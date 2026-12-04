"""SpatialEngine: reference resolution, validation and execution of SpatialQuery.

Pure computation over a WorldSnapshot. No database, network, clock or randomness.
Result order is always (distance, name, id) or (name, id), so identical input gives identical
output.
"""

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from worldos_contracts import (
    Candidate,
    Exclusion,
    Marker,
    QueryGeometry,
    QueryMethod,
    QueryResult,
    Ref,
    ResultItem,
    SpatialEntity,
    SpatialQuery,
    Zone,
)
from worldos_contracts.query import QueryFilters
from worldos_contracts.simulation import Modification

from . import __version__
from .errors import (
    AmbiguousReference,
    InvalidQuery,
    MissingGeometry,
    ReferenceNotFound,
    UnsupportedQueryType,
    WorldMismatch,
)
from .geometry import entity_footprint
from .operations import (
    Measure,
    Placed,
    ZoneMode,
    distance_between,
    intersection_between,
    place_entity,
    place_zone,
    validate_radius,
    zone_contains,
)
from .routing import (
    DEFAULT_GRID_CELL_M,
    NavGrid,
    PlannedRoute,
    build_grid,
    direct_line,
    distance_along,
    plan_route,
)
from .snapshot import WorldSnapshot

_ENTITY_KINDS = ("entity_id", "entity_name", "entity_type")
_ZONE_KINDS = ("zone_id", "zone_name")


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


@dataclass(frozen=True)
class Match:
    entity: SpatialEntity
    distance_m: float | None  # None when the operation has no distance (zone, intersection)


@dataclass(frozen=True)
class SearchResult:
    matches: tuple[Match, ...]
    excluded: tuple[Exclusion, ...]
    warnings: tuple[str, ...]
    total_matched: int  # before truncation to max_results


@dataclass(frozen=True)
class ResolvedQuery:
    """A SpatialQuery whose references are all resolved. Produced by validate_spatial_query."""

    query: SpatialQuery
    targets: tuple[SpatialEntity, ...]  # candidate set (all entities when target_entity is None)
    anchor: Placed | None  # the `of` object of the constraint, entity or zone
    zone: Placed | None  # the zone of an inside_zone constraint
    subject: Placed | None  # the single target of a `distance` query
    excluded_ids: frozenset[UUID]
    origin: Placed | None = None  # route_between.origin
    destination: Placed | None = None  # route_between.destination
    avoid: tuple[Placed, ...] = ()  # route_between.avoid zones, treated as blocked


@dataclass(frozen=True)
class RouteOutcome:
    """Result of SpatialEngine.route. `route` is None when no path exists."""

    route: PlannedRoute | None
    warnings: tuple[str, ...]


def _candidate(e: SpatialEntity | Zone) -> Candidate:
    return Candidate(
        id=e.id,
        name=e.name,
        entity_type=e.entity_type if isinstance(e, SpatialEntity) else "zone",
    )


