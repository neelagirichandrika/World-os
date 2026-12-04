from typing import Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from .common import (
    IDENTITY_QUATERNION,
    BoundingBox,
    Contract,
    EntityType,
    Metadata,
    Name,
    Quaternion,
    Source,
    Vec2,
    Vec3,
)

ZoneKind = Literal["work_area", "restricted", "walkway", "exit_zone", "custom"]


class SpatialEntity(Contract):
    id: UUID
    world_id: UUID
    name: Name
    entity_type: EntityType = "unknown"
    position: Vec3  # reference point of the entity in world space (meters). Required.
    rotation: Quaternion = IDENTITY_QUATERNION
    # None = geometry unknown. Such entities are excluded from geometric operations and
    # reported in QueryResult.excluded, never treated as being at the origin.
    bounding_box: BoundingBox | None = None
    # Optional horizontal outline (x, z), counter-clockwise, >= 3 points. Falls back to the
    # bounding box rectangle when absent.
    footprint: list[Vec2] | None = Field(default=None, min_length=3)
    # None = unknown. 0.0 means "believed wrong". `user` sourced entities use 1.0.
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    source: Source
    is_obstacle: bool = True
    source_node: str | None = None  # glTF node path, for mapping back to the rendered scene
    metadata: Metadata = {}


class Zone(Contract):
    id: UUID
    world_id: UUID
    name: Name
    kind: ZoneKind = "custom"
    footprint: list[Vec2] = Field(min_length=3)  # (x, z), simple polygon, no self-intersection
    y_min: float = 0.0
    y_max: float = 3.0
    source: Source = "user"
    metadata: Metadata = {}

    @model_validator(mode="after")
    def _heights(self) -> Self:
        if not self.y_min < self.y_max:
            raise ValueError("y_min must be less than y_max")
        return self


class ZoneCreate(Contract):
    """Request body for POST /worlds/{id}/zones. Server assigns id, world_id and source=user."""

    name: Name
    kind: ZoneKind = "custom"
    footprint: list[Vec2] = Field(min_length=3, max_length=1000)
    y_min: float = 0.0
    y_max: float = 3.0
    metadata: Metadata = {}

    @model_validator(mode="after")
    def _heights(self) -> Self:
        if not self.y_min < self.y_max:
            raise ValueError("y_min must be less than y_max")
        return self


class EntityCreate(Contract):
    """Request body for POST /worlds/{id}/entities. Server assigns id, world_id, `source=user`."""

    name: Name
    entity_type: EntityType = "unknown"
    position: Vec3
    rotation: Quaternion = IDENTITY_QUATERNION
    bounding_box: BoundingBox | None = None
    footprint: list[Vec2] | None = Field(default=None, min_length=3)
    is_obstacle: bool = True
    metadata: Metadata = {}
