# API Contract (v1)

Status: specification, mostly implemented. Implemented: health, worlds (create, list, get, rename, delete), members and roles, the version log, entities, zones, structured queries, `ai-query`, simulations, GLB and self-contained .gltf import by raw body, and Cognito access-token verification. Specified but not built: the S3 presigned upload and asset lifecycle, share links, restoring versions, jobs. See `docs/API.md` for exactly what runs. Shapes are defined in `packages/contracts` and exposed through FastAPI's OpenAPI document at `/api/v1/openapi.json`.

## Conventions
- **Base path:** `/api/v1`. Paths below omit it.
- **Versioning:** URL major version. Within v1 only additive changes. A breaking change creates `/api/v2` and v1 keeps working for at least one release. Responses include `X-API-Version: 1`.
- **Format:** JSON, UTF-8, `Content-Type: application/json`. Max request body 1 MiB (uploads go to S3, not the API).
- **Auth:** `Authorization: Bearer <Cognito access token>` on every endpoint except `GET /health`. Local development may use `WORLDOS_AUTH_MODE=dev` (refused unless `WORLDOS_ENV=local`). Authorization is per world: roles `owner`, `editor`, `viewer`. Viewers can read, query and ask AI questions. Editors can also create entities, zones, imports and simulations. Owners can also rename and delete the world and manage members. Cognito tokens are verified locally against the pool's JWKS (RS256, `iss`, `exp`, `token_use=access`, `client_id`); this is tested with locally generated keys but has not been run against a real Cognito pool. Access to a world the user is not a member of returns `404`, not `403`, so existence is not revealed.
- **Request ids:** server returns `X-Request-ID` (echoes client's if valid) and includes it in errors.
- **Pagination:** cursor based on list endpoints. `?limit=` (1..200, default 50) and `?cursor=` (opaque). Response `{ "items": [...], "next_cursor": "..." | null }`. Ordering is stable (`created_at`, `id`).
- **Rate limits:** per user. Default 120 req/min, `ai-query` 10 req/min, upload requests 20/min. Exceeding returns `429` with `Retry-After`.
- **Idempotency:** `POST` creation endpoints accept an optional `Idempotency-Key` header (24 h window).
- **Errors:** RFC 9457 `application/problem+json`, body = `Problem` contract:

```json
{
  "type": "urn:worldos:error:validation_failed",
  "title": "Request validation failed",
  "status": 422,
  "detail": "bounding_box.min must be <= max on every axis",
  "code": "validation_failed",
  "request_id": "7f1c...",
  "errors": [{"field": "bounding_box", "message": "min must be <= max on every axis", "code": "value_error"}],
  "candidates": []
}
```

| HTTP | code | When |
|---|---|---|
| 400 | `bad_request` | Malformed JSON, bad cursor |
| 401 | `unauthenticated` | Missing/invalid/expired token |
| 403 | `forbidden` | Role too low for an existing, visible world |
| 404 | `not_found` | Resource missing or not visible to the user |
| 408 | `query_timeout` | Engine exceeded its time limit |
| 409 | `capability_missing` | World lacks what the operation needs (for example splat-only world) |
| 409 | `world_not_ready` | World still processing |
| 409 | `conflict` | The owner's membership cannot be changed or removed |
| 413 | `payload_too_large` | Body over limit |
| 415 | `unsupported_media_type` | Import body is not `model/gltf-binary` or `model/gltf+json` |
| 422 | `invalid_asset` | Uploaded model rejected (not a GLB/glTF, external URI, bad lengths, limits) |
| 422 | `validation_failed` | Contract validation failed |
| 422 | `ambiguous_reference` | A name matched several entities. `candidates` lists them |
| 422 | `reference_not_found` | A referenced entity/zone does not exist |
| 422 | `invalid_geometry` | Footprint/zone polygon is not simple, has zero area, too many vertices, or a non-finite coordinate |
| 422 | `missing_geometry` | The anchor of a footprint-measure query has no bounding box or footprint |
| 422 | `invalid_query` | Well-formed but unusable query (for example a zone used as `target_entity`) |
| 422 | `limit_exceeded` | Per-world or per-user limit reached |
| 501 | `not_implemented` | Specified but not built yet (`bbox` filter) |
| 429 | `rate_limited` | Limit exceeded (`Retry-After` header) |
| 502 | `llm_unavailable` | Provider failed or timed out (ai-query only) |
| 503 | `llm_not_configured` | No language model configured (ai-query only) |
| 503 | `llm_rate_limited` | The model provider is rate limiting |
| 503 | `auth_not_configured` | `cognito` mode without pool id and app client id; nothing is let through |
| 503 | `auth_unavailable` | The Cognito signing keys could not be fetched |
| 500 | `internal_error` | Unexpected. No internals leaked |

## Endpoints

### POST /worlds
Creates an empty world. Roles: any authenticated user (becomes owner).
Request (`WorldCreate`):
```json
{"name": "Plant 1", "coordinate_system": {"unit_scale_applied": 1.0}, "metadata": {"site": "Leeds"}}
```
Validation: `name` 1..200 non-blank; metadata <= 16 KiB; at most 100 worlds per user.
`201` Response (`World`) with `Location: /api/v1/worlds/{id}`:
```json
{"id": "6c1e...", "name": "Plant 1", "status": "created", "version": 1, "assets": [],
 "coordinate_system": {"up_axis": "y", "handedness": "right", "unit": "meter", "unit_scale_applied": 1.0},
 "capabilities": {"render": false, "metric_scale": true, "entities": false, "collision": false, "semantics": "none"},
 "metadata": {"site": "Leeds"}, "created_at": "2025-01-01T12:00:00Z"}
```

### GET /worlds
Worlds the user is a member of. Pagination as above. Optional `?status=ready`.
`200`: `{ "items": [World, ...], "next_cursor": null }`

### GET /worlds/{world_id}
`200` `World`. `404` if not a member.

### POST /worlds/{world_id}/entities
Manually creates an entity (user drawn, or for worlds without extractable geometry). Roles: editor, owner. Server sets `id`, `world_id`, `source="user"`, `confidence=1.0`. Increments `world.version`.
Request (`EntityCreate`):
```json
{"name": "Forklift Bay", "entity_type": "obstacle", "position": [12.0, 0.5, 8.0],
 "bounding_box": {"min": [11, 0, 7], "max": [13, 1, 9]}}
```
Validation: contract rules; `bounding_box` must contain `position` (tolerance 1e-6) when both given; footprint must be a simple polygon (<= 1000 vertices); world must not be `processing`; at most 20 000 entities per world; name unique per world is NOT required. The first entity moves a `created` world to `ready`. Every entity or zone creation increments `world.version` and recomputes `capabilities` from the stored data.
`201` `SpatialEntity`. Errors: 404, 403 (viewer), 409 `world_not_ready`, 422.

### GET /worlds/{world_id}/entities
Query parameters: `entity_type` (repeatable), `name_contains`, `min_confidence`, `source`, `bbox=minx,minz,maxx,maxz` (footprint intersects), `limit`, `cursor`.
`200` `{ "items": [SpatialEntity], "next_cursor": "..." }`.

### POST /worlds/{world_id}/queries
Executes a structured `SpatialQuery`. Roles: viewer and above. Read-only. This is the single execution path also used by `ai-query`.
Request (`SpatialQuery`):
```json
{"query_type": "find_within_distance",
 "target_entity": {"kind": "entity_type", "value": "machine"},
 "spatial_constraints": [{"kind": "within_distance", "of": {"kind": "entity_name", "value": "Emergency Exit A"}, "distance_m": 5}]}
```
`200` (`QueryResult`):
```json
{"query": { "...": "echo of executed query with defaults filled" },
 "items": [{"entity_id": "00000000-0000-4000-8000-000000000201", "name": "CNC-01", "entity_type": "machine",
            "distance_m": 2.5, "position": [4, 1, 13], "confidence": 0.9}],
 "geometry": {"route": null, "markers": [{"position": [0.25, 1.1, 14], "label": "Emergency Exit A", "entity_id": "00000000-0000-4000-8000-000000000101"}], "zone_footprint": null},
 "excluded": [], "warnings": [],
 "method": {"engine_version": "0.1.0", "world_version": 1, "snapshot_hash": "9a3f...", "distance_measure": "footprint"}}
```
Order of validation: contract (422) -> world visible (404) -> world ready/capability (409) -> reference resolution (422 `reference_not_found`/`ambiguous_reference`) -> execution (408 on timeout). Hard limits: `max_results` <= 200.

### POST /worlds/{world_id}/ai-query
Translates a question into a `SpatialQuery`, then runs it through the same path as `/queries`. Rate limit 10/min/user.
Request (`AiQueryRequest`): `{"question": "Which machine is closest to the main entrance?", "explain": true}`. `question` 3..1000 chars.
`200` (`AiQueryResponse`):
```json
{"status": "ok",
 "query": {"query_type": "find_nearest", "target_entity": {"kind": "entity_type", "value": "machine"},
           "spatial_constraints": [{"kind": "nearest_to", "of": {"kind": "entity_name", "value": "Main Entrance"}, "measure": "footprint"}],
           "filters": {"max_results": 1}},
 "result": { "items": [{"entity_id": "...0204", "name": "Mill-04", "distance_m": 2.5}], "...": "QueryResult" },
 "explanation": "Mill-04 is the closest machine to the Main Entrance, 2.5 m away (footprint distance).",
 "clarification": null, "reason": null}
```
Other statuses: `needs_clarification` (`clarification` set, no `result`), `unsupported` (`reason` set). The LLM output is never returned as a result. If the produced query fails validation after one repair attempt the response is `status="unsupported"`. If the produced query is valid but references an ambiguous or missing entity, the response is `422` as for `/queries`. `explanation` is generated text and is non-authoritative.

### POST /worlds/{world_id}/simulations
Runs a what-if scenario synchronously on a snapshot of the current world version. Roles: editor, owner. Does not modify the world.
Request (`SimulationRequest`):
```json
{"modifications": [{"kind": "disable_exit", "entity": {"kind": "entity_name", "value": "Emergency Exit A"}}],
 "agent_radius_m": 0.4, "grid_cell_m": 0.25, "seed": 0}
```
`201` (`Simulation`):
```json
{"scenario_id": "b2d4...", "world_id": "6c1e...",
 "initial_conditions": {"world_version": 1, "snapshot_hash": "9a3f...", "agent_radius_m": 0.4, "grid_cell_m": 0.25, "seed": 0},
 "modifications": [{"kind": "disable_exit", "entity": {"kind": "entity_name", "value": "Emergency Exit A"}}],
 "results": {"metrics": [{"name": "route_to_nearest_exit_m", "subject": "...0201", "before": 3.1, "after": 41.8, "unit": "m"}],
             "newly_unreachable": [], "affected_entities": ["...0201"],
             "routes": [{"subject_id": "...0201", "subject_name": "CNC-01", "before_exit_id": "...", "before_exit_name": "Exit A",
                         "before_route": [[1.0, 0, 2.0], [4.0, 0, 2.0]], "after_exit_id": "...", "after_exit_name": "Exit B", "after_route": [[1.0, 0, 2.0]]}],
             "findings": ["CNC-01: nearest exit changes from Exit A (3.10 m) to Exit B (41.80 m)."],
             "engine_versions": {"spatial": "0.1.0", "simulation": "0.1.0"}, "results_hash": "c01e..."},
 "status": "completed", "assumptions": ["Agent modeled as a circle of 0.4 m radius", "Grid cell 0.25 m", "1 entity ignored: no geometry"],
 "created_at": "2025-01-01T12:05:00Z"}
```
Validation: references resolvable; at most 50 modifications; `world.capabilities.collision` must be true else `409 capability_missing`. Errors: 404, 403, 408, 409, 422. Implemented: the evaluated objects are entities of type `machine` or `workstation`, the targets are entities of type `exit`; limits 40 objects, 8 exits (`422 limit_exceeded`). `routes` carries the nearest-exit waypoints `[x, 0, z]` before and after, `null` when no route exists. `affected_entities` lists objects whose route got longer, shorter, changed exit or was lost. The stored snapshot is content-addressed by `snapshot_hash`, so a run can be replayed after the world changes. The `Location` header points to the new simulation.

### GET /worlds/{world_id}/simulations
Paginated list of `Simulation` for the world, newest first. Roles: viewer and above. `GET /worlds/{world_id}/simulations/{scenario_id}` returns one.

### PATCH /worlds/{world_id} and DELETE /worlds/{world_id} (implemented)
`PATCH` takes `WorldUpdate` (`name` only, unknown fields rejected) and returns the `World`. `DELETE` returns `204` and removes the world with its entities, zones, simulations, snapshots, members and history. Roles: owner. Non-members get `404`, members with a lower role `403 forbidden`.

### Members (implemented)
- `GET /worlds/{world_id}/members` returns `[Member]` (`user_sub`, `role`), owner first. Roles: viewer and above.
- `PUT /worlds/{world_id}/members/{user_sub}` with `MemberUpdate` (`role`: `editor` or `viewer`) adds or changes a member. Roles: owner. Ownership cannot be granted (`422`); the owner's own entry cannot be changed (`409 conflict`). At most 50 members per world.
- `DELETE /worlds/{world_id}/members/{user_sub}` returns `204`. The owner may remove anyone but themself (`409`); a member may remove only themself.
- `user_sub` is the identity provider's user id (`^[A-Za-z0-9_.:@-]{1,128}$`). There is no lookup by email.

### GET /worlds/{world_id}/versions (implemented)
Paginated `WorldChange` log, newest first: `world_version` after the change, `change` (`created`, `entity_added`, `zone_added`, `assets_imported`, `renamed`, `simulated`), `detail`, `user_sub`, `at`. Roles: viewer and above. It is a log only; restoring an earlier version is not implemented. Entries are written right after the change, not in the same transaction.

### Zones (implemented in milestone 1)
`POST /worlds/{id}/zones` takes `ZoneCreate` (`name`, `kind`, `footprint` 3..1000 `[x, z]` points, `y_min < y_max`, `metadata`), validates that the polygon is simple with positive area, returns `201 Zone`. `GET /worlds/{id}/zones` is paginated.

### Additional endpoints required for the asset lifecycle (not in the requested list)
| Method + path | Purpose | Roles |
|---|---|---|
| `POST /worlds/{id}/assets` body `{kind, filename, size_bytes, content_type}` | Validates extension/size/type, returns `{asset_id, upload: {url, fields}, expires_in}` (presigned POST) | editor, owner |
| `POST /worlds/{id}/assets/{asset_id}/complete` | Marks uploaded, enqueues validation job. `202` | editor, owner |
| `GET /worlds/{id}/assets/{asset_id}/download-url` | Short-lived signed GET URL for ready assets only | viewer+ |
| `GET /jobs/{job_id}` | Job status for a world the user can see | viewer+ |
| `GET /health` | Liveness, unauthenticated, no internals | public |

## Contract testing
- Every example above is also a test fixture under `tests/` and must validate against the contracts models (the factory fixture covers the query examples).
- The API's generated OpenAPI is compared to committed `packages/contracts/schema/` for the shared models in CI.
