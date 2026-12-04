"""Persistence boundary. No spatial logic lives here.

`WorldRepository` is the interface the services use. `InMemoryRepository` is the only
implementation in milestone 1 (data is lost when the process stops). A PostgreSQL/PostGIS
implementation of the same interface is the next persistence milestone; see
docs/decisions/0001-in-memory-repository.md.
"""

import copy
import threading
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from worldos_contracts import Simulation, SpatialEntity, World, WorldChange, Zone


@dataclass(frozen=True)
class StoredWorld:
    world: World
    owner_sub: str
    seq: int  # creation order, used for stable cursor pagination


@dataclass(frozen=True)
class EntityFilter:
    entity_types: tuple[str, ...] = ()
    name_contains: str | None = None
    min_confidence: float | None = None
    source: str | None = None


class WorldRepository(Protocol):
    def create_world(self, world: World, owner_sub: str) -> StoredWorld: ...

    def get_world(self, world_id: UUID) -> StoredWorld | None: ...

    def list_worlds(
        self,
        user_sub: str,
        *,
        status: str | None,
        after_seq: int,
        limit: int,
        owned_only: bool = False,
    ) -> list[StoredWorld]:
        """Worlds the user owns or (unless `owned_only`) is a member of, in creation order."""
        ...

    def get_role(self, world_id: UUID, user_sub: str) -> str | None:
        """`editor` or `viewer` for a member, None otherwise. The owner is not stored here."""
        ...

    def set_member(self, world_id: UUID, user_sub: str, role: str) -> None: ...

    def remove_member(self, world_id: UUID, user_sub: str) -> bool:
        """True if the user was a member."""
        ...

    def list_members(self, world_id: UUID) -> list[tuple[str, str]]:
        """(user_sub, role) sorted by user_sub. Excludes the owner."""
        ...

    def update_world(self, world: World) -> None: ...

    def record_change(self, world_id: UUID, change: WorldChange) -> None: ...

    def list_changes(
        self, world_id: UUID, *, before_seq: int | None, limit: int
    ) -> list[tuple[int, WorldChange]]:
        """Newest first."""
        ...

    def delete_world(self, world_id: UUID) -> None:
        """Remove the world and everything stored under it."""
        ...

    def commit_entity(self, entity: SpatialEntity, updated_world: World) -> None:
        """Store the entity and the updated world atomically."""
        ...

    def commit_entities(self, entities: list[SpatialEntity], updated_world: World) -> None:
        """Store all entities and the updated world in one atomic step (used by imports)."""
        ...

    def commit_zone(self, zone: Zone, updated_world: World) -> None: ...

    def list_entities(
        self, world_id: UUID, flt: EntityFilter, *, after_seq: int, limit: int
    ) -> list[tuple[int, SpatialEntity]]: ...

    def all_entities(self, world_id: UUID) -> list[SpatialEntity]: ...

    def list_zones(
        self, world_id: UUID, *, after_seq: int, limit: int
    ) -> list[tuple[int, Zone]]: ...

    def all_zones(self, world_id: UUID) -> list[Zone]: ...

    def save_simulation(self, simulation: Simulation, snapshot_payload: dict[str, Any]) -> None:
        """Store the run and its snapshot (content-addressed by snapshot hash)."""
        ...

    def list_simulations(
        self, world_id: UUID, *, before_seq: int | None, limit: int
    ) -> list[tuple[int, Simulation]]:
        """Newest first. `before_seq` None means from the newest."""
        ...

    def get_simulation(
        self, world_id: UUID, scenario_id: UUID
    ) -> tuple[Simulation, dict[str, Any]] | None: ...


