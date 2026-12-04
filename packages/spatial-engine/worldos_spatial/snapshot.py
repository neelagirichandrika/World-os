"""Immutable, validated view of one world version. The engine only ever reads snapshots."""

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property
from typing import Any
from uuid import UUID

from worldos_contracts import CoordinateSystem, SpatialEntity, Zone

from .errors import DuplicateEntityId, LimitExceeded, WorldMismatch
from .geometry import Footprint, entity_footprint, zone_footprint

MAX_ENTITIES = 20_000  # matches the per-world limit in docs/API_CONTRACT.md
MAX_ZONES = 2_000


@dataclass(frozen=True)
class WorldSnapshot:
    """Entities and zones of one world at one version.

    Always create with `WorldSnapshot.build`, which validates and canonically orders the data.
    """

    world_id: UUID
    world_version: int
    entities: tuple[SpatialEntity, ...]
    zones: tuple[Zone, ...]
    coordinate_system: CoordinateSystem

    @classmethod
    def build(
        cls,
        *,
        world_id: UUID,
        world_version: int,
        entities: Iterable[SpatialEntity] = (),
        zones: Iterable[Zone] = (),
        coordinate_system: CoordinateSystem | None = None,
    ) -> "WorldSnapshot":
        ents = tuple(entities)
        zns = tuple(zones)
        if len(ents) > MAX_ENTITIES:
            raise LimitExceeded(f"{len(ents)} entities exceeds the limit of {MAX_ENTITIES}")
        if len(zns) > MAX_ZONES:
            raise LimitExceeded(f"{len(zns)} zones exceeds the limit of {MAX_ZONES}")
        seen: set[UUID] = set()
        for e in ents:
            if e.id in seen:
                raise DuplicateEntityId(f"duplicate entity id {e.id}")
            seen.add(e.id)
            if e.world_id != world_id:
                raise WorldMismatch(
                    f"entity {e.id} belongs to world {e.world_id}, not snapshot world {world_id}"
                )
        zone_ids: set[UUID] = set()
        for z in zns:
            if z.id in zone_ids:
                raise DuplicateEntityId(f"duplicate zone id {z.id}")
            zone_ids.add(z.id)
            if z.world_id != world_id:
                raise WorldMismatch(f"zone {z.id} belongs to world {z.world_id}")
        snap = cls(
            world_id=world_id,
            world_version=world_version,
            entities=tuple(sorted(ents, key=lambda e: str(e.id))),
            zones=tuple(sorted(zns, key=lambda z: str(z.id))),
            coordinate_system=coordinate_system or CoordinateSystem(),
        )
        # Validate every geometry now so a bad shape fails here, not in the middle of a query.
        snap.entity_footprints  # noqa: B018
        snap.zone_footprints  # noqa: B018
        return snap

    @cached_property
    def entity_footprints(self) -> dict[UUID, Footprint | None]:
        return {e.id: entity_footprint(e) for e in self.entities}

    @cached_property
    def zone_footprints(self) -> dict[UUID, Footprint]:
        return {z.id: zone_footprint(z) for z in self.zones}

    def canonical_payload(self) -> dict[str, Any]:
        """JSON-ready content of the snapshot (everything except `world_version`).

        Stored content-addressed so a simulation can be replayed after the live world changed;
        `from_payload` rebuilds an identical snapshot from it.
        """
        return {
            "world_id": str(self.world_id),
            "coordinate_system": self.coordinate_system.model_dump(mode="json"),
            "entities": [e.model_dump(mode="json") for e in self.entities],
            "zones": [z.model_dump(mode="json") for z in self.zones],
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any], *, world_version: int) -> "WorldSnapshot":
        """Rebuild a snapshot from `canonical_payload()`. Validates everything again."""
        return cls.build(
            world_id=UUID(str(payload["world_id"])),
            world_version=world_version,
            entities=[SpatialEntity.model_validate(e) for e in payload["entities"]],
            zones=[Zone.model_validate(z) for z in payload["zones"]],
            coordinate_system=CoordinateSystem.model_validate(payload["coordinate_system"]),
        )

    @cached_property
    def snapshot_hash(self) -> str:
        """sha256 of canonical JSON. Independent of input order and of `world_version`."""
        canonical = json.dumps(
            self.canonical_payload(), sort_keys=True, separators=(",", ":"), ensure_ascii=True
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def entity(self, entity_id: UUID) -> SpatialEntity | None:
        return next((e for e in self.entities if e.id == entity_id), None)
