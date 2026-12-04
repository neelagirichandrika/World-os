"""Deterministic spatial computation over an in-memory world snapshot.

No database, network, clock, randomness or LLM. See docs/SPATIAL_ENGINE.md for semantics.
"""

__version__ = "0.1.0"

from collections.abc import Collection  # noqa: E402
from uuid import UUID  # noqa: E402

from worldos_contracts import SpatialEntity, Zone  # noqa: E402
from worldos_contracts.query import QueryFilters  # noqa: E402

from .engine import (  # noqa: E402
    Match,
    ResolvedQuery,
    RouteOutcome,
    SearchResult,
    SpatialEngine,
    validate_spatial_query,
)
from .errors import (  # noqa: E402
    AmbiguousReference,
    DuplicateEntityId,
    InvalidGeometry,
    InvalidQuery,
    InvalidRadius,
    LimitExceeded,
    MissingGeometry,
    ReferenceNotFound,
    SpatialError,
    UnsupportedQueryType,
    WorldMismatch,
)
from .geometry import (  # noqa: E402
    calculate_bounding_box,
    union_bounding_boxes,
    validate_entity_geometry,
    validate_zone_geometry,
)
from .operations import (  # noqa: E402
    IntersectionResult,
    Measure,
    ZoneMode,
    calculate_distance,
    detect_intersection,
)
from .relationships import RelationThresholds, get_spatial_relationships  # noqa: E402
from .routing import (  # noqa: E402
    DEFAULT_GRID_CELL_M,
    NavGrid,
    PlannedRoute,
    build_grid,
    plan_route,
)
from .snapshot import WorldSnapshot  # noqa: E402


def _targets(snapshot: WorldSnapshot, entity_type: str | None) -> tuple[SpatialEntity, ...]:
    if entity_type is None:
        return snapshot.entities
    wanted = entity_type.strip().casefold()
    return tuple(e for e in snapshot.entities if e.entity_type == wanted)


def find_nearest_entity(
    snapshot: WorldSnapshot,
    anchor: SpatialEntity | Zone,
    *,
    entity_type: str | None = None,
    measure: Measure = "footprint",
    exclude_ids: Collection[UUID] = frozenset(),
    filters: QueryFilters | None = None,
) -> Match | None:
    """The closest entity to `anchor` (never the anchor itself), or None if there is none."""
    engine = SpatialEngine(snapshot)
    result = engine.nearest(
        engine.placed(anchor),
        targets=_targets(snapshot, entity_type),
        filters=filters,
        measure=measure,
        exclude_ids=exclude_ids,
        limit=1,
    )
    return result.matches[0] if result.matches else None


def find_entities_within_radius(
    snapshot: WorldSnapshot,
    anchor: SpatialEntity | Zone,
    radius_m: float,
    *,
    entity_type: str | None = None,
    measure: Measure = "footprint",
    exclude_ids: Collection[UUID] = frozenset(),
    filters: QueryFilters | None = None,
) -> SearchResult:
    """Entities with distance <= radius_m from `anchor` (inclusive), nearest first.

    Raises InvalidRadius for a radius that is not a finite number in (0, 1000].
    """
    engine = SpatialEngine(snapshot)
    return engine.within_radius(
        engine.placed(anchor),
        radius_m,
        targets=_targets(snapshot, entity_type),
        filters=filters,
        measure=measure,
        exclude_ids=exclude_ids,
    )


def find_entities_in_zone(
    snapshot: WorldSnapshot,
    zone: Zone,
    *,
    mode: ZoneMode = "overlaps",
    entity_type: str | None = None,
    filters: QueryFilters | None = None,
) -> SearchResult:
    """Entities in `zone` under `mode` (overlaps, fully_inside, centroid_inside)."""
    engine = SpatialEngine(snapshot)
    return engine.in_zone(
        engine.placed(zone), mode, targets=_targets(snapshot, entity_type), filters=filters
    )


__all__ = [
    "DEFAULT_GRID_CELL_M",
    "AmbiguousReference",
    "DuplicateEntityId",
    "IntersectionResult",
    "InvalidGeometry",
    "InvalidQuery",
    "InvalidRadius",
    "LimitExceeded",
    "Match",
    "Measure",
    "NavGrid",
    "PlannedRoute",
    "MissingGeometry",
    "ReferenceNotFound",
    "RelationThresholds",
    "ResolvedQuery",
    "RouteOutcome",
    "SearchResult",
    "SpatialEngine",
    "SpatialError",
    "UnsupportedQueryType",
    "WorldMismatch",
    "WorldSnapshot",
    "build_grid",
    "plan_route",
    "ZoneMode",
    "calculate_bounding_box",
    "calculate_distance",
    "detect_intersection",
    "find_entities_in_zone",
    "find_entities_within_radius",
    "find_nearest_entity",
    "get_spatial_relationships",
    "union_bounding_boxes",
    "validate_entity_geometry",
    "validate_spatial_query",
    "validate_zone_geometry",
]
