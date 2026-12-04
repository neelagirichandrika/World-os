"""factory_demo.json must conform to the contracts and match its generator."""

import importlib.util
import json
from pathlib import Path
from uuid import UUID

from worldos_contracts import SpatialEntity, World, Zone

DIR = Path(__file__).resolve().parents[1] / "fixtures" / "factory"
FIXTURE = DIR / "factory_demo.json"


def _builder():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(
        "build_factory_demo", DIR / "build_factory_demo.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_json_matches_generator():
    expected = json.dumps(_builder().build(), indent=2) + "\n"
    assert FIXTURE.read_text(encoding="utf-8") == expected, (
        "run: uv run python tests/fixtures/factory/build_factory_demo.py"
    )


def test_fixture_conforms_to_contracts_and_is_synthetic():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert data["synthetic"] is True
    world = World.model_validate(data["world"])
    entities = [SpatialEntity.model_validate(e) for e in data["entities"]]
    zones = [Zone.model_validate(z) for z in data["zones"]]
    assert len({e.id for e in entities}) == len(entities) == 11
    assert len(zones) == 3
    assert all(e.world_id == world.id for e in entities)
    assert all(z.world_id == world.id for z in zones)
    assert all(UUID(e["id"]) for e in data["entities"])
    needed = {
        "Factory Entrance",
        "Emergency Exit",
        "Machine A",
        "Machine B",
        "Machine C",
        "Conveyor Belt",
        "Storage Zone",
        "Restricted Zone",
        "Main Pathway",
    }
    assert needed <= {e.name for e in entities} | {z.name for z in zones}


def test_every_entity_position_is_inside_its_bounding_box():
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for e in data["entities"]:
        box = e["bounding_box"]
        if box is None:
            continue
        assert all(
            lo <= p <= hi for p, lo, hi in zip(e["position"], box["min"], box["max"], strict=True)
        )
