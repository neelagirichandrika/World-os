import math
from uuid import UUID, uuid4

import pytest
from spatial_helpers import WORLD, make_entity, make_snapshot, make_zone
from worldos_contracts import SpatialQuery
from worldos_contracts.query import QueryFilters
from worldos_spatial import (
    AmbiguousReference,
    DuplicateEntityId,
    InvalidGeometry,
    InvalidQuery,
    InvalidRadius,
    LimitExceeded,
    MissingGeometry,
    ReferenceNotFound,
    SpatialEngine,
    WorldMismatch,
    WorldSnapshot,
    find_entities_within_radius,
    find_nearest_entity,
    validate_spatial_query,
)
from worldos_spatial.snapshot import MAX_ENTITIES


def _line_world():
    anchor = make_entity("anchor", (0, 0, 0), (1, 1, 1), entity_type="exit")
    near = make_entity("near", (3, 0, 0), (4, 1, 1))  # gap 2
    mid = make_entity("mid", (6, 0, 0), (7, 1, 1))  # gap 5
    far = make_entity("far", (11, 0, 0), (12, 1, 1))  # gap 10
    return anchor, near, mid, far, make_snapshot([anchor, near, mid, far])


# ---------------------------------------------------------------- radius
def test_radius_basic_sorted_nearest_first():
    anchor, near, mid, _far, snap = _line_world()
    r = find_entities_within_radius(snap, anchor, 6)
    assert [m.entity.name for m in r.matches] == ["near", "mid"]
    assert [m.distance_m for m in r.matches] == [2.0, 5.0]


def test_radius_boundary_is_inclusive():
    anchor, *_rest, snap = _line_world()
    assert [m.entity.name for m in find_entities_within_radius(snap, anchor, 5).matches] == [
        "near",
        "mid",
    ]
    assert [m.entity.name for m in find_entities_within_radius(snap, anchor, 4.999).matches] == [
        "near"
    ]


def test_radius_excludes_anchor_itself():
    anchor, *_rest, snap = _line_world()
    names = [m.entity.name for m in find_entities_within_radius(snap, anchor, 1000).matches]
    assert "anchor" not in names


@pytest.mark.parametrize("radius", [0, -1, math.nan, math.inf, -math.inf, 1000.5, "5", True])
def test_radius_invalid_values_rejected(radius):
    anchor, *_rest, snap = _line_world()
    with pytest.raises(InvalidRadius):
        find_entities_within_radius(snap, anchor, radius)


def test_radius_type_filter_and_empty_result():
    anchor, *_rest, snap = _line_world()
    r = find_entities_within_radius(snap, anchor, 100, entity_type="nothing_like_this")
    assert r.matches == ()


def test_radius_empty_scene():
    anchor = make_entity("lonely", (0, 0, 0), (1, 1, 1))
    snap = make_snapshot([])
    assert find_entities_within_radius(snap, anchor, 5).matches == ()


def test_radius_reports_entities_without_geometry():
    anchor, *_rest = _line_world()
    ghost = make_entity("ghost", position=(2, 0, 0), entity_type="machine")
    snap = make_snapshot([anchor, ghost])
    r = find_entities_within_radius(snap, anchor, 10)
    assert r.matches == ()
    assert [(e.entity_id, e.reason) for e in r.excluded] == [(ghost.id, "no_geometry")]
    # the centroid measure can still place it
    c = find_entities_within_radius(snap, anchor, 10, measure="centroid")
    assert [m.entity.name for m in c.matches] == ["ghost"]


def test_radius_anchor_without_geometry_raises():
    ghost = make_entity("ghost", position=(2, 0, 0))
    snap = make_snapshot([ghost, make_entity("other", (0, 0, 0), (1, 1, 1))])
    with pytest.raises(MissingGeometry):
        find_entities_within_radius(snap, ghost, 5)


def test_radius_confidence_filter_reports_reasons():
    anchor = make_entity("anchor", (0, 0, 0), (1, 1, 1))
    sure = make_entity("sure", (2, 0, 0), (3, 1, 1), confidence=0.9)
    shaky = make_entity("shaky", (2, 0, 2), (3, 1, 3), confidence=0.2)
    unknown = make_entity("unknown", (2, 0, 4), (3, 1, 5), confidence=None)
    snap = make_snapshot([anchor, sure, shaky, unknown])
    r = find_entities_within_radius(snap, anchor, 50, filters=QueryFilters(min_confidence=0.5))
    assert [m.entity.name for m in r.matches] == ["sure"]
    assert {(e.entity_id, e.reason) for e in r.excluded} == {
        (shaky.id, "low_confidence"),
        (unknown.id, "unknown_confidence"),
    }


def test_radius_max_results_truncates_with_warning():
    anchor, *_rest, snap = _line_world()
    r = find_entities_within_radius(snap, anchor, 50, filters=QueryFilters(max_results=2))
    assert len(r.matches) == 2 and r.total_matched == 3
    assert any("max_results" in w for w in r.warnings)


