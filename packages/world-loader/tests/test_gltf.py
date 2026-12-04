""".gltf (JSON) import: same node walk as GLB, its own file rules."""

import json
from typing import Any

import pytest
from glb_helpers import box_node, make_glb, scene
from worldos_loader import (
    InvalidAsset,
    LoaderLimits,
    extract_gltf_nodes,
    extract_in_subprocess,
    extract_nodes,
)


def gltf(document: dict[str, Any]) -> bytes:
    return json.dumps(document).encode("utf-8")


def code_of(data: bytes, limits: LoaderLimits | None = None) -> str:
    with pytest.raises(InvalidAsset) as info:
        extract_gltf_nodes(data, limits)
    return info.value.code


DOC = scene([box_node("Machine A", (3.0, 1.0, 5.0), (2.0, 2.0, 4.0))])


def test_gltf_gives_the_same_result_as_the_glb_of_the_same_scene() -> None:
    assert extract_gltf_nodes(gltf(DOC)) == extract_nodes(make_glb(DOC))
    (node,) = extract_gltf_nodes(gltf(DOC)).nodes
    assert node.box_min == (2.0, 0.0, 3.0) and node.box_max == (4.0, 2.0, 7.0)


def test_embedded_data_uris_are_allowed_and_not_decoded() -> None:
    doc = {**DOC, "buffers": [{"byteLength": 4, "uri": "data:application/octet-stream;base64,!!"}]}
    assert len(extract_gltf_nodes(gltf(doc)).nodes) == 1  # invalid base64 is never looked at


@pytest.mark.parametrize("uri", ["scene.bin", "http://evil.example/a.bin", "file:///etc/passwd"])
def test_external_uris_are_rejected(uri: str) -> None:
    assert code_of(gltf({**DOC, "buffers": [{"byteLength": 4, "uri": uri}]})) == "external_uri"
    assert code_of(gltf({**DOC, "images": [{"uri": uri}]})) == "external_uri"


def test_version_and_format_checks() -> None:
    assert code_of(gltf({**DOC, "asset": {"version": "1.0"}})) == "unsupported_version"
    assert code_of(gltf({k: v for k, v in DOC.items() if k != "asset"})) == "unsupported_version"
    assert code_of(b"[1, 2, 3]") == "not_gltf"
    assert code_of(b"{not json") == "bad_json"
    assert code_of(b"\xff\xfe{}") == "not_gltf"
    assert code_of(make_glb(DOC)) == "not_gltf"  # a GLB sent as .gltf is named as such


def test_size_limit_applies_before_parsing() -> None:
    assert code_of(gltf(DOC), LoaderLimits(max_gltf_bytes=50)) == "too_large"


def test_child_process_handles_gltf() -> None:
    assert extract_in_subprocess(gltf(DOC), kind="gltf") == extract_gltf_nodes(gltf(DOC))
    with pytest.raises(InvalidAsset) as info:
        extract_in_subprocess(gltf({**DOC, "images": [{"uri": "x.png"}]}), kind="gltf")
    assert info.value.code == "external_uri"
