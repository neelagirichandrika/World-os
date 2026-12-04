from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from .common import (
    IDENTITY_QUATERNION,
    Contract,
    CoordinateSystem,
    Metadata,
    Name,
    Quaternion,
    Vec3,
)

AssetKind = Literal["glb", "gltf", "splat", "proxy_glb", "thumbnail"]
# uploading -> quarantined -> validating -> ready | rejected
AssetStatus = Literal["pending_upload", "quarantined", "validating", "ready", "rejected"]
WorldStatus = Literal["created", "processing", "ready", "failed"]


class AssetTransform(Contract):
    position: Vec3 = (0.0, 0.0, 0.0)
    rotation: Quaternion = IDENTITY_QUATERNION
    scale: Vec3 = (1.0, 1.0, 1.0)


class AssetRef(Contract):
    asset_id: UUID
    kind: AssetKind
    status: AssetStatus
    size_bytes: int | None = Field(default=None, ge=0)
    sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    transform: AssetTransform = AssetTransform()
    # Set when status == "rejected". Human readable, never a stack trace.
    rejection_reason: str | None = None


class WorldCapabilities(Contract):
    """What this world supports. Derived by the ingest pipeline, never trusted from the client."""

    render: bool = False
    metric_scale: bool = False  # coordinates are calibrated meters
    entities: bool = False  # at least one entity with a bounding box exists
    collision: bool = False  # footprints/boxes good enough for routes and intersections
    semantics: Literal["none", "partial", "full"] = "none"


class World(Contract):
    id: UUID
    name: Name
    status: WorldStatus = "created"
    version: int = Field(default=1, ge=1)  # increments on any entity/zone edit
    assets: list[AssetRef] = []
    coordinate_system: CoordinateSystem = CoordinateSystem()
    capabilities: WorldCapabilities = WorldCapabilities()
    metadata: Metadata = {}
    created_at: AwareDatetime
