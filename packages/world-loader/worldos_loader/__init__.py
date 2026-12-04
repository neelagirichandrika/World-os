"""Asset validation and entity extraction for uploaded GLB files.

`extract_in_subprocess` is the entry point the API uses: it runs the parser (`glb.py`) in a child
process with time and memory limits. The parser reads only the GLB header and JSON chunk.
"""

from .glb import (
    ExtractedNode,
    Extraction,
    InvalidAsset,
    LoaderLimits,
    extract_gltf_nodes,
    extract_nodes,
)
from .sandbox import WorkerFailure, extract_in_subprocess

__version__ = "0.1.0"

__all__ = [
    "ExtractedNode",
    "Extraction",
    "InvalidAsset",
    "LoaderLimits",
    "WorkerFailure",
    "extract_gltf_nodes",
    "extract_in_subprocess",
    "extract_nodes",
]
