"""World members and roles: owner, editor, viewer (docs/API_CONTRACT.md, Auth)."""

from typing import Any

import pytest
from api_helpers import P, load_factory
from fastapi.testclient import TestClient

OWNER = {"X-Dev-User": "olivia"}
EDITOR = {"X-Dev-User": "eddie"}
VIEWER = {"X-Dev-User": "vera"}
STRANGER = {"X-Dev-User": "sam"}
BLOCK = {"kind": "block_zone", "zone": {"kind": "zone_name", "value": "Main Pathway"}}
QUERY = {
    "query_type": "find_within_distance",
    "target_entity": {"kind": "entity_type", "value": "machine"},
    "spatial_constraints": [
        {
            "kind": "within_distance",
            "of": {"kind": "entity_name", "value": "Emergency Exit"},
            "distance_m": 5,
        }
    ],
}


@pytest.fixture
def wid(client: TestClient) -> str:
    world_id = load_factory(client, headers=OWNER)
    for who, role in (("eddie", "editor"), ("vera", "viewer")):
        r = client.put(f"{P}/worlds/{world_id}/members/{who}", json={"role": role}, headers=OWNER)
        assert r.status_code == 200, r.text
    return world_id


def call(client: TestClient, wid: str, op: str, headers: dict[str, str]) -> Any:
    ops = {
        "get": ("GET", f"/worlds/{wid}", None),
        "entities": ("GET", f"/worlds/{wid}/entities", None),
        "zones": ("GET", f"/worlds/{wid}/zones", None),
        "query": ("POST", f"/worlds/{wid}/queries", QUERY),
        "sim_list": ("GET", f"/worlds/{wid}/simulations", None),
        "members": ("GET", f"/worlds/{wid}/members", None),
        "add_entity": ("POST", f"/worlds/{wid}/entities", {"name": "N", "position": [1, 0, 1]}),
        "add_zone": (
            "POST",
            f"/worlds/{wid}/zones",
            {"name": "Z", "footprint": [[0, 0], [1, 0], [1, 1]]},
        ),
        "simulate": ("POST", f"/worlds/{wid}/simulations", {"modifications": [BLOCK]}),
        "rename": ("PATCH", f"/worlds/{wid}", {"name": "renamed"}),
        "share": ("PUT", f"/worlds/{wid}/members/zed", {"role": "viewer"}),
    }
    method, path, body = ops[op]
    return client.request(method, P + path, json=body, headers=headers)


READ = ["get", "entities", "zones", "query", "sim_list", "members"]
EDIT = ["add_entity", "add_zone", "simulate"]
OWN = ["rename", "share"]


@pytest.mark.parametrize("op", READ)
def test_every_role_can_read_and_query(client: TestClient, wid: str, op: str) -> None:
    for who in (OWNER, EDITOR, VIEWER):
        assert call(client, wid, op, who).status_code == 200, (op, who)


@pytest.mark.parametrize("op", EDIT)
def test_editors_can_change_content_viewers_cannot(client: TestClient, wid: str, op: str) -> None:
    assert call(client, wid, op, EDITOR).status_code == 201
    assert call(client, wid, op, OWNER).status_code == 201
    r = call(client, wid, op, VIEWER)
    assert r.status_code == 403 and r.json()["code"] == "forbidden"


@pytest.mark.parametrize("op", OWN)
def test_only_the_owner_renames_and_shares(client: TestClient, wid: str, op: str) -> None:
    for who in (EDITOR, VIEWER):
        r = call(client, wid, op, who)
        assert r.status_code == 403 and r.json()["code"] == "forbidden", (op, who)
    assert call(client, wid, op, OWNER).status_code == 200


@pytest.mark.parametrize("op", READ + EDIT + OWN)
def test_non_members_see_404_not_403(client: TestClient, wid: str, op: str) -> None:
    r = call(client, wid, op, STRANGER)
    assert r.status_code == 404 and r.json()["code"] == "not_found"


