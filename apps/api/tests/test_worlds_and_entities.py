from uuid import UUID, uuid4

import pytest
from api_helpers import P
from fastapi.testclient import TestClient
from pydantic import ValidationError
from worldos_api.config import Settings
from worldos_contracts import Problem, SpatialEntity, World, Zone

BOX = {"min": [0, 0, 0], "max": [2, 2, 2]}


def _world(client: TestClient, name: str = "W", headers: dict[str, str] | None = None) -> str:
    r = client.post(f"{P}/worlds", json={"name": name}, headers=headers)
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def _entity(client: TestClient, wid: str, **over):  # type: ignore[no-untyped-def]
    body = {"name": "E", "entity_type": "machine", "position": [1, 1, 1], "bounding_box": BOX}
    body.update(over)
    return client.post(f"{P}/worlds/{wid}/entities", json=body)


def _assert_problem(r, status: int, code: str) -> Problem:  # type: ignore[no-untyped-def]
    assert r.status_code == status, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    p = Problem.model_validate(r.json())
    assert p.code == code and p.status == status and p.request_id
    return p


# ---------------------------------------------------------------- worlds
def test_create_and_get_world(client: TestClient):
    r = client.post(f"{P}/worlds", json={"name": "  Plant 1  ", "metadata": {"site": "x"}})
    assert r.status_code == 201
    world = World.model_validate(r.json())
    assert world.name == "Plant 1" and world.version == 1 and world.status == "created"
    assert world.capabilities.metric_scale and not world.capabilities.entities
    assert r.headers["location"] == f"{P}/worlds/{world.id}"
    got = client.get(f"{P}/worlds/{world.id}")
    assert got.status_code == 200 and World.model_validate(got.json()) == world


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 201},
        {"name": "ok", "unknown_field": 1},
        {"name": "ok", "coordinate_system": {"unit": "foot"}},
        {"name": "ok", "coordinate_system": {"unit_scale_applied": 0}},
        {"name": "ok", "metadata": {"blob": "x" * 20000}},
    ],
)
def test_create_world_validation(client: TestClient, body):  # type: ignore[no-untyped-def]
    p = _assert_problem(client.post(f"{P}/worlds", json=body), 422, "validation_failed")
    assert p.errors


def test_malformed_json_is_422_problem(client: TestClient):
    r = client.post(
        f"{P}/worlds", content=b"{not json", headers={"content-type": "application/json"}
    )
    assert r.status_code == 422 and r.json()["code"] == "validation_failed"


def test_unknown_world_404(client: TestClient):
    _assert_problem(client.get(f"{P}/worlds/{uuid4()}"), 404, "not_found")
    _assert_problem(client.get(f"{P}/worlds/not-a-uuid"), 422, "validation_failed")


def test_other_users_world_looks_missing(client: TestClient):
    wid = _world(client, headers={"X-Dev-User": "alice"})
    assert client.get(f"{P}/worlds/{wid}", headers={"X-Dev-User": "alice"}).status_code == 200
    _assert_problem(
        client.get(f"{P}/worlds/{wid}", headers={"X-Dev-User": "bob"}), 404, "not_found"
    )
    r = client.post(
        f"{P}/worlds/{wid}/entities",
        json={"name": "x", "position": [0, 0, 0]},
        headers={"X-Dev-User": "bob"},
    )
    _assert_problem(r, 404, "not_found")
    assert client.get(f"{P}/worlds", headers={"X-Dev-User": "bob"}).json()["items"] == []


def test_invalid_dev_user_header_rejected(client: TestClient):
    r = client.get(f"{P}/worlds", headers={"X-Dev-User": "bad user!"})
    _assert_problem(r, 400, "bad_request")


def test_world_list_pagination(client: TestClient):
    ids = [_world(client, f"W{i}") for i in range(5)]
    first = client.get(f"{P}/worlds?limit=2").json()
    assert [w["id"] for w in first["items"]] == ids[:2] and first["next_cursor"]
    second = client.get(f"{P}/worlds?limit=2&cursor={first['next_cursor']}").json()
    assert [w["id"] for w in second["items"]] == ids[2:4]
    third = client.get(f"{P}/worlds?limit=2&cursor={second['next_cursor']}").json()
    assert [w["id"] for w in third["items"]] == ids[4:] and third["next_cursor"] is None


