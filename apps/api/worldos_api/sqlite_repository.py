"""SQLite implementation of WorldRepository (SQLAlchemy Core, bound parameters only).

Objects are stored as validated JSON documents next to the few columns used to look them up.
Everything read back goes through `model_validate`, so a damaged row fails loudly instead of
producing a half-valid object. There is no spatial logic here: filtering by geometry stays in the
spatial engine. See docs/decisions/0001-in-memory-repository.md for why SQLite and not PostGIS.
"""

import json
import threading
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Column,
    Engine,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    delete,
    event,
    insert,
    or_,
    select,
    update,
)
from sqlalchemy.pool import StaticPool
from worldos_contracts import Simulation, SpatialEntity, World, WorldChange, Zone

from worldos_api.repository import EntityFilter, StoredWorld

_meta = MetaData()
_worlds = Table(
    "worlds",
    _meta,
    Column("seq", Integer, primary_key=True, autoincrement=True),
    Column("id", String(36), unique=True, nullable=False),
    Column("owner_sub", String(200), nullable=False, index=True),
    Column("data", Text, nullable=False),
)
_entities = Table(
    "entities",
    _meta,
    Column("seq", Integer, primary_key=True, autoincrement=True),
    Column("world_id", String(36), nullable=False, index=True),
    Column("id", String(36), nullable=False),
    Column("data", Text, nullable=False),
)
_zones = Table(
    "zones",
    _meta,
    Column("seq", Integer, primary_key=True, autoincrement=True),
    Column("world_id", String(36), nullable=False, index=True),
    Column("data", Text, nullable=False),
)
_simulations = Table(
    "simulations",
    _meta,
    Column("seq", Integer, primary_key=True, autoincrement=True),
    Column("world_id", String(36), nullable=False, index=True),
    Column("scenario_id", String(36), nullable=False, index=True),
    Column("data", Text, nullable=False),
)
_snapshots = Table(
    "snapshots",
    _meta,
    Column("world_id", String(36), primary_key=True),
    Column("hash", String(64), primary_key=True),
    Column("payload", Text, nullable=False),
)


_changes = Table(
    "changes",
    _meta,
    Column("seq", Integer, primary_key=True, autoincrement=True),
    Column("world_id", String(36), nullable=False, index=True),
    Column("data", Text, nullable=False),
)
_members = Table(
    "members",
    _meta,
    Column("world_id", String(36), primary_key=True),
    Column("user_sub", String(128), primary_key=True, index=True),
    Column("role", String(16), nullable=False),
)


def _dump(model: Any) -> str:
    return str(model.model_dump_json())


