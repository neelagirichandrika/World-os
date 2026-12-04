"""Validate a binary glTF (GLB) file and extract object boxes from its node tree.

Uploaded files are hostile. This module therefore:
- reads only the GLB header and the JSON chunk; it never decodes the binary buffers, images or
  any compressed payload, so there is nothing to decompress or execute;
- checks the magic bytes, version and every declared length against the real size before it
  allocates anything;
- caps the JSON size, node count, tree depth and number of results;
- rejects any external or embedded `uri` (buffers and images must live in the GLB itself).

Geometry comes from the POSITION accessor `min`/`max` that the glTF specification requires. A
node without them is returned without a box (unknown), never with a box at the origin.

It is meant to run inside the worker child process (see sandbox.py) with time and memory limits.
Coordinates stay as stored: glTF is right-handed, Y-up, meters, like the contracts.
"""

import json
import math
import re
import struct
from dataclasses import dataclass, field
from typing import Any

MAGIC = b"glTF"
JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942
HEADER_BYTES = 12
CHUNK_HEADER_BYTES = 8


class InvalidAsset(ValueError):
    """The file is not an acceptable GLB. `code` is stable; the message is safe to show."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class LoaderLimits:
    max_bytes: int = 200 * 1024 * 1024
    max_gltf_bytes: int = 20 * 1024 * 1024  # .gltf JSON including embedded data: buffers
    max_json_bytes: int = 8 * 1024 * 1024
    max_nodes: int = 5_000
    max_depth: int = 64
    max_entities: int = 2_000


@dataclass(frozen=True)
class ExtractedNode:
    name: str
    node_path: str
    entity_type: str
    type_guessed: bool
    position: tuple[float, float, float]
    box_min: tuple[float, float, float] | None
    box_max: tuple[float, float, float] | None
    is_obstacle: bool


@dataclass
class Extraction:
    nodes: list[ExtractedNode] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    skipped: int = 0


# Name keywords to entity types. First match wins, so order matters. The guess is marked as such
# (`type_guessed`); the API gives it a confidence below 1 and never presents it as certain.
_TYPE_RULES: tuple[tuple[str, str], ...] = (
    (r"\b(emergency[ _-]?)?exit\b", "exit"),
    (r"\bentrance\b|\bentry\b", "entrance"),
    (r"\bconveyor\b|\bbelt\b", "conveyor"),
    (r"\bmachine\b|\bcnc\b|\blathe\b|\bpress\b|\bmill\b", "machine"),
    (r"\brack\b|\bshelf\b|\bshelving\b", "storage_rack"),
    (r"\bcart\b|\btrolley\b", "cart"),
    (r"\bcabinet\b|\blocker\b", "cabinet"),
    (r"\bwall\b", "wall"),
    (r"\bfloor\b|\bground\b|\bslab\b", "floor"),
)
_NON_OBSTACLE = {"floor", "exit", "entrance"}
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")


def guess_type(name: str) -> str | None:
    text = re.sub(r"[_\-.]+", " ", name.lower())
    for pattern, entity_type in _TYPE_RULES:
        if re.search(pattern, text):
            return entity_type
    return None


def clean_name(raw: object, index: int) -> str:
    text = _CONTROL.sub(" ", raw) if isinstance(raw, str) else ""
    text = " ".join(text.split())[:200]
    return text or f"node_{index}"


def read_json_chunk(data: bytes, limits: LoaderLimits) -> dict[str, Any]:
    size = len(data)
    if size > limits.max_bytes:
        raise InvalidAsset("too_large", f"file is larger than {limits.max_bytes} bytes")
    if size < HEADER_BYTES + CHUNK_HEADER_BYTES:
        raise InvalidAsset("not_glb", "file is too short to be a GLB")
    if data[:4] != MAGIC:
        raise InvalidAsset("not_glb", "missing glTF magic bytes (this is not a GLB file)")
    version, total = struct.unpack_from("<II", data, 4)
    if version != 2:
        raise InvalidAsset("unsupported_version", f"glTF version {version} is not supported")
    if total != size:
        raise InvalidAsset("bad_length", "declared length does not match the file size")

    offset = HEADER_BYTES
    chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
    if chunk_type != JSON_CHUNK:
        raise InvalidAsset("bad_chunk", "first chunk is not JSON")
    if chunk_len > limits.max_json_bytes:
        raise InvalidAsset("json_too_large", "scene description is too large")
    start = offset + CHUNK_HEADER_BYTES
    end = start + chunk_len
    if end > size:
        raise InvalidAsset("bad_length", "JSON chunk runs past the end of the file")
    try:
        document = json.loads(data[start:end].decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise InvalidAsset("bad_json", "scene description is not valid JSON") from exc
    if not isinstance(document, dict):
        raise InvalidAsset("bad_json", "scene description is not an object")

    # Remaining chunks must have honest lengths. Their content is never read.
    pos = end
    while pos < size:
        if pos + CHUNK_HEADER_BYTES > size:
            raise InvalidAsset("bad_length", "truncated chunk header")
        length, _kind = struct.unpack_from("<II", data, pos)
        pos += CHUNK_HEADER_BYTES + length
        if pos > size:
            raise InvalidAsset("bad_length", "chunk runs past the end of the file")
    return document


def _reject_external_uris(document: dict[str, Any]) -> None:
    for key in ("buffers", "images"):
        items = document.get(key, [])
        if not isinstance(items, list):
            raise InvalidAsset("bad_json", f"'{key}' must be a list")
        for item in items:
            if isinstance(item, dict) and "uri" in item:
                raise InvalidAsset(
                    "external_uri",
                    "files that reference external or embedded URIs are not accepted; "
                    "export a self-contained GLB",
                )


def _is_num(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _vec(value: object, n: int) -> list[float] | None:
    if isinstance(value, list) and len(value) == n and all(_is_num(v) for v in value):
        return [float(v) for v in value]
    return None


Matrix = list[list[float]]


def _identity() -> Matrix:
    return [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]


def _mul(a: Matrix, b: Matrix) -> Matrix:
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _local_matrix(node: dict[str, Any]) -> Matrix | None:
    """Column-major `matrix`, or composed T * R * S. None when the node's values are invalid."""
    raw = node.get("matrix")
    if raw is not None:
        m = _vec(raw, 16)
        if m is None:
            return None
        return [[m[c * 4 + r] for c in range(4)] for r in range(4)]
    t = _vec(node.get("translation", [0, 0, 0]), 3)
    r = _vec(node.get("rotation", [0, 0, 0, 1]), 4)
    s = _vec(node.get("scale", [1, 1, 1]), 3)
    if t is None or r is None or s is None:
        return None
    x, y, z, w = r
    norm = math.sqrt(x * x + y * y + z * z + w * w)
    if norm < 1e-9:
        return None
    x, y, z, w = x / norm, y / norm, z / norm, w / norm
    rot = [
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]
    mat = _identity()
    for i in range(3):
        for j in range(3):
            mat[i][j] = rot[i][j] * s[j]
        mat[i][3] = t[i]
    return mat


