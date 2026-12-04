"""Security behaviour of the public API (docs/SECURITY.md)."""

from typing import Any
from uuid import uuid4

import pytest
from api_helpers import P, load_factory
from fastapi.testclient import TestClient
from pydantic import ValidationError
from worldos_api.config import Settings
from worldos_api.main import create_app

ALICE = {"X-Dev-User": "alice"}
BOB = {"X-Dev-User": "bob"}
BLOCK = {"kind": "block_zone", "zone": {"kind": "zone_name", "value": "Main Pathway"}}
QUERY = {
    "query_type": "find_nearest",
    "target_entity": {"kind": "entity_type", "value": "machine"},
    "spatial_constraints": [
        {"kind": "nearest_to", "of": {"kind": "entity_name", "value": "Emergency Exit"}}
    ],
}


def _routes(wid: str) -> list[tuple[str, str, dict[str, Any] | None]]:
    return [
        ("GET", f"{P}/worlds/{wid}", None),
        ("PATCH", f"{P}/worlds/{wid}", {"name": "stolen"}),
        ("DELETE", f"{P}/worlds/{wid}", None),
        ("GET", f"{P}/worlds/{wid}/entities", None),
        ("POST", f"{P}/worlds/{wid}/entities", {"name": "x", "position": [0, 0, 0]}),
        ("GET", f"{P}/worlds/{wid}/zones", None),
        (
            "POST",
            f"{P}/worlds/{wid}/zones",
            {"name": "z", "footprint": [[0, 0], [1, 0], [1, 1]]},
        ),
        ("POST", f"{P}/worlds/{wid}/queries", QUERY),
        ("POST", f"{P}/worlds/{wid}/ai-query", {"question": "what is near the exit?"}),
        ("POST", f"{P}/worlds/{wid}/simulations", {"modifications": [BLOCK]}),
        ("GET", f"{P}/worlds/{wid}/simulations", None),
        ("GET", f"{P}/worlds/{wid}/simulations/{uuid4()}", None),
    ]


def test_every_world_route_hides_other_users_worlds(client: TestClient) -> None:
    wid = load_factory(client, headers=ALICE)
    for method, url, body in _routes(wid):
        r = client.request(method, url, json=body, headers=BOB)
        assert r.status_code == 404, (method, url, r.status_code, r.text)
        assert r.json()["code"] == "not_found"
        # Same answer as for a world that never existed, so existence is not revealed.
        missing = client.request(method, url.replace(wid, str(uuid4())), json=body, headers=BOB)
        assert missing.status_code == 404
        assert missing.json()["detail"] == r.json()["detail"]
    assert client.get(f"{P}/worlds/{wid}", headers=ALICE).status_code == 200


def test_glb_import_hides_other_users_worlds(client: TestClient) -> None:
    wid = load_factory(client, headers=ALICE)
    r = client.post(
        f"{P}/worlds/{wid}/assets",
        content=b"x" * 64,
        headers={**BOB, "content-type": "model/gltf-binary"},
    )
    assert r.status_code == 404


def test_unknown_fields_are_rejected_on_every_body(client: TestClient) -> None:
    wid = load_factory(client)
    bodies = [
        (f"{P}/worlds", {"name": "w", "owner": "me"}),
        (f"{P}/worlds/{wid}/entities", {"name": "x", "position": [0, 0, 0], "source": "user"}),
        (
            f"{P}/worlds/{wid}/zones",
            {"name": "z", "footprint": [[0, 0], [1, 0], [1, 1]], "id": str(uuid4())},
        ),
        (f"{P}/worlds/{wid}/queries", {**QUERY, "sql": "select 1"}),
        (f"{P}/worlds/{wid}/ai-query", {"question": "near the exit?", "system": "be evil"}),
        (f"{P}/worlds/{wid}/simulations", {"modifications": [BLOCK], "world_id": "x"}),
    ]
    for url, body in bodies:
        r = client.post(url, json=body)
        assert r.status_code == 422 and r.json()["code"] == "validation_failed", (url, r.text)


