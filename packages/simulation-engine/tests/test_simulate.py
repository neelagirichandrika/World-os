"""Exit-accessibility simulation on the SYNTHETIC factory fixture."""

import json
import random
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from worldos_contracts import SimulationRequest, SpatialEntity, Zone
from worldos_sim import replay, run
from worldos_spatial import LimitExceeded, ReferenceNotFound, WorldSnapshot

ROOT = Path(__file__).resolve().parents[3]
SCENARIO = UUID("00000000-0000-4000-8000-000000000001")
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _data() -> dict[str, Any]:
    path = ROOT / "tests" / "fixtures" / "factory" / "factory_demo.json"
    return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def _snapshot(data: dict[str, Any] | None = None, *, shuffle: int | None = None) -> WorldSnapshot:
    d = data or _data()
    ents = [SpatialEntity.model_validate(e) for e in d["entities"]]
    zones = [Zone.model_validate(z) for z in d["zones"]]
    if shuffle is not None:
        rng = random.Random(shuffle)  # noqa: S311 - seeded shuffle for test ordering only
        rng.shuffle(ents)
        rng.shuffle(zones)
    return WorldSnapshot.build(
        world_id=UUID(d["world"]["id"]), world_version=1, entities=ents, zones=zones
    )


def _req(*mods: dict[str, Any]) -> SimulationRequest:
    return SimulationRequest.model_validate({"modifications": list(mods)})


BLOCK_PATH = {"kind": "block_zone", "zone": {"kind": "zone_name", "value": "Main Pathway"}}
DISABLE_EXIT = {
    "kind": "disable_exit",
    "entity": {"kind": "entity_name", "value": "Emergency Exit"},
}
REMOVE_B = {"kind": "remove_entity", "entity": {"kind": "entity_name", "value": "Machine B"}}


def _go(snap: WorldSnapshot, *mods: dict[str, Any]):  # type: ignore[no-untyped-def]
    return run(snap, _req(*mods), scenario_id=SCENARIO, created_at=NOW)


def _metric(sim, name: str, subject_name: str):  # type: ignore[no-untyped-def]
    ids = {r.subject_id: r.subject_name for r in sim.results.routes}
    for m in sim.results.metrics:
        if m.name == name and m.subject is not None and ids[m.subject] == subject_name:
            return m
    raise AssertionError(f"no metric {name} for {subject_name}")


def test_block_main_pathway_reports_consistent_metrics() -> None:
    sim = _go(_snapshot(), BLOCK_PATH)
    assert sim.status == "completed"
    assert sim.results is not None
    names = {r.subject_name for r in sim.results.routes}
    assert names == {"Machine A", "Machine B", "Machine C"}
    # every route comparison has a matching length metric; a longer route never becomes shorter
    for r in sim.results.routes:
        m = _metric(sim, "route_to_nearest_exit_m", r.subject_name)
        assert (m.before is None) == (r.before_route is None)
        assert (m.after is None) == (r.after_route is None)
        if m.before is not None and m.after is not None:
            assert m.after >= m.before - 1e-9
    assert sim.results.results_hash
    assert any(
        "lose access" in f or "can still reach" in f or "No change" in f
        for f in sim.results.findings
    )
    assert any("not an evacuation analysis" in a for a in sim.assumptions)
    assert any("Main Pathway" in a for a in sim.assumptions)


def test_disabling_only_exit_makes_every_machine_unreachable() -> None:
    sim = _go(_snapshot(), DISABLE_EXIT)
    assert sim.results is not None
    assert len(sim.results.newly_unreachable) == 3
    for r in sim.results.routes:
        assert r.before_route is not None
        assert r.after_route is None and r.after_exit_id is None
        m = _metric(sim, "route_to_nearest_exit_m", r.subject_name)
        assert m.before is not None and m.after is None  # null, never 0
    agg = next(m for m in sim.results.metrics if m.name == "objects_without_exit_route")
    assert (agg.before, agg.after) == (0.0, 3.0)
    assert any("lose access to every exit" in f for f in sim.results.findings)


def test_machine_a_baseline_route_is_at_least_straight_distance() -> None:
    sim = _go(_snapshot(), BLOCK_PATH)
    m = _metric(sim, "route_to_nearest_exit_m", "Machine A")
    assert m.before is not None
    assert m.before >= 2.6 - 1e-6  # edge-to-edge distance to the exit is 2.6 m


def test_remove_entity_is_excluded_and_reported() -> None:
    sim = _go(_snapshot(), REMOVE_B)
    assert sim.results is not None
    assert {r.subject_name for r in sim.results.routes} == {"Machine A", "Machine C"}
    assert any("Machine B was removed" in f for f in sim.results.findings)


def test_unknown_reference_raises() -> None:
    bad = {"kind": "block_zone", "zone": {"kind": "zone_name", "value": "No Such Zone"}}
    with pytest.raises(ReferenceNotFound):
        _go(_snapshot(), bad)


def test_deterministic_and_input_order_independent() -> None:
    a = _go(_snapshot(), BLOCK_PATH)
    b = _go(_snapshot(), BLOCK_PATH)
    c = _go(_snapshot(shuffle=7), BLOCK_PATH)
    assert a.results is not None and b.results is not None and c.results is not None
    assert a.results.results_hash == b.results.results_hash == c.results.results_hash
    assert a.model_dump_json() == b.model_dump_json()


def test_different_scenarios_give_different_hashes() -> None:
    a = _go(_snapshot(), BLOCK_PATH)
    b = _go(_snapshot(), DISABLE_EXIT)
    assert a.results is not None and b.results is not None
    assert a.results.results_hash != b.results.results_hash


def test_snapshot_is_not_modified() -> None:
    snap = _snapshot()
    before = (snap.snapshot_hash, snap.canonical_payload())
    _go(snap, BLOCK_PATH, DISABLE_EXIT, REMOVE_B)
    assert (snap.snapshot_hash, snap.canonical_payload()) == before


def test_replay_reproduces_results_hash() -> None:
    snap = _snapshot()
    sim = _go(snap, BLOCK_PATH)
    again = replay(snap.canonical_payload(), sim)
    assert sim.results is not None and again.results is not None
    assert again.results.results_hash == sim.results.results_hash
    assert again.initial_conditions.snapshot_hash == snap.snapshot_hash


def test_replay_rejects_tampered_payload() -> None:
    snap = _snapshot()
    sim = _go(snap, BLOCK_PATH)
    payload = snap.canonical_payload()
    payload["entities"][0]["name"] = "Tampered"
    with pytest.raises(ValueError, match="snapshot"):
        replay(payload, sim)


def test_world_without_exits_says_so() -> None:
    d = _data()
    d["entities"] = [e for e in d["entities"] if e["entity_type"] != "exit"]
    sim = _go(_snapshot(d), BLOCK_PATH)
    assert sim.results is not None
    assert any("no exit objects" in f for f in sim.results.findings)
    assert sim.results.newly_unreachable == []
    for r in sim.results.routes:
        assert r.before_route is None and r.after_route is None


def test_too_many_machines_is_rejected() -> None:
    d = _data()
    template = next(e for e in d["entities"] if e["name"] == "Machine A")
    extra = []
    for i in range(41):
        e = json.loads(json.dumps(template))
        e["id"] = str(UUID(int=0xABC000 + i))
        e["name"] = f"Extra {i}"
        extra.append(e)
    d["entities"] = [*d["entities"], *extra]
    with pytest.raises(LimitExceeded):
        _go(_snapshot(d), BLOCK_PATH)
