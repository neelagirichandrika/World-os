"""Routing (backend task B2). The routing room is a SYNTHETIC fixture variant with walls, one door
and one pallet; every expected value below is worked out by hand in the comments.

Routing room (meters, Y-up, floor plane x/z):
    floor        x 0..20,    z 0..10
    Wall South   x 10..10.2, z 0..4     } a divider with a 2 m door at z 4..6
    Wall North   x 10..10.2, z 6..10    }
    Pallet       x 4..5,     z 4..6     (on the straight line from A to B)
    Station A    x 1..2,     z 4.5..5.5 (centre 1.5, 5)
    Station B    x 18..19,   z 4.5..5.5 (centre 18.5, 5)
Agent radius 0.4 m, grid cell 0.25 m.
"""

import json
import math
import time
from uuid import UUID

import pytest
from pydantic import ValidationError
from shapely.geometry import LineString, Point, box
from spatial_helpers import WORLD, make_entity, make_snapshot, make_zone
from worldos_contracts import QueryResult, Ref, SpatialQuery
from worldos_contracts.simulation import BlockZone, DisableExit, MoveEntity, RemoveEntity
from worldos_spatial import (
    AmbiguousReference,
    InvalidQuery,
    LimitExceeded,
    ReferenceNotFound,
    SpatialEngine,
    WorldSnapshot,
)

R = 0.4
WALL_S = ((10, 0, 0), (10.2, 3, 4))
WALL_N = ((10, 0, 6), (10.2, 3, 10))
PALLET = ((4, 0, 4), (5, 1.5, 6))


def floor():
    return make_entity(
        "Floor", (0, 0, 0), (20, 0, 10), entity_type="floor", entity_id=UUID(int=100)
    )


def station(name, x0, z0, *, entity_type="workstation", uid):
    return make_entity(
        name, (x0, 0, z0), (x0 + 1, 1, z0 + 1), entity_type=entity_type, entity_id=UUID(int=uid)
    )


def room(*, walls=True, pallet=True, extra=()):
    ents = [
        floor(),
        station("Station A", 1, 4.5, uid=1),
        station("Station B", 18, 4.5, uid=2),
    ]
    if walls:
        ents += [
            make_entity("Wall South", *WALL_S, entity_type="wall", entity_id=UUID(int=10)),
            make_entity("Wall North", *WALL_N, entity_type="wall", entity_id=UUID(int=11)),
        ]
    if pallet:
        ents.append(make_entity("Pallet", *PALLET, entity_type="pallet", entity_id=UUID(int=12)))
    return make_snapshot([*ents, *extra])


def obstacle_shapes(snapshot, *names):
    return [
        box(
            e.bounding_box.min[0],
            e.bounding_box.min[2],
            e.bounding_box.max[0],
            e.bounding_box.max[2],
        )
        for e in snapshot.entities
        if e.name in names
    ]


def q(query_type, origin, destination, radius=R):
    return SpatialQuery.model_validate(
        {
            "query_type": query_type,
            "spatial_constraints": [
                {
                    "kind": "route_between",
                    "origin": ref("entity_name", origin),
                    "destination": ref("entity_name", destination),
                    "agent_radius_m": radius,
                }
            ],
        }
    )


def route_of(engine, origin="Station A", destination="Station B"):
    return engine.execute(q("route", origin, destination))


def xz(result):
    return [(p[0], p[2]) for p in route_pts(result)]


def dist(result: QueryResult, index: int = 0) -> float:
    d = result.items[index].distance_m
    assert d is not None
    return d


def route_pts(result: QueryResult) -> list[tuple[float, float, float]]:
    route = result.geometry.route
    assert route is not None
    return route


def ref(kind: str, value: str) -> Ref:
    return Ref.model_validate({"kind": kind, "value": value})


# ---------------------------------------------------------------- criterion 1
def test_empty_room_route_is_straight_within_one_cell():
    # Gap between A (ends x = 2) and B (starts x = 18) is 16 m; nothing in between.
    result = route_of(SpatialEngine(room(walls=False, pallet=False)))
    length = dist(result)
    assert 16.0 <= length <= 16.0 + 0.25
    assert result.items[0].name == "Station B"
    pts = xz(result)
    assert pts[0][0] == pytest.approx(2.0) and pts[-1][0] == pytest.approx(18.0)
    assert len(pts) <= 4  # access leg, one straight run, access leg


