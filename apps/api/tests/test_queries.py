"""POST /worlds/{id}/queries on the SYNTHETIC factory loaded through the public API."""

from typing import Any
from uuid import UUID

import pytest
from api_helpers import P, load_factory
from fastapi.testclient import TestClient
from worldos_contracts import Problem, QueryResult, World


@pytest.fixture
def world_id(client: TestClient) -> str:
    return load_factory(client)


def q(client: TestClient, wid: str, payload: dict[str, Any]):  # type: ignore[no-untyped-def]
    return client.post(f"{P}/worlds/{wid}/queries", json=payload)


def ok(client: TestClient, wid: str, payload: dict[str, Any]) -> QueryResult:
    r = q(client, wid, payload)
    assert r.status_code == 200, r.text
    return QueryResult.model_validate(r.json())


def names(result: QueryResult) -> list[str]:
    return [i.name for i in result.items]


def ref(kind: str, value: str) -> dict[str, str]:
    return {"kind": kind, "value": value}


def test_factory_world_state_after_loading(client: TestClient, world_id: str):
    world = World.model_validate(client.get(f"{P}/worlds/{world_id}").json())
    assert world.status == "ready" and world.capabilities.entities and world.capabilities.collision
    assert world.version == 1 + 3 + 11  # create + 3 zones + 11 entities
    entities = client.get(f"{P}/worlds/{world_id}/entities?limit=200").json()["items"]
    assert len(entities) == 11
    sensor = next(e for e in entities if e["name"] == "Unsurveyed Sensor")
    assert sensor["bounding_box"] is None


def test_q1_machines_within_5m_of_emergency_exit(client: TestClient, world_id: str):
    r = ok(
        client,
        world_id,
        {
            "query_type": "find_within_distance",
            "target_entity": ref("entity_type", "machine"),
            "spatial_constraints": [
                {
                    "kind": "within_distance",
                    "of": ref("entity_name", "Emergency Exit"),
                    "distance_m": 5,
                }
            ],
        },
    )
    assert names(r) == ["Machine A"] and r.items[0].distance_m == 2.6
    assert r.method.distance_measure == "footprint" and r.method.world_version == 15
    assert r.geometry.markers[0].label == "Emergency Exit"


def test_q2_machine_closest_to_entrance(client: TestClient, world_id: str):
    r = ok(
        client,
        world_id,
        {
            "query_type": "find_nearest",
            "target_entity": ref("entity_type", "machine"),
            "spatial_constraints": [
                {"kind": "nearest_to", "of": ref("entity_name", "Factory Entrance")}
            ],
            "filters": {"max_results": 1},
        },
    )
    assert names(r) == ["Machine B"]
    assert r.items[0].distance_m == pytest.approx(14.204225, abs=1e-6)


def test_q3_objects_intersecting_restricted_zone(client: TestClient, world_id: str):
    r = ok(
        client,
        world_id,
        {
            "query_type": "objects_in_zone",
            "spatial_constraints": [
                {
                    "kind": "inside_zone",
                    "zone": ref("zone_name", "Restricted Zone"),
                    "mode": "overlaps",
                }
            ],
        },
    )
    assert sorted(names(r)) == ["Hazmat Cabinet", "Machine C"]
    assert r.geometry.zone_footprint == [(26, 6), (34, 6), (34, 12), (26, 12)]
    assert [e.reason for e in r.excluded] == ["no_geometry"]


def test_q4_objects_inside_storage_zone(client: TestClient, world_id: str):
    r = ok(
        client,
        world_id,
        {
            "query_type": "objects_in_zone",
            "spatial_constraints": [
                {
                    "kind": "inside_zone",
                    "zone": ref("zone_name", "Storage Zone"),
                    "mode": "fully_inside",
                }
            ],
        },
    )
    assert sorted(names(r)) == ["Pallet Rack 1", "Pallet Rack 2"]


