"""Shared primitives.

Coordinate convention (applies to every contract in this package):
- World space is right-handed, Y-up, unit = meter.
- Vec3 is (x, y, z). Rotations are unit quaternions (x, y, z, w), same as glTF/Three.js.
- 2D footprints are (x, z) pairs on the horizontal plane. PostGIS stores them as (X=x, Y=z).
- Bounding boxes are axis-aligned in world space.

Unknown vs zero: an unknown optional value is `None` (JSON null / key omitted). Zero is never
used to mean "unknown". Required fields (e.g. `position`) must be real values.
"""

import json
import math
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)


class Contract(BaseModel):
    """Base for all contracts. Unknown fields are rejected, never ignored."""

    model_config = ConfigDict(extra="forbid")


def _finite(values: tuple[float, ...]) -> tuple[float, ...]:
    if not all(math.isfinite(v) for v in values):
        raise ValueError("all components must be finite numbers")
    return values


def _unit_quaternion(q: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    _finite(q)
    norm = math.sqrt(sum(c * c for c in q))
    if abs(norm - 1.0) > 1e-3:
        raise ValueError(f"quaternion must be unit length, got norm {norm:.4f}")
    return q


Vec2 = Annotated[tuple[float, float], AfterValidator(_finite)]
Vec3 = Annotated[tuple[float, float, float], AfterValidator(_finite)]
Quaternion = Annotated[tuple[float, float, float, float], AfterValidator(_unit_quaternion)]

IDENTITY_QUATERNION: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)

# Where a value came from. `user` is authoritative and is never overwritten by automated sources.
Source = Literal["gltf_node", "rule", "vision", "user", "import"]

# Lowercase snake_case vocabulary, e.g. machine, exit, entrance, wall, shelf, unknown.
EntityType = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,39}$")]

# Display names: whitespace is trimmed, blank is rejected.
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]

MAX_METADATA_BYTES = 16_384


def check_metadata_size(metadata: dict[str, JsonValue]) -> dict[str, JsonValue]:
    if len(json.dumps(metadata)) > MAX_METADATA_BYTES:
        raise ValueError(f"metadata exceeds {MAX_METADATA_BYTES} bytes when serialized")
    return metadata


Metadata = Annotated[dict[str, JsonValue], AfterValidator(check_metadata_size)]


class BoundingBox(Contract):
    min: Vec3
    max: Vec3
    frame: Literal["world"] = "world"

    @model_validator(mode="after")
    def _ordered(self) -> "BoundingBox":
        if any(lo > hi for lo, hi in zip(self.min, self.max, strict=True)):
            raise ValueError("min must be <= max on every axis")
        return self


class CoordinateSystem(Contract):
    up_axis: Literal["y"] = "y"
    handedness: Literal["right"] = "right"
    unit: Literal["meter"] = "meter"
    # Factor already applied to source geometry to reach meters (e.g. 0.001 for millimeter CAD).
    unit_scale_applied: float = Field(default=1.0, gt=0)
