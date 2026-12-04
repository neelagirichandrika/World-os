"""The factory fixture must always conform to the contracts. It is the shared test world for
spatial-engine tests, API tests and the web app's offline mode."""

import json
from pathlib import Path

from worldos_contracts import SpatialEntity, SpatialQuery, World, Zone

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "factory" / "world.json"


def test_fixture_conforms_to_contracts():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    world = World.model_validate(data["world"])
    entities = [SpatialEntity.model_validate(e) for e in data["entities"]]
    zones = [Zone.model_validate(z) for z in data["zones"]]
    ids = {e.id for e in entities}
    assert len(ids) == len(entities)
    assert all(e.world_id == world.id for e in entities)
    assert all(z.world_id == world.id for z in zones)
    for case in data["expected_queries"]:
        SpatialQuery.model_validate(case["query"])
        for item in case["expect"]["items"]:
            assert __import__("uuid").UUID(item["entity_id"]) in ids