# ---------------------------------------------------------------- criterion 2
def test_wall_with_door_forces_route_through_the_door():
    snap = room()
    engine = SpatialEngine(snap)
    result = route_of(engine)
    pts = xz(result)
    line = LineString(pts)
    # Where the route crosses the wall's centre line x = 10.1, it must be inside the door gap
    # (z 4..6) shrunk by the agent radius: z 4.4..5.6.
    crossing = line.intersection(LineString([(10.1, -1), (10.1, 11)]))
    assert isinstance(crossing, Point)
    assert 4.4 - 1e-6 <= crossing.y <= 5.6 + 1e-6
    # Longer than the blocked straight line (16 m), shorter than a generous detour bound.
    assert 16.0 < dist(result) < 20.0


def test_route_keeps_agent_radius_clear_of_obstacles():
    snap = room()
    engine = SpatialEngine(snap)
    pts = xz(route_of(engine))
    obstacles = obstacle_shapes(
        snap, "Wall South", "Wall North", "Pallet", "Station A", "Station B"
    )
    grid = engine.nav_grid(R)
    # B2 criterion 2 is checked as clearance: every segment except the two access legs stays at
    # least r from every obstacle (1 mm tolerance for the polygonal buffer). A smoothed shortcut
    # may clip the corner of a blocked cell while keeping that clearance, so cells are not tested
    # along shortcuts; every vertex, though, is the centre of a free cell.
    for a, b in zip(pts[1:-2], pts[2:-1], strict=True):
        seg = LineString([a, b])
        steps = max(2, math.ceil(seg.length / 0.02))
        for k in range(steps + 1):
            p = seg.interpolate(k / steps, normalized=True)
            assert min(o.distance(p) for o in obstacles) >= R - 1e-3, (a, b, p)
    for x, z in pts[1:-1]:
        i, j = int((x - grid.x0) / grid.cell), int((z - grid.z0) / grid.cell)
        assert not grid.blocked[j * grid.nx + i], (x, z)


def test_access_legs_start_and_end_on_the_outlines():
    pts = xz(route_of(SpatialEngine(room())))
    a_box, b_box = box(1, 4.5, 2, 5.5), box(18, 4.5, 19, 5.5)
    assert a_box.exterior.distance(Point(pts[0])) < 1e-6
    assert b_box.exterior.distance(Point(pts[-1])) < 1e-6


# ---------------------------------------------------------------- criterion 3
def test_enclosed_destination_has_no_route():
    cage = [
        make_entity(
            "Cage W", (17.2, 0, 3.7), (17.4, 2, 6.3), entity_type="wall", entity_id=UUID(int=20)
        ),
        make_entity(
            "Cage E", (19.6, 0, 3.7), (19.8, 2, 6.3), entity_type="wall", entity_id=UUID(int=21)
        ),
        make_entity(
            "Cage S", (17.2, 0, 3.5), (19.8, 2, 3.7), entity_type="wall", entity_id=UUID(int=22)
        ),
        make_entity(
            "Cage N", (17.2, 0, 6.3), (19.8, 2, 6.5), entity_type="wall", entity_id=UUID(int=23)
        ),
    ]
    engine = SpatialEngine(room(extra=cage))
    outcome = engine.route(engine._entities[UUID(int=1)], engine._entities[UUID(int=2)], R)
    assert outcome.route is None
    result = route_of(engine)
    assert result.items == [] and result.geometry.route is None
    assert any("no route" in w for w in result.warnings)


def test_agent_too_wide_for_the_door_has_no_route():
    # Door is 2 m wide; an agent of radius 1.05 m needs 2.1 m.
    result = SpatialEngine(room(pallet=False)).execute(
        q("route", "Station A", "Station B", radius=1.05)
    )
    assert result.geometry.route is None and result.items == []


