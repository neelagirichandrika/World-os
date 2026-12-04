"""Core pairwise operations: distance, intersection, zone membership.

All functions are pure and deterministic. Horizontal distance and containment use the XZ plane.
Vertical extent only matters for intersection and zone membership.
"""

import math
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from shapely.geometry import Point
from worldos_contracts import SpatialEntity, Zone
from worldos_contracts.common import Vec3

from .errors import InvalidRadius, MissingGeometry, WorldMismatch
from .geometry import (
    Footprint,
    entity_footprint,
    horizontal_overlap,
    ranges_overlap,
    ranges_touch_or_overlap,
    snap,
    zone_footprint,
)

Measure = Literal["footprint", "centroid"]
ZoneMode = Literal["fully_inside", "overlaps", "centroid_inside"]
MAX_RADIUS_M = 1000.0


@dataclass(frozen=True)
class Placed:
    """An entity or zone in the common form used by operations."""

    id: UUID
    name: str
    kind: Literal["entity", "zone"]
    world_id: UUID
    center: tuple[float, float]  # (x, z) reference point used by the centroid measure
    position: Vec3
    footprint: Footprint | None  # None = no geometry
    entity: SpatialEntity | None = None
    zone: Zone | None = None


def place_entity(entity: SpatialEntity, fp: Footprint | None) -> Placed:
    return Placed(
        id=entity.id,
        name=entity.name,
        kind="entity",
        world_id=entity.world_id,
        center=(snap(entity.position[0]), snap(entity.position[2])),
        position=entity.position,
        footprint=fp,
        entity=entity,
    )


def place_zone(zone: Zone, footprint: Footprint | None = None) -> Placed:
    fp = footprint or zone_footprint(zone)
    c = fp.shape.centroid
    cx, cz = snap(c.x), snap(c.y)
    return Placed(
        id=zone.id,
        name=zone.name,
        kind="zone",
        world_id=zone.world_id,
        center=(cx, cz),
        position=(cx, zone.y_min, cz),
        footprint=fp,
        zone=zone,
    )


def _place(obj: SpatialEntity | Zone) -> Placed:
    return (
        place_entity(obj, entity_footprint(obj))
        if isinstance(obj, SpatialEntity)
        else place_zone(obj)
    )


def distance_between(a: Placed, b: Placed, measure: Measure) -> float:
    """Distance in meters, rounded to 1e-6. Raises MissingGeometry for the footprint measure."""
    if measure == "centroid":
        return snap(math.hypot(a.center[0] - b.center[0], a.center[1] - b.center[1]))
    for p in (a, b):
        if p.footprint is None:
            raise MissingGeometry(
                f"{p.name!r} has no bounding box or footprint; use the centroid measure",
                entity_id=p.id,
            )
    assert a.footprint is not None and b.footprint is not None
    return snap(a.footprint.shape.distance(b.footprint.shape))


def calculate_distance(
    a: SpatialEntity | Zone, b: SpatialEntity | Zone, measure: Measure = "footprint"
) -> float:
    """Horizontal distance in meters between two objects of the same world.

    - `footprint`: minimum distance between their horizontal shapes. 0 when touching or overlapping.
    - `centroid`: distance between reference points (`position` for entities, polygon centroid
      for zones).
    Vertical separation is ignored. Raises WorldMismatch for objects of different worlds and
    MissingGeometry when the footprint measure is requested for an object without geometry.
    """
    if a.world_id != b.world_id:
        raise WorldMismatch("objects belong to different worlds and share no coordinate frame")
    if measure not in ("footprint", "centroid"):
        raise ValueError(f"unknown distance measure {measure!r}")
    return distance_between(_place(a), _place(b), measure)


