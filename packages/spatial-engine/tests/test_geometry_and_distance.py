import math
from uuid import uuid4

import pytest
from spatial_helpers import WORLD, make_entity, make_zone
from worldos_contracts import SpatialEntity
from worldos_spatial import (
    InvalidGeometry,
    LimitExceeded,
    MissingGeometry,
    WorldMismatch,
    calculate_bounding_box,
    calculate_distance,
    union_bounding_boxes,
    validate_entity_geometry,
    validate_zone_geometry,
)


# ---------------------------------------------------------------- bounding boxes
def test_bounding_box_from_points():
    box = calculate_bounding_box([(1, 2, 3), (-1, 5, 0), (4, 0, 2)])
    assert box.min == (-1, 0, 0)
    assert box.max == (4, 5, 3)


def test_bounding_box_single_point_is_degenerate_but_valid():
    box = calculate_bounding_box([(2, 3, 4)])
    assert box.min == box.max == (2, 3, 4)


def test_bounding_box_empty_rejected():
    with pytest.raises(InvalidGeometry):
        calculate_bounding_box([])


@pytest.mark.parametrize("bad", [(math.nan, 0, 0), (0, math.inf, 0), (0, 0, -math.inf)])
def test_bounding_box_non_finite_rejected(bad):
    with pytest.raises(InvalidGeometry):
        calculate_bounding_box([(0, 0, 0), bad])


def test_bounding_box_wrong_dimension_rejected():
    with pytest.raises(InvalidGeometry):
        calculate_bounding_box([(0, 0)])


def test_bounding_box_rotation_and_translation():
    # 2 x 1 x 1 box centered at origin, rotated 90 degrees about +Y, moved to (10, 0, 5).
    half = math.sqrt(0.5)
    q = (0.0, half, 0.0, half)
    corners = [(x, y, z) for x in (-1, 1) for y in (-0.5, 0.5) for z in (-0.5, 0.5)]
    box = calculate_bounding_box(corners, position=(10, 0, 5), rotation=q)
    # x extent (2) and z extent (1) swap: x in 9.5..10.5, z in 4..6
    assert box.min == pytest.approx((9.5, -0.5, 4.0), abs=1e-6)
    assert box.max == pytest.approx((10.5, 0.5, 6.0), abs=1e-6)


def test_bounding_box_rejects_non_unit_rotation():
    with pytest.raises(InvalidGeometry):
        calculate_bounding_box([(0, 0, 0)], rotation=(0, 0, 0, 2))


def test_union_bounding_boxes():
    a = calculate_bounding_box([(0, 0, 0), (1, 1, 1)])
    b = calculate_bounding_box([(2, -1, 0), (3, 0, 5)])
    u = union_bounding_boxes([a, b])
    assert u.min == (0, -1, 0) and u.max == (3, 1, 5)
    with pytest.raises(InvalidGeometry):
        union_bounding_boxes([])


# ---------------------------------------------------------------- geometry validation
def test_bowtie_footprint_rejected():
    e = make_entity("bow", (0, 0, 0), (2, 1, 2), footprint=[(0, 0), (2, 2), (2, 0), (0, 2)])
    with pytest.raises(InvalidGeometry):
        validate_entity_geometry(e)


def test_zone_zero_area_rejected():
    z = make_zone("flat", (0, 0, 5, 5)).model_copy(update={"footprint": [(0, 0), (1, 1), (2, 2)]})
    with pytest.raises(InvalidGeometry):
        validate_zone_geometry(z)


def test_too_many_vertices_rejected():
    pts = [
        (math.cos(i / 1001 * 2 * math.pi) * 10, math.sin(i / 1001 * 2 * math.pi) * 10)
        for i in range(1001)
    ]
    e = make_entity("round", footprint=pts)
    with pytest.raises(LimitExceeded):
        validate_entity_geometry(e)


def test_model_construct_non_finite_position_rejected():
    e = SpatialEntity.model_construct(
        id=uuid4(),
        world_id=WORLD,
        name="x",
        entity_type="machine",
        position=(math.nan, 0.0, 0.0),
        rotation=(0, 0, 0, 1),
        bounding_box=None,
        footprint=None,
        confidence=None,
        source="user",
        is_obstacle=True,
        source_node=None,
        metadata={},
    )
    with pytest.raises(InvalidGeometry):
        validate_entity_geometry(e)