# ---------------------------------------------------------------- nearest
def test_nearest_returns_closest():
    anchor, _near, _mid, _far, snap = _line_world()
    m = find_nearest_entity(snap, anchor)
    assert m is not None and m.entity.name == "near" and m.distance_m == 2.0


def test_anchor_from_another_world_rejected():
    anchor, *_rest, snap = _line_world()
    stranger = make_entity("s", (0, 0, 0), (1, 1, 1), world_id=uuid4())
    with pytest.raises(WorldMismatch):
        find_nearest_entity(snap, stranger)


def test_nearest_none_when_alone():
    only = make_entity("only", (0, 0, 0), (1, 1, 1))
    assert find_nearest_entity(make_snapshot([only]), only) is None


def test_nearest_tie_broken_by_name_then_id():
    anchor = make_entity("anchor", (0, 0, 0), (1, 1, 1))
    b = make_entity("B", (3, 0, 0), (4, 1, 1), entity_id=UUID(int=2))
    a2 = make_entity("A", (-3, 0, 0), (-2, 1, 1), entity_id=UUID(int=3))
    a1 = make_entity("A", (0, 0, 3), (1, 1, 4), entity_id=UUID(int=1))  # same name, lower id
    snap = make_snapshot([anchor, b, a2, a1])
    engine = SpatialEngine(snap)
    r = engine.nearest(engine.placed(anchor), targets=snap.entities, limit=3)
    assert [m.entity.id for m in r.matches] == [UUID(int=1), UUID(int=3), UUID(int=2)]


def test_nearest_exclude_ids():
    anchor, near, *_rest, snap = _line_world()
    m = find_nearest_entity(snap, anchor, exclude_ids={near.id})
    assert m is not None and m.entity.name == "mid"


def test_nearest_to_zone_anchor():
    zone = make_zone("Z", (0, 0, 2, 2))
    e1 = make_entity("e1", (5, 0, 0), (6, 1, 1))
    e2 = make_entity("e2", (9, 0, 0), (10, 1, 1))
    m = find_nearest_entity(make_snapshot([e1, e2], [zone]), zone)
    assert m is not None and m.entity.name == "e1" and m.distance_m == 3.0


# ---------------------------------------------------------------- snapshot
def test_duplicate_entity_ids_rejected():
    a = make_entity("a", (0, 0, 0), (1, 1, 1), entity_id=UUID(int=1))
    b = make_entity("b", (2, 0, 0), (3, 1, 1), entity_id=UUID(int=1))
    with pytest.raises(DuplicateEntityId):
        make_snapshot([a, b])


def test_entity_from_other_world_rejected():
    a = make_entity("a", (0, 0, 0), (1, 1, 1), world_id=uuid4())
    with pytest.raises(WorldMismatch):
        make_snapshot([a])


def test_invalid_geometry_rejected_at_build():
    bad = make_entity("bad", (0, 0, 0), (2, 1, 2), footprint=[(0, 0), (2, 2), (2, 0), (0, 2)])
    with pytest.raises(InvalidGeometry):
        make_snapshot([bad])


def test_entity_limit():
    ents = [make_entity(f"e{i}", position=(0, 0, 0)) for i in range(MAX_ENTITIES + 1)]
    with pytest.raises(LimitExceeded):
        make_snapshot(ents)


def test_snapshot_hash_independent_of_order_and_version():
    es = [
        make_entity(f"e{i}", (i, 0, 0), (i + 1, 1, 1), entity_id=UUID(int=i + 1)) for i in range(5)
    ]
    s1 = make_snapshot(es, version=1)
    s2 = make_snapshot(list(reversed(es)), version=7)
    assert s1.snapshot_hash == s2.snapshot_hash
    assert s1.entities == s2.entities


def test_snapshot_hash_changes_with_content():
    a = make_entity("a", (0, 0, 0), (1, 1, 1), entity_id=UUID(int=1))
    moved = a.model_copy(update={"position": (0.6, 0.5, 0.5)})
    assert make_snapshot([a]).snapshot_hash != make_snapshot([moved]).snapshot_hash


def test_empty_snapshot_is_valid_and_hashable():
    s = make_snapshot([])
    assert s.entities == () and len(s.snapshot_hash) == 64


def test_same_query_twice_identical_output():
    anchor, *_rest, snap = _line_world()
    first = find_entities_within_radius(snap, anchor, 100)
    second = find_entities_within_radius(snap, anchor, 100)
    assert first == second


# ---------------------------------------------------------------- reference resolution
def _q(**kw):  # type: ignore[no-untyped-def]
    return SpatialQuery.model_validate(kw)


def _within(of, target=None, dist=5):  # type: ignore[no-untyped-def]
    return _q(
        query_type="find_within_distance",
        target_entity=target or {"kind": "entity_type", "value": "machine"},
        spatial_constraints=[
            {
                "kind": "within_distance",
                "of": {"kind": "entity_name", "value": of},
                "distance_m": dist,
            }
        ],
    )


