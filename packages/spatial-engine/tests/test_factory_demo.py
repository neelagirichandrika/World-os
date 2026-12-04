"""The five demonstration questions on the SYNTHETIC factory (tests/fixtures/factory).

Expected values are hand-calculated in build_factory_demo.py and re-derived without the engine
by tests/independent.py. Engine output must match both.
"""

import independent as ind
import pytest
from worldos_contracts import SpatialQuery
from worldos_spatial import (
    RelationThresholds,
    SpatialEngine,
    get_spatial_relationships,
)


def _run(engine: SpatialEngine, **payload):  # type: ignore[no-untyped-def]
    return engine.execute(SpatialQuery.model_validate(payload))


def _by_name(factory_data, name):  # type: ignore[no-untyped-def]
    return next(e for e in factory_data["entities"] if e["name"] == name)


def _zone(factory_data, name):  # type: ignore[no-untyped-def]
    return next(z for z in factory_data["zones"] if z["name"] == name)


def _names(result):  # type: ignore[no-untyped-def]
    return [i.name for i in result.items]


def test_dataset_is_marked_synthetic(factory_data):
    assert factory_data["synthetic"] is True
    assert "SYNTHETIC" in factory_data["description"]
    assert all(e["metadata"]["synthetic"] for e in factory_data["entities"])


# 1. Which machines are within five meters of the emergency exit?
def test_q1_machines_within_5m_of_emergency_exit(factory_engine, factory_data):
    result = _run(
        factory_engine,
        query_type="find_within_distance",
        target_entity={"kind": "entity_type", "value": "machine"},
        spatial_constraints=[
            {
                "kind": "within_distance",
                "of": {"kind": "entity_name", "value": "Emergency Exit"},
                "distance_m": 5,
            }
        ],
    )
    assert _names(result) == ["Machine A"]
    assert result.items[0].distance_m == 2.6
    # Machine B is just outside: sqrt(3.6^2 + 4^2) = 5.38145
    wider = _run(
        factory_engine,
        query_type="find_within_distance",
        target_entity={"kind": "entity_type", "value": "machine"},
        spatial_constraints=[
            {
                "kind": "within_distance",
                "of": {"kind": "entity_name", "value": "Emergency Exit"},
                "distance_m": 5.4,
            }
        ],
    )
    assert _names(wider) == ["Machine A", "Machine B"]
    assert wider.items[1].distance_m == pytest.approx(5.38145, abs=1e-6)
    # exact-boundary inclusivity: radius equal to Machine A's distance still includes it
    exact = _run(
        factory_engine,
        query_type="find_within_distance",
        target_entity={"kind": "entity_type", "value": "machine"},
        spatial_constraints=[
            {
                "kind": "within_distance",
                "of": {"kind": "entity_name", "value": "Emergency Exit"},
                "distance_m": 2.6,
            }
        ],
    )
    assert _names(exact) == ["Machine A"]
    # independent check
    exit_rect = ind.rect(_by_name(factory_data, "Emergency Exit"))
    for e in factory_data["entities"]:
        if e["entity_type"] == "machine":
            d = ind.distance(ind.rect(e), exit_rect)
            assert (e["name"] in _names(result)) == (d <= 5)


# 2. Which machine is closest to the entrance?
def test_q2_machine_closest_to_entrance(factory_engine, factory_data):
    result = _run(
        factory_engine,
        query_type="find_nearest",
        target_entity={"kind": "entity_type", "value": "machine"},
        spatial_constraints=[
            {"kind": "nearest_to", "of": {"kind": "entity_name", "value": "Factory Entrance"}}
        ],
        filters={"max_results": 1},
    )
    assert _names(result) == ["Machine B"]
    assert result.items[0].distance_m == pytest.approx(14.204225, abs=1e-6)
    entrance = ind.rect(_by_name(factory_data, "Factory Entrance"))
    dists = {
        e["name"]: ind.distance(ind.rect(e), entrance)
        for e in factory_data["entities"]
        if e["entity_type"] == "machine"
    }
    assert min(dists, key=dists.get) == "Machine B"  # type: ignore[arg-type]


# 3. Which objects intersect the restricted zone?
def test_q3_objects_intersecting_restricted_zone(factory_engine, factory_data):
    result = _run(
        factory_engine,
        query_type="objects_in_zone",
        spatial_constraints=[
            {
                "kind": "inside_zone",
                "zone": {"kind": "zone_name", "value": "Restricted Zone"},
                "mode": "overlaps",
            }
        ],
    )
    assert sorted(_names(result)) == ["Hazmat Cabinet", "Machine C"]
    full = _run(
        factory_engine,
        query_type="objects_in_zone",
        spatial_constraints=[
            {
                "kind": "inside_zone",
                "zone": {"kind": "zone_name", "value": "Restricted Zone"},
                "mode": "fully_inside",
            }
        ],
    )
    assert _names(full) == ["Hazmat Cabinet"]
    # the sensor has no geometry, so it is reported instead of silently dropped
    assert [e.reason for e in result.excluded] == ["no_geometry"]
    assert result.geometry.zone_footprint == [(26, 6), (34, 6), (34, 12), (26, 12)]
    zone = ind.rect_of_zone(_zone(factory_data, "Restricted Zone"))
    expected = sorted(
        e["name"]
        for e in factory_data["entities"]
        if e["bounding_box"] and ind.overlap_area(ind.rect(e), zone) > 0
    )
    assert sorted(_names(result)) == expected


