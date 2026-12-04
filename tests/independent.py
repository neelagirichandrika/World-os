"""Independent reference calculations for axis-aligned rectangles.

Deliberately shares no code with worldos_spatial (no shapely, no engine imports). Used to
cross-check engine output and the hand-calculated expectations in factory_demo.json.
"""

import math
from typing import Any

Rect = tuple[float, float, float, float]  # min_x, min_z, max_x, max_z


def rect_of_entity(entity: dict[str, Any]) -> Rect | None:
    box = entity.get("bounding_box")
    if box is None:
        return None
    return (box["min"][0], box["min"][2], box["max"][0], box["max"][2])


def rect(entity: dict[str, Any]) -> Rect:
    """rect_of_entity for an entity that must have a bounding box."""
    r = rect_of_entity(entity)
    assert r is not None, f"{entity['name']} has no bounding box"
    return r


def rect_of_zone(zone: dict[str, Any]) -> Rect:
    xs = [p[0] for p in zone["footprint"]]
    zs = [p[1] for p in zone["footprint"]]
    return (min(xs), min(zs), max(xs), max(zs))


def gap(lo1: float, hi1: float, lo2: float, hi2: float) -> float:
    """Size of the empty gap between two intervals (0 if they touch or overlap)."""
    return max(0.0, lo2 - hi1, lo1 - hi2)


def distance(a: Rect, b: Rect) -> float:
    return math.hypot(gap(a[0], a[2], b[0], b[2]), gap(a[1], a[3], b[1], b[3]))


def overlap_area(a: Rect, b: Rect) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    d = min(a[3], b[3]) - max(a[1], b[1])
    return w * d if w > 0 and d > 0 else 0.0


def covered(inner: Rect, outer: Rect) -> bool:
    return (
        outer[0] <= inner[0]
        and outer[1] <= inner[1]
        and inner[2] <= outer[2]
        and inner[3] <= outer[3]
    )