# ---------------------------------------------------------------- criterion 4 and 7
def test_obstacles_on_straight_line_hand_verified():
    # Line from centre (1.5, 5) to centre (18.5, 5) at z = 5. It leaves A at x = 2 and reaches B
    # at x = 18. Corridor z 4.6..5.4. Pallet (x 4..5, z 4..6) overlaps from x = 4: 4 - 2 = 2.0 m.
    # The walls stop at z = 4 and start at z = 6, so the corridor passes the door untouched.
    result = SpatialEngine(room()).execute(q("obstacles_on_route", "Station A", "Station B"))
    assert [(i.name, i.distance_m) for i in result.items] == [("Pallet", 2.0)]
    assert [(p[0], p[2]) for p in route_pts(result)] == [(2.0, 5.0), (18.0, 5.0)]
    assert any("straight line" in w for w in result.warnings)


def test_obstacles_ordered_along_the_line():
    # Station C x 18..19, z 8..9 (centre 18.5, 8.5). The line from (1.5, 5) rises 3.5 m over
    # 17 m: at x = 4 it is at z = 5.51 (inside the pallet), at x = 10.1 at z = 6.77 (inside
    # Wall North, z >= 6). Pallet first, then the wall. Wall South (z <= 4) is not touched.
    snap = room(extra=[station("Station C", 18, 8, uid=3)])
    result = SpatialEngine(snap).execute(q("obstacles_on_route", "Station A", "Station C"))
    assert [i.name for i in result.items] == ["Pallet", "Wall North"]
    d = [dist(result, k) for k in range(len(result.items))]
    assert d == sorted(d) and 1.9 < d[0] < 2.1 and 7.9 < d[1] < 8.3


def test_obstacles_skip_non_obstacles_and_report_missing_geometry():
    ghost = make_entity(
        "Ghost Crate", position=(8, 0, 5), entity_type="pallet", entity_id=UUID(int=30)
    )
    exit_door = make_entity(
        "Side Exit", (7, 0, 4.8), (7.4, 2, 5.2), entity_type="exit", entity_id=UUID(int=31)
    )
    exit_door = exit_door.model_copy(update={"is_obstacle": False})
    result = SpatialEngine(room(extra=[ghost, exit_door])).execute(
        q("obstacles_on_route", "Station A", "Station B")
    )
    assert [i.name for i in result.items] == ["Pallet"]
    assert [(x.entity_id, x.reason) for x in result.excluded] == [(UUID(int=30), "no_geometry")]


def test_touching_objects_have_nothing_between_them():
    a = make_entity("A", (0, 0, 0), (1, 1, 1), entity_id=UUID(int=1))
    b = make_entity("B", (1, 0, 0), (2, 1, 1), entity_id=UUID(int=2))
    result = SpatialEngine(make_snapshot([a, b])).execute(q("obstacles_on_route", "A", "B"))
    assert result.items == [] and "touch or overlap" in result.warnings[0]


# ---------------------------------------------------------------- criterion 5
def test_route_is_byte_identical_across_runs_and_input_order():
    snap = room()
    first = route_of(SpatialEngine(snap)).model_dump_json()
    second = route_of(SpatialEngine(snap)).model_dump_json()
    shuffled = WorldSnapshot.build(
        world_id=WORLD, world_version=1, entities=list(reversed(snap.entities)), zones=snap.zones
    )
    third = route_of(SpatialEngine(shuffled)).model_dump_json()
    assert first == second == third
    assert json.loads(first)["geometry"]["route"]


def test_factory_route_performance(factory_snapshot):
    """B2 target: a 40 m x 30 m floor at 0.25 m cells routes in under 200 ms. Measured on the
    development machine: 37 to 48 ms cold (grid build plus search). The assertion uses 1 s so
    a slow CI runner does not fail spuriously; it still catches an order-of-magnitude regression."""
    query = q("route", "Factory Entrance", "Emergency Exit")
    best = math.inf
    result = None
    for _ in range(3):
        engine = SpatialEngine(factory_snapshot)  # cold: no cached grid
        start = time.perf_counter()
        result = engine.execute(query)
        best = min(best, time.perf_counter() - start)
    assert result is not None and result.items and best < 1.0


def test_factory_route_is_at_least_the_footprint_gap(factory_snapshot):
    # Entrance x 19..22, z 29.6..30; exit x 0..0.4, z 13..15. Gap dx 18.6, dz 14.6 -> 23.646 m.
    result = SpatialEngine(factory_snapshot).execute(
        q("route", "Factory Entrance", "Emergency Exit")
    )
    assert 23.646 <= dist(result) < 23.646 * 1.15


