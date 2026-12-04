import json
import sys
from pathlib import Path
from uuid import UUID

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from spatial_helpers import ROOT  # noqa: E402
from worldos_contracts import SpatialEntity, Zone  # noqa: E402
from worldos_spatial import SpatialEngine, WorldSnapshot  # noqa: E402


@pytest.fixture(scope="session")
def factory_data() -> dict:  # type: ignore[type-arg]
    path = ROOT / "tests" / "fixtures" / "factory" / "factory_demo.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def factory_snapshot(factory_data: dict) -> WorldSnapshot:  # type: ignore[type-arg]
    world_id = UUID(factory_data["world"]["id"])
    return WorldSnapshot.build(
        world_id=world_id,
        world_version=1,
        entities=[SpatialEntity.model_validate(e) for e in factory_data["entities"]],
        zones=[Zone.model_validate(z) for z in factory_data["zones"]],
    )


@pytest.fixture(scope="session")
def factory_engine(factory_snapshot: WorldSnapshot) -> SpatialEngine:
    return SpatialEngine(factory_snapshot)