def test_q5_nearest_to_machine_a(client: TestClient, world_id: str):
    r = ok(
        client,
        world_id,
        {
            "query_type": "find_nearest",
            "spatial_constraints": [{"kind": "nearest_to", "of": ref("entity_name", "Machine A")}],
            "filters": {"max_results": 3},
        },
    )
    assert names(r) == ["Emergency Exit", "Machine B", "Conveyor Belt"]
    assert [i.distance_m for i in r.items] == [2.6, 4.0, pytest.approx(4.472136, abs=1e-6)]


def test_query_by_id_after_listing(client: TestClient, world_id: str):
    ents = client.get(f"{P}/worlds/{world_id}/entities?name_contains=Machine C").json()["items"]
    r = ok(
        client,
        world_id,
        {
            "query_type": "find_within_distance",
            "target_entity": None,
            "spatial_constraints": [
                {"kind": "within_distance", "of": ref("entity_id", ents[0]["id"]), "distance_m": 2}
            ],
        },
    )
    assert names(r) == ["Hazmat Cabinet"]  # 1.5 m away


def test_filters_min_confidence_reports_exclusions(client: TestClient, world_id: str):
    r = ok(
        client,
        world_id,
        {
            "query_type": "find_within_distance",
            "target_entity": ref("entity_type", "sensor"),
            "spatial_constraints": [
                {
                    "kind": "within_distance",
                    "of": ref("entity_name", "Machine A"),
                    "distance_m": 20,
                    "measure": "centroid",
                }
            ],
            "filters": {"min_confidence": 0.5},
        },
    )
    # created through the API, the sensor has server-assigned confidence 1.0, so it passes
    assert names(r) == ["Unsurveyed Sensor"] and r.method.distance_measure == "centroid"


def test_ambiguous_reference_returns_candidates(client: TestClient, world_id: str):
    r = q(
        client,
        world_id,
        {
            "query_type": "find_nearest",
            "spatial_constraints": [{"kind": "nearest_to", "of": ref("entity_name", "Machine")}],
        },
    )
    assert r.status_code == 422
    p = Problem.model_validate(r.json())
    assert p.code == "ambiguous_reference"
    assert sorted(c.name for c in p.candidates) == ["Machine A", "Machine B", "Machine C"]


def test_unknown_reference_is_422_not_found(client: TestClient, world_id: str):
    r = q(
        client,
        world_id,
        {
            "query_type": "find_nearest",
            "spatial_constraints": [{"kind": "nearest_to", "of": ref("entity_name", "Warp Core")}],
        },
    )
    assert r.status_code == 422 and r.json()["code"] == "reference_not_found"


def test_anchor_without_geometry_is_missing_geometry(client: TestClient, world_id: str):
    r = q(
        client,
        world_id,
        {
            "query_type": "find_nearest",
            "spatial_constraints": [
                {"kind": "nearest_to", "of": ref("entity_name", "Unsurveyed Sensor")}
            ],
        },
    )
    assert r.status_code == 422 and r.json()["code"] == "missing_geometry"


def route_query(query_type: str, origin: str, destination: str) -> dict[str, Any]:
    return {
        "query_type": query_type,
        "spatial_constraints": [
            {
                "kind": "route_between",
                "origin": ref("entity_name", origin),
                "destination": ref("entity_name", destination),
            }
        ],
    }


def test_route_query_returns_a_walkable_route(client: TestClient, world_id: str):
    r = ok(client, world_id, route_query("route", "Factory Entrance", "Emergency Exit"))
    # One item: the destination, with the walking distance edge to edge. The footprint gap is
    # hypot(18.6, 14.6) = 23.646 m, so the route can only be longer.
    assert names(r) == ["Emergency Exit"]
    walked = r.items[0].distance_m
    assert walked is not None and 23.646 <= walked < 27.2
    route = r.geometry.route
    assert route is not None and len(route) >= 2 and all(p[1] == 0.0 for p in route)
    length = sum(
        ((b[0] - a[0]) ** 2 + (b[2] - a[2]) ** 2) ** 0.5
        for a, b in zip(route, route[1:], strict=False)
    )
    assert abs(length - walked) < 1e-5
    assert [m.label for m in r.geometry.markers] == ["Factory Entrance", "Emergency Exit"]
    assert r.method.distance_measure is None


