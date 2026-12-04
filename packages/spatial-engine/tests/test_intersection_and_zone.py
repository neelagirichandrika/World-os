from uuid import uuid4

import pytest
from spatial_helpers import make_entity, make_snapshot, make_zone
from worldos_spatial import (
    MissingGeometry,
    WorldMismatch,
    detect_intersection,
    find_entities_in_zone,
)

BOX = ((0, 0, 0), (2, 2, 2))


def test_overlapping_boxes_intersect():
    a = make_entity("a", *BOX)
    b = make_entity("b", (1, 1, 1), (3, 3, 3))
    r = detect_intersection(a, b)
    assert r.intersects and not r.touching
    assert r.overlap_area_m2 == 1.0
    assert r.vertical_overlap_m == 1.0 and r.vertical_checked


def test_touching_face_is_not_intersection():
    a = make_entity("a", *BOX)
    b = make_entity("b", (2, 0, 0), (4, 2, 2))
    r = detect_intersection(a, b)
    assert not r.intersects and r.touching


def test_touching_corner_is_not_intersection():
    a = make_entity("a", *BOX)
    b = make_entity("b", (2, 0, 2), (4, 2, 4))
    r = detect_intersection(a, b)
    assert not r.intersects and r.touching


def test_vertical_stack_touching_is_not_intersection():
    a = make_entity("a", *BOX)
    b = make_entity("b", (0, 2, 0), (2, 4, 2))  # sits exactly on top
    r = detect_intersection(a, b)
    assert not r.intersects and r.touching


def test_separated_vertically_does_not_intersect():
    a = make_entity("a", *BOX)
    b = make_entity("b", (0, 5, 0), (2, 6, 2))  # same footprint, far above
    r = detect_intersection(a, b)
    assert not r.intersects and not r.touching


def test_separated_horizontally_does_not_intersect():
    a = make_entity("a", *BOX)
    b = make_entity("b", (5, 0, 5), (6, 2, 6))
    r = detect_intersection(a, b)
    assert not r.intersects and not r.touching


def test_containment_counts_as_intersection():
    a = make_entity("a", (0, 0, 0), (10, 10, 10))
    b = make_entity("b", (4, 4, 4), (5, 5, 5))
    assert detect_intersection(a, b).intersects


def test_zero_height_object_inside_other_intersects():
    a = make_entity("a", (0, 0, 0), (4, 4, 4))
    marking = make_entity("m", (1, 2, 1), (2, 2, 2))  # flat at y=2
    assert detect_intersection(a, marking).intersects


def test_intersection_is_symmetric():
    a = make_entity("a", *BOX)
    b = make_entity("b", (1, 1, 1), (3, 3, 3))
    assert detect_intersection(a, b) == detect_intersection(b, a)


def test_intersection_requires_geometry():
    a = make_entity("a", *BOX)
    b = make_entity("b", position=(1, 1, 1))
    with pytest.raises(MissingGeometry):
        detect_intersection(a, b)


def test_intersection_across_worlds_rejected():
    a = make_entity("a", *BOX)
    b = make_entity("b", *BOX, world_id=uuid4())
    with pytest.raises(WorldMismatch):
        detect_intersection(a, b)


def test_footprint_only_entity_checks_horizontal_only():
    fp = [(0, 0), (2, 0), (2, 2), (0, 2)]
    a = make_entity("a", footprint=fp, position=(1, 0, 1))  # no bounding box
    b = make_entity("b", (1, 50, 1), (3, 51, 3))
    r = detect_intersection(a, b)
    assert r.intersects and not r.vertical_checked and r.vertical_overlap_m is None


# ---------------------------------------------------------------- zones
def _zone_world():
    zone = make_zone("Z", (10, 10, 20, 20), y=(0, 4))
    inside = make_entity("inside", (12, 0, 12), (14, 2, 14))
    straddle = make_entity("straddle", (19, 0, 12), (22, 2, 14))
    edge_touch = make_entity("edge", (20, 0, 12), (22, 2, 14))  # shares x=20 edge only
    outside = make_entity("outside", (30, 0, 30), (31, 1, 31))
    too_tall = make_entity("tall", (12, 0, 12), (14, 9, 14))  # pokes through the top
    above = make_entity("above", (12, 6, 12), (14, 8, 14))  # over the zone, outside y range
    no_geo = make_entity("nogeo", position=(15, 1, 15))
    snap = make_snapshot([inside, straddle, edge_touch, outside, too_tall, above, no_geo], [zone])
    return snap, zone


def _names(result):
    return [m.entity.name for m in result.matches]


def test_zone_overlaps_mode():
    snap, zone = _zone_world()
    r = find_entities_in_zone(snap, zone, mode="overlaps")
    assert _names(r) == ["inside", "straddle", "tall"]  # edge-touch and above excluded
    assert [(x.reason) for x in r.excluded] == ["no_geometry"]


def test_zone_fully_inside_mode():
    snap, zone = _zone_world()
    r = find_entities_in_zone(snap, zone, mode="fully_inside")
    assert _names(r) == ["inside"]  # tall exceeds y_max, straddle exceeds x


def test_zone_centroid_inside_mode_needs_no_geometry():
    snap, zone = _zone_world()
    r = find_entities_in_zone(snap, zone, mode="centroid_inside")
    # positions: inside (13,1,13) yes; straddle (20.5,1,13) no; tall (13,4.5,13) y > 4 no;
    # nogeo (15,1,15) yes; edge (21,..) no
    assert _names(r) == ["inside", "nogeo"]
    assert r.excluded == ()


def test_zone_boundary_polygon_edge_is_inside_for_covers():
    zone = make_zone("Z", (0, 0, 10, 10))
    flush = make_entity("flush", (0, 0, 0), (2, 1, 2))  # touches zone corner edges from inside
    snap = make_snapshot([flush], [zone])
    assert _names(find_entities_in_zone(snap, zone, mode="fully_inside")) == ["flush"]


def test_zone_entity_type_filter():
    snap, zone = _zone_world()
    r = find_entities_in_zone(snap, zone, mode="overlaps", entity_type="conveyor")
    assert r.matches == ()


def test_zone_empty_world():
    zone = make_zone("Z", (0, 0, 1, 1))
    r = find_entities_in_zone(make_snapshot([], [zone]), zone)
    assert r.matches == () and r.excluded == ()


def test_zone_footprint_only_entity_warns_about_vertical():
    zone = make_zone("Z", (0, 0, 10, 10))
    e = make_entity("fp", footprint=[(1, 1), (2, 1), (2, 2), (1, 2)], position=(1.5, 0, 1.5))
    r = find_entities_in_zone(make_snapshot([e], [zone]), zone, mode="overlaps")
    assert _names(r) == ["fp"]
    assert r.warnings and "vertical" in r.warnings[0]