class SpatialEngine:
    def __init__(
        self,
        snapshot: WorldSnapshot,
        *,
        blocked_zone_ids: frozenset[UUID] = frozenset(),
        disabled_exit_ids: frozenset[UUID] = frozenset(),
        grid_cell_m: float = DEFAULT_GRID_CELL_M,
    ) -> None:
        """`blocked_zone_ids` and `disabled_exit_ids` come from simulation modifications
        (see with_modifications); a plain world has neither."""
        self.snapshot = snapshot
        self.blocked_zone_ids = blocked_zone_ids
        self.disabled_exit_ids = disabled_exit_ids
        self.grid_cell_m = grid_cell_m
        self._grids: dict[float, NavGrid] = {}
        self._entities: dict[UUID, Placed] = {
            e.id: place_entity(e, snapshot.entity_footprints[e.id]) for e in snapshot.entities
        }
        self._zones: dict[UUID, Placed] = {
            z.id: place_zone(z, snapshot.zone_footprints[z.id]) for z in snapshot.zones
        }

    # ------------------------------------------------------------------ resolution
    def resolve_entities(self, ref: Ref) -> list[SpatialEntity]:
        """All entities matching the reference, in canonical order. May be empty."""
        if ref.kind not in _ENTITY_KINDS:
            raise InvalidQuery(f"{ref.kind!r} is a zone reference where an entity is required")
        ents = self.snapshot.entities
        if ref.kind == "entity_id":
            try:
                wanted = UUID(ref.value)
            except ValueError as exc:
                raise InvalidQuery(f"{ref.value!r} is not a valid entity id") from exc
            return [e for e in ents if e.id == wanted]
        if ref.kind == "entity_type":
            return [e for e in ents if e.entity_type == _norm(ref.value)]
        wanted_name = _norm(ref.value)
        exact = [e for e in ents if _norm(e.name) == wanted_name]
        if exact:
            return exact
        return [e for e in ents if _norm(e.name).startswith(wanted_name)]

    def resolve_zones(self, ref: Ref) -> list[Zone]:
        if ref.kind not in _ZONE_KINDS:
            raise InvalidQuery(f"{ref.kind!r} is an entity reference where a zone is required")
        zones = self.snapshot.zones
        if ref.kind == "zone_id":
            try:
                wanted = UUID(ref.value)
            except ValueError as exc:
                raise InvalidQuery(f"{ref.value!r} is not a valid zone id") from exc
            return [z for z in zones if z.id == wanted]
        wanted_name = _norm(ref.value)
        exact = [z for z in zones if _norm(z.name) == wanted_name]
        if exact:
            return exact
        return [z for z in zones if _norm(z.name).startswith(wanted_name)]

    def _one_entity(self, ref: Ref) -> Placed:
        found = self.resolve_entities(ref)
        if not found:
            raise ReferenceNotFound("entity", ref.value)
        if len(found) > 1:
            raise AmbiguousReference("entity", ref.value, [_candidate(e) for e in found])
        return self._entities[found[0].id]

    def _one_zone(self, ref: Ref) -> Placed:
        found = self.resolve_zones(ref)
        if not found:
            raise ReferenceNotFound("zone", ref.value)
        if len(found) > 1:
            raise AmbiguousReference("zone", ref.value, [_candidate(z) for z in found])
        return self._zones[found[0].id]

    def _one_object(self, ref: Ref) -> Placed:
        return self._one_zone(ref) if ref.kind in _ZONE_KINDS else self._one_entity(ref)

    def placed(self, obj: SpatialEntity | Zone) -> Placed:
        """Placed form of an object, using cached geometry when it belongs to the snapshot.

        Objects not stored in the snapshot (hypothetical probes) are allowed but must belong to
        the same world.
        """
        if obj.world_id != self.snapshot.world_id:
            raise WorldMismatch(
                f"{obj.name!r} belongs to world {obj.world_id}, not {self.snapshot.world_id}"
            )
        if isinstance(obj, SpatialEntity):
            return self._entities.get(obj.id) or place_entity(obj, entity_footprint(obj))
        return self._zones.get(obj.id) or place_zone(obj)

    # ------------------------------------------------------------------ validation
    def validate(self, query: SpatialQuery) -> ResolvedQuery:
        """Resolve every reference. Raises instead of guessing (not found, ambiguous, invalid)."""
        qt = query.query_type
        by_kind: dict[str, Any] = {c.kind: c for c in query.spatial_constraints}

        excluded: set[UUID] = set()
        exclude = by_kind.get("exclude")
        if exclude is not None:
            for ref in exclude.refs:
                found = self.resolve_entities(ref)
                if not found:
                    raise ReferenceNotFound("entity", ref.value)
                excluded.update(e.id for e in found)

        target = query.target_entity
        if target is None:
            targets: tuple[SpatialEntity, ...] = self.snapshot.entities
        else:
            matched = self.resolve_entities(target)
            if not matched and target.kind != "entity_type":
                raise ReferenceNotFound("entity", target.value)
            targets = tuple(matched)

        anchor = zone = subject = None
        if qt in ("find_within_distance", "find_nearest", "distance", "intersections"):
            anchor = self._one_object(by_kind[_ANCHOR_CONSTRAINT[qt]].of)
        if qt == "objects_in_zone":
            zone = self._one_zone(by_kind["inside_zone"].zone)
        if qt == "distance":
            if len(targets) > 1:
                raise AmbiguousReference(
                    "entity", target.value if target else "*", [_candidate(e) for e in targets]
                )
            if not targets:
                raise ReferenceNotFound("entity", target.value if target else "*")
            subject = self._entities[targets[0].id]
        if qt == "find_within_distance":
            validate_radius(by_kind["within_distance"].distance_m)
        origin = destination = None
        avoid: tuple[Placed, ...] = ()
        if qt in ("route", "obstacles_on_route"):
            leg = by_kind["route_between"]
            origin = self._one_object(leg.origin)
            destination = self._one_object(leg.destination)
            if origin.id == destination.id:
                raise InvalidQuery("origin and destination are the same object")
            avoid = tuple(self._one_zone(r) for r in leg.avoid)
        return ResolvedQuery(
            query=query,
            targets=targets,
            anchor=anchor,
            zone=zone,
            subject=subject,
            excluded_ids=frozenset(excluded),
            origin=origin,
            destination=destination,
            avoid=avoid,
        )

    # ------------------------------------------------------------------ searches
    def _candidates(
        self,
        targets: Iterable[SpatialEntity],
        *,
        anchor_id: UUID | None,
        exclude_ids: Collection[UUID],
        filters: QueryFilters,
    ) -> tuple[list[SpatialEntity], list[Exclusion]]:
        kept: list[SpatialEntity] = []
        excluded: list[Exclusion] = []
        name_part = _norm(filters.name_contains) if filters.name_contains else None
        for e in targets:
            if e.id == anchor_id or e.id in exclude_ids:
                continue
            if filters.entity_types and e.entity_type not in filters.entity_types:
                continue
            if name_part is not None and name_part not in _norm(e.name):
                continue
            if filters.min_confidence is not None:
                if e.confidence is None:
                    excluded.append(Exclusion(entity_id=e.id, reason="unknown_confidence"))
                    continue
                if e.confidence < filters.min_confidence:
                    excluded.append(Exclusion(entity_id=e.id, reason="low_confidence"))
                    continue
            kept.append(e)
        return kept, excluded

    @staticmethod
    def _finish(
        matches: list[Match],
        excluded: list[Exclusion],
        filters: QueryFilters,
        warnings: Sequence[str] = (),
        *,
        limit: int | None = None,
    ) -> SearchResult:
        matches.sort(
            key=lambda m: (
                m.distance_m if m.distance_m is not None else 0.0,
                _norm(m.entity.name),
                str(m.entity.id),
            )
        )
        total = len(matches)
        cap = limit if limit is not None else filters.max_results
        out_warnings = list(warnings)
        if total > cap and limit is None:
            out_warnings.append(f"{total} objects matched, showing the first {cap} (max_results)")
        unique = {x.entity_id: x for x in excluded}
        ordered = tuple(unique[k] for k in sorted(unique, key=str))
        return SearchResult(tuple(matches[:cap]), ordered, tuple(out_warnings), total)

    def _require_anchor_geometry(self, anchor: Placed, measure: Measure) -> None:
        if measure == "footprint" and anchor.footprint is None:
            raise MissingGeometry(
                f"{anchor.name!r} has no bounding box or footprint; use the centroid measure",
                entity_id=anchor.id,
            )

    def _measured(
        self,
        anchor: Placed,
        candidates: Sequence[SpatialEntity],
        measure: Measure,
        excluded: list[Exclusion],
    ) -> list[Match]:
        out: list[Match] = []
        for e in candidates:
            p = self._entities[e.id]
            if measure == "footprint" and p.footprint is None:
                excluded.append(Exclusion(entity_id=e.id, reason="no_geometry"))
                continue
            out.append(Match(e, distance_between(anchor, p, measure)))
        return out

    def within_radius(
        self,
        anchor: Placed,
        radius_m: float,
        *,
        targets: Iterable[SpatialEntity],
        filters: QueryFilters | None = None,
        measure: Measure = "footprint",
        exclude_ids: Collection[UUID] = frozenset(),
    ) -> SearchResult:
        """Entities whose distance to `anchor` is <= radius_m (inclusive, compared at 1e-6 m)."""
        radius = validate_radius(radius_m)
        filters = filters or QueryFilters()
        self._require_anchor_geometry(anchor, measure)
        cands, excluded = self._candidates(
            targets, anchor_id=anchor.id, exclude_ids=exclude_ids, filters=filters
        )
        measured = self._measured(anchor, cands, measure, excluded)
        limit = round(radius, 6)
        hits = [m for m in measured if m.distance_m is not None and m.distance_m <= limit]
        return self._finish(hits, excluded, filters)

    def nearest(
        self,
        anchor: Placed,
        *,
        targets: Iterable[SpatialEntity],
        filters: QueryFilters | None = None,
        measure: Measure = "footprint",
        exclude_ids: Collection[UUID] = frozenset(),
        limit: int = 1,
    ) -> SearchResult:
        if limit < 1:
            raise InvalidQuery("limit must be >= 1")
        filters = filters or QueryFilters()
        self._require_anchor_geometry(anchor, measure)
        cands, excluded = self._candidates(
            targets, anchor_id=anchor.id, exclude_ids=exclude_ids, filters=filters
        )
        measured = self._measured(anchor, cands, measure, excluded)
        return self._finish(measured, excluded, filters, limit=limit)

    def in_zone(
        self,
        zone: Placed,
        mode: ZoneMode = "overlaps",
        *,
        targets: Iterable[SpatialEntity],
        filters: QueryFilters | None = None,
        exclude_ids: Collection[UUID] = frozenset(),
    ) -> SearchResult:
        filters = filters or QueryFilters()
        cands, excluded = self._candidates(
            targets, anchor_id=None, exclude_ids=exclude_ids, filters=filters
        )
        hits: list[Match] = []
        unknown_vertical = 0
        for e in cands:
            p = self._entities[e.id]
            if mode != "centroid_inside":
                if p.footprint is None:
                    excluded.append(Exclusion(entity_id=e.id, reason="no_geometry"))
                    continue
                if p.footprint.y_range is None:
                    unknown_vertical += 1
            if zone_contains(p, zone, mode):
                hits.append(Match(e, None))
        return self._finish(hits, excluded, filters, _vertical_warning(unknown_vertical))

    def intersecting(
        self,
        subject: Placed,
        *,
        targets: Iterable[SpatialEntity],
        filters: QueryFilters | None = None,
        exclude_ids: Collection[UUID] = frozenset(),
    ) -> SearchResult:
        """Targets that positively overlap `subject` (entity or zone) in 3D. Touching is not an
        intersection."""
        filters = filters or QueryFilters()
        if subject.footprint is None:
            raise MissingGeometry(
                f"{subject.name!r} has no bounding box or footprint", entity_id=subject.id
            )
        cands, excluded = self._candidates(
            targets, anchor_id=subject.id, exclude_ids=exclude_ids, filters=filters
        )
        hits: list[Match] = []
        unknown_vertical = 0
        for e in cands:
            fp = self._entities[e.id].footprint
            if fp is None:
                excluded.append(Exclusion(entity_id=e.id, reason="no_geometry"))
                continue
            result = intersection_between(fp, subject.footprint)
            if not result.vertical_checked:
                unknown_vertical += 1
            if result.intersects:
                hits.append(Match(e, None))
        return self._finish(hits, excluded, filters, _vertical_warning(unknown_vertical))

    # ------------------------------------------------------------------ execution
    def execute(self, query: SpatialQuery) -> QueryResult:
        rq = self.validate(query)
        by_kind: dict[str, Any] = {c.kind: c for c in query.spatial_constraints}
        filters = query.filters
        qt = query.query_type
        measure: Measure | None = None
        items: list[ResultItem]
        search: SearchResult
        geometry = QueryGeometry()

        if qt == "find_within_distance":
            c = by_kind["within_distance"]
            radius_measure: Measure = c.measure
            measure = radius_measure
            assert rq.anchor is not None
            search = self.within_radius(
                rq.anchor,
                c.distance_m,
                targets=rq.targets,
                filters=filters,
                measure=radius_measure,
                exclude_ids=rq.excluded_ids,
            )
        elif qt == "find_nearest":
            nearest_measure: Measure = by_kind["nearest_to"].measure
            measure = nearest_measure
            assert rq.anchor is not None
            search = self.nearest(
                rq.anchor,
                targets=rq.targets,
                filters=filters,
                measure=nearest_measure,
                exclude_ids=rq.excluded_ids,
                limit=filters.max_results,
            )
        elif qt == "objects_in_zone":
            mode = by_kind["inside_zone"].mode
            assert rq.zone is not None
            search = self.in_zone(
                rq.zone, mode, targets=rq.targets, filters=filters, exclude_ids=rq.excluded_ids
            )
        elif qt == "intersections":
            assert rq.anchor is not None
            search = self.intersecting(
                rq.anchor, targets=rq.targets, filters=filters, exclude_ids=rq.excluded_ids
            )
        elif qt == "distance":
            return self._execute_distance(rq, by_kind["distance_to"].measure)
        elif qt == "route":
            return self._execute_route(rq, by_kind["route_between"].agent_radius_m)
        elif qt == "obstacles_on_route":
            return self._execute_obstacles(rq, by_kind["route_between"].agent_radius_m)
        else:  # pragma: no cover - the contract only allows the types above
            raise UnsupportedQueryType(f"query_type {qt!r} is not implemented")

        items = [_item(m.entity, m.distance_m) for m in search.matches]
        warnings = list(search.warnings)
        target = query.target_entity
        if target is not None and target.kind == "entity_type" and not rq.targets:
            warnings.append(f"no objects of type {target.value!r} exist in this world")
        if not self.snapshot.entities:
            warnings.append("world has no entities")
        anchor = rq.anchor or rq.zone
        markers = [_marker(anchor)] if anchor is not None else []
        zone_outline = None
        if rq.zone is not None and rq.zone.footprint is not None:
            zone_outline = _outline(rq.zone)
        geometry = QueryGeometry(markers=markers, zone_footprint=zone_outline)
        return QueryResult(
            query=query,
            items=items,
            geometry=geometry,
            excluded=list(search.excluded),
            warnings=warnings,
            method=self._method(measure),
        )

    def _execute_distance(self, rq: ResolvedQuery, measure: Measure) -> QueryResult:
        assert rq.subject is not None and rq.anchor is not None
        item = _place_item(rq.anchor, distance_between(rq.subject, rq.anchor, measure))
        return QueryResult(
            query=rq.query,
            items=[item],
            geometry=QueryGeometry(markers=[_marker(rq.subject), _marker(rq.anchor)]),
            method=self._method(measure),
        )

    # ------------------------------------------------------------------ routing
    @staticmethod
    def shape_of(p: Placed) -> BaseGeometry:
        """Horizontal shape used for routing: the footprint, or the reference point."""
        return p.footprint.shape if p.footprint is not None else Point(p.center)

    def _is_obstacle(self, p: Placed) -> bool:
        e = p.entity
        return e is not None and e.is_obstacle and e.entity_type != "floor"

    def _ignored_obstacles(self) -> int:
        return sum(
            1 for p in self._entities.values() if self._is_obstacle(p) and p.footprint is None
        )

    def nav_grid(self, agent_radius_m: float) -> NavGrid:
        """Occupancy grid for one agent radius (cached; the engine is immutable)."""
        cached = self._grids.get(agent_radius_m)
        if cached is not None:
            return cached
        obstacles: list[BaseGeometry] = [
            p.footprint.shape
            for p in self._entities.values()
            if self._is_obstacle(p) and p.footprint is not None
        ]
        obstacles += [
            z.footprint.shape
            for z in self._zones.values()
            if z.id in self.blocked_zone_ids and z.footprint is not None
        ]
        floors = [
            p.footprint.shape
            for p in self._entities.values()
            if p.entity is not None and p.entity.entity_type == "floor" and p.footprint is not None
        ]
        shapes = [self.shape_of(p) for p in (*self._entities.values(), *self._zones.values())]
        if shapes:
            bounds = [s.bounds for s in shapes]
            extent = (
                min(b[0] for b in bounds),
                min(b[1] for b in bounds),
                max(b[2] for b in bounds),
                max(b[3] for b in bounds),
            )
        else:
            extent = (0.0, 0.0, 0.0, 0.0)
        floor = unary_union(floors) if floors else None
        grid = build_grid(
            obstacles, extent=extent, floor=floor, cell=self.grid_cell_m, radius=agent_radius_m
        )
        self._grids[agent_radius_m] = grid
        return grid

    def route(self, origin: Placed, destination: Placed, agent_radius_m: float) -> RouteOutcome:
        """Walking route from the outline of `origin` to the outline of `destination`."""
        warnings: list[str] = []
        ignored = self._ignored_obstacles()
        if ignored:
            warnings.append(f"{ignored} obstacles without geometry were ignored")
        if destination.id in self.disabled_exit_ids:
            warnings.append(f"{destination.name} is a disabled exit")
            return RouteOutcome(None, tuple(warnings))
        grid = self.nav_grid(agent_radius_m)
        planned = plan_route(grid, self.shape_of(origin), self.shape_of(destination))
        if planned is None:
            warnings.append(
                f"no route from {origin.name} to {destination.name} for an agent of radius "
                f"{agent_radius_m} m"
            )
        return RouteOutcome(planned, tuple(warnings))

    def _execute_route(self, rq: ResolvedQuery, radius: float) -> QueryResult:
        assert rq.origin is not None and rq.destination is not None
        router = self
        extra: list[str] = []
        if rq.avoid:
            # Same snapshot, more blocked zones: a throwaway engine, the stored world is unchanged.
            router = SpatialEngine(
                self.snapshot,
                blocked_zone_ids=self.blocked_zone_ids | {z.id for z in rq.avoid},
                disabled_exit_ids=self.disabled_exit_ids,
                grid_cell_m=self.grid_cell_m,
            )
            names = ", ".join(sorted(z.name for z in rq.avoid))
            extra.append(f"avoided zones treated as blocked for this route: {names}")
            for end in (rq.origin, rq.destination):
                inside = [
                    z.name
                    for z in rq.avoid
                    if z.footprint is not None and self.shape_of(end).intersects(z.footprint.shape)
                ]
                if inside:
                    extra.append(f"{end.name} touches an avoided zone ({', '.join(inside)})")
        outcome = router.route(rq.origin, rq.destination, radius)
        outcome = RouteOutcome(outcome.route, (*extra, *outcome.warnings))
        planned = outcome.route
        items = [] if planned is None else [_place_item(rq.destination, planned.length_m)]
        route = None if planned is None else [(x, 0.0, z) for x, z in planned.points]
        return QueryResult(
            query=rq.query,
            items=items,
            geometry=QueryGeometry(
                route=route, markers=[_marker(rq.origin), _marker(rq.destination)]
            ),
            warnings=list(outcome.warnings),
            method=self._method(None),
        )

    def _execute_obstacles(self, rq: ResolvedQuery, radius: float) -> QueryResult:
        """Obstacles overlapping the straight line between origin and destination, widened by the
        agent radius on each side. Ordered by distance along that line."""
        assert rq.origin is not None and rq.destination is not None
        o, d = rq.origin, rq.destination
        filters = rq.query.filters
        warnings: list[str] = []
        markers = [_marker(o), _marker(d)]
        line = direct_line(self.shape_of(o), o.center, self.shape_of(d), d.center)
        if line is None:
            warnings.append(f"{o.name} and {d.name} touch or overlap; nothing lies between them")
            return QueryResult(
                query=rq.query,
                items=[],
                geometry=QueryGeometry(markers=markers),
                warnings=warnings,
                method=self._method(None),
            )
        corridor = line.buffer(radius, cap_style="flat")
        cands, excluded = self._candidates(
            rq.targets,
            anchor_id=None,
            exclude_ids=rq.excluded_ids | {o.id, d.id},
            filters=filters,
        )
        hits: list[Match] = []
        for e in cands:
            p = self._entities[e.id]
            if not self._is_obstacle(p):
                continue
            if p.footprint is None:
                excluded.append(Exclusion(entity_id=e.id, reason="no_geometry"))
                continue
            along = distance_along(line, p.footprint.shape, corridor)
            if along is not None:
                hits.append(Match(e, along))
        warnings.append(
            f"obstacles overlapping the straight line from {o.name} to {d.name}, "
            f"widened by {radius} m on each side; distances are measured along that line"
        )
        search = self._finish(hits, excluded, filters, warnings)
        (ax, az), (bx, bz) = line.coords
        return QueryResult(
            query=rq.query,
            items=[_item(m.entity, m.distance_m) for m in search.matches],
            geometry=QueryGeometry(route=[(ax, 0.0, az), (bx, 0.0, bz)], markers=markers),
            excluded=list(search.excluded),
            warnings=list(search.warnings),
            method=self._method(None),
        )

    # ------------------------------------------------------------------ modifications
    def with_modifications(self, mods: Sequence[Modification]) -> "SpatialEngine":
        """A new engine with the modifications applied. This engine and its snapshot are
        unchanged. References resolve against this engine's world."""
        entities = {e.id: e for e in self.snapshot.entities}
        blocked = set(self.blocked_zone_ids)
        disabled = set(self.disabled_exit_ids)
        for m in mods:
            if m.kind == "block_zone":
                blocked.add(self._one_zone(m.zone).id)
                continue
            target = self._one_entity(m.entity)
            current = entities.get(target.id)
            if current is None:
                raise ReferenceNotFound("entity", m.entity.value)
            if m.kind == "remove_entity":
                del entities[target.id]
                disabled.discard(target.id)
            elif m.kind == "disable_exit":
                if current.entity_type != "exit":
                    raise InvalidQuery(f"{current.name!r} is a {current.entity_type}, not an exit")
                disabled.add(target.id)
            elif m.kind == "move_entity":
                entities[target.id] = _moved(current, m.new_position)
        snapshot = WorldSnapshot.build(
            world_id=self.snapshot.world_id,
            world_version=self.snapshot.world_version,
            entities=entities.values(),
            zones=self.snapshot.zones,
            coordinate_system=self.snapshot.coordinate_system,
        )
        return SpatialEngine(
            snapshot,
            blocked_zone_ids=frozenset(blocked),
            disabled_exit_ids=frozenset(disabled),
            grid_cell_m=self.grid_cell_m,
        )

    def _method(self, measure: Measure | None) -> QueryMethod:
        return QueryMethod(
            engine_version=__version__,
            world_version=self.snapshot.world_version,
            snapshot_hash=self.snapshot.snapshot_hash,
            distance_measure=measure,
        )