def test_route_is_deterministic_through_the_api(client: TestClient, world_id: str):
    payload = route_query("route", "Machine A", "Machine C")
    assert (
        q(client, world_id, payload).json()["geometry"]
        == q(client, world_id, payload).json()["geometry"]
    )


def test_obstacles_on_route_lists_what_blocks_the_straight_line(client: TestClient, world_id: str):
    r = ok(
        client, world_id, route_query("obstacles_on_route", "Factory Entrance", "Emergency Exit")
    )
    # Straight line from the entrance centre (20.5, 29.8) to the exit centre (0.2, 14). Only
    # Machine B (x 4..7, z 19..22) sits within 0.4 m of it.
    assert names(r) == ["Machine B"]
    assert r.geometry.route is not None and len(r.geometry.route) == 2
    assert any("straight line" in w for w in r.warnings)


def test_route_needs_collision_capability(client: TestClient, app, world_id: str):  # type: ignore[no-untyped-def]
    repo = app.state.service.repo
    world = repo.get_world(UUID(world_id)).world
    repo.update_world(
        world.model_copy(
            update={"capabilities": world.capabilities.model_copy(update={"collision": False})}
        )
    )
    r = q(client, world_id, route_query("route", "Machine A", "Machine C"))
    assert r.status_code == 409 and r.json()["code"] == "capability_missing"
    # Non-routing queries still work.
    assert (
        q(
            client,
            world_id,
            {
                "query_type": "find_nearest",
                "spatial_constraints": [
                    {"kind": "nearest_to", "of": ref("entity_name", "Machine A")}
                ],
            },
        ).status_code
        == 200
    )


def test_route_to_itself_is_422(client: TestClient, world_id: str):
    r = q(client, world_id, route_query("route", "Machine A", "Machine A"))
    assert r.status_code == 422 and r.json()["code"] == "invalid_query"


@pytest.mark.parametrize(
    "payload",
    [
        {"query_type": "drop_tables", "spatial_constraints": []},
        {"query_type": "find_nearest", "spatial_constraints": []},
        {
            "query_type": "find_within_distance",
            "spatial_constraints": [
                {"kind": "within_distance", "of": ref("entity_name", "x"), "distance_m": -5}
            ],
        },
        {
            "query_type": "find_within_distance",
            "spatial_constraints": [
                {"kind": "within_distance", "of": ref("entity_name", "x"), "distance_m": 5000}
            ],
        },
        {
            "query_type": "find_within_distance",
            "sql": "select 1",
            "spatial_constraints": [
                {"kind": "within_distance", "of": ref("entity_name", "x"), "distance_m": 1}
            ],
        },
        {
            "query_type": "find_nearest",
            "spatial_constraints": [{"kind": "nearest_to", "of": ref("entity_name", "x")}],
            "filters": {"max_results": 1000},
        },
    ],
)
def test_invalid_queries_are_422_validation(client: TestClient, world_id: str, payload):  # type: ignore[no-untyped-def]
    r = q(client, world_id, payload)
    assert r.status_code == 422 and r.json()["code"] == "validation_failed"


def test_zone_used_as_target_is_invalid_query(client: TestClient, world_id: str):
    r = q(
        client,
        world_id,
        {
            "query_type": "find_nearest",
            "target_entity": ref("zone_name", "Storage Zone"),
            "spatial_constraints": [{"kind": "nearest_to", "of": ref("entity_name", "Machine A")}],
        },
    )
    assert r.status_code == 422 and r.json()["code"] == "invalid_query"