def validate_radius(radius_m: float) -> float:
    if not isinstance(radius_m, int | float) or isinstance(radius_m, bool):
        raise InvalidRadius(f"radius must be a number, got {radius_m!r}")
    if not math.isfinite(radius_m) or radius_m <= 0:
        raise InvalidRadius(f"radius must be a finite number > 0, got {radius_m!r}")
    if radius_m > MAX_RADIUS_M:
        raise InvalidRadius(f"radius {radius_m} exceeds the maximum of {MAX_RADIUS_M} m")
    return float(radius_m)


@dataclass(frozen=True)
class IntersectionResult:
    """Outcome of an intersection test between two objects.

    intersects: positive overlap horizontally AND vertically (vertical check skipped if unknown).
    touching: shapes share a boundary or corner but have no positive overlap.
    vertical_checked: False when either object has no known vertical extent. Then `intersects`
        reflects the horizontal test only.
    """

    intersects: bool
    touching: bool
    overlap_area_m2: float
    vertical_overlap_m: float | None
    vertical_checked: bool


def intersection_between(a: Footprint, b: Footprint) -> IntersectionResult:
    horizontal = horizontal_overlap(a.shape, b.shape)
    area = snap(a.shape.intersection(b.shape).area) if horizontal else 0.0
    if a.y_range is None or b.y_range is None:
        touching = (not horizontal) and a.shape.intersects(b.shape)
        return IntersectionResult(horizontal, touching, area, None, False)
    vertical = ranges_overlap(a.y_range, b.y_range)
    v_len = snap(max(0.0, min(a.y_range[1], b.y_range[1]) - max(a.y_range[0], b.y_range[0])))
    intersects = horizontal and vertical
    touching = (
        not intersects
        and a.shape.intersects(b.shape)
        and ranges_touch_or_overlap(a.y_range, b.y_range)
    )
    return IntersectionResult(intersects, touching, area, v_len, True)


def detect_intersection(a: SpatialEntity | Zone, b: SpatialEntity | Zone) -> IntersectionResult:
    """Do two objects overlap in 3D (horizontal shape and vertical range)?

    Touching faces, edges or corners are reported as `touching`, not `intersects`.
    Raises MissingGeometry if either object has no geometry, WorldMismatch across worlds.
    """
    if a.world_id != b.world_id:
        raise WorldMismatch("objects belong to different worlds and share no coordinate frame")
    pa, pb = _place(a), _place(b)
    for p in (pa, pb):
        if p.footprint is None:
            raise MissingGeometry(f"{p.name!r} has no bounding box or footprint", entity_id=p.id)
    assert pa.footprint is not None and pb.footprint is not None
    return intersection_between(pa.footprint, pb.footprint)


def zone_contains(entity: Placed, zone: Placed, mode: ZoneMode) -> bool:
    """Is the entity in the zone under `mode`?

    - overlaps: positive horizontal overlap and positive vertical overlap (if known).
    - fully_inside: whole footprint covered by the zone polygon (touching its edge is allowed)
      and the vertical extent within [y_min, y_max] (if known).
    - centroid_inside: the entity's `position` lies in the polygon (edge inclusive) and
      y_min <= position.y <= y_max. Needs no bounding box.
    """
    assert zone.footprint is not None and zone.footprint.y_range is not None
    zy = zone.footprint.y_range
    if mode == "centroid_inside":
        pt = Point(entity.center[0], entity.center[1])
        return bool(zone.footprint.shape.covers(pt)) and zy[0] <= entity.position[1] <= zy[1]
    if entity.footprint is None:
        raise MissingGeometry(
            f"{entity.name!r} has no bounding box or footprint", entity_id=entity.id
        )
    ey = entity.footprint.y_range
    if mode == "overlaps":
        if not horizontal_overlap(zone.footprint.shape, entity.footprint.shape):
            return False
        return True if ey is None else ranges_overlap(zy, ey)
    if mode == "fully_inside":
        if not zone.footprint.shape.covers(entity.footprint.shape):
            return False
        return True if ey is None else (zy[0] <= ey[0] and ey[1] <= zy[1])
    raise ValueError(f"unknown zone mode {mode!r}")
