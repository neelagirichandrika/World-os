"""Child-process entry point: reads a file from stdin, writes the extraction as JSON to stdout.

Run as `python -m worldos_loader.worker <glb|gltf> [max_bytes max_gltf_bytes]`. It has no network
or database access by design; the parent passes only the file bytes and a scrubbed environment.
Exit code 0 with a JSON document on success, 3 with a JSON error on an invalid file, 2 for bad
arguments, any other code on a crash.
"""

import json
import sys
from dataclasses import asdict

from .glb import InvalidAsset, LoaderLimits, extract_gltf_nodes, extract_nodes


def main(argv: list[str]) -> int:
    kind = argv[0] if argv else "glb"
    if kind not in ("glb", "gltf"):
        return 2
    limits = LoaderLimits()
    if len(argv) >= 3 and argv[1].isdigit() and argv[2].isdigit():
        limits = LoaderLimits(max_bytes=int(argv[1]), max_gltf_bytes=int(argv[2]))
    data = sys.stdin.buffer.read()
    try:
        extraction = (extract_nodes if kind == "glb" else extract_gltf_nodes)(data, limits)
    except InvalidAsset as exc:
        sys.stdout.write(json.dumps({"error": {"code": exc.code, "message": str(exc)}}))
        return 3
    sys.stdout.write(json.dumps(asdict(extraction)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