@pytest.mark.parametrize("query", ["limit=0", "limit=201", "limit=abc", "status=weird"])
def test_world_list_bad_params(client: TestClient, query: str):
    _assert_problem(client.get(f"{P}/worlds?{query}"), 422, "validation_failed")


def test_world_list_bad_cursor(client: TestClient):
    _assert_problem(client.get(f"{P}/worlds?cursor=garbage"), 400, "bad_request")


def test_world_status_filter(client: TestClient):
    _world(client)
    assert client.get(f"{P}/worlds?status=ready").json()["items"] == []
    assert len(client.get(f"{P}/worlds?status=created").json()["items"]) == 1


def test_request_id_echoed_or_generated(client: TestClient):
    r = client.get(f"{P}/health", headers={"X-Request-ID": "abc-123"})
    assert r.headers["x-request-id"] == "abc-123"
    r = client.get(f"{P}/health", headers={"X-Request-ID": "bad id with spaces"})
    assert (
        r.headers["x-request-id"] != "bad id with spaces" and len(r.headers["x-request-id"]) == 32
    )
    p = _assert_problem(
        client.get(f"{P}/worlds/{uuid4()}", headers={"X-Request-ID": "trace-9"}), 404, "not_found"
    )
    assert p.request_id == "trace-9"


def test_oversized_body_rejected(client: TestClient):
    r = client.post(
        f"{P}/worlds",
        content=b"x" * (1024 * 1024 + 1),
        headers={"content-type": "application/json"},
    )
    _assert_problem(r, 413, "payload_too_large")


