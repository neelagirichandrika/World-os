"""Application services. Orchestrate repository and spatial engine; hold no geometry code."""

import threading
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID, uuid4

from worldos_contracts import (
    AssetImportResult,
    BoundingBox,
    EntityCreate,
    FieldError,
    Member,
    MemberUpdate,
    QueryResult,
    Simulation,
    SimulationRequest,
    SpatialEntity,
    SpatialQuery,
    World,
    WorldCapabilities,
    WorldChange,
    WorldCreate,
    WorldUpdate,
    Zone,
    ZoneCreate,
)
from worldos_loader import InvalidAsset, LoaderLimits, WorkerFailure, extract_in_subprocess
from worldos_sim import run as run_simulation_engine
from worldos_spatial import (
    LimitExceeded,
    SpatialEngine,
    SpatialError,
    WorldSnapshot,
    validate_entity_geometry,
    validate_zone_geometry,
)

from worldos_api.auth import User
from worldos_api.config import Settings
from worldos_api.errors import ProblemError
from worldos_api.pagination import decode_cursor, encode_cursor
from worldos_api.ratelimit import SlidingWindowLimiter
from worldos_api.repository import EntityFilter, StoredWorld, WorldRepository

MAX_ENTITIES_PER_WORLD = 20_000
MAX_ZONES_PER_WORLD = 2_000
MAX_WORLDS_PER_USER = 100
MAX_MEMBERS_PER_WORLD = 50
Role = Literal["owner", "editor", "viewer"]
ChangeKind = Literal[
    "created", "entity_added", "zone_added", "assets_imported", "renamed", "simulated"
]
_RANK: dict[str, int] = {"viewer": 1, "editor": 2, "owner": 3}
_DEMO_READ_ONLY = "the public demo is read-only; sign in to create or change worlds"
_CONTAINMENT_TOLERANCE = 1e-6


def derive_capabilities(
    previous: WorldCapabilities, entities: list[SpatialEntity]
) -> WorldCapabilities:
    """Capabilities follow the stored data, never client input (docs/ARCHITECTURE.md section 4)."""
    with_geometry = [e for e in entities if e.bounding_box is not None or e.footprint is not None]
    obstacles = [e for e in entities if e.is_obstacle]
    obstacles_with_geometry = [e for e in obstacles if e in with_geometry]
    collision = bool(obstacles) and len(obstacles_with_geometry) / len(obstacles) > 0.5
    typed = sum(1 for e in entities if e.entity_type != "unknown")
    share = typed / len(entities) if entities else 0.0
    semantics = "none" if typed == 0 else ("full" if share >= 0.8 else "partial")
    return previous.model_copy(
        update={
            "entities": bool(with_geometry),
            "collision": collision,
            "semantics": semantics,
        }
    )


