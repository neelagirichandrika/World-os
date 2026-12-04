"""Read-only public demo: anonymous visitors see the SYNTHETIC factory and nothing else, can read,
query and simulate without saving, and every write is refused. Registered users are unaffected."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from api_helpers import FACTORY_JSON, ROOT, P
from fastapi.testclient import TestClient
from pydantic import ValidationError
from test_cognito_auth import CLIENT, POOL, SIGNING, StaticKeys, token
from worldos_api.config import Settings
from worldos_api.main import create_app
from worldos_api.public_demo import DEMO_OWNER_SUB, DemoDataMissing, seed_public_demo
from worldos_api.repository import InMemoryRepository
from worldos_api.sqlite_repository import SqliteRepository
from worldos_contracts import QueryResult, Simulation

DEMO = json.loads(FACTORY_JSON.read_text("utf-8"))["world"]["id"]
GLB = (ROOT / "apps" / "web" / "public" / "demo" / "factory_demo.glb").read_bytes()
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


def demo_settings(**extra: Any) -> Settings:
    return Settings(  # type: ignore[call-arg]
        env="prod",
        auth_mode="cognito",
        cognito_user_pool_id=POOL,
        cognito_app_client_id=CLIENT,
        public_demo=True,
        _env_file=None,  # pyright: ignore[reportCallIssue]
        **extra,
    )


def registered(sub: str = "user-registered-1") -> dict[str, str]:
    return {"Authorization": f"Bearer {token(sub=sub)}"}


@pytest.fixture(params=["memory", "sqlite"])
def demo(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[TestClient]:
    repo: Any = SqliteRepository(str(tmp_path / "demo.db")) if request.param == "sqlite" else None
    app = create_app(
        demo_settings(), repository=repo, jwks=StaticKeys({"k1": SIGNING.public_key()})
    )
    with TestClient(app) as c:
        yield c
    if repo is not None:
        repo.close()


def state(c: TestClient) -> dict[str, Any]:
    """Everything a visitor can observe about the demo world."""
    return {
        "world": c.get(f"{P}/worlds/{DEMO}").json(),
        "entities": c.get(f"{P}/worlds/{DEMO}/entities?limit=200").json(),
        "zones": c.get(f"{P}/worlds/{DEMO}/zones").json(),
        "sims": c.get(f"{P}/worlds/{DEMO}/simulations").json(),
        "versions": c.get(f"{P}/worlds/{DEMO}/versions").json(),
        "members": c.get(f"{P}/worlds/{DEMO}/members").json(),
    }


# ---------------------------------------------------------------------------- reading


def test_health_announces_the_demo(demo: TestClient) -> None:
    body = demo.get(f"{P}/health").json()
    assert body["public_demo"] == "enabled" and body["demo_world_id"] == DEMO
    assert body["env"] == "prod"


def test_visitor_sees_only_the_demo_world(demo: TestClient) -> None:
    items = demo.get(f"{P}/worlds").json()["items"]
    assert [w["id"] for w in items] == [DEMO]
    assert items[0]["name"] == "Synthetic Factory (demo)" and items[0]["status"] == "ready"
    assert demo.get(f"{P}/worlds", params={"status": "processing"}).json()["items"] == []
    assert demo.get(f"{P}/worlds", params={"cursor": "MQ"}).json()["items"] == []


def test_visitor_reads_the_factory(demo: TestClient) -> None:
    s = state(demo)
    assert len(s["entities"]["items"]) == 11 and len(s["zones"]["items"]) == 3
    assert s["members"] == [{"user_sub": DEMO_OWNER_SUB, "role": "owner"}]
    assert s["sims"]["items"] == []


def test_visitor_queries_with_hand_checked_answer(demo: TestClient) -> None:
    r = demo.post(f"{P}/worlds/{DEMO}/queries", json=QUERY)
    assert r.status_code == 200, r.text
    result = QueryResult.model_validate(r.json())
    assert [(i.name, i.distance_m) for i in result.items] == [("Machine A", 2.6)]


# ---------------------------------------------------------------------------- simulations


def test_visitor_simulation_is_computed_but_never_saved(demo: TestClient) -> None:
    before = state(demo)
    r = demo.post(f"{P}/worlds/{DEMO}/simulations", json={"modifications": [BLOCK]})
    assert r.status_code == 201, r.text
    sim = Simulation.model_validate(r.json())
    assert sim.results is not None and len(sim.results.routes) == 3
    assert sim.results.results_hash
    # nothing stored: no record, no history entry, world and content unchanged
    assert state(demo) == before
    assert demo.get(f"{P}/worlds/{DEMO}/simulations/{sim.scenario_id}").status_code == 404


def test_visitor_simulations_are_deterministic(demo: TestClient) -> None:
    a = demo.post(f"{P}/worlds/{DEMO}/simulations", json={"modifications": [BLOCK]}).json()
    b = demo.post(f"{P}/worlds/{DEMO}/simulations", json={"modifications": [BLOCK]}).json()
    assert a["results"]["results_hash"] == b["results"]["results_hash"]


# ---------------------------------------------------------------------------- writes


WRITES: list[tuple[str, str, dict[str, Any]]] = [
    ("POST", "/worlds", {"json": {"name": "visitor world"}}),
    ("PATCH", f"/worlds/{DEMO}", {"json": {"name": "renamed"}}),
    ("DELETE", f"/worlds/{DEMO}", {}),
    ("POST", f"/worlds/{DEMO}/entities", {"json": {"name": "x", "position": [1, 0, 1]}}),
    (
        "POST",
        f"/worlds/{DEMO}/zones",
        {"json": {"name": "z", "footprint": [[0, 0], [1, 0], [1, 1]]}},
    ),
    (
        "POST",
        f"/worlds/{DEMO}/assets",
        {"content": GLB, "headers": {"content-type": "model/gltf-binary"}},
    ),
    ("PUT", f"/worlds/{DEMO}/members/someone", {"json": {"role": "editor"}}),
    ("PUT", f"/worlds/{DEMO}/members/public:visitor", {"json": {"role": "editor"}}),
    ("DELETE", f"/worlds/{DEMO}/members/public:visitor", {}),
    ("DELETE", f"/worlds/{DEMO}/members/{DEMO_OWNER_SUB}", {}),
    ("POST", f"/worlds/{DEMO}/ai-query", {"json": {"question": "machines near the exit?"}}),
]


@pytest.mark.parametrize(
    ("method", "path", "kwargs"), WRITES, ids=[f"{m} {p}" for m, p, _ in WRITES]
)
def test_every_write_is_refused_for_visitors(
    demo: TestClient, method: str, path: str, kwargs: dict[str, Any]
) -> None:
    before = state(demo)
    r = demo.request(method, P + path, **kwargs)
    assert r.status_code == 403, (method, path, r.status_code, r.text)
    assert r.json()["code"] == "forbidden"
    assert state(demo) == before


def test_every_mutating_route_is_covered_by_the_write_tests(demo: TestClient) -> None:
    """Fails when a new write route is added without a visitor test above."""
    spec = demo.get(f"{P}/openapi.json").json()["paths"]
    mutating = {
        (method.upper(), path.removeprefix(P))
        for path, ops in spec.items()
        for method in ops
        if method in ("post", "put", "patch", "delete")
    }
    allowed_for_visitors = {
        ("POST", "/worlds/{world_id}/queries"),
        ("POST", "/worlds/{world_id}/simulations"),  # computed, not saved (tested above)
    }
    covered = {
        (
            m,
            p.replace(DEMO, "{world_id}").split("/members/")[0]
            + ("/members/{user_sub}" if "/members/" in p else ""),
        )
        for m, p, _ in WRITES
    }
    assert mutating - allowed_for_visitors <= covered, mutating - allowed_for_visitors - covered


def test_dev_user_header_cannot_impersonate_the_demo_owner(demo: TestClient) -> None:
    owner = {"X-Dev-User": DEMO_OWNER_SUB}
    assert demo.delete(f"{P}/worlds/{DEMO}", headers=owner).status_code == 403
    assert demo.patch(f"{P}/worlds/{DEMO}", json={"name": "x"}, headers=owner).status_code == 403


# ---------------------------------------------------------------------------- isolation


def test_registered_users_worlds_stay_private(demo: TestClient) -> None:
    alice = registered("alice-sub")
    r = demo.post(f"{P}/worlds", json={"name": "Alice private"}, headers=alice)
    assert r.status_code == 201, r.text
    wid = r.json()["id"]
    # visitors cannot see or touch it
    assert [w["id"] for w in demo.get(f"{P}/worlds").json()["items"]] == [DEMO]
    for method, path in (
        ("GET", f"/worlds/{wid}"),
        ("GET", f"/worlds/{wid}/entities"),
        ("POST", f"/worlds/{wid}/queries"),
        ("DELETE", f"/worlds/{wid}"),
    ):
        body = QUERY if path.endswith("queries") else None
        r = demo.request(method, P + path, json=body)
        assert r.status_code == 404, (method, path, r.status_code)
    # the registered user keeps full access and does not see the demo world in their list
    assert demo.get(f"{P}/worlds/{wid}", headers=alice).status_code == 200
    assert [w["id"] for w in demo.get(f"{P}/worlds", headers=alice).json()["items"]] == [wid]
    assert (
        demo.post(
            f"{P}/worlds/{wid}/entities",
            json={"name": "Press", "position": [0, 0, 0]},
            headers=alice,
        ).status_code
        == 201
    )


@pytest.mark.parametrize(
    "header",
    [
        "",
        "Bearer not-a-jwt",
        "Basic dXNlcjpwYXNz",
        "Bearer " + token(client_id="otherclient"),
    ],
)
def test_a_request_with_any_authorization_header_is_never_a_visitor(
    demo: TestClient, header: str
) -> None:
    r = demo.get(f"{P}/worlds", headers={"Authorization": header})
    assert r.status_code == 401 and r.json()["code"] == "unauthenticated"


def test_expired_token_does_not_fall_back_to_demo(demo: TestClient) -> None:
    import time

    expired = {"Authorization": f"Bearer {token(exp=int(time.time()) - 3600)}"}
    assert demo.get(f"{P}/worlds/{DEMO}", headers=expired).status_code == 401


# ---------------------------------------------------------------------------- limits and config


def test_visitor_compute_shares_one_rate_limit() -> None:
    app = create_app(
        demo_settings(public_demo_rate_per_minute=2),
        jwks=StaticKeys({"k1": SIGNING.public_key()}),
    )
    with TestClient(app) as c:
        assert c.post(f"{P}/worlds/{DEMO}/queries", json=QUERY).status_code == 200
        assert (
            c.post(f"{P}/worlds/{DEMO}/simulations", json={"modifications": [BLOCK]}).status_code
            == 201
        )
        r = c.post(f"{P}/worlds/{DEMO}/queries", json=QUERY)
        assert r.status_code == 429 and r.json()["code"] == "rate_limited"
        assert int(r.headers["retry-after"]) >= 1
        # reads are not limited, and registered users have their own budget
        assert c.get(f"{P}/worlds/{DEMO}/entities").status_code == 200
        wid = c.post(f"{P}/worlds", json={"name": "w"}, headers=registered()).json()["id"]
        r = c.post(f"{P}/worlds/{wid}/queries", json=QUERY, headers=registered())
        assert r.status_code == 422  # reached the engine (empty world: unknown reference)


def test_demo_is_off_by_default() -> None:
    settings = Settings(env="prod", auth_mode="cognito", _env_file=None)  # type: ignore[call-arg]
    with TestClient(create_app(settings)) as c:
        assert "public_demo" not in c.get(f"{P}/health").json()
        r = c.get(f"{P}/worlds")
        assert r.status_code == 503 and r.json()["code"] == "auth_not_configured"


def test_demo_without_cognito_pool_still_refuses_tokens() -> None:
    # The Render setup today: cognito mode, no pool configured, demo on.
    settings = Settings(env="prod", auth_mode="cognito", public_demo=True, _env_file=None)  # type: ignore[call-arg]
    with TestClient(create_app(settings)) as c:
        assert c.get(f"{P}/worlds").json()["items"][0]["id"] == DEMO
        r = c.get(f"{P}/worlds", headers={"Authorization": "Bearer a.b.c"})
        assert r.status_code == 503 and r.json()["code"] == "auth_not_configured"


def test_demo_never_combines_with_dev_auth() -> None:
    with pytest.raises(ValidationError):
        Settings(env="local", auth_mode="dev", public_demo=True, _env_file=None)  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        Settings(env="prod", auth_mode="dev", _env_file=None)  # type: ignore[call-arg]


def test_seeding_is_idempotent_across_restarts(tmp_path: Path) -> None:
    db = str(tmp_path / "restart.db")
    for _ in range(3):
        repo = SqliteRepository(db)
        app = create_app(demo_settings(), repository=repo, jwks=StaticKeys({}))
        with TestClient(app) as c:
            assert [w["id"] for w in c.get(f"{P}/worlds").json()["items"]] == [DEMO]
            assert len(c.get(f"{P}/worlds/{DEMO}/entities?limit=200").json()["items"]) == 11
        repo.close()


def test_missing_fixture_fails_loudly(tmp_path: Path) -> None:
    with pytest.raises(DemoDataMissing):
        seed_public_demo(InMemoryRepository(), tmp_path / "nope.json")


def test_packaged_fixture_copy_matches_the_test_fixture() -> None:
    packaged = ROOT / "apps" / "api" / "worldos_api" / "data" / "factory_demo.json"
    assert packaged.read_bytes() == FACTORY_JSON.read_bytes(), (
        "copy tests/fixtures/factory/factory_demo.json to apps/api/worldos_api/data/"
    )