# 4. Which objects are inside the storage zone?
def test_q4_objects_inside_storage_zone(factory_engine, factory_data):
    def q(mode):  # type: ignore[no-untyped-def]
        return _run(
            factory_engine,
            query_type="objects_in_zone",
            spatial_constraints=[
                {
                    "kind": "inside_zone",
                    "zone": {"kind": "zone_name", "value": "Storage Zone"},
                    "mode": mode,
                }
            ],
        )

    assert sorted(_names(q("fully_inside"))) == ["Pallet Rack 1", "Pallet Rack 2"]
    assert sorted(_names(q("overlaps"))) == ["Pallet Rack 1", "Pallet Rack 2", "Staging Cart"]
    zone = ind.rect_of_zone(_zone(factory_data, "Storage Zone"))
    inside = sorted(
        e["name"]
        for e in factory_data["entities"]
        if e["bounding_box"] and ind.covered(ind.rect(e), zone)
    )
    assert sorted(_names(q("fully_inside"))) == inside


# 5. Which objects are nearest to Machine A?
def test_q5_nearest_to_machine_a(factory_engine, factory_data):
    result = _run(
        factory_engine,
        query_type="find_nearest",
        spatial_constraints=[
            {"kind": "nearest_to", "of": {"kind": "entity_name", "value": "Machine A"}}
        ],
        target_entity={"kind": "entity_type", "value": "machine"},
        filters={"max_results": 1},
    )
    assert _names(result) == ["Machine B"]  # nearest *machine*

    result = _run(
        factory_engine,
        query_type="find_nearest",
        target_entity=None,
        spatial_constraints=[
            {"kind": "nearest_to", "of": {"kind": "entity_name", "value": "Machine A"}}
        ],
        filters={"max_results": 3},
    )
    assert _names(result) == ["Emergency Exit", "Machine B", "Conveyor Belt"]
    assert [i.distance_m for i in result.items] == [2.6, 4.0, pytest.approx(4.472136, abs=1e-6)]
    assert [e.reason for e in result.excluded] == ["no_geometry"]  # Unsurveyed Sensor
    a = ind.rect(_by_name(factory_data, "Machine A"))
    ranked = sorted(
        (ind.distance(a, ind.rect(e)), e["name"])
        for e in factory_data["entities"]
        if e["bounding_box"] and e["name"] != "Machine A"
    )
    assert [n for _, n in ranked[:3]] == _names(result)


def test_result_reports_method_and_is_deterministic(factory_engine):
    payload = dict(
        query_type="find_nearest",
        spatial_constraints=[
            {"kind": "nearest_to", "of": {"kind": "entity_name", "value": "Machine A"}}
        ],
        target_entity=None,
        filters={"max_results": 5},
    )
    first, second = _run(factory_engine, **payload), _run(factory_engine, **payload)
    assert first == second
    assert first.method.distance_measure == "footprint"
    assert first.method.world_version == 1 and len(first.method.snapshot_hash) == 64


def test_intersections_query_on_dataset(factory_engine):
    result = _run(
        factory_engine,
        query_type="intersections",
        target_entity=None,
        spatial_constraints=[
            {"kind": "intersects_with", "of": {"kind": "zone_name", "value": "Main Pathway"}}
        ],
    )
    # Machine A (z=15 edge) and Conveyor Belt (z=17 edge) only TOUCH the pathway
    assert result.items == []


def test_distance_query(factory_engine):
    result = _run(
        factory_engine,
        query_type="distance",
        target_entity={"kind": "entity_name", "value": "Machine A"},
        spatial_constraints=[
            {"kind": "distance_to", "of": {"kind": "entity_name", "value": "Machine B"}}
        ],
    )
    assert result.items[0].name == "Machine B" and result.items[0].distance_m == 4.0
    assert [m.label for m in result.geometry.markers] == ["Machine A", "Machine B"]


def test_relationships_match_hand_calculation(factory_snapshot, factory_data):
    rels = get_spatial_relationships(factory_snapshot, RelationThresholds(near_m=3, adjacent_m=0.3))
    names = {e.id: e.name for e in factory_snapshot.entities}
    names.update({z.id: z.name for z in factory_snapshot.zones})

    def pairs(kind):  # type: ignore[no-untyped-def]
        return {
            frozenset((names[r.source_entity], names[r.target_entity]))
            for r in rels
            if r.relationship_type == kind
        }

    exp = factory_data["expected"]["relationships"]
    for kind in ("adjacent_to", "near", "inside"):
        assert pairs(kind) == {frozenset(p) for p in exp[kind]}, kind
    assert pairs("intersects") == set()
    assert pairs("on_top_of") == set()
    assert all(r.evidence for r in rels)
    near = {
        frozenset((names[r.source_entity], names[r.target_entity])): r.distance
        for r in rels
        if r.relationship_type == "near"
    }
    assert near[frozenset(("Pallet Rack 1", "Pallet Rack 2"))] == pytest.approx(1.414214, abs=1e-6)
    assert near[frozenset(("Emergency Exit", "Machine A"))] == 2.6
    # the sensor has no geometry, so no relationship mentions it
    sensor = next(e.id for e in factory_snapshot.entities if e.name == "Unsurveyed Sensor")
    assert all(sensor not in (r.source_entity, r.target_entity) for r in rels)
    # deterministic order
    assert rels == get_spatial_relationships(
        factory_snapshot, RelationThresholds(near_m=3, adjacent_m=0.3)
    )


def test_main_pathway_is_touched_only_by_expected_entities(factory_engine, factory_data):
    zone = ind.rect_of_zone(_zone(factory_data, "Main Pathway"))
    touching = sorted(
        e["name"]
        for e in factory_data["entities"]
        if e["bounding_box"]
        and ind.distance(ind.rect(e), zone) == 0
        and ind.overlap_area(ind.rect(e), zone) == 0
    )
    assert touching == factory_data["expected"]["main_pathway_touching_only"]
