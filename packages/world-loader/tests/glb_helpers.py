"""Build small GLB files for tests (no external tools)."""

import json
import struct
from typing import Any

JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942


def make_glb(document: dict[str, Any], binary: bytes = b"") -> bytes:
    raw = json.dumps(document, separators=(",", ":")).encode("utf-8")
    raw += b" " * (-len(raw) % 4)
    chunks = struct.pack("<II", len(raw), JSON_CHUNK) + raw
    if binary:
        padded = binary + b"\x00" * (-len(binary) % 4)
        chunks += struct.pack("<II", len(padded), BIN_CHUNK) + padded
    return b"glTF" + struct.pack("<II", 2, 12 + len(chunks)) + chunks


def cube_accessors() -> list[dict[str, Any]]:
    return [
        {"componentType": 5126, "count": 24, "type": "VEC3", "min": [-0.5] * 3, "max": [0.5] * 3}
    ]


def scene(nodes: list[dict[str, Any]], roots: list[int] | None = None) -> dict[str, Any]:
    """A document with one unit-cube mesh (index 0) and the given nodes."""
    return {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": roots if roots is not None else list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "accessors": cube_accessors(),
    }


def box_node(name: str, centre: tuple[float, float, float], size: tuple[float, float, float]):  # type: ignore[no-untyped-def]
    return {"name": name, "mesh": 0, "translation": list(centre), "scale": list(size)}