def test_name_resolution_case_insensitive_exact():
    anchor, *_rest, snap = _line_world()
    assert validate_spatial_query(_within("ANCHOR"), snap).anchor.id == anchor.id  # type: ignore[union-attr]


def test_name_resolution_unique_prefix():
    a = make_entity("Emergency Exit North", (0, 0, 0), (1, 1, 1), entity_type="exit")
    snap = make_snapshot([a])
    assert validate_spatial_query(_within("emergency"), snap).anchor.id == a.id  # type: ignore[union-attr]


def test_ambiguous_name_lists_candidates():
    a = make_entity("Exit A", (0, 0, 0), (1, 1, 1), entity_type="exit")
    b = make_entity("Exit B", (5, 0, 0), (6, 1, 1), entity_type="exit")
    snap = make_snapshot([a, b])
    with pytest.raises(AmbiguousReference) as err:
        validate_spatial_query(_within("exit"), snap)
    assert {c.id for c in err.value.candidates} == {a.id, b.id}


def test_exact_match_wins_over_prefix():
    a = make_entity("Exit", (0, 0, 0), (1, 1, 1), entity_type="exit")
    b = make_entity("Exit B", (5, 0, 0), (6, 1, 1), entity_type="exit")
    assert validate_spatial_query(_within("exit"), make_snapshot([a, b])).anchor.id == a.id  # type: ignore[union-attr]


def test_unknown_name_not_found():
    _a, *_rest, snap = _line_world()
    with pytest.raises(ReferenceNotFound):
        validate_spatial_query(_within("nonexistent"), snap)


def test_unknown_target_name_not_found_but_unknown_type_is_empty():
    anchor, *_rest, snap = _line_world()
    with pytest.raises(ReferenceNotFound):
        validate_spatial_query(_within("anchor", {"kind": "entity_name", "value": "ghost"}), snap)
    rq = validate_spatial_query(_within("anchor", {"kind": "entity_type", "value": "ghost"}), snap)
    assert rq.targets == ()


def test_zone_reference_where_entity_required_is_invalid():
    _a, *_rest, snap = _line_world()
    q = _q(
        query_type="find_within_distance",
        target_entity={"kind": "zone_name", "value": "x"},
        spatial_constraints=[
            {
                "kind": "within_distance",
                "of": {"kind": "entity_name", "value": "anchor"},
                "distance_m": 1,
            }
        ],
    )
    with pytest.raises(InvalidQuery):
        validate_spatial_query(q, snap)


def test_bad_uuid_reference_is_invalid():
    _a, *_rest, snap = _line_world()
    q = _q(
        query_type="find_within_distance",
        target_entity={"kind": "entity_type", "value": "machine"},
        spatial_constraints=[
            {
                "kind": "within_distance",
                "of": {"kind": "entity_id", "value": "not-a-uuid"},
                "distance_m": 1,
            }
        ],
    )
    with pytest.raises(InvalidQuery):
        validate_spatial_query(q, snap)


def test_route_endpoints_are_resolved_by_validation():
    anchor, _near, _mid, far, snap = _line_world()
    q = _q(
        query_type="route",
        spatial_constraints=[
            {
                "kind": "route_between",
                "origin": {"kind": "entity_name", "value": "anchor"},
                "destination": {"kind": "entity_name", "value": "far"},
            }
        ],
    )
    rq = validate_spatial_query(q, snap)
    assert rq.origin is not None and rq.origin.id == anchor.id
    assert rq.destination is not None and rq.destination.id == far.id


def test_empty_world_query_with_type_refs_returns_warning():
    zone = make_zone("Z", (0, 0, 1, 1))
    snap = WorldSnapshot.build(world_id=WORLD, world_version=1, zones=[zone])
    q = _q(
        query_type="objects_in_zone",
        spatial_constraints=[{"kind": "inside_zone", "zone": {"kind": "zone_name", "value": "Z"}}],
    )
    result = SpatialEngine(snap).execute(q)
    assert result.items == [] and "world has no entities" in result.warnings


def test_a_type_that_matches_no_object_is_reported_not_silently_empty():
    anchor, *_rest, snap = _line_world()
    q = _q(
        query_type="find_within_distance",
        target_entity={"kind": "entity_type", "value": "forklift"},
        spatial_constraints=[
            {
                "kind": "within_distance",
                "of": {"kind": "entity_id", "value": str(anchor.id)},
                "distance_m": 50,
            }
        ],
    )
    result = SpatialEngine(snap).execute(q)
    assert result.items == []
    assert "no objects of type 'forklift' exist in this world" in result.warnings
    ok = SpatialEngine(snap).execute(
        _q(
            query_type="find_within_distance",
            target_entity={"kind": "entity_type", "value": "machine"},
            spatial_constraints=[
                {
                    "kind": "within_distance",
                    "of": {"kind": "entity_id", "value": str(anchor.id)},
                    "distance_m": 50,
                }
            ],
        )
    )
    assert not any("no objects of type" in w for w in ok.warnings)