def _mesh_box(
    document: dict[str, Any], mesh_index: object
) -> tuple[list[float], list[float]] | None:
    """Local-space min/max of a mesh from its POSITION accessors, or None when unknown."""
    meshes = document.get("meshes", [])
    accessors = document.get("accessors", [])
    if not isinstance(mesh_index, int) or not isinstance(meshes, list):
        return None
    if not 0 <= mesh_index < len(meshes) or not isinstance(accessors, list):
        return None
    mesh = meshes[mesh_index]
    prims = mesh.get("primitives", []) if isinstance(mesh, dict) else []
    lo: list[float] | None = None
    hi: list[float] | None = None
    if not isinstance(prims, list) or not prims:
        return None
    for prim in prims:
        attributes = prim.get("attributes", {}) if isinstance(prim, dict) else {}
        idx = attributes.get("POSITION") if isinstance(attributes, dict) else None
        if not isinstance(idx, int) or not 0 <= idx < len(accessors):
            return None
        acc = accessors[idx]
        a_min = _vec(acc.get("min"), 3) if isinstance(acc, dict) else None
        a_max = _vec(acc.get("max"), 3) if isinstance(acc, dict) else None
        if a_min is None or a_max is None or any(a > b for a, b in zip(a_min, a_max, strict=True)):
            return None
        lo = a_min if lo is None else [min(a, b) for a, b in zip(lo, a_min, strict=True)]
        hi = a_max if hi is None else [max(a, b) for a, b in zip(hi, a_max, strict=True)]
    return (lo, hi) if lo is not None and hi is not None else None


def extract_nodes(data: bytes, limits: LoaderLimits | None = None) -> Extraction:
    """Validate a GLB and return one entry per node that has a mesh. Raises InvalidAsset."""
    limits = limits or LoaderLimits()
    document = read_json_chunk(data, limits)
    _reject_external_uris(document)
    return _walk(document, limits)