class InMemoryRepository:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._worlds: dict[UUID, StoredWorld] = {}
        self._entities: dict[UUID, list[tuple[int, SpatialEntity]]] = {}
        self._zones: dict[UUID, list[tuple[int, Zone]]] = {}
        self._seq = 0
        self._sims: dict[UUID, list[tuple[int, Simulation]]] = {}
        self._snapshots: dict[tuple[UUID, str], dict[str, Any]] = {}
        self._members: dict[UUID, dict[str, str]] = {}  # world -> user_sub -> editor|viewer
        self._changes: dict[UUID, list[tuple[int, WorldChange]]] = {}

    def _next(self) -> int:
        self._seq += 1
        return self._seq

    def create_world(self, world: World, owner_sub: str) -> StoredWorld:
        with self._lock:
            stored = StoredWorld(world, owner_sub, self._next())
            self._worlds[world.id] = stored
            self._entities[world.id] = []
            self._zones[world.id] = []
            return stored

    def get_world(self, world_id: UUID) -> StoredWorld | None:
        with self._lock:
            return self._worlds.get(world_id)

    def list_worlds(
        self,
        user_sub: str,
        *,
        status: str | None,
        after_seq: int,
        limit: int,
        owned_only: bool = False,
    ) -> list[StoredWorld]:
        with self._lock:
            rows = sorted(
                (
                    w
                    for w in self._worlds.values()
                    if (
                        w.owner_sub == user_sub
                        or (not owned_only and user_sub in self._members.get(w.world.id, {}))
                    )
                    and w.seq > after_seq
                    and (status is None or w.world.status == status)
                ),
                key=lambda w: w.seq,
            )
            return rows[:limit]

    def get_role(self, world_id: UUID, user_sub: str) -> str | None:
        with self._lock:
            return self._members.get(world_id, {}).get(user_sub)

    def set_member(self, world_id: UUID, user_sub: str, role: str) -> None:
        with self._lock:
            self._members.setdefault(world_id, {})[user_sub] = role

    def remove_member(self, world_id: UUID, user_sub: str) -> bool:
        with self._lock:
            return self._members.get(world_id, {}).pop(user_sub, None) is not None

    def list_members(self, world_id: UUID) -> list[tuple[str, str]]:
        with self._lock:
            return sorted(self._members.get(world_id, {}).items())

    def _replace_world(self, world: World) -> None:
        old = self._worlds[world.id]
        self._worlds[world.id] = StoredWorld(world, old.owner_sub, old.seq)

    def update_world(self, world: World) -> None:
        with self._lock:
            self._replace_world(world)

    def record_change(self, world_id: UUID, change: WorldChange) -> None:
        with self._lock:
            self._changes.setdefault(world_id, []).append((self._next(), change))

    def list_changes(
        self, world_id: UUID, *, before_seq: int | None, limit: int
    ) -> list[tuple[int, WorldChange]]:
        with self._lock:
            rows = sorted(self._changes.get(world_id, []), key=lambda r: r[0], reverse=True)
            if before_seq is not None:
                rows = [r for r in rows if r[0] < before_seq]
            return rows[:limit]

    def delete_world(self, world_id: UUID) -> None:
        with self._lock:
            self._worlds.pop(world_id, None)
            self._changes.pop(world_id, None)
            self._entities.pop(world_id, None)
            self._zones.pop(world_id, None)
            self._sims.pop(world_id, None)
            self._members.pop(world_id, None)
            for key in [k for k in self._snapshots if k[0] == world_id]:
                del self._snapshots[key]

    def commit_entity(self, entity: SpatialEntity, updated_world: World) -> None:
        with self._lock:
            self._entities[entity.world_id].append((self._next(), entity))
            self._replace_world(updated_world)

    def commit_entities(self, entities: list[SpatialEntity], updated_world: World) -> None:
        with self._lock:
            for entity in entities:
                self._entities[entity.world_id].append((self._next(), entity))
            self._replace_world(updated_world)

    def commit_zone(self, zone: Zone, updated_world: World) -> None:
        with self._lock:
            self._zones[zone.world_id].append((self._next(), zone))
            self._replace_world(updated_world)

    def list_entities(
        self, world_id: UUID, flt: EntityFilter, *, after_seq: int, limit: int
    ) -> list[tuple[int, SpatialEntity]]:
        needle = flt.name_contains.casefold() if flt.name_contains else None
        with self._lock:
            out: list[tuple[int, SpatialEntity]] = []
            for seq, e in self._entities.get(world_id, []):
                if seq <= after_seq:
                    continue
                if flt.entity_types and e.entity_type not in flt.entity_types:
                    continue
                if needle is not None and needle not in e.name.casefold():
                    continue
                if flt.min_confidence is not None and (
                    e.confidence is None or e.confidence < flt.min_confidence
                ):
                    continue
                if flt.source is not None and e.source != flt.source:
                    continue
                out.append((seq, e))
                if len(out) >= limit:
                    break
            return out

    def all_entities(self, world_id: UUID) -> list[SpatialEntity]:
        with self._lock:
            return [e for _, e in self._entities.get(world_id, [])]

    def list_zones(self, world_id: UUID, *, after_seq: int, limit: int) -> list[tuple[int, Zone]]:
        with self._lock:
            return [(s, z) for s, z in self._zones.get(world_id, []) if s > after_seq][:limit]

    def all_zones(self, world_id: UUID) -> list[Zone]:
        with self._lock:
            return [z for _, z in self._zones.get(world_id, [])]

    def save_simulation(self, simulation: Simulation, snapshot_payload: dict[str, Any]) -> None:
        with self._lock:
            key = (simulation.world_id, simulation.initial_conditions.snapshot_hash)
            self._snapshots.setdefault(key, copy.deepcopy(snapshot_payload))
            self._sims.setdefault(simulation.world_id, []).append((self._next(), simulation))

    def list_simulations(
        self, world_id: UUID, *, before_seq: int | None, limit: int
    ) -> list[tuple[int, Simulation]]:
        with self._lock:
            rows = sorted(self._sims.get(world_id, []), key=lambda r: r[0], reverse=True)
            if before_seq is not None:
                rows = [r for r in rows if r[0] < before_seq]
            return rows[:limit]

    def get_simulation(
        self, world_id: UUID, scenario_id: UUID
    ) -> tuple[Simulation, dict[str, Any]] | None:
        with self._lock:
            for _, sim in self._sims.get(world_id, []):
                if sim.scenario_id == scenario_id:
                    key = (world_id, sim.initial_conditions.snapshot_hash)
                    return sim, copy.deepcopy(self._snapshots[key])
            return None
