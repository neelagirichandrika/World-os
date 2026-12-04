# Data Contracts

Source of truth: `packages/contracts/worldos_contracts/` (Pydantic v2). JSON Schema is exported to `packages/contracts/schema/` by `python -m worldos_contracts.export_schema`. The exporter rewrites homogeneous fixed-length tuples from `prefixItems` to `items` + `minItems`/`maxItems`. That is equivalent for validation, and it lets the web generator type positions as `[number, number, number]` instead of `unknown`. This page explains the conventions. If it disagrees with the code, the code wins and this page is a bug.

## Conventions
- **Coordinates:** right-handed, Y-up, meters. `Vec3 = [x, y, z]`. Rotation is a unit quaternion `[x, y, z, w]` (glTF/Three.js order). Footprints are `[x, z]` pairs, counter-clockwise. Bounding boxes are axis-aligned in world space (`frame: "world"`).
- **Units:** all distances are meters. The API never accepts feet or millimeters. Imports record `coordinate_system.unit_scale_applied`.
- **IDs:** UUID strings. **Timestamps:** RFC 3339 with timezone (UTC).
- **Names:** `name` fields are trimmed; blank is rejected; max 200 characters.
- **Strictness:** unknown JSON fields are rejected (`extra="forbid"`). NaN and infinity are rejected. Metadata is limited to 16 KiB serialized.
- **Entity types:** lowercase snake_case, 2 to 40 characters. Recommended vocabulary: `machine`, `workstation`, `conveyor`, `shelf`, `exit`, `entrance`, `door`, `wall`, `floor`, `obstacle`, `unknown`. The vocabulary is configuration, not an enum, so new types need no contract change.

## Missing and uncertain values

| Situation | Representation |
|---|---|
| Value unknown | `null` (or omitted). Never `0`, `""` or a sentinel |
| Geometry unknown | `bounding_box: null`, `footprint: null`. Entity is excluded from geometric operations and listed in `QueryResult.excluded` (`no_geometry`) |
| Confidence unknown | `confidence: null`. A `min_confidence` filter excludes these (`unknown_confidence`) |
| Confidence low | `0 <= confidence <= 1`. Filtered by `filters.min_confidence`; entities below it are listed as `low_confidence` |
| Origin of a value | `source`: `gltf_node`, `rule`, `vision`, `user`, `import`. `user` is authoritative and never overwritten |
| Metric not computable | `null` in `Metric.before/after` |
| Result not available | `Simulation.results: null` |
| Required value | `position` is always required. Clients must not send `[0,0,0]` to mean "unknown" |

## Models

### World
| Field | Type | Notes |
|---|---|---|
| id | uuid | |
| name | string 1..200 | trimmed, not blank |
| status | `created`/`processing`/`ready`/`failed` | |
| version | int >= 1 | increments on entity/zone edits |
| assets | AssetRef[] | `asset_id`, `kind`, `status`, `size_bytes?`, `sha256?`, `transform`, `rejection_reason?` |
| coordinate_system | CoordinateSystem | `up_axis=y`, `handedness=right`, `unit=meter`, `unit_scale_applied` |
| capabilities | WorldCapabilities | `render`, `metric_scale`, `entities`, `collision`, `semantics` |
| metadata | object | free JSON, <= 16 KiB |
| created_at | datetime | |

### SpatialEntity
`id`, `world_id`, `name` (1..200), `entity_type`, `position` (Vec3, required), `rotation` (unit quaternion, default identity), `bounding_box?`, `footprint?` (>= 3 points), `confidence?` (0..1), `source`, `is_obstacle` (default true), `source_node?`, `metadata`.

### Zone
`id`, `world_id`, `name`, `kind` (`work_area`/`restricted`/`walkway`/`exit_zone`/`custom`), `footprint` (simple polygon, >= 3 points), `y_min < y_max`, `source`, `metadata`. `ZoneCreate` is the request body. Polygons are validated as simple with positive area (engine function `validate_zone_geometry`) before storage.

