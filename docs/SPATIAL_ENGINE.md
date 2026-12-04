# Spatial Engine (implemented)

Package: `packages/spatial-engine` (`worldos_spatial`). Pure Python, shapely for polygons. No database, network, clock, randomness or LLM. 110 tests including the factory demonstration.

## Conventions
Right-handed, Y-up, meters (see `DATA_CONTRACTS.md`). Horizontal geometry lives in the XZ plane. Every coordinate is snapped to 1e-6 m before a decision is made and every distance is returned rounded to 1e-6 m, so "touching" is decided on exact numbers and output is identical on every platform.

## Public functions

| Function | Returns | Notes |
|---|---|---|
| `calculate_distance(a, b, measure="footprint")` | float (m) | `a`, `b` are entities or zones of the same world |
| `find_nearest_entity(snapshot, anchor, ...)` | `Match` or `None` | Never returns the anchor |
| `find_entities_within_radius(snapshot, anchor, radius_m, ...)` | `SearchResult` | Radius inclusive, nearest first |
| `detect_intersection(a, b)` | `IntersectionResult` | 3D overlap, touching reported separately |
| `find_entities_in_zone(snapshot, zone, mode=...)` | `SearchResult` | Modes below |
| `calculate_bounding_box(points, position=None, rotation=None)` | `BoundingBox` | AABB of points, optional local-to-world transform |
| `union_bounding_boxes(boxes)` | `BoundingBox` | |
| `get_spatial_relationships(snapshot, thresholds=None)` | `list[SpatialRelationship]` | With evidence |
| `validate_spatial_query(query, snapshot)` | `ResolvedQuery` | Resolves every reference or raises |
| `SpatialEngine(snapshot).execute(query)` | `QueryResult` | Full contract result |
| `WorldSnapshot.build(...)` | immutable snapshot | Validates, orders canonically, hashes |

`SearchResult` = `matches` (entity + distance), `excluded` (id + reason), `warnings`, `total_matched`.

## Semantics (all tested)

**Distance.** `footprint`: shortest horizontal distance between the two shapes (0 when touching or overlapping). `centroid`: distance between reference points (`position` for entities, polygon centroid for zones). Vertical separation is ignored by both. An entity's footprint is its explicit `footprint` polygon if given, otherwise its bounding-box rectangle. A box with no horizontal thickness becomes a line or point.

**Radius.** Valid range is a finite number with 0 < r <= 1000. Anything else raises `InvalidRadius`. The comparison `distance <= radius` is inclusive.

**Intersection.** Positive overlap horizontally (interiors intersect) and positive overlap vertically. Sharing only a face, edge or corner is `touching`, not `intersects`. A zero-height object lying strictly inside another counts as intersecting. If an entity has a footprint but no bounding box, the vertical test is skipped, `vertical_checked` is False and the query result carries a warning.

**Zone modes** (zone has a polygon and `y_min..y_max`):
- `overlaps`: positive horizontal overlap and positive vertical overlap.
- `fully_inside`: zone polygon covers the whole footprint (touching the zone edge is allowed) and the vertical extent lies within the zone's range.
- `centroid_inside`: the entity's `position` is inside the polygon (edge inclusive) and within `y_min..y_max`. Needs no bounding box.

**Missing and uncertain data.**
- Entities with neither bounding box nor footprint are never used in geometric results. When they would otherwise match the target they are listed in `excluded` with `no_geometry`. The `centroid` measure and `centroid_inside` mode can still use their `position`.
- An anchor without geometry under the `footprint` measure raises `MissingGeometry` (API 422). The engine does not substitute a point.
- `min_confidence` excludes entities with unknown confidence (`unknown_confidence`) and with lower confidence (`low_confidence`).
- Invalid geometry (self-intersecting or zero-area polygon, non-finite coordinate, more than 1000 vertices) raises at snapshot build or entity creation. Nothing is repaired silently.

**Different worlds.** Each world has its own frame. Mixing objects from different worlds raises `WorldMismatch`. Coordinates are always meters, so no unit conversion happens inside the engine (`unit_scale_applied` records what the importer already did).

**Duplicates and empty scenes.** Duplicate entity or zone ids raise `DuplicateEntityId` when the snapshot is built. An empty snapshot is valid and yields empty results with the warning `world has no entities`.

**References** (`Ref`): `entity_id`/`zone_id` must be a valid UUID that exists. Names compare case-insensitively with whitespace normalised. An exact match wins, otherwise a unique prefix matches. Several matches where one is needed raise `AmbiguousReference` with candidates. `entity_type` refs may match zero entities (empty result); `id` and `name` refs that match nothing raise `ReferenceNotFound`.

**Ordering and truncation.** Distance results sort by (distance, name, id). Zone and intersection results sort by (name, id). `filters.max_results` truncates after sorting and adds a warning. Results never depend on input order (tested by permuting the snapshot).

**Relationships.** For each pair of entities with geometry: `intersects` (positive 3D overlap), else `adjacent_to` (distance <= 0.3 m), else `near` (distance <= 3 m). Symmetric relationships are emitted once with the smaller id as source. `on_top_of` is directional (bottom within 0.05 m of the other's top, overlapping footprints). `inside` goes from entity to zone using `fully_inside`. Each relationship has evidence. Thresholds are configurable through `RelationThresholds`. `blocks` needs routing and is not produced yet.

## Query types
| query_type | Status |
|---|---|
| `find_within_distance`, `find_nearest`, `objects_in_zone`, `intersections`, `distance` | implemented |
| `route`, `obstacles_on_route` | not implemented. `UnsupportedQueryType` (API 501) |

`target_entity` omitted means "any entity". For `distance`, the result item describes the `of` object and carries the distance to the target. `intersections` returns targets that positively overlap the `of` entity or zone.

## Known limitations
- Brute-force search, O(n) per query and O(n^2) for relationships (capped at 2000 geometry-bearing entities). Fine for factory-sized worlds; large worlds need a spatial index.
- Axis-aligned boxes only. Rotation is applied when computing a box from points (`calculate_bounding_box`) but a stored `rotation` does not turn the bounding box. Use `footprint` for oriented shapes.
- Distances are horizontal. Multi-level buildings are not modelled.
- No query timeout yet. The entity cap (20 000) bounds the work.
- The engine has no LLM involvement. Routing (`route`, `obstacles_on_route`) is a grid search with blocked zones, and the simulation engine builds on it; neither is described in detail here, see `docs/API.md` and `packages/simulation-engine/README.md`.