class SqliteRepository:
    """`path` is a file path, or ":memory:" for a private in-process database (tests)."""

    def __init__(self, path: str) -> None:
        self._lock = threading.RLock()
        if path == ":memory:":
            self._engine: Engine = create_engine(
                "sqlite://",
                connect_args={"check_same_thread": False},
                poolclass=StaticPool,
            )
        else:
            Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
            self._engine = create_engine(
                "sqlite:///" + str(Path(path).expanduser().resolve()).replace("\\", "/"),
                connect_args={"check_same_thread": False},
            )

        @event.listens_for(self._engine, "connect")
        def _pragmas(dbapi_conn: Any, _record: Any) -> None:
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()

        _meta.create_all(self._engine)

    def close(self) -> None:
        self._engine.dispose()

    # ------------------------------------------------------------------ worlds
    @staticmethod
    def _stored(row: Any) -> StoredWorld:
        return StoredWorld(World.model_validate_json(row.data), row.owner_sub, row.seq)

    def create_world(self, world: World, owner_sub: str) -> StoredWorld:
        with self._lock, self._engine.begin() as conn:
            res = conn.execute(
                insert(_worlds).values(id=str(world.id), owner_sub=owner_sub, data=_dump(world))
            )
            key = res.inserted_primary_key
            if key is None:
                raise RuntimeError("insert returned no key")
            seq = key[0]
        return StoredWorld(world, owner_sub, int(seq))

    def get_world(self, world_id: UUID) -> StoredWorld | None:
        with self._lock, self._engine.connect() as conn:
            row = conn.execute(select(_worlds).where(_worlds.c.id == str(world_id))).first()
        return self._stored(row) if row else None

    def list_worlds(
        self,
        user_sub: str,
        *,
        status: str | None,
        after_seq: int,
        limit: int,
        owned_only: bool = False,
    ) -> list[StoredWorld]:
        visible = _worlds.c.owner_sub == user_sub
        if not owned_only:
            shared = select(_members.c.world_id).where(_members.c.user_sub == user_sub)
            visible = or_(visible, _worlds.c.id.in_(shared))
        stmt = select(_worlds).where(visible, _worlds.c.seq > after_seq).order_by(_worlds.c.seq)
        out: list[StoredWorld] = []
        with self._lock, self._engine.connect() as conn:
            for row in conn.execute(stmt):
                stored = self._stored(row)
                if status is None or stored.world.status == status:
                    out.append(stored)
                    if len(out) >= limit:
                        break
        return out

    # ------------------------------------------------------------------ history
    def record_change(self, world_id: UUID, change: WorldChange) -> None:
        with self._lock, self._engine.begin() as conn:
            conn.execute(insert(_changes).values(world_id=str(world_id), data=_dump(change)))

    def list_changes(
        self, world_id: UUID, *, before_seq: int | None, limit: int
    ) -> list[tuple[int, WorldChange]]:
        stmt = select(_changes).where(_changes.c.world_id == str(world_id))
        if before_seq is not None:
            stmt = stmt.where(_changes.c.seq < before_seq)
        stmt = stmt.order_by(_changes.c.seq.desc()).limit(limit)
        with self._lock, self._engine.connect() as conn:
            return [
                (int(r.seq), WorldChange.model_validate_json(r.data)) for r in conn.execute(stmt)
            ]

    # ------------------------------------------------------------------ members
    def get_role(self, world_id: UUID, user_sub: str) -> str | None:
        with self._lock, self._engine.connect() as conn:
            row = conn.execute(
                select(_members.c.role).where(
                    _members.c.world_id == str(world_id), _members.c.user_sub == user_sub
                )
            ).first()
        return str(row.role) if row else None

    def set_member(self, world_id: UUID, user_sub: str, role: str) -> None:
        wid = str(world_id)
        with self._lock, self._engine.begin() as conn:
            conn.execute(
                delete(_members).where(_members.c.world_id == wid, _members.c.user_sub == user_sub)
            )
            conn.execute(insert(_members).values(world_id=wid, user_sub=user_sub, role=role))

    def remove_member(self, world_id: UUID, user_sub: str) -> bool:
        with self._lock, self._engine.begin() as conn:
            res = conn.execute(
                delete(_members).where(
                    _members.c.world_id == str(world_id), _members.c.user_sub == user_sub
                )
            )
        return bool(res.rowcount)

    def list_members(self, world_id: UUID) -> list[tuple[str, str]]:
        stmt = (
            select(_members.c.user_sub, _members.c.role)
            .where(_members.c.world_id == str(world_id))
            .order_by(_members.c.user_sub)
        )
        with self._lock, self._engine.connect() as conn:
            return [(str(r.user_sub), str(r.role)) for r in conn.execute(stmt)]

    def update_world(self, world: World) -> None:
        with self._lock, self._engine.begin() as conn:
            conn.execute(
                update(_worlds).where(_worlds.c.id == str(world.id)).values(data=_dump(world))
            )

    def delete_world(self, world_id: UUID) -> None:
        wid = str(world_id)
        with self._lock, self._engine.begin() as conn:
            for table in (_entities, _zones, _simulations, _snapshots, _members, _changes):
                conn.execute(delete(table).where(table.c.world_id == wid))
            conn.execute(delete(_worlds).where(_worlds.c.id == wid))

    # ------------------------------------------------------------------ entities and zones
    def commit_entity(self, entity: SpatialEntity, updated_world: World) -> None:
        with self._lock, self._engine.begin() as conn:
            conn.execute(
                insert(_entities).values(
                    world_id=str(entity.world_id), id=str(entity.id), data=_dump(entity)
                )
            )
            conn.execute(
                update(_worlds)
                .where(_worlds.c.id == str(updated_world.id))
                .values(data=_dump(updated_world))
            )

    def commit_entities(self, entities: list[SpatialEntity], updated_world: World) -> None:
        with self._lock, self._engine.begin() as conn:
            if entities:
                conn.execute(
                    insert(_entities),
                    [
                        {"world_id": str(e.world_id), "id": str(e.id), "data": _dump(e)}
                        for e in entities
                    ],
                )
            conn.execute(
                update(_worlds)
                .where(_worlds.c.id == str(updated_world.id))
                .values(data=_dump(updated_world))
            )

    def commit_zone(self, zone: Zone, updated_world: World) -> None:
        with self._lock, self._engine.begin() as conn:
            conn.execute(insert(_zones).values(world_id=str(zone.world_id), data=_dump(zone)))
            conn.execute(
                update(_worlds)
                .where(_worlds.c.id == str(updated_world.id))
                .values(data=_dump(updated_world))
            )

    def list_entities(
        self, world_id: UUID, flt: EntityFilter, *, after_seq: int, limit: int
    ) -> list[tuple[int, SpatialEntity]]:
        needle = flt.name_contains.casefold() if flt.name_contains else None
        stmt = (
            select(_entities)
            .where(_entities.c.world_id == str(world_id), _entities.c.seq > after_seq)
            .order_by(_entities.c.seq)
        )
        out: list[tuple[int, SpatialEntity]] = []
        with self._lock, self._engine.connect() as conn:
            for row in conn.execute(stmt):
                e = SpatialEntity.model_validate_json(row.data)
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
                out.append((int(row.seq), e))
                if len(out) >= limit:
                    break
        return out

    def all_entities(self, world_id: UUID) -> list[SpatialEntity]:
        stmt = (
            select(_entities.c.data)
            .where(_entities.c.world_id == str(world_id))
            .order_by(_entities.c.seq)
        )
        with self._lock, self._engine.connect() as conn:
            return [SpatialEntity.model_validate_json(r.data) for r in conn.execute(stmt)]

    def list_zones(self, world_id: UUID, *, after_seq: int, limit: int) -> list[tuple[int, Zone]]:
        stmt = (
            select(_zones)
            .where(_zones.c.world_id == str(world_id), _zones.c.seq > after_seq)
            .order_by(_zones.c.seq)
            .limit(limit)
        )
        with self._lock, self._engine.connect() as conn:
            return [(int(r.seq), Zone.model_validate_json(r.data)) for r in conn.execute(stmt)]

    def all_zones(self, world_id: UUID) -> list[Zone]:
        stmt = (
            select(_zones.c.data).where(_zones.c.world_id == str(world_id)).order_by(_zones.c.seq)
        )
        with self._lock, self._engine.connect() as conn:
            return [Zone.model_validate_json(r.data) for r in conn.execute(stmt)]

    # ------------------------------------------------------------------ simulations
    def save_simulation(self, simulation: Simulation, snapshot_payload: dict[str, Any]) -> None:
        wid = str(simulation.world_id)
        digest = simulation.initial_conditions.snapshot_hash
        payload = json.dumps(snapshot_payload, sort_keys=True, separators=(",", ":"))
        with self._lock, self._engine.begin() as conn:
            exists = conn.execute(
                select(_snapshots.c.hash).where(
                    _snapshots.c.world_id == wid, _snapshots.c.hash == digest
                )
            ).first()
            if exists is None:
                conn.execute(insert(_snapshots).values(world_id=wid, hash=digest, payload=payload))
            conn.execute(
                insert(_simulations).values(
                    world_id=wid, scenario_id=str(simulation.scenario_id), data=_dump(simulation)
                )
            )

    def list_simulations(
        self, world_id: UUID, *, before_seq: int | None, limit: int
    ) -> list[tuple[int, Simulation]]:
        stmt = select(_simulations).where(_simulations.c.world_id == str(world_id))
        if before_seq is not None:
            stmt = stmt.where(_simulations.c.seq < before_seq)
        stmt = stmt.order_by(_simulations.c.seq.desc()).limit(limit)
        with self._lock, self._engine.connect() as conn:
            return [
                (int(r.seq), Simulation.model_validate_json(r.data)) for r in conn.execute(stmt)
            ]

    def get_simulation(
        self, world_id: UUID, scenario_id: UUID
    ) -> tuple[Simulation, dict[str, Any]] | None:
        with self._lock, self._engine.connect() as conn:
            row = conn.execute(
                select(_simulations).where(
                    _simulations.c.world_id == str(world_id),
                    _simulations.c.scenario_id == str(scenario_id),
                )
            ).first()
            if row is None:
                return None
            sim = Simulation.model_validate_json(row.data)
            snap = conn.execute(
                select(_snapshots.c.payload).where(
                    _snapshots.c.world_id == str(world_id),
                    _snapshots.c.hash == sim.initial_conditions.snapshot_hash,
                )
            ).first()
        if snap is None:
            return None
        payload: dict[str, Any] = json.loads(snap.payload)
        return sim, payload