### SpatialRelationship
`source_entity`, `target_entity`, `target_kind` (`entity`/`zone`), `relationship_type` (`near`, `inside`, `adjacent_to`, `on_top_of`, `intersects`, `blocks`), `distance?` (m), `evidence[]` (at least one: `method`, `threshold_m?`, `detail?`), `world_version`. Evidence is always from deterministic computation.

### SpatialQuery
```json
{
  "query_type": "find_within_distance",
  "target_entity": {"kind": "entity_type", "value": "machine"},
  "spatial_constraints": [
    {"kind": "within_distance", "of": {"kind": "entity_name", "value": "Emergency Exit A"}, "distance_m": 5, "measure": "footprint"}
  ],
  "filters": {"entity_types": null, "name_contains": null, "min_confidence": null, "max_results": 50}
}
```
- `target_entity`: what is searched for. `null` means any entity (allowed for every type except `distance`, and `route` where it must be null).
- `Ref = {kind: entity_id|entity_name|entity_type|zone_id|zone_name, value}`.

| query_type | target_entity | required constraint (exactly one) | optional |
|---|---|---|---|
| `find_within_distance` | optional | `within_distance` {of, distance_m (0,1000], measure} | `exclude` |
| `find_nearest` | optional | `nearest_to` {of, measure}; count = `filters.max_results` | `exclude` |
| `objects_in_zone` | optional | `inside_zone` {zone, mode: fully_inside/overlaps/centroid_inside} | `exclude` |
| `route` | must be null | `route_between` {origin, destination, agent_radius_m (0,5]} | |
| `obstacles_on_route` | optional | `route_between` | `exclude` |
| `intersections` | optional | `intersects_with` {of: entity or zone}. Returns targets that positively overlap `of` | `exclude` |
| `distance` | required (exactly one entity A) | `distance_to` {of: entity or zone, measure}. The single result item describes `of` and carries the distance | |

The model validator enforces this table. `within_distance.of`, `nearest_to.of`, `distance_to.of` and `intersects_with.of` accept entity or zone references. Examples are in `tests/fixtures/factory/world.json` (`expected_queries`) and the five demonstration questions in `docs/API.md`.

### QueryResult
`query` (the executed query), `items[]` (`entity_id`, `name`, `entity_type`, `distance_m?`, `position`, `confidence?`), `geometry` (`route?` Vec3[], `markers[]`, `zone_footprint?`), `excluded[]` (`entity_id`, `reason`), `warnings[]`, `method` (`engine_version`, `world_version`, `snapshot_hash`, `distance_measure?`).

### Simulation
- `SimulationRequest`: `modifications[]` (1..50), `agent_radius_m`, `grid_cell_m`, `seed`.
- Modification kinds: `remove_entity {entity}`, `move_entity {entity, new_position}`, `block_zone {zone}`, `disable_exit {entity}`.
- `Member`: `user_sub` (`^[A-Za-z0-9_.:@-]{1,128}$`), `role` (`owner` | `editor` | `viewer`). `MemberUpdate`: `role` (`editor` | `viewer`).
- `WorldChange`: `world_version` (>= 1), `change` (`created` | `entity_added` | `zone_added` | `assets_imported` | `renamed` | `simulated`), `detail?` (<= 300 chars), `user_sub`, `at` (aware datetime).
- `WorldUpdate`: `name`. `AssetImportResult`: `entities_created`, `entities_without_geometry`, `skipped`, `warnings[]`, `world`.
- `Simulation`: `scenario_id`, `world_id`, `initial_conditions` (`world_version`, `snapshot_hash`, `agent_radius_m`, `grid_cell_m`, `seed`), `modifications`, `results?` (`metrics[]`, `newly_unreachable[]`, `affected_entities[]`, `routes[]` of `RouteComparison {subject_id, subject_name, before/after_exit_id, before/after_exit_name, before/after_route}`, `findings[]`, `engine_versions`, `results_hash`), `status`, `assumptions[]` (engine generated), `created_at`.

## Change policy
- Additive changes (new optional field, new enum value in a response) are minor. Update the schema, regenerate web types, note in `docs/CHANGELOG.md` when it exists.
- Breaking changes (rename, removal, new required field, tighter validation on existing input) need a new API version.
- CI runs `export_schema --check`, which fails if committed schema files are stale.