# ---------------------------------------------------------------- criterion 6: modifications
def test_with_modifications_returns_new_engine_and_leaves_original_unchanged():
    snap = room()
    engine = SpatialEngine(snap)
    before_hash, before_route = snap.snapshot_hash, route_of(engine).model_dump_json()
    pallet = ref("entity_id", str(UUID(int=12)))
    changed = engine.with_modifications([RemoveEntity(kind="remove_entity", entity=pallet)])
    assert changed is not engine
    assert engine.snapshot.snapshot_hash == before_hash
    assert route_of(engine).model_dump_json() == before_route
    assert UUID(int=12) not in {e.id for e in changed.snapshot.entities}
    # Without the pallet the route is shorter.
    assert dist(route_of(changed)) < dist(route_of(engine))


def test_move_entity_translates_box_and_position():
    engine = SpatialEngine(room())
    moved = engine.with_modifications(
        [
            MoveEntity(
                kind="move_entity",
                entity=ref("entity_name", "Pallet"),
                new_position=(4.5, 0.75, 8.0),
            )
        ]
    )
    p = next(e for e in moved.snapshot.entities if e.name == "Pallet")
    assert p.bounding_box is not None
    assert p.position == (4.5, 0.75, 8.0)
    assert p.bounding_box.min == (4.0, 0.0, 7.0) and p.bounding_box.max == (5.0, 1.5, 9.0)
    # Moved off the straight line, so nothing lies between A and B any more.
    assert moved.execute(q("obstacles_on_route", "Station A", "Station B")).items == []


def test_blocked_zone_closes_the_door():
    door = make_zone("Doorway", (9.5, 3.5, 10.7, 6.5))
    engine = SpatialEngine(
        WorldSnapshot.build(world_id=WORLD, world_version=1, entities=room().entities, zones=[door])
    )
    assert route_of(engine).items
    closed = engine.with_modifications(
        [BlockZone(kind="block_zone", zone=ref("zone_name", "Doorway"))]
    )
    assert route_of(closed).geometry.route is None
    assert route_of(engine).items  # original still open


def test_disabled_exit_cannot_be_a_destination():
    exit_door = make_entity(
        "Exit E", (19.6, 0, 4.5), (20, 2, 5.5), entity_type="exit", entity_id=UUID(int=40)
    )
    engine = SpatialEngine(room(extra=[exit_door.model_copy(update={"is_obstacle": False})]))
    assert route_of(engine, destination="Exit E").items
    disabled = engine.with_modifications(
        [DisableExit(kind="disable_exit", entity=ref("entity_name", "Exit E"))]
    )
    result = route_of(disabled, destination="Exit E")
    assert result.items == [] and any("disabled exit" in w for w in result.warnings)
    with pytest.raises(InvalidQuery):
        engine.with_modifications(
            [DisableExit(kind="disable_exit", entity=ref("entity_name", "Pallet"))]
        )


def test_modification_references_must_resolve():
    engine = SpatialEngine(room())
    with pytest.raises(ReferenceNotFound):
        engine.with_modifications(
            [RemoveEntity(kind="remove_entity", entity=ref("entity_name", "Forklift"))]
        )


# ---------------------------------------------------------------- validation and edge cases
def test_origin_equal_to_destination_is_invalid():
    with pytest.raises(InvalidQuery):
        SpatialEngine(room()).execute(q("route", "Station A", "Station A"))


def test_ambiguous_route_endpoint():
    with pytest.raises(AmbiguousReference):
        SpatialEngine(room()).execute(q("route", "Station", "Pallet"))


def test_route_to_a_zone_and_from_an_entity_without_geometry(factory_snapshot):
    engine = SpatialEngine(factory_snapshot)
    to_zone = engine.execute(
        SpatialQuery.model_validate(
            {
                "query_type": "route",
                "spatial_constraints": [
                    {
                        "kind": "route_between",
                        "origin": ref("entity_name", "Machine A"),
                        "destination": ref("zone_name", "Storage Zone"),
                    }
                ],
            }
        )
    )
    assert to_zone.items[0].entity_type == "zone" and dist(to_zone) > 0
    from_point = engine.execute(q("route", "Unsurveyed Sensor", "Emergency Exit"))
    assert from_point.items and route_pts(from_point)[0][0] == pytest.approx(10.0)