def test_empty_world_returns_empty_result_with_warning(client: TestClient):
    wid = client.post(f"{P}/worlds", json={"name": "empty"}).json()["id"]
    client.post(
        f"{P}/worlds/{wid}/zones",
        json={"name": "Z", "footprint": [[0, 0], [5, 0], [5, 5], [0, 5]]},
    )
    r = ok(
        client,
        wid,
        {
            "query_type": "objects_in_zone",
            "spatial_constraints": [{"kind": "inside_zone", "zone": ref("zone_name", "Z")}],
        },
    )
    assert r.items == [] and "world has no entities" in r.warnings


def test_queries_for_unknown_or_foreign_world_are_404(client: TestClient, world_id: str):
    payload = {
        "query_type": "find_nearest",
        "spatial_constraints": [{"kind": "nearest_to", "of": ref("entity_name", "Machine A")}],
    }
    assert q(client, str(UUID(int=5)), payload).status_code == 404
    r = client.post(
        f"{P}/worlds/{world_id}/queries", json=payload, headers={"X-Dev-User": "mallory"}
    )
    assert r.status_code == 404


def test_world_without_metric_scale_is_409(client: TestClient, app, world_id: str):  # type: ignore[no-untyped-def]
    repo = app.state.service.repo
    world = repo.get_world(UUID(world_id)).world
    caps = world.capabilities.model_copy(update={"metric_scale": False})
    repo.update_world(world.model_copy(update={"capabilities": caps}))
    r = q(
        client,
        world_id,
        {
            "query_type": "find_nearest",
            "spatial_constraints": [{"kind": "nearest_to", "of": ref("entity_name", "Machine A")}],
        },
    )
    assert r.status_code == 409 and r.json()["code"] == "capability_missing"


def test_processing_world_query_is_409(client: TestClient, app, world_id: str):  # type: ignore[no-untyped-def]
    repo = app.state.service.repo
    repo.update_world(
        repo.get_world(UUID(world_id)).world.model_copy(update={"status": "processing"})
    )
    r = q(
        client,
        world_id,
        {
            "query_type": "find_nearest",
            "spatial_constraints": [{"kind": "nearest_to", "of": ref("entity_name", "Machine A")}],
        },
    )
    assert r.status_code == 409 and r.json()["code"] == "world_not_ready"


def test_results_change_after_editing_the_world(client: TestClient, world_id: str):
    query = {
        "query_type": "find_nearest",
        "target_entity": ref("entity_type", "machine"),
        "spatial_constraints": [
            {"kind": "nearest_to", "of": ref("entity_name", "Factory Entrance")}
        ],
        "filters": {"max_results": 1},
    }
    before = ok(client, world_id, query)
    assert names(before) == ["Machine B"]
    # a new machine right next to the entrance must become the answer (cache invalidation)
    client.post(
        f"{P}/worlds/{world_id}/entities",
        json={
            "name": "Machine D",
            "entity_type": "machine",
            "position": [20.5, 1, 27],
            "bounding_box": {"min": [19, 0, 26], "max": [22, 2, 28]},
        },
    )
    after = ok(client, world_id, query)
    assert names(after) == ["Machine D"] and after.items[0].distance_m == 1.6
    assert after.method.world_version == before.method.world_version + 1
    assert after.method.snapshot_hash != before.method.snapshot_hash
    assert ok(client, world_id, query) == after  # deterministic


def test_same_world_loaded_twice_gives_same_answers(client: TestClient):
    first, second = load_factory(client), load_factory(client)
    query = {
        "query_type": "find_nearest",
        "spatial_constraints": [{"kind": "nearest_to", "of": ref("entity_name", "Machine A")}],
        "filters": {"max_results": 5},
    }
    a, b = ok(client, first, query), ok(client, second, query)
    assert [(i.name, i.distance_m) for i in a.items] == [(i.name, i.distance_m) for i in b.items]
