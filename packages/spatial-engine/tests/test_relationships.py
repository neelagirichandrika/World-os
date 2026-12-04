import pytest
from spatial_helpers import make_entity, make_snapshot, make_zone
from worldos_spatial import (
    InvalidQuery,
    LimitExceeded,
    RelationThresholds,
    get_spatial_relationships,
)


def _kinds(rels):  # type: ignore[no-untyped-def]
    return sorted(r.relationship_type for r in rels)


def test_overlap_gives_intersects_only():
    a = make_entity("a", (0, 0, 0), (2, 2, 2))
    b = make_entity("b", (1, 0, 1), (3, 2, 3))
    rels = get_spatial_relationships(make_snapshot([a, b]))
    assert _kinds(rels) == ["intersects"]
    assert rels[0].distance == 0.0 and rels[0].evidence[0].method == "aabb_overlap"


def test_touching_is_adjacent_not_intersecting():
    a = make_entity("a", (0, 0, 0), (2, 2, 2))
    b = make_entity("b", (2, 0, 0), (4, 2, 2))
    assert _kinds(get_spatial_relationships(make_snapshot([a, b]))) == ["adjacent_to"]


def test_near_band_boundaries_are_inclusive():
    a = make_entity("a", (0, 0, 0), (1, 1, 1))
    b = make_entity("b", (1.3, 0, 0), (2, 1, 1))  # gap 0.3 -> adjacent
    c = make_entity("c", (5, 0, 0), (6, 1, 1))  # gap from b = 3 -> near
    rels = get_spatial_relationships(make_snapshot([a, b, c]))
    by_kind = {r.relationship_type: r for r in rels if r.distance in (0.3, 3.0)}
    assert set(by_kind) == {"adjacent_to", "near"}
    assert by_kind["near"].evidence[0].threshold_m == 3.0


def test_far_entities_have_no_relationship():
    a = make_entity("a", (0, 0, 0), (1, 1, 1))
    b = make_entity("b", (50, 0, 0), (51, 1, 1))
    assert get_spatial_relationships(make_snapshot([a, b])) == []


def test_on_top_of_is_directional():
    table = make_entity("table", (0, 0, 0), (4, 1, 4))
    box = make_entity("box", (1, 1, 1), (2, 2, 2))
    rels = [
        r
        for r in get_spatial_relationships(make_snapshot([table, box]))
        if r.relationship_type == "on_top_of"
    ]
    assert len(rels) == 1
    assert rels[0].source_entity == box.id and rels[0].target_entity == table.id


def test_floating_box_is_not_on_top():
    table = make_entity("table", (0, 0, 0), (4, 1, 4))
    box = make_entity("box", (1, 3, 1), (2, 4, 2))
    kinds = _kinds(get_spatial_relationships(make_snapshot([table, box])))
    assert "on_top_of" not in kinds


def test_inside_zone_relationship_targets_zone():
    zone = make_zone("Z", (0, 0, 10, 10))
    e = make_entity("e", (1, 0, 1), (2, 1, 2))
    rels = get_spatial_relationships(make_snapshot([e], [zone]))
    assert [(r.relationship_type, r.target_kind, r.target_entity) for r in rels] == [
        ("inside", "zone", zone.id)
    ]


def test_entities_without_geometry_produce_nothing():
    a = make_entity("a", (0, 0, 0), (1, 1, 1))
    ghost = make_entity("ghost", position=(0.5, 0.5, 0.5))
    assert get_spatial_relationships(make_snapshot([a, ghost])) == []


def test_empty_world_has_no_relationships():
    assert get_spatial_relationships(make_snapshot([])) == []


def test_invalid_thresholds_rejected():
    with pytest.raises(InvalidQuery):
        RelationThresholds(near_m=1, adjacent_m=2)
    with pytest.raises(InvalidQuery):
        RelationThresholds(adjacent_m=0)


def test_pairwise_limit(monkeypatch):  # type: ignore[no-untyped-def]
    import worldos_spatial.relationships as rel

    monkeypatch.setattr(rel, "MAX_PAIRWISE_ENTITIES", 2)
    es = [make_entity(f"e{i}", (i * 10, 0, 0), (i * 10 + 1, 1, 1)) for i in range(3)]
    with pytest.raises(LimitExceeded):
        get_spatial_relationships(make_snapshot(es))