# ---------------------------------------------------------------- distance
def test_distance_separated_boxes_axis():
    a = make_entity("a", (0, 0, 0), (2, 1, 2))
    b = make_entity("b", (5, 0, 0), (7, 1, 2))
    assert calculate_distance(a, b) == 3.0


def test_distance_diagonal():
    a = make_entity("a", (0, 0, 0), (2, 1, 2))
    b = make_entity("b", (5, 0, 6), (7, 1, 8))  # gap dx=3, dz=4
    assert calculate_distance(a, b) == 5.0
    assert calculate_distance(b, a) == 5.0  # symmetric


def test_distance_touching_is_zero():
    a = make_entity("a", (0, 0, 0), (2, 1, 2))
    b = make_entity("b", (2, 0, 0), (4, 1, 2))
    assert calculate_distance(a, b) == 0.0


def test_distance_overlapping_is_zero():
    a = make_entity("a", (0, 0, 0), (3, 1, 3))
    b = make_entity("b", (1, 0, 1), (4, 1, 4))
    assert calculate_distance(a, b) == 0.0


def test_distance_identical_entity_is_zero():
    a = make_entity("a", (0, 0, 0), (2, 1, 2))
    assert calculate_distance(a, a) == 0.0


def test_distance_ignores_vertical_separation():
    a = make_entity("a", (0, 0, 0), (2, 1, 2))
    b = make_entity("b", (5, 10, 0), (7, 11, 2))
    assert calculate_distance(a, b) == 3.0


def test_distance_centroid_uses_position():
    a = make_entity("a", (0, 0, 0), (2, 1, 2), position=(1, 0.5, 1))
    b = make_entity("b", (5, 0, 5), (7, 1, 7), position=(4, 0.5, 5))  # (3, 4) apart in XZ
    assert calculate_distance(a, b, "centroid") == 5.0


def test_distance_centroid_works_without_geometry():
    a = make_entity("a", position=(0, 0, 0))
    b = make_entity("b", position=(3, 9, 4))
    assert calculate_distance(a, b, "centroid") == 5.0


def test_distance_footprint_without_geometry_raises():
    a = make_entity("a", (0, 0, 0), (1, 1, 1))
    b = make_entity("b", position=(3, 0, 4))
    with pytest.raises(MissingGeometry) as err:
        calculate_distance(a, b)
    assert err.value.entity_id == b.id


def test_distance_different_worlds_rejected():
    a = make_entity("a", (0, 0, 0), (1, 1, 1))
    b = make_entity("b", (5, 0, 0), (6, 1, 1), world_id=uuid4())
    with pytest.raises(WorldMismatch):
        calculate_distance(a, b)


def test_distance_unknown_measure_rejected():
    a = make_entity("a", (0, 0, 0), (1, 1, 1))
    with pytest.raises(ValueError):
        calculate_distance(a, a, "manhattan")  # type: ignore[arg-type]


def test_distance_to_zone():
    z = make_zone("zone", (10, 0, 20, 10))
    e = make_entity("e", (0, 0, 0), (4, 1, 4))
    assert calculate_distance(e, z) == 6.0


def test_distance_with_footprint_polygon_beats_bbox():
    # L-shaped footprint: the bounding box corner (4,4) is empty space.
    l_shape = [(0, 0), (4, 0), (4, 2), (2, 2), (2, 4), (0, 4)]
    a = make_entity("l", (0, 0, 0), (4, 1, 4), footprint=l_shape)
    b = make_entity("b", (3, 0, 3), (5, 1, 5))  # sits in the notch
    # nearest points: (2,3)/(2,2)-(4,2) region -> gap is 1.0 along x or z
    assert calculate_distance(a, b) == pytest.approx(1.0)


def test_distance_snaps_to_micrometers():
    a = make_entity("a", (0, 0, 0), (1, 1, 1))
    b = make_entity("b", (1.0000004, 0, 0), (2, 1, 1))
    assert calculate_distance(a, b) == 0.0  # 0.0000004 snaps away
