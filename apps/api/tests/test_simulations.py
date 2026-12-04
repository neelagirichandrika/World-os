"""POST/GET /worlds/{id}/simulations on the SYNTHETIC factory loaded through the public API."""

from typing import Any
from uuid import uuid4

import pytest
from api_helpers import P, load_factory
from fastapi.testclient import TestClient
from worldos_contracts import Page, Problem, Simulation, World

BLOCK_PATH = {"kind": "block_zone", "zone": {"kind": "zone_name", "value": "Main Pathway"}}
DISABLE_EXIT = {
    "kind": "disable_exit",
    "entity": {"kind": "entity_name", "value": "Emergency Exit"},
}


@pytest.fixture
def world_id(client: TestClient) -> str:
    return load_factory(client)


def _run(client: TestClient, wid: str, *mods: dict[str, Any], **kw: Any):  # type: ignore[no-untyped-def]
    return client.post(f"{P}/worlds/{wid}/simulations", json={"modifications": list(mods)}, **kw)


def test_block_main_pathway_creates_simulation(client: TestClient, world_id: str) -> None:
    r = _run(client, world_id, BLOCK_PATH)
    assert r.status_code == 201, r.text
    sim = Simulation.model_validate(r.json())
    assert r.headers["location"].endswith(f"/worlds/{world_id}/simulations/{sim.scenario_id}")
    assert sim.status == "completed" and sim.results is not None
    assert len(sim.results.routes) == 3
    assert sim.results.results_hash
    assert sim.initial_conditions.world_version == 15


def test_simulation_does_not_change_the_world(client: TestClient, world_id: str) -> None:
    before = client.get(f"{P}/worlds/{world_id}").json()
    ents_before = client.get(f"{P}/worlds/{world_id}/entities?limit=200").json()
    assert _run(client, world_id, BLOCK_PATH, DISABLE_EXIT).status_code == 201
    assert client.get(f"{P}/worlds/{world_id}").json() == before
    assert client.get(f"{P}/worlds/{world_id}/entities?limit=200").json() == ents_before


def test_same_scenario_gives_same_results_hash(client: TestClient, world_id: str) -> None:
    a = Simulation.model_validate(_run(client, world_id, BLOCK_PATH).json())
    b = Simulation.model_validate(_run(client, world_id, BLOCK_PATH).json())
    assert a.scenario_id != b.scenario_id
    assert a.results is not None and b.results is not None
    assert a.results.results_hash == b.results.results_hash


def test_get_and_list_simulations_newest_first(client: TestClient, world_id: str) -> None:
    first = Simulation.model_validate(_run(client, world_id, BLOCK_PATH).json())
    second = Simulation.model_validate(_run(client, world_id, DISABLE_EXIT).json())
    got = client.get(f"{P}/worlds/{world_id}/simulations/{first.scenario_id}")
    assert got.status_code == 200 and Simulation.model_validate(got.json()) == first
    page = client.get(f"{P}/worlds/{world_id}/simulations?limit=1")
    parsed = Page[Simulation].model_validate(page.json())
    assert [s.scenario_id for s in parsed.items] == [second.scenario_id]
    assert parsed.next_cursor is not None
    nxt = client.get(f"{P}/worlds/{world_id}/simulations?limit=1&cursor={parsed.next_cursor}")
    rest = Page[Simulation].model_validate(nxt.json())
    assert [s.scenario_id for s in rest.items] == [first.scenario_id]
    assert rest.next_cursor is None


def test_unknown_simulation_is_404(client: TestClient, world_id: str) -> None:
    r = client.get(f"{P}/worlds/{world_id}/simulations/{uuid4()}")
    assert r.status_code == 404 and Problem.model_validate(r.json()).code == "not_found"


def test_unknown_zone_is_422_reference_not_found(client: TestClient, world_id: str) -> None:
    bad = {"kind": "block_zone", "zone": {"kind": "zone_name", "value": "Nowhere"}}
    r = _run(client, world_id, bad)
    assert r.status_code == 422 and r.json()["code"] == "reference_not_found"


def test_empty_and_unknown_fields_are_422(client: TestClient, world_id: str) -> None:
    assert _run(client, world_id).status_code == 422
    r = client.post(
        f"{P}/worlds/{world_id}/simulations",
        json={"modifications": [BLOCK_PATH], "surprise": 1},
    )
    assert r.status_code == 422 and r.json()["code"] == "validation_failed"


def test_world_without_obstacle_geometry_is_409(client: TestClient) -> None:
    wid = client.post(f"{P}/worlds", json={"name": "empty"}).json()["id"]
    r = _run(client, wid, BLOCK_PATH)
    assert r.status_code == 409 and r.json()["code"] == "capability_missing"


def test_other_users_world_is_404(client: TestClient) -> None:
    alice = {"X-Dev-User": "alice"}
    wid = load_factory(client, headers=alice)
    bob = {"X-Dev-User": "bob"}
    for r in (
        _run(client, wid, BLOCK_PATH, headers=bob),
        client.get(f"{P}/worlds/{wid}/simulations", headers=bob),
        client.get(f"{P}/worlds/{wid}/simulations/{uuid4()}", headers=bob),
    ):
        assert r.status_code == 404 and r.json()["code"] == "not_found"


def test_simulation_survives_later_world_edits(client: TestClient, world_id: str) -> None:
    sim = Simulation.model_validate(_run(client, world_id, BLOCK_PATH).json())
    client.post(f"{P}/worlds/{world_id}/entities", json={"name": "Late", "position": [1, 0, 1]})
    world = World.model_validate(client.get(f"{P}/worlds/{world_id}").json())
    assert world.version > sim.initial_conditions.world_version
    again = Simulation.model_validate(
        client.get(f"{P}/worlds/{world_id}/simulations/{sim.scenario_id}").json()
    )
    assert again == sim