_ANCHOR_CONSTRAINT = {
    "find_within_distance": "within_distance",
    "find_nearest": "nearest_to",
    "distance": "distance_to",
    "intersections": "intersects_with",
}


def _vertical_warning(count: int) -> list[str]:
    if not count:
        return []
    return [
        f"{count} objects have no known vertical extent; only the horizontal overlap was checked"
    ]


def _item(entity: SpatialEntity, distance: float | None) -> ResultItem:
    return ResultItem(
        entity_id=entity.id,
        name=entity.name,
        entity_type=entity.entity_type,
        distance_m=distance,
        position=entity.position,
        confidence=entity.confidence,
    )


def _place_item(p: Placed, distance: float | None) -> ResultItem:
    if p.entity is not None:
        return _item(p.entity, distance)
    return ResultItem(
        entity_id=p.id, name=p.name, entity_type="zone", distance_m=distance, position=p.position
    )


def _moved(entity: SpatialEntity, new_position: tuple[float, float, float]) -> SpatialEntity:
    """The entity translated so its position is `new_position`; box and footprint move with it."""
    dx, dy, dz = (n - o for n, o in zip(new_position, entity.position, strict=True))
    data = entity.model_dump(mode="python")
    data["position"] = new_position
    box = entity.bounding_box
    if box is not None:
        data["bounding_box"] = {
            "min": (box.min[0] + dx, box.min[1] + dy, box.min[2] + dz),
            "max": (box.max[0] + dx, box.max[1] + dy, box.max[2] + dz),
            "frame": box.frame,
        }
    if entity.footprint is not None:
        data["footprint"] = [(x + dx, z + dz) for x, z in entity.footprint]
    return SpatialEntity.model_validate(data)


def _marker(p: Placed) -> Marker:
    return Marker(position=p.position, label=p.name, entity_id=p.id if p.kind == "entity" else None)


def _outline(zone: Placed) -> list[tuple[float, float]]:
    assert zone.zone is not None
    return [(x, z) for x, z in zone.zone.footprint]


def validate_spatial_query(query: SpatialQuery, snapshot: WorldSnapshot) -> ResolvedQuery:
    """Resolve and check every reference in `query` against `snapshot`.

    Raises ReferenceNotFound, AmbiguousReference, InvalidQuery, InvalidRadius or
    UnsupportedQueryType. Never guesses.
    """
    return SpatialEngine(snapshot).validate(query)