def test_cors_allows_only_configured_origin(client: TestClient):
    ok = client.options(
        f"{P}/worlds",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options(
        f"{P}/worlds",
        headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in bad.headers


def test_settings_refuse_dev_auth_outside_local_and_wildcard_cors():
    with pytest.raises(ValidationError):
        Settings(env="prod", auth_mode="dev", _env_file=None)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        Settings(cors_origins=["*"], _env_file=None)  # type: ignore[call-arg]


# ---------------------------------------------------------------- entities
def test_create_entity_updates_world(client: TestClient):
    wid = _world(client)
    r = _entity(client, wid)
    assert r.status_code == 201
    e = SpatialEntity.model_validate(r.json())
    assert e.source == "user" and e.confidence == 1.0 and str(e.world_id) == wid
    world = World.model_validate(client.get(f"{P}/worlds/{wid}").json())
    assert world.version == 2 and world.status == "ready" and world.capabilities.entities
    assert world.capabilities.collision and world.capabilities.semantics == "full"


def test_client_cannot_set_server_fields(client: TestClient):
    wid = _world(client)
    for field, value in (
        ("id", str(uuid4())),
        ("source", "rule"),
        ("confidence", 0.1),
        ("world_id", str(uuid4())),
    ):
        _assert_problem(_entity(client, wid, **{field: value}), 422, "validation_failed")


@pytest.mark.parametrize(
    "over",
    [
        {"name": ""},
        {"entity_type": "Bad Type"},
        {"position": [0, 0]},
        {"position": [0, 0, "x"]},
        {"rotation": [0, 0, 0, 2]},
        {"bounding_box": {"min": [1, 1, 1], "max": [0, 0, 0]}},
        {"footprint": [[0, 0], [1, 1]]},
        {"metadata": {"k": "x" * 20000}},
    ],
)
def test_create_entity_validation(client: TestClient, over):  # type: ignore[no-untyped-def]
    wid = _world(client)
    _assert_problem(_entity(client, wid, **over), 422, "validation_failed")


def test_nan_and_infinity_rejected(client: TestClient):
    wid = _world(client)
    for raw in (b'{"name":"x","position":[NaN,0,0]}', b'{"name":"x","position":[0,Infinity,0]}'):
        r = client.post(
            f"{P}/worlds/{wid}/entities", content=raw, headers={"content-type": "application/json"}
        )
        _assert_problem(r, 422, "validation_failed")


def test_position_outside_bounding_box_rejected(client: TestClient):
    wid = _world(client)
    p = _assert_problem(_entity(client, wid, position=[5, 1, 1]), 422, "validation_failed")
    assert p.errors[0].field == "position"


def test_self_intersecting_footprint_rejected(client: TestClient):
    wid = _world(client)
    r = _entity(client, wid, footprint=[[0, 0], [2, 2], [2, 0], [0, 2]])
    _assert_problem(r, 422, "invalid_geometry")


def test_entity_without_geometry_allowed_but_unknown_stays_null(client: TestClient):
    wid = _world(client)
    r = client.post(f"{P}/worlds/{wid}/entities", json={"name": "tag", "position": [3, 0, 3]})
    assert r.status_code == 201 and r.json()["bounding_box"] is None
    world = World.model_validate(client.get(f"{P}/worlds/{wid}").json())
    assert not world.capabilities.entities  # nothing with geometry yet


def test_entity_limit(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    import worldos_api.services as services

    monkeypatch.setattr(services, "MAX_ENTITIES_PER_WORLD", 2)
    wid = _world(client)
    assert _entity(client, wid, name="a").status_code == 201
    assert _entity(client, wid, name="b").status_code == 201
    _assert_problem(_entity(client, wid, name="c"), 422, "limit_exceeded")


def test_processing_world_is_not_writable(client: TestClient, app):  # type: ignore[no-untyped-def]
    wid = _world(client)
    repo = app.state.service.repo
    world = repo.get_world(UUID(wid)).world
    repo.update_world(world.model_copy(update={"status": "processing"}))
    _assert_problem(_entity(client, wid), 409, "world_not_ready")


def test_list_entities_filters_and_pagination(client: TestClient):
    wid = _world(client)
    for i in range(5):
        assert _entity(client, wid, name=f"Pump {i}", entity_type="pump").status_code == 201
    assert _entity(client, wid, name="Door", entity_type="door").status_code == 201
    r = client.get(f"{P}/worlds/{wid}/entities?limit=4").json()
    assert len(r["items"]) == 4 and r["next_cursor"]
    rest = client.get(f"{P}/worlds/{wid}/entities?limit=4&cursor={r['next_cursor']}").json()
    assert len(rest["items"]) == 2 and rest["next_cursor"] is None
    names = [e["name"] for e in r["items"] + rest["items"]]
    assert names == ["Pump 0", "Pump 1", "Pump 2", "Pump 3", "Pump 4", "Door"]
    assert len(client.get(f"{P}/worlds/{wid}/entities?entity_type=door").json()["items"]) == 1
    assert (
        len(
            client.get(f"{P}/worlds/{wid}/entities?entity_type=pump&entity_type=door").json()[
                "items"
            ]
        )
        == 6
    )
    assert len(client.get(f"{P}/worlds/{wid}/entities?name_contains=pump 3").json()["items"]) == 1
    assert client.get(f"{P}/worlds/{wid}/entities?min_confidence=1.1").status_code == 422
    assert client.get(f"{P}/worlds/{wid}/entities?source=rule").json()["items"] == []


def test_bbox_filter_is_explicitly_not_implemented(client: TestClient):
    wid = _world(client)
    _assert_problem(client.get(f"{P}/worlds/{wid}/entities?bbox=0,0,1,1"), 501, "not_implemented")


# ---------------------------------------------------------------- zones
def test_zone_create_list_and_validation(client: TestClient):
    wid = _world(client)
    ok = client.post(
        f"{P}/worlds/{wid}/zones",
        json={"name": "Z", "kind": "restricted", "footprint": [[0, 0], [4, 0], [4, 4], [0, 4]]},
    )
    assert ok.status_code == 201
    Zone.model_validate(ok.json())
    assert client.get(f"{P}/worlds/{wid}/zones").json()["items"][0]["name"] == "Z"
    bad_bowtie = client.post(
        f"{P}/worlds/{wid}/zones",
        json={"name": "bow", "footprint": [[0, 0], [2, 2], [2, 0], [0, 2]]},
    )
    _assert_problem(bad_bowtie, 422, "invalid_geometry")
    flat = client.post(
        f"{P}/worlds/{wid}/zones", json={"name": "flat", "footprint": [[0, 0], [1, 1], [2, 2]]}
    )
    _assert_problem(flat, 422, "invalid_geometry")
    inverted = client.post(
        f"{P}/worlds/{wid}/zones",
        json={"name": "up", "footprint": [[0, 0], [4, 0], [4, 4]], "y_min": 5, "y_max": 1},
    )
    _assert_problem(inverted, 422, "validation_failed")