def test_only_the_owner_deletes(client: TestClient, wid: str) -> None:
    for who in (EDITOR, VIEWER):
        assert client.delete(f"{P}/worlds/{wid}", headers=who).status_code == 403
    assert client.delete(f"{P}/worlds/{wid}", headers=OWNER).status_code == 204
    # memberships go with the world
    assert client.get(f"{P}/worlds/{wid}", headers=EDITOR).status_code == 404
    assert client.get(f"{P}/worlds", headers=EDITOR).json()["items"] == []


def test_member_list_and_shared_worlds_listing(client: TestClient, wid: str) -> None:
    members = client.get(f"{P}/worlds/{wid}/members", headers=VIEWER).json()
    assert members == [
        {"user_sub": "olivia", "role": "owner"},
        {"user_sub": "eddie", "role": "editor"},
        {"user_sub": "vera", "role": "viewer"},
    ]
    for who in (OWNER, EDITOR, VIEWER):
        ids = [w["id"] for w in client.get(f"{P}/worlds", headers=who).json()["items"]]
        assert ids == [wid]
    assert client.get(f"{P}/worlds", headers=STRANGER).json()["items"] == []


def test_role_change_and_removal(client: TestClient, wid: str) -> None:
    r = client.put(f"{P}/worlds/{wid}/members/vera", json={"role": "editor"}, headers=OWNER)
    assert r.status_code == 200 and r.json() == {"user_sub": "vera", "role": "editor"}
    assert call(client, wid, "add_entity", VIEWER).status_code == 201  # vera is an editor now
    assert client.delete(f"{P}/worlds/{wid}/members/vera", headers=OWNER).status_code == 204
    assert call(client, wid, "get", VIEWER).status_code == 404
    assert client.delete(f"{P}/worlds/{wid}/members/vera", headers=OWNER).status_code == 404


def test_members_can_leave_but_not_remove_others(client: TestClient, wid: str) -> None:
    r = client.delete(f"{P}/worlds/{wid}/members/eddie", headers=VIEWER)
    assert r.status_code == 403
    assert client.delete(f"{P}/worlds/{wid}/members/vera", headers=VIEWER).status_code == 204
    assert call(client, wid, "get", VIEWER).status_code == 404


def test_owner_cannot_be_changed_or_removed(client: TestClient, wid: str) -> None:
    r = client.put(f"{P}/worlds/{wid}/members/olivia", json={"role": "viewer"}, headers=OWNER)
    assert r.status_code == 409
    assert client.delete(f"{P}/worlds/{wid}/members/olivia", headers=OWNER).status_code == 409
    r = client.put(f"{P}/worlds/{wid}/members/eddie", json={"role": "owner"}, headers=OWNER)
    assert r.status_code == 422  # ownership cannot be granted


@pytest.mark.parametrize("sub", ["has space", "x" * 129, "semi;colon"])
def test_member_ids_are_validated(client: TestClient, wid: str, sub: str) -> None:
    r = client.put(f"{P}/worlds/{wid}/members/{sub}", json={"role": "viewer"}, headers=OWNER)
    assert r.status_code == 422


def test_unknown_fields_in_member_body_are_rejected(client: TestClient, wid: str) -> None:
    r = client.put(
        f"{P}/worlds/{wid}/members/zed", json={"role": "viewer", "admin": True}, headers=OWNER
    )
    assert r.status_code == 422


def test_shared_worlds_do_not_count_against_the_owner_limit(client: TestClient, wid: str) -> None:
    # eddie is a member of one world but owns none, so creating one must work normally.
    assert client.post(f"{P}/worlds", json={"name": "own"}, headers=EDITOR).status_code == 201
    names = sorted(w["name"] for w in client.get(f"{P}/worlds", headers=EDITOR).json()["items"])
    assert names == ["Synthetic Factory (demo)", "own"]


def test_viewer_can_ask_ai_route_exists_but_cannot_simulate(client: TestClient, wid: str) -> None:
    r = client.post(f"{P}/worlds/{wid}/ai-query", json={"question": "near exit?"}, headers=VIEWER)
    assert r.status_code == 503 and r.json()["code"] == "llm_not_configured"  # past the role check
    r = client.post(f"{P}/worlds/{wid}/ai-query", json={"question": "near exit?"}, headers=STRANGER)
    assert r.status_code == 404