def read_gltf_json(data: bytes, limits: LoaderLimits) -> dict[str, Any]:
    """Validate a .gltf (JSON) file: size, UTF-8 JSON object, asset.version "2.0", and only
    embedded `data:` URIs. Embedded buffers are never decoded, only counted in the size."""
    if len(data) > limits.max_gltf_bytes:
        raise InvalidAsset("too_large", f".gltf files may be at most {limits.max_gltf_bytes} bytes")
    head = data[:64].lstrip()
    if data[:4] == MAGIC:
        raise InvalidAsset("not_gltf", "this is a binary GLB; upload it as model/gltf-binary")
    if not head.startswith(b"{"):
        raise InvalidAsset("not_gltf", "not a glTF JSON file")
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise InvalidAsset("bad_json", "scene description is not valid JSON") from exc
    if not isinstance(document, dict):
        raise InvalidAsset("bad_json", "scene description is not an object")
    asset = document.get("asset")
    if not isinstance(asset, dict) or asset.get("version") != "2.0":
        raise InvalidAsset("unsupported_version", 'asset.version must be "2.0"')
    for key in ("buffers", "images"):
        items = document.get(key, [])
        if not isinstance(items, list):
            raise InvalidAsset("bad_json", f"'{key}' must be a list")
        for item in items:
            uri = item.get("uri") if isinstance(item, dict) else None
            if uri is not None and not (isinstance(uri, str) and uri.startswith("data:")):
                raise InvalidAsset(
                    "external_uri",
                    "the file references external files; embed them (data: URIs) or export a GLB",
                )
    return document


def extract_gltf_nodes(data: bytes, limits: LoaderLimits | None = None) -> Extraction:
    """Validate a .gltf (JSON) file and return one entry per mesh node. Raises InvalidAsset."""
    limits = limits or LoaderLimits()
    return _walk(read_gltf_json(data, limits), limits)


def _walk(document: dict[str, Any], limits: LoaderLimits) -> Extraction:
    nodes = document.get("nodes", [])
    if not isinstance(nodes, list):
        raise InvalidAsset("bad_json", "'nodes' must be a list")
    if len(nodes) > limits.max_nodes:
        raise InvalidAsset("too_many_nodes", f"more than {limits.max_nodes} nodes")
    scenes = document.get("scenes", [])
    scene_index = document.get("scene", 0)
    roots: list[int] = []
    if isinstance(scenes, list) and scenes:
        scene = (
            scenes[scene_index]
            if isinstance(scene_index, int) and 0 <= scene_index < len(scenes)
            else scenes[0]
        )
        listed = scene.get("nodes", []) if isinstance(scene, dict) else []
        roots = [n for n in listed if isinstance(n, int)] if isinstance(listed, list) else []
    elif nodes:
        roots = list(range(len(nodes)))

    result = Extraction()
    visited: set[int] = set()
    stack: list[tuple[int, Matrix, str, int]] = [(r, _identity(), "", 0) for r in reversed(roots)]
    while stack:
        index, parent_matrix, parent_path, depth = stack.pop()
        if not 0 <= index < len(nodes) or not isinstance(nodes[index], dict):
            result.skipped += 1
            continue
        if index in visited:
            raise InvalidAsset("bad_tree", "a node is reachable twice (cycle or shared child)")
        if depth > limits.max_depth:
            raise InvalidAsset("too_deep", f"node tree is deeper than {limits.max_depth}")
        visited.add(index)
        node: dict[str, Any] = nodes[index]
        local = _local_matrix(node)
        if local is None:
            result.skipped += 1
            result.warnings.append(f"node {index} has invalid transform values and was skipped")
            continue
        world = _mul(parent_matrix, local)
        name = clean_name(node.get("name"), index)
        path = f"{parent_path}/{index}"

        children = node.get("children", [])
        if isinstance(children, list):
            for child in reversed(children):
                if isinstance(child, int):
                    stack.append((child, world, path, depth + 1))

        if "mesh" not in node:
            continue
        if len(result.nodes) >= limits.max_entities:
            result.skipped += 1
            continue
        box = _mesh_box(document, node["mesh"])
        guessed = guess_type(name)
        entity_type = guessed or "unknown"
        origin = (world[0][3], world[1][3], world[2][3])
        if box is None:
            result.warnings.append(f"'{name}' has no bounds in the file; its geometry is unknown")
            result.nodes.append(
                ExtractedNode(
                    name,
                    path,
                    entity_type,
                    guessed is not None,
                    origin,
                    None,
                    None,
                    entity_type not in _NON_OBSTACLE,
                )
            )
            continue
        lo, hi = box
        corners = [
            (x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])
        ]
        pts = [
            tuple(
                world[r][0] * c[0] + world[r][1] * c[1] + world[r][2] * c[2] + world[r][3]
                for r in range(3)
            )
            for c in corners
        ]
        bmin = (min(p[0] for p in pts), min(p[1] for p in pts), min(p[2] for p in pts))
        bmax = (max(p[0] for p in pts), max(p[1] for p in pts), max(p[2] for p in pts))
        if not all(math.isfinite(v) for v in (*bmin, *bmax)):
            result.skipped += 1
            continue
        center = tuple((a + b) / 2 for a, b in zip(bmin, bmax, strict=True))
        result.nodes.append(
            ExtractedNode(
                name,
                path,
                entity_type,
                guessed is not None,
                (center[0], bmin[1], center[2]),
                bmin,
                bmax,
                entity_type not in _NON_OBSTACLE,
            )
        )
    return result
