"""Read-only public demo: the SYNTHETIC factory, visible without an account.

Enabled by WORLDOS_PUBLIC_DEMO=true (off by default). At startup the demo world is written into
the repository from tests/fixtures/factory/factory_demo.json with its fixed ids, owned by the
reserved account `system:public-demo`. Seeding is idempotent, so an in-memory store (rebuilt on
every restart) and a persistent store (seeded once) behave the same.

Who is a demo visitor is decided in auth.py; what a visitor may do is enforced in services.py
(an implied viewer role on this one world, writes refused, simulations computed but not saved).
"""

import json
from pathlib import Path
from typing import Any
from uuid import UUID

from worldos_contracts import SpatialEntity, World, Zone
from worldos_spatial import validate_entity_geometry, validate_zone_geometry

from worldos_api.repository import WorldRepository

# The colon is outside the X-Dev-User pattern, so no dev-mode user can take this name, and Cognito
# `sub` values are UUIDs, so no registered user can either.
DEMO_OWNER_SUB = "system:public-demo"

_FIXTURE_CANDIDATES = (
    # repository checkout (tests, local runs)
    Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "factory" / "factory_demo.json",
    # a copy shipped next to the package (container images that do not copy tests/)
    Path(__file__).resolve().parent / "data" / "factory_demo.json",
)


class DemoDataMissing(RuntimeError):
    """The demo fixture file is not available, so the public demo cannot start."""


def _load_fixture(path: Path | None) -> dict[str, Any]:
    candidates = (path,) if path is not None else _FIXTURE_CANDIDATES
    for candidate in candidates:
        if candidate is not None and candidate.is_file():
            data: dict[str, Any] = json.loads(candidate.read_text(encoding="utf-8"))
            return data
    raise DemoDataMissing(
        "WORLDOS_PUBLIC_DEMO is on but factory_demo.json was not found "
        f"(looked in: {', '.join(str(c) for c in candidates if c is not None)})"
    )


def demo_world_id(fixture: Path | None = None) -> UUID:
    return UUID(_load_fixture(fixture)["world"]["id"])


def seed_public_demo(repo: WorldRepository, fixture: Path | None = None) -> UUID:
    """Write the demo world if it is not stored yet. Returns its id. Every object is validated
    with the contract models and the spatial engine's geometry checks before it is stored."""
    data = _load_fixture(fixture)
    world = World.model_validate({**data["world"], "status": "ready"})
    if repo.get_world(world.id) is not None:
        return world.id
    zones = [Zone.model_validate(z) for z in data["zones"]]
    entities = [SpatialEntity.model_validate(e) for e in data["entities"]]
    for z in zones:
        if z.world_id != world.id:
            raise ValueError(f"demo zone {z.id} belongs to another world")
        validate_zone_geometry(z)
    for e in entities:
        if e.world_id != world.id:
            raise ValueError(f"demo entity {e.id} belongs to another world")
        validate_entity_geometry(e)
    repo.create_world(world, DEMO_OWNER_SUB)
    for z in zones:
        repo.commit_zone(z, world)
    repo.commit_entities(entities, world)
    return world.id