class WorldService:
    def __init__(self, repo: WorldRepository, settings: Settings) -> None:
        self.repo = repo
        self.settings = settings
        self._engines: dict[UUID, tuple[int, SpatialEngine]] = {}
        self._engine_lock = threading.Lock()
        # Set by create_app after seeding when WORLDOS_PUBLIC_DEMO is on; None otherwise.
        self.demo_world_id: UUID | None = None
        self._demo_limiter = SlidingWindowLimiter(settings.public_demo_rate_per_minute)

    # ------------------------------------------------------------------ access
    def role_of(self, stored: StoredWorld, user: User) -> Role | None:
        if user.anonymous:
            # The public-demo visitor: viewer on the demo world, nothing anywhere else. The role
            # is implied, never stored, so it cannot be listed, changed or removed.
            return "viewer" if stored.world.id == self.demo_world_id else None
        if stored.owner_sub == user.sub:
            return "owner"
        role = self.repo.get_role(stored.world.id, user.sub)
        if role == "editor":
            return "editor"
        if role == "viewer":
            return "viewer"
        return None

    def _visible(self, world_id: UUID, user: User, need: Role = "viewer") -> StoredWorld:
        """Worlds the user has no role on look exactly like missing worlds (404). A member whose
        role is too low gets 403, because the world's existence is already known to them."""
        stored = self.repo.get_world(world_id)
        role = self.role_of(stored, user) if stored is not None else None
        if stored is None or role is None:
            raise ProblemError(404, "not_found", "world not found")
        if _RANK[role] < _RANK[need]:
            if user.anonymous:
                raise ProblemError(403, "forbidden", _DEMO_READ_ONLY)
            raise ProblemError(403, "forbidden", f"this needs the {need} role; you are {role}")
        return stored

    def _require_registered(self, user: User) -> None:
        """Refuse operations that are not tied to one world's role check (creating a world,
        changing members) for the public-demo visitor."""
        if user.anonymous:
            raise ProblemError(403, "forbidden", _DEMO_READ_ONLY)

    def _demo_budget(self, user: User) -> None:
        """One shared rate limit for all anonymous queries and simulations."""
        if not user.anonymous:
            return
        retry = self._demo_limiter.check("public-demo")
        if retry is not None:
            raise ProblemError(
                429,
                "rate_limited",
                "the public demo is busy; try again shortly",
                headers={"Retry-After": str(retry)},
            )

    # ------------------------------------------------------------------ history
    def _log(
        self,
        world_id: UUID,
        version: int,
        change: ChangeKind,
        user: User,
        detail: str | None,
    ) -> None:
        """Written right after the change it describes (not in the same transaction)."""
        self.repo.record_change(
            world_id,
            WorldChange(
                world_version=version,
                change=change,
                detail=detail[:300] if detail else None,
                user_sub=user.sub,
                at=datetime.now(UTC),
            ),
        )

    def list_changes(
        self, world_id: UUID, user: User, *, limit: int, cursor: str | None
    ) -> tuple[list[WorldChange], str | None]:
        self._visible(world_id, user)
        before = decode_cursor(cursor) if cursor else None
        rows = self.repo.list_changes(world_id, before_seq=before, limit=limit + 1)
        page, more = rows[:limit], len(rows) > limit
        return [c for _, c in page], (encode_cursor(page[-1][0]) if more and page else None)

    # ------------------------------------------------------------------ members
    def list_members(self, world_id: UUID, user: User) -> list[Member]:
        stored = self._visible(world_id, user)
        rows = self.repo.list_members(world_id)
        # model_validate checks each stored role against the contract's Literal.
        return [Member(user_sub=stored.owner_sub, role="owner")] + [
            Member.model_validate({"user_sub": sub, "role": role}) for sub, role in rows
        ]

    def set_member(self, world_id: UUID, sub: str, body: MemberUpdate, user: User) -> Member:
        self._visible(world_id, user)  # 404 for worlds the visitor cannot see
        self._require_registered(user)
        stored = self._visible(world_id, user, need="owner")
        if sub == stored.owner_sub:
            raise ProblemError(409, "conflict", "the owner's role cannot be changed")
        if (
            self.repo.get_role(world_id, sub) is None
            and len(self.repo.list_members(world_id)) >= MAX_MEMBERS_PER_WORLD
        ):
            raise ProblemError(
                422, "limit_exceeded", f"at most {MAX_MEMBERS_PER_WORLD} members per world"
            )
        self.repo.set_member(world_id, sub, body.role)
        return Member(user_sub=sub, role=body.role)

    def remove_member(self, world_id: UUID, sub: str, user: User) -> None:
        stored = self._visible(world_id, user)
        self._require_registered(user)
        if sub == stored.owner_sub:
            raise ProblemError(409, "conflict", "the owner cannot be removed")
        # Members may leave on their own; removing someone else needs the owner role.
        if sub != user.sub:
            self._visible(world_id, user, need="owner")
        if not self.repo.remove_member(world_id, sub):
            raise ProblemError(404, "not_found", "member not found")

    # ------------------------------------------------------------------ worlds
    def create_world(self, body: WorldCreate, user: User) -> World:
        self._require_registered(user)
        existing = self.repo.list_worlds(
            user.sub, status=None, after_seq=0, limit=MAX_WORLDS_PER_USER + 1, owned_only=True
        )
        if len(existing) >= MAX_WORLDS_PER_USER:
            raise ProblemError(
                422, "limit_exceeded", f"at most {MAX_WORLDS_PER_USER} worlds per user"
            )
        world = World(
            id=uuid4(),
            name=body.name,
            status="created",
            version=1,
            coordinate_system=body.coordinate_system,
            # Coordinates of an API-authored world are meters in its own frame.
            capabilities=WorldCapabilities(metric_scale=True),
            metadata=body.metadata,
            created_at=datetime.now(UTC),
        )
        self.repo.create_world(world, user.sub)
        self._log(world.id, world.version, "created", user, None)
        return world

    def get_world(self, world_id: UUID, user: User) -> World:
        return self._visible(world_id, user).world

    def rename_world(self, world_id: UUID, body: WorldUpdate, user: User) -> World:
        world = self._visible(world_id, user, need="owner").world
        updated = world.model_copy(update={"name": body.name})
        self.repo.update_world(updated)
        self._log(world_id, updated.version, "renamed", user, f"{world.name} -> {body.name}")
        return updated

    def delete_world(self, world_id: UUID, user: User) -> None:
        self._visible(world_id, user, need="owner")
        self.repo.delete_world(world_id)
        with self._engine_lock:
            self._engines.pop(world_id, None)

    def list_worlds(
        self, user: User, *, status: str | None, limit: int, cursor: str | None
    ) -> tuple[list[World], str | None]:
        if user.anonymous:
            # Exactly the demo world (one page), never anything from the repository's users.
            demo = self.repo.get_world(self.demo_world_id) if self.demo_world_id else None
            if cursor is not None or demo is None:
                return [], None
            if status is not None and demo.world.status != status:
                return [], None
            return [demo.world], None
        rows = self.repo.list_worlds(
            user.sub, status=status, after_seq=decode_cursor(cursor), limit=limit + 1
        )
        page, more = rows[:limit], len(rows) > limit
        return [r.world for r in page], (encode_cursor(page[-1].seq) if more and page else None)

    # ------------------------------------------------------------------ entities and zones
    def _require_writable(self, world: World) -> None:
        if world.status == "processing":
            raise ProblemError(409, "world_not_ready", "world is still processing")

    def create_entity(self, world_id: UUID, body: EntityCreate, user: User) -> SpatialEntity:
        stored = self._visible(world_id, user, need="editor")
        world = stored.world
        self._require_writable(world)
        box = body.bounding_box
        if box is not None and not all(
            lo - _CONTAINMENT_TOLERANCE <= p <= hi + _CONTAINMENT_TOLERANCE
            for p, lo, hi in zip(body.position, box.min, box.max, strict=True)
        ):
            raise ProblemError(
                422,
                "validation_failed",
                "position must lie inside bounding_box",
                errors=[
                    FieldError(
                        field="position",
                        message="position must lie inside bounding_box",
                        code="value_error",
                    )
                ],
            )
        entity = SpatialEntity(
            id=uuid4(),
            world_id=world_id,
            name=body.name,
            entity_type=body.entity_type,
            position=body.position,
            rotation=body.rotation,
            bounding_box=body.bounding_box,
            footprint=body.footprint,
            confidence=1.0,
            source="user",
            is_obstacle=body.is_obstacle,
            metadata=body.metadata,
        )
        validate_entity_geometry(entity)  # raises SpatialError subclasses -> 422
        entities = self.repo.all_entities(world_id)
        if len(entities) >= MAX_ENTITIES_PER_WORLD:
            raise LimitExceeded(f"a world can hold at most {MAX_ENTITIES_PER_WORLD} entities")
        updated = world.model_copy(
            update={
                "version": world.version + 1,
                "status": "ready" if world.status == "created" else world.status,
                "capabilities": derive_capabilities(world.capabilities, [*entities, entity]),
            }
        )
        self.repo.commit_entity(entity, updated)
        self._log(world_id, updated.version, "entity_added", user, entity.name)
        return entity

    def list_entities(
        self,
        world_id: UUID,
        user: User,
        flt: EntityFilter,
        *,
        limit: int,
        cursor: str | None,
    ) -> tuple[list[SpatialEntity], str | None]:
        self._visible(world_id, user)
        rows = self.repo.list_entities(
            world_id, flt, after_seq=decode_cursor(cursor), limit=limit + 1
        )
        page, more = rows[:limit], len(rows) > limit
        return [e for _, e in page], (encode_cursor(page[-1][0]) if more and page else None)

    def create_zone(self, world_id: UUID, body: ZoneCreate, user: User) -> Zone:
        stored = self._visible(world_id, user, need="editor")
        world = stored.world
        self._require_writable(world)
        zone = Zone(
            id=uuid4(),
            world_id=world_id,
            name=body.name,
            kind=body.kind,
            footprint=body.footprint,
            y_min=body.y_min,
            y_max=body.y_max,
            source="user",
            metadata=body.metadata,
        )
        validate_zone_geometry(zone)
        if len(self.repo.all_zones(world_id)) >= MAX_ZONES_PER_WORLD:
            raise LimitExceeded(f"a world can hold at most {MAX_ZONES_PER_WORLD} zones")
        self.repo.commit_zone(zone, world.model_copy(update={"version": world.version + 1}))
        self._log(world_id, world.version + 1, "zone_added", user, zone.name)
        return zone

    def import_glb(
        self,
        world_id: UUID,
        data: bytes,
        user: User,
        kind: Literal["glb", "gltf"] = "glb",
    ) -> AssetImportResult:
        """Add one entity per mesh node of an uploaded GLB or self-contained .gltf.

        The file is parsed only in the loader's child process. Names and types from the file are
        untrusted data: they are stored, never interpreted. Entities get source `gltf_node`; a type
        guessed from a name has confidence 0.6, an unknown type has no confidence.
        """
        stored = self._visible(world_id, user, need="editor")
        world = stored.world
        self._require_writable(world)
        try:
            extraction = extract_in_subprocess(
                data,
                LoaderLimits(
                    max_bytes=self.settings.max_glb_bytes,
                    max_gltf_bytes=self.settings.max_gltf_bytes,
                ),
                kind=kind,
            )
        except InvalidAsset as exc:
            raise ProblemError(422, "invalid_asset", str(exc)) from exc
        except WorkerFailure as exc:
            raise ProblemError(422, "invalid_asset", str(exc)) from exc

        existing = self.repo.all_entities(world_id)
        room = MAX_ENTITIES_PER_WORLD - len(existing)
        warnings = list(extraction.warnings)
        created: list[SpatialEntity] = []
        skipped = extraction.skipped
        for node in extraction.nodes:
            if len(created) >= room:
                skipped += 1
                continue
            box = (
                BoundingBox(min=node.box_min, max=node.box_max)
                if node.box_min is not None and node.box_max is not None
                else None
            )
            entity = SpatialEntity(
                id=uuid4(),
                world_id=world_id,
                name=node.name,
                entity_type=node.entity_type,
                position=node.position,
                bounding_box=box,
                confidence=0.6 if node.type_guessed else None,
                source="gltf_node",
                is_obstacle=node.is_obstacle,
                source_node=node.node_path,
            )
            try:
                validate_entity_geometry(entity)
            except SpatialError:
                skipped += 1
                warnings.append(f"'{node.name}' has invalid geometry and was skipped")
                continue
            created.append(entity)
        if len(created) < len(extraction.nodes):
            warnings.append(f"{len(extraction.nodes) - len(created)} node(s) were not imported")

        updated = world.model_copy(
            update={
                "version": world.version + 1,
                "status": "ready" if world.status == "created" and created else world.status,
                "capabilities": derive_capabilities(world.capabilities, [*existing, *created]),
            }
        )
        self.repo.commit_entities(created, updated)
        self._log(
            world_id,
            updated.version,
            "assets_imported",
            user,
            f"{len(created)} object(s) from {kind.upper()}",
        )
        return AssetImportResult(
            entities_created=len(created),
            entities_without_geometry=sum(1 for e in created if e.bounding_box is None),
            skipped=skipped,
            warnings=warnings[:50],
            world=updated,
        )

    def list_zones(
        self, world_id: UUID, user: User, *, limit: int, cursor: str | None
    ) -> tuple[list[Zone], str | None]:
        self._visible(world_id, user)
        rows = self.repo.list_zones(world_id, after_seq=decode_cursor(cursor), limit=limit + 1)
        page, more = rows[:limit], len(rows) > limit
        return [z for _, z in page], (encode_cursor(page[-1][0]) if more and page else None)

    # ------------------------------------------------------------------ queries
    def _snapshot(self, world: World) -> WorldSnapshot:
        return WorldSnapshot.build(
            world_id=world.id,
            world_version=world.version,
            entities=self.repo.all_entities(world.id),
            zones=self.repo.all_zones(world.id),
            coordinate_system=world.coordinate_system,
        )

    # ------------------------------------------------------------------ simulations
    def run_simulation(self, world_id: UUID, request: SimulationRequest, user: User) -> Simulation:
        """Run a what-if scenario on a snapshot of the world. The world itself is not changed."""
        # Visitors may run a scenario on the demo world as viewers; the result is returned and
        # never stored (no simulation record, no snapshot, no history entry).
        world = self._visible(world_id, user, need="viewer" if user.anonymous else "editor").world
        self._demo_budget(user)
        if world.status == "processing":
            raise ProblemError(409, "world_not_ready", "world is still processing")
        if not world.capabilities.metric_scale or not world.capabilities.collision:
            raise ProblemError(
                409,
                "capability_missing",
                "simulations need metric coordinates and obstacle geometry "
                "(capabilities.collision is false for this world)",
            )
        snapshot = self._snapshot(world)
        simulation = run_simulation_engine(
            snapshot, request, scenario_id=uuid4(), created_at=datetime.now(UTC)
        )
        if user.anonymous:
            return simulation
        self.repo.save_simulation(simulation, snapshot.canonical_payload())
        self._log(world.id, world.version, "simulated", user, str(simulation.scenario_id))
        return simulation

    def list_simulations(
        self, world_id: UUID, user: User, *, limit: int, cursor: str | None
    ) -> tuple[list[Simulation], str | None]:
        self._visible(world_id, user)
        before = decode_cursor(cursor) if cursor else None
        rows = self.repo.list_simulations(world_id, before_seq=before, limit=limit + 1)
        page, more = rows[:limit], len(rows) > limit
        return [s for _, s in page], (encode_cursor(page[-1][0]) if more and page else None)

    def get_simulation(self, world_id: UUID, scenario_id: UUID, user: User) -> Simulation:
        self._visible(world_id, user)
        found = self.repo.get_simulation(world_id, scenario_id)
        if found is None:
            raise ProblemError(404, "not_found", "simulation not found")
        return found[0]

    def _engine(self, world: World) -> SpatialEngine:
        with self._engine_lock:
            cached = self._engines.get(world.id)
            if cached is not None and cached[0] == world.version:
                return cached[1]
        engine = SpatialEngine(self._snapshot(world))
        with self._engine_lock:
            self._engines[world.id] = (world.version, engine)
        return engine

    def run_query(self, world_id: UUID, query: SpatialQuery, user: User) -> QueryResult:
        """The single execution path for spatial queries (structured now, AI-produced later)."""
        world = self._visible(world_id, user).world
        self._demo_budget(user)
        if world.status == "processing":
            raise ProblemError(409, "world_not_ready", "world is still processing")
        if not world.capabilities.metric_scale:
            raise ProblemError(
                409,
                "capability_missing",
                "this world has no calibrated metric coordinates, "
                "so spatial queries are unavailable",
            )
        if query.query_type in ("route", "obstacles_on_route") and not world.capabilities.collision:
            raise ProblemError(
                409,
                "capability_missing",
                "routing needs obstacle geometry (capabilities.collision is false for this world)",
            )
        return self._engine(world).execute(query)
