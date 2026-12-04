from typing import Literal
from uuid import UUID

from pydantic import Field

from .common import Contract

RelationshipType = Literal["near", "inside", "adjacent_to", "on_top_of", "intersects", "blocks"]


class Evidence(Contract):
    """Why a relationship exists. Always produced by deterministic computation."""

    method: Literal[
        "footprint_distance",
        "centroid_distance",
        "aabb_overlap",
        "polygon_contains",
        "route_clearance",
    ]
    threshold_m: float | None = None
    detail: str | None = Field(default=None, max_length=500)


class SpatialRelationship(Contract):
    source_entity: UUID
    target_entity: UUID  # entity id or zone id
    target_kind: Literal["entity", "zone"] = "entity"
    relationship_type: RelationshipType
    distance: float | None = Field(default=None, ge=0)  # meters; None when not meaningful
    evidence: list[Evidence] = Field(min_length=1)
    world_version: int = Field(ge=1)
