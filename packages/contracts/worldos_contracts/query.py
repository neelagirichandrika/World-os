"""SpatialQuery: the only thing the spatial engine executes.

Both POST /queries (client-built) and POST /ai-query (LLM-built) end in this model, so the LLM has
no way to reach the engine except through this validation.

Semantics:
- `target_entity`: what is searched for (e.g. all entities of type "machine"). None = any entity.
- `spatial_constraints`: relations the results must satisfy relative to other entities/zones.
- `filters`: non-spatial narrowing and result limits.
"""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from .common import Contract, EntityType

RefKind = Literal["entity_id", "entity_name", "entity_type", "zone_id", "zone_name"]
DistanceMeasure = Literal["footprint", "centroid"]

QueryType = Literal[
    "find_within_distance",
    "find_nearest",
    "objects_in_zone",
    "route",
    "obstacles_on_route",
    "intersections",
    "distance",
]


class Ref(Contract):
    kind: RefKind
    value: str = Field(min_length=1, max_length=200)


class WithinDistance(Contract):
    kind: Literal["within_distance"]
    of: Ref
    distance_m: float = Field(gt=0, le=1000)
    measure: DistanceMeasure = "footprint"


class NearestTo(Contract):
    kind: Literal["nearest_to"]
    of: Ref
    measure: DistanceMeasure = "footprint"


class InsideZone(Contract):
    kind: Literal["inside_zone"]
    zone: Ref
    mode: Literal["fully_inside", "overlaps", "centroid_inside"] = "overlaps"


class Exclude(Contract):
    kind: Literal["exclude"]
    refs: list[Ref] = Field(min_length=1, max_length=50)


class RouteBetween(Contract):
    kind: Literal["route_between"]
    origin: Ref
    destination: Ref
    agent_radius_m: float = Field(default=0.4, gt=0, le=5)
    # Zones treated as blocked for this route only (for example a closed pathway). The stored
    # world is not changed. Only valid for query_type "route".
    avoid: list[Ref] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _avoid_zones_only(self) -> Self:
        bad = [r.kind for r in self.avoid if r.kind not in ("zone_id", "zone_name")]
        if bad:
            raise ValueError("avoid accepts zone references only (zone_id or zone_name)")
        return self


class DistanceTo(Contract):
    kind: Literal["distance_to"]
    of: Ref
    measure: DistanceMeasure = "footprint"


class IntersectsWith(Contract):
    kind: Literal["intersects_with"]
    of: Ref


SpatialConstraint = Annotated[
    WithinDistance | NearestTo | InsideZone | Exclude | RouteBetween | DistanceTo | IntersectsWith,
    Field(discriminator="kind"),
]


class QueryFilters(Contract):
    entity_types: list[EntityType] | None = None  # extra narrowing on result types
    name_contains: str | None = Field(default=None, min_length=1, max_length=100)
    min_confidence: float | None = Field(
        default=None, ge=0, le=1
    )  # entities with unknown confidence are excluded when set
    max_results: int = Field(default=50, ge=1, le=200)


# query_type -> the one constraint kind it requires (exactly once). `exclude` is always optional.
_REQUIRED: dict[str, str] = {
    "find_within_distance": "within_distance",
    "find_nearest": "nearest_to",
    "objects_in_zone": "inside_zone",
    "route": "route_between",
    "obstacles_on_route": "route_between",
    "intersections": "intersects_with",
    "distance": "distance_to",
}
_NEEDS_TARGET = {"distance"}  # all other types treat a missing target as "any entity"
_NO_TARGET = {"route"}


class SpatialQuery(Contract):
    query_type: QueryType
    target_entity: Ref | None = None
    spatial_constraints: list[SpatialConstraint] = Field(min_length=1, max_length=10)
    filters: QueryFilters = QueryFilters()

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        required = _REQUIRED[self.query_type]
        kinds: list[str] = [c.kind for c in self.spatial_constraints]
        if kinds.count(required) != 1:
            raise ValueError(f"{self.query_type} requires exactly one '{required}' constraint")
        extra = [k for k in kinds if k not in (required, "exclude")]
        if extra:
            raise ValueError(f"{self.query_type} does not accept constraints: {sorted(set(extra))}")
        if kinds.count("exclude") > 1:
            raise ValueError("at most one 'exclude' constraint is allowed")
        if self.query_type in _NEEDS_TARGET and self.target_entity is None:
            raise ValueError(f"{self.query_type} requires target_entity")
        if self.query_type in _NO_TARGET and self.target_entity is not None:
            raise ValueError(f"{self.query_type} must not set target_entity")
        if self.query_type != "route" and any(
            isinstance(c, RouteBetween) and c.avoid for c in self.spatial_constraints
        ):
            raise ValueError("route_between.avoid is only supported for query_type 'route'")
        return self
