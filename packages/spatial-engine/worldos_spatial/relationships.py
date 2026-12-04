"""Spatial relationships between entities, and between entities and zones.

Every relationship carries Evidence produced by the computation that created it. Relationships
that need routing (`blocks`) are not produced yet.
"""

from dataclasses import dataclass

from worldos_contracts import Evidence, SpatialRelationship

from .engine import SpatialEngine
from .errors import InvalidQuery, LimitExceeded
from .geometry import horizontal_overlap
from .operations import Placed, distance_between, intersection_between, zone_contains
from .snapshot import WorldSnapshot

MAX_PAIRWISE_ENTITIES = 2_000  # brute-force pairs; larger worlds need an index (known limitation)


@dataclass(frozen=True)
class RelationThresholds:
    """All distances in meters, footprint measure.

    Entity pairs get at most one of: intersects (positive 3D overlap), adjacent_to
    (0 <= d <= adjacent_m), near (adjacent_m < d <= near_m). `on_top_of` is directional.
    """

    near_m: float = 3.0
    adjacent_m: float = 0.3
    stack_tolerance_m: float = 0.05

    def __post_init__(self) -> None:
        if not (0 < self.adjacent_m <= self.near_m):
            raise InvalidQuery("thresholds need 0 < adjacent_m <= near_m")
        if self.stack_tolerance_m < 0:
            raise InvalidQuery("stack_tolerance_m must be >= 0")


def get_spatial_relationships(
    snapshot: WorldSnapshot, thresholds: RelationThresholds | None = None
) -> list[SpatialRelationship]:
    """Compute relationships for every entity with geometry.

    Symmetric relationships (intersects, adjacent_to, near) are emitted once per pair, with the
    smaller entity id as source. `inside` goes from entity to zone. `on_top_of` goes from the
    upper entity to the lower one. Entities without geometry produce no relationships. Output is
    sorted by (relationship_type, source, target).
    """
    th = thresholds or RelationThresholds()
    engine = SpatialEngine(snapshot)
    placed = [engine._entities[e.id] for e in snapshot.entities]  # noqa: SLF001
    geo = [p for p in placed if p.footprint is not None]
    if len(geo) > MAX_PAIRWISE_ENTITIES:
        raise LimitExceeded(
            f"{len(geo)} entities with geometry exceeds the pairwise limit "
            f"of {MAX_PAIRWISE_ENTITIES}"
        )
    out: list[SpatialRelationship] = []
    version = snapshot.world_version

    for i, a in enumerate(geo):
        assert a.footprint is not None
        for b in geo[i + 1 :]:
            assert b.footprint is not None
            hit = intersection_between(a.footprint, b.footprint)
            if hit.intersects:
                detail = f"overlap area {hit.overlap_area_m2} m2"
                if hit.vertical_overlap_m is not None:
                    detail += f", vertical overlap {hit.vertical_overlap_m} m"
                out.append(
                    SpatialRelationship(
                        source_entity=a.id,
                        target_entity=b.id,
                        relationship_type="intersects",
                        distance=0.0,
                        evidence=[Evidence(method="aabb_overlap", detail=detail)],
                        world_version=version,
                    )
                )
            else:
                d = distance_between(a, b, "footprint")
                if d <= th.adjacent_m:
                    kind, limit = "adjacent_to", th.adjacent_m
                elif d <= th.near_m:
                    kind, limit = "near", th.near_m
                else:
                    kind = None
                    limit = 0.0
                if kind is not None:
                    out.append(
                        SpatialRelationship(
                            source_entity=a.id,
                            target_entity=b.id,
                            relationship_type=kind,
                            distance=d,
                            evidence=[Evidence(method="footprint_distance", threshold_m=limit)],
                            world_version=version,
                        )
                    )
            out.extend(_on_top_of(a, b, th, version))
            out.extend(_on_top_of(b, a, th, version))

    for zone in engine._zones.values():  # noqa: SLF001
        for p in geo:
            if zone_contains(p, zone, "fully_inside"):
                out.append(
                    SpatialRelationship(
                        source_entity=p.id,
                        target_entity=zone.id,
                        target_kind="zone",
                        relationship_type="inside",
                        distance=0.0,
                        evidence=[
                            Evidence(
                                method="polygon_contains",
                                detail=f"footprint covered by zone {zone.name!r}",
                            )
                        ],
                        world_version=version,
                    )
                )
    out.sort(key=lambda r: (r.relationship_type, str(r.source_entity), str(r.target_entity)))
    return out


def _on_top_of(
    upper: Placed, lower: Placed, th: RelationThresholds, version: int
) -> list[SpatialRelationship]:
    """`upper` rests on `lower`: bottoms meet within tolerance and footprints overlap."""
    assert upper.footprint is not None and lower.footprint is not None
    uy, ly = upper.footprint.y_range, lower.footprint.y_range
    if uy is None or ly is None:
        return []
    gap = uy[0] - ly[1]
    if abs(gap) > th.stack_tolerance_m or uy[1] <= ly[1]:
        return []
    if not horizontal_overlap(upper.footprint.shape, lower.footprint.shape):
        return []
    return [
        SpatialRelationship(
            source_entity=upper.id,
            target_entity=lower.id,
            relationship_type="on_top_of",
            distance=max(0.0, round(gap, 6)),
            evidence=[
                Evidence(
                    method="aabb_overlap",
                    threshold_m=th.stack_tolerance_m,
                    detail=f"gap between upper bottom and lower top is {round(gap, 6)} m",
                )
            ],
            world_version=version,
        )
    ]