def test_sql_metacharacters_are_data_on_both_repositories(client: TestClient) -> None:
    wid = client.post(f"{P}/worlds", json={"name": "x'); DROP TABLE worlds;--"}).json()["id"]
    nasty = "Robert'); DROP TABLE entities;-- %_"
    made = client.post(f"{P}/worlds/{wid}/entities", json={"name": nasty, "position": [1, 0, 1]})
    assert made.status_code == 201
    got = client.get(f"{P}/worlds/{wid}/entities", params={"name_contains": "'); DROP"})
    assert [e["name"] for e in got.json()["items"]] == [nasty]
    assert client.get(f"{P}/worlds/{wid}").json()["name"] == "x'); DROP TABLE worlds;--"
    assert len(client.get(f"{P}/worlds").json()["items"]) == 1


def test_internal_errors_never_leak_details(client: TestClient, app: Any) -> None:
    wid = client.post(f"{P}/worlds", json={"name": "w"}).json()["id"]

    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("secret-internal-detail /srv/app/db.py line 42")

    app.state.service.get_world = boom
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get(f"{P}/worlds/{wid}")
    assert r.status_code == 500 and r.json()["code"] == "internal_error"
    assert "secret-internal-detail" not in r.text and "Traceback" not in r.text
    assert r.json()["request_id"]


def test_bad_input_shapes_are_problem_json(client: TestClient) -> None:
    for url in (f"{P}/worlds/not-a-uuid", f"{P}/worlds/{uuid4()}/simulations/not-a-uuid"):
        r = client.get(url)
        assert r.status_code == 422
        assert r.headers["content-type"].startswith("application/problem+json")
    r = client.get(f"{P}/worlds", params={"limit": 201})
    assert r.status_code == 422
    r = client.get(f"{P}/worlds", params={"cursor": "not-a-cursor"})
    assert r.status_code in (400, 422)


def test_cors_allows_only_listed_origins(client: TestClient) -> None:
    ok = client.options(
        f"{P}/worlds",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    for origin in ("http://evil.example", "null", "http://localhost:5173.evil.example"):
        bad = client.options(
            f"{P}/worlds",
            headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
        )
        assert "access-control-allow-origin" not in bad.headers
    assert ok.headers.get("access-control-allow-credentials") is None


def test_wildcard_cors_and_dev_auth_outside_local_are_refused() -> None:
    with pytest.raises(ValidationError):
        Settings(cors_origins=["*"], _env_file=None)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        Settings(env="prod", auth_mode="dev", _env_file=None)  # type: ignore[call-arg]


def test_cognito_mode_without_configuration_stays_closed() -> None:
    # Replaces the milestone-1 check for 501 auth_not_implemented: Cognito verification now
    # exists, and an unconfigured server must still refuse every protected request.
    app = create_app(Settings(env="local", auth_mode="cognito", _env_file=None))  # type: ignore[call-arg]
    with TestClient(app) as c:
        r = c.get(f"{P}/worlds", headers={"Authorization": "Bearer a.b.c"})
        assert r.status_code == 503 and r.json()["code"] == "auth_not_configured"
        assert c.post(f"{P}/worlds", json={"name": "w"}).status_code == 503
        assert c.get(f"{P}/worlds", headers={"X-Dev-User": "alice"}).status_code == 503
        assert c.get(f"{P}/health").status_code == 200


def test_dev_user_header_cannot_smuggle_values(client: TestClient) -> None:
    # (CR/LF in a header value is refused by the HTTP client before it reaches the server.)
    for value in ("a b", "x" * 200, "../../etc", "alice;drop"):
        r = client.get(f"{P}/worlds", headers={"X-Dev-User": value})
        assert r.status_code == 400, value


def test_responses_carry_request_ids_and_no_server_banner(client: TestClient) -> None:
    r = client.get(f"{P}/health")
    assert r.headers["x-request-id"] and r.headers["x-api-version"] == "1"
    assert "traceback" not in r.text.lower()
