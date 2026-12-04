import sys
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID, uuid4

from worldos_contracts import BoundingBox, SpatialEntity, Zone
from worldos_spatial import WorldSnapshot

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests"))  # for independent.py

WORLD = UUID("00000000-0000-4000-8000-0000000000aa")


def make_entity(
    name: str,
    lo: tuple[float, float, float] | None = None,
    hi: tuple[float, float, float] | None = None,
    *,
    entity_type: str = "machine",
    position: tuple[float, float, float] | None = None,
    world_id: UUID = WORLD,
    confidence: float | None = 1.0,
    footprint: Sequence[tuple[float, float]] | None = None,
    entity_id: UUID | None = None,
) -> SpatialEntity:
    box = BoundingBox(min=lo, max=hi) if lo is not None and hi is not None else None
    if position is None:
        if lo is not None and hi is not None:
            position = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2)
        else:
            position = (0.0, 0.0, 0.0)
    return SpatialEntity(
        id=entity_id or uuid4(),
        world_id=world_id,
        name=name,
        entity_type=entity_type,
        position=position,
        bounding_box=box,
        footprint=list(footprint) if footprint is not None else None,
        confidence=confidence,
        source="user",
    )


def make_zone(
    name: str,
    rect: tuple[float, float, float, float],
    *,
    y: tuple[float, float] = (0.0, 4.0),
    world_id: UUID = WORLD,
) -> Zone:
    x0, z0, x1, z1 = rect
    return Zone(
        id=uuid4(),
        world_id=world_id,
        name=name,
        footprint=[(x0, z0), (x1, z0), (x1, z1), (x0, z1)],
        y_min=y[0],
        y_max=y[1],
    )


def make_snapshot(entities=(), zones=(), version: int = 1) -> WorldSnapshot:  # type: ignore[no-untyped-def]
    return WorldSnapshot.build(
        world_id=WORLD, world_version=version, entities=entities, zones=zones
    )
