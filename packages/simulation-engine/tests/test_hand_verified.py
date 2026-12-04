"""Simulation on tests/fixtures/corridor: every expected length is a face-to-face gap that can be
checked by hand (the derivation is in the fixture's description)."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from worldos_contracts import SimulationRequest, SpatialEntity, Zone
from worldos_sim import replay, run
from worldos_spatial import WorldSnapshot

ROOT = Path(__file__).resolve().parents[3]
DATA: dict[str, Any] = json.loads(
    (ROOT / "tests" / "fixtures" / "corridor" / "corridor.json").read_text("utf-8")
)
SNAP = WorldSnapshot.build(
    world_id=UUID(DATA["world"]["id"]),
    world_version=1,
    entities=[SpatialEntity.model_validate(e) for e in DATA["entities"]],
    zones=[Zone.model_validate(z) for z in DATA["zones"]],
)
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def ref(name: str) -> dict[str, str]:
    return {"kind": "entity_name", "value": name}


def simulate(*mods: dict[str, Any]):  # type: ignore[no-untyped-def]
    req = SimulationRequest.model_validate({"modifications": list(mods)})
    return run(SNAP, req, scenario_id=UUID(int=7), created_at=NOW)


def metrics(sim) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    assert sim.results is not None
    out = {m.name: m for m in sim.results.metrics if m.subject is not None}
    (route,) = sim.results.routes
    return {
        "length": out["route_to_nearest_exit_m"],
        "reachable": out["reachable_exits"],
        "route": route,
    }


def straight(points: list[tuple[float, float, float]] | None, z_rows: set[float]) -> bool:
    """All waypoints on one free row, so the route is a straight horizontal line."""
    assert points is not None
    zs = {round(p[2], 6) for p in points}
    return len(zs) == 1 and zs <= z_rows


ROWS = {0.375, 0.625, 0.875}


def test_baseline_is_the_3_m_gap_to_the_west_exit() -> None:
    m = metrics(simulate({"kind": "disable_exit", "entity": ref("East Exit")}))
    # before = untouched world
    assert m["length"].before == pytest.approx(3.0, abs=1e-6)
    assert m["reachable"].before == 2.0
    assert m["route"].before_exit_name == "West Exit"
    assert straight(m["route"].before_route, ROWS)
    # disabling the farther exit changes nothing for the machine
    assert m["length"].after == pytest.approx(3.0, abs=1e-6)
    assert m["reachable"].after == 1.0


def test_disabling_the_west_exit_switches_to_the_8_m_east_exit() -> None:
    sim = simulate({"kind": "disable_exit", "entity": ref("West Exit")})
    m = metrics(sim)
    assert m["length"].after == pytest.approx(8.0, abs=1e-6)
    assert m["reachable"].after == 1.0
    assert m["route"].after_exit_name == "East Exit"
    assert straight(m["route"].after_route, ROWS)
    assert sim.results is not None
    assert sim.results.affected_entities == [UUID(DATA["entities"][0]["id"])]
    assert any("from West Exit (3.00 m) to East Exit (8.00 m)" in f for f in sim.results.findings)


def test_disabling_both_exits_leaves_no_route() -> None:
    sim = simulate(
        {"kind": "disable_exit", "entity": ref("West Exit")},
        {"kind": "disable_exit", "entity": ref("East Exit")},
    )
    m = metrics(sim)
    assert m["length"].after is None and m["reachable"].after == 0.0
    assert m["route"].after_route is None
    assert sim.results is not None
    assert sim.results.newly_unreachable == [UUID(DATA["entities"][0]["id"])]


def test_blocking_the_barrier_cuts_off_the_west_exit() -> None:
    m = metrics(
        simulate({"kind": "block_zone", "zone": {"kind": "zone_name", "value": "West Barrier"}})
    )
    assert m["length"].after == pytest.approx(8.0, abs=1e-6)
    # No way round: end walls close the corridor and the barrier spans it from wall to wall.
    assert m["reachable"].after == 1.0
    assert m["route"].after_exit_name == "East Exit"


def test_moving_the_machine_4_m_east_makes_the_east_exit_nearest() -> None:
    sim = simulate(
        {"kind": "move_entity", "entity": ref("Machine M"), "new_position": [4.5, 0.0, 0.625]}
    )
    m = metrics(sim)
    assert m["length"].after == pytest.approx(4.0, abs=1e-6)  # 9 - 5
    assert m["reachable"].after == 2.0
    assert m["route"].after_exit_name == "East Exit"
    assert straight(m["route"].after_route, ROWS)


def test_hand_verified_results_replay_identically() -> None:
    sim = simulate({"kind": "disable_exit", "entity": ref("West Exit")})
    again = replay(SNAP.canonical_payload(), sim)
    assert sim.results is not None and again.results is not None
    assert again.results.results_hash == sim.results.results_hash
