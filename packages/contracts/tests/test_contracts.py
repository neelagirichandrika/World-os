import pytest
from pydantic import ValidationError
from worldos_contracts import BoundingBox, EntityCreate, SpatialQuery, WorldCreate

WITHIN = {
    "kind": "within_distance",
    "of": {"kind": "entity_name", "value": "Exit A"},
    "distance_m": 5,
}
MACHINE = {"kind": "entity_type", "value": "machine"}


def test_valid_within_distance_query():
    q = SpatialQuery.model_validate(
        {
            "query_type": "find_within_distance",
            "target_entity": MACHINE,
            "spatial_constraints": [WITHIN],
        }
    )
    assert q.filters.max_results == 50


def test_find_without_target_means_any_entity():
    q = SpatialQuery.model_validate(
        {
            "query_type": "find_nearest",
            "spatial_constraints": [
                {"kind": "nearest_to", "of": {"kind": "entity_name", "value": "A"}}
            ],
        }
    )
    assert q.target_entity is None


@pytest.mark.parametrize(
    "payload",
    [
        # wrong constraint for query type
        {"query_type": "find_nearest", "target_entity": MACHINE, "spatial_constraints": [WITHIN]},
        # distance needs the first entity
        {
            "query_type": "distance",
            "spatial_constraints": [
                {"kind": "distance_to", "of": {"kind": "entity_name", "value": "B"}}
            ],
        },
        # route must not have a target
        {
            "query_type": "route",
            "target_entity": MACHINE,
            "spatial_constraints": [
                {"kind": "route_between", "origin": MACHINE, "destination": MACHINE}
            ],
        },
        # unknown query type, unknown field, non-positive distance
        {"query_type": "drop_tables", "spatial_constraints": [WITHIN]},
        {
            "query_type": "find_within_distance",
            "target_entity": MACHINE,
            "spatial_constraints": [WITHIN],
            "sql": "x",
        },
        {
            "query_type": "find_within_distance",
            "target_entity": MACHINE,
            "spatial_constraints": [{**WITHIN, "distance_m": -1}],
        },
    ],
)
def test_invalid_queries_rejected(payload):
    with pytest.raises(ValidationError):
        SpatialQuery.model_validate(payload)


def test_bounding_box_must_be_ordered():
    with pytest.raises(ValidationError):
        BoundingBox(min=(1, 0, 0), max=(0, 1, 1))


def test_non_finite_and_non_unit_rejected():
    with pytest.raises(ValidationError):
        EntityCreate(name="m", position=(float("nan"), 0, 0))
    with pytest.raises(ValidationError):
        EntityCreate(name="m", position=(0, 0, 0), rotation=(0, 0, 0, 2))


def test_entity_type_pattern():
    with pytest.raises(ValidationError):
        EntityCreate(name="m", position=(0, 0, 0), entity_type="Machine!")


def test_unknown_values_are_none_not_zero():
    e = EntityCreate(name="m", position=(0, 0, 0))
    assert e.bounding_box is None


def test_blank_world_name_rejected():
    with pytest.raises(ValidationError):
        WorldCreate(name="")


def _route(avoid, query_type="route"):
    return {
        "query_type": query_type,
        "spatial_constraints": [
            {
                "kind": "route_between",
                "origin": {"kind": "entity_name", "value": "A"},
                "destination": {"kind": "entity_name", "value": "B"},
                "avoid": avoid,
            }
        ],
    }


def test_route_avoid_accepts_zone_references():
    q = SpatialQuery.model_validate(_route([{"kind": "zone_name", "value": "Pathway"}]))
    assert q.spatial_constraints[0].avoid[0].value == "Pathway"  # type: ignore[union-attr]
    assert SpatialQuery.model_validate(_route([])).spatial_constraints  # default is empty


@pytest.mark.parametrize(
    "payload",
    [
        _route([{"kind": "entity_name", "value": "Pallet"}]),  # entities cannot be avoided
        _route([{"kind": "zone_name", "value": "Z"}], "obstacles_on_route"),  # route only
        _route([{"kind": "zone_name", "value": str(i)} for i in range(11)]),  # at most 10
    ],
)
def test_route_avoid_is_validated(payload):
    with pytest.raises(ValidationError):
        SpatialQuery.model_validate(payload)