def test_obstacle_without_geometry_is_ignored_with_warning():
    ghost = make_entity("Ghost", position=(8, 0, 5), entity_type="pallet", entity_id=UUID(int=30))
    result = route_of(SpatialEngine(room(extra=[ghost])))
    assert result.items and any("without geometry were ignored" in w for w in result.warnings)


def test_grid_size_is_capped():
    a = make_entity("A", (0, 0, 0), (1, 1, 1), entity_id=UUID(int=1))
    b = make_entity("B", (999, 0, 999), (1000, 1, 1000), entity_id=UUID(int=2))
    with pytest.raises(LimitExceeded):
        SpatialEngine(make_snapshot([a, b])).execute(q("route", "A", "B"))


# ---------------------------------------------------------------- route_between.avoid (used by AI)
def avoid_query(*zones: str, origin: str = "Station A", destination: str = "Station B"):
    return SpatialQuery.model_validate(
        {
            "query_type": "route",
            "spatial_constraints": [
                {
                    "kind": "route_between",
                    "origin": {"kind": "entity_name", "value": origin},
                    "destination": {"kind": "entity_name", "value": destination},
                    "agent_radius_m": R,
                    "avoid": [{"kind": "zone_name", "value": z} for z in zones],
                }
            ],
        }
    )


def doorway_world():
    door = make_zone("Doorway", (9.5, 3.5, 10.7, 6.5))
    return WorldSnapshot.build(
        world_id=WORLD, world_version=1, entities=room().entities, zones=[door]
    )


def test_avoid_blocks_a_zone_for_this_route_only():
    engine = SpatialEngine(doorway_world())
    plain = engine.execute(avoid_query())
    blocked = engine.execute(avoid_query("Doorway"))
    assert plain.items and blocked.items == [] and blocked.geometry.route is None
    assert any("avoided zones treated as blocked" in w and "Doorway" in w for w in blocked.warnings)
    assert any("no route" in w for w in blocked.warnings)
    # Nothing was stored: the same engine routes normally again, and its own state is untouched.
    assert engine.execute(avoid_query()).items
    assert not engine.blocked_zone_ids


def test_avoid_detours_around_a_zone_when_a_path_exists():
    zone = make_zone("Lane", (6, 4.4, 9, 5.6))  # blocks the straight line, leaves room around it
    snap = WorldSnapshot.build(
        world_id=WORLD,
        world_version=1,
        entities=room(walls=False, pallet=False).entities,
        zones=[zone],
    )
    engine = SpatialEngine(snap)
    plain, detour = engine.execute(avoid_query()), engine.execute(avoid_query("Lane"))
    assert dist(detour) > dist(plain)
    line = LineString([(p[0], p[2]) for p in route_pts(detour)])
    assert not line.relate_pattern(box(6, 4.4, 9, 5.6), "T********")


def test_avoid_warns_when_an_endpoint_touches_the_avoided_zone():
    zone = make_zone("Near A", (0, 4, 3, 6))
    snap = WorldSnapshot.build(
        world_id=WORLD, world_version=1, entities=room().entities, zones=[zone]
    )
    result = SpatialEngine(snap).execute(avoid_query("Near A"))
    assert any("Station A touches an avoided zone" in w for w in result.warnings)


def test_avoid_must_name_existing_unambiguous_zones():
    engine = SpatialEngine(doorway_world())
    with pytest.raises(ReferenceNotFound):
        engine.execute(avoid_query("No Such Zone"))
    # An entity reference in `avoid` is refused already when the query is built.
    with pytest.raises(ValidationError, match="zone references only"):
        avoid_entity = SpatialQuery.model_validate(
            {
                "query_type": "route",
                "spatial_constraints": [
                    {
                        "kind": "route_between",
                        "origin": {"kind": "entity_name", "value": "Station A"},
                        "destination": {"kind": "entity_name", "value": "Station B"},
                        "avoid": [{"kind": "entity_name", "value": "Pallet"}],
                    }
                ],
            }
        )
        engine.execute(avoid_entity)
