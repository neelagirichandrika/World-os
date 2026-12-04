"""Geometry primitives.

Conventions (see docs/DATA_CONTRACTS.md): right-handed, Y-up, meters. Horizontal operations use
the XZ plane. All coordinates are snapped to 1e-6 m before any decision, so "touching" is decided
on exact values and results are identical across platforms.
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from shapely.geometry import LineString, Point, Polygon
from shapely.geometry.base import BaseGeometry
from worldos_contracts import BoundingBox, SpatialEntity, Zone

from .errors import InvalidGeometry, LimitExceeded

SNAP_DECIMALS = 6
MAX_POLYGON_VERTICES = 1000
_INTERIOR_OVERLAP = "T********"  # DE-9IM: interiors intersect, i.e. positive overlap, not touching


def snap(value: float) -> float:
    """Round to 1e-6 m and normalise -0.0."""
    return round(value, SNAP_DECIMALS) + 0.0


def _check_finite(values: Iterable[float], what: str) -> None:
    for v in values:
        if not isinstance(v, int | float) or not math.isfinite(v):
            raise InvalidGeometry(f"{what} contains a non-finite coordinate: {v!r}")


def rotate_vector(
    q: tuple[float, float, float, float], v: tuple[float, float, float]
) -> tuple[float, float, float]:
    """Rotate v by unit quaternion q = (x, y, z, w)."""
    _check_finite(q, "rotation")
    norm = math.sqrt(sum(c * c for c in q))
    if abs(norm - 1.0) > 1e-3:
        raise InvalidGeometry(f"rotation must be a unit quaternion, got norm {norm:.4f}")
    ux, uy, uz, w = q
    vx, vy, vz = v
    # t = 2 * (u x v); v' = v + w * t + u x t
    tx = 2 * (uy * vz - uz * vy)
    ty = 2 * (uz * vx - ux * vz)
    tz = 2 * (ux * vy - uy * vx)
    return (
        vx + w * tx + (uy * tz - uz * ty),
        vy + w * ty + (uz * tx - ux * tz),
        vz + w * tz + (ux * ty - uy * tx),
    )


def calculate_bounding_box(
    points: Iterable[Sequence[float]],
    *,
    position: tuple[float, float, float] | None = None,
    rotation: tuple[float, float, float, float] | None = None,
) -> BoundingBox:
    """Axis-aligned world-space bounding box of a point set.

    If `rotation`/`position` are given, `points` are treated as local coordinates and transformed
    (rotate, then translate) before the box is computed. The result is the AABB of the transformed
    points, which is larger than the true shape for rotated non-axis-aligned objects.
    Raises InvalidGeometry for an empty set or non-finite values.
    """
    pts: list[tuple[float, float, float]] = []
    for p in points:
        if len(p) != 3:
            raise InvalidGeometry(f"each point needs 3 coordinates, got {len(p)}")
        _check_finite(p, "point")
        pts.append((float(p[0]), float(p[1]), float(p[2])))
    if not pts:
        raise InvalidGeometry("cannot compute a bounding box from zero points")
    if position is not None:
        _check_finite(position, "position")
    if rotation is not None:
        pts = [rotate_vector(rotation, p) for p in pts]
    if position is not None:
        pts = [(p[0] + position[0], p[1] + position[1], p[2] + position[2]) for p in pts]
    xs, ys, zs = zip(*pts, strict=True)
    return BoundingBox(
        min=(snap(min(xs)), snap(min(ys)), snap(min(zs))),
        max=(snap(max(xs)), snap(max(ys)), snap(max(zs))),
    )


def union_bounding_boxes(boxes: Iterable[BoundingBox]) -> BoundingBox:
    items = list(boxes)
    if not items:
        raise InvalidGeometry("cannot take the union of zero bounding boxes")
    return BoundingBox(
        min=(
            min(b.min[0] for b in items),
            min(b.min[1] for b in items),
            min(b.min[2] for b in items),
        ),
        max=(
            max(b.max[0] for b in items),
            max(b.max[1] for b in items),
            max(b.max[2] for b in items),
        ),
    )


@dataclass(frozen=True)
class Footprint:
    """Horizontal shape (XZ plane) plus optional vertical extent of an entity or zone."""

    shape: BaseGeometry
    y_range: tuple[float, float] | None  # None = vertical extent unknown


def _rect_shape(min_x: float, min_z: float, max_x: float, max_z: float) -> BaseGeometry:
    """Rectangle, or a line/point if the box has no horizontal thickness."""
    dx, dz = max_x - min_x, max_z - min_z
    if dx > 0 and dz > 0:
        return Polygon([(min_x, min_z), (max_x, min_z), (max_x, max_z), (min_x, max_z)])
    if dx == 0 and dz == 0:
        return Point(min_x, min_z)
    return LineString([(min_x, min_z), (max_x, max_z)])


def _polygon(points: Sequence[tuple[float, float]], what: str) -> Polygon:
    if len(points) > MAX_POLYGON_VERTICES:
        raise LimitExceeded(f"{what} has {len(points)} vertices, limit is {MAX_POLYGON_VERTICES}")
    for p in points:
        _check_finite(p, what)
    poly = Polygon([(snap(x), snap(z)) for x, z in points])
    if not poly.is_valid:
        raise InvalidGeometry(f"{what} is not a valid simple polygon (self-intersection?)")
    if poly.area <= 0:
        raise InvalidGeometry(f"{what} has zero area")
    return poly


def entity_footprint(entity: SpatialEntity) -> Footprint | None:
    """Footprint of an entity, or None when it has neither footprint nor bounding box.

    Explicit footprint wins for the horizontal shape. The vertical range always comes from the
    bounding box (None if the box is missing).
    """
    _check_finite(entity.position, f"position of {entity.name!r}")
    box = entity.bounding_box
    y_range: tuple[float, float] | None = None
    if box is not None:
        _check_finite((*box.min, *box.max), f"bounding box of {entity.name!r}")
        y_range = (snap(box.min[1]), snap(box.max[1]))
    if entity.footprint is not None:
        return Footprint(_polygon(entity.footprint, f"footprint of {entity.name!r}"), y_range)
    if box is None:
        return None
    return Footprint(
        _rect_shape(snap(box.min[0]), snap(box.min[2]), snap(box.max[0]), snap(box.max[2])),
        y_range,
    )


def zone_footprint(zone: Zone) -> Footprint:
    poly = _polygon(zone.footprint, f"zone {zone.name!r}")
    _check_finite((zone.y_min, zone.y_max), f"zone {zone.name!r} height")
    if not zone.y_min < zone.y_max:
        raise InvalidGeometry(f"zone {zone.name!r} needs y_min < y_max")
    return Footprint(poly, (snap(zone.y_min), snap(zone.y_max)))


def horizontal_overlap(a: BaseGeometry, b: BaseGeometry) -> bool:
    """True when interiors overlap (positive overlap). Touching edges or corners is False."""
    return bool(a.relate_pattern(b, _INTERIOR_OVERLAP))


def ranges_overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Positive vertical overlap. A zero-height range counts if strictly inside the other."""
    lo, hi = max(a[0], b[0]), min(a[1], b[1])
    if hi > lo:
        return True
    if hi < lo:
        return False
    # hi == lo: contact at a single height
    if a[0] == a[1] and b[0] < a[0] < b[1]:
        return True
    return b[0] == b[1] and a[0] < b[0] < a[1]


def ranges_touch_or_overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return max(a[0], b[0]) <= min(a[1], b[1])


def validate_entity_geometry(entity: SpatialEntity) -> None:
    """Raise InvalidGeometry/LimitExceeded if the entity's geometry cannot be used."""
    entity_footprint(entity)


def validate_zone_geometry(zone: Zone) -> None:
    zone_footprint(zone)
