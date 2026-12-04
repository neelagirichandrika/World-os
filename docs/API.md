# API: what is implemented now

`docs/API_CONTRACT.md` is the full specification. This page covers only what runs today. The curl examples were captured from a running server (`uvicorn`, dev auth, 2026-12-02); later sections were added as features landed and are covered by the API test suite. Ids, timestamps and hashes differ on every run.

Base path `/api/v1`. Interactive docs at `/api/v1/docs`, OpenAPI at `/api/v1/openapi.json`.

## Status
| Endpoint | Status |
|---|---|
| `GET /health` | implemented |
| `POST /worlds`, `GET /worlds`, `GET /worlds/{id}` | implemented |
| `PATCH /worlds/{id}` (rename), `DELETE /worlds/{id}` (204, removes everything under the world) | implemented, owner only |
| `GET /worlds/{id}/members`, `PUT` and `DELETE /worlds/{id}/members/{user_sub}` | implemented (roles below) |
| `GET /worlds/{id}/versions` | implemented: change log, newest first. Restoring a version is not implemented |
| `POST /worlds/{id}/entities`, `GET /worlds/{id}/entities` | implemented (`bbox` filter returns 501) |
| `POST /worlds/{id}/zones`, `GET /worlds/{id}/zones` | implemented (needed to define zones) |
| `POST /worlds/{id}/queries` | implemented for all 7 query types (a route needs obstacle geometry, otherwise `409 capability_missing`) |
| `POST /worlds/{id}/ai-query` | implemented. Needs a configured model (`WORLDOS_LLM_*`, see DEVELOPMENT.md), otherwise `503 llm_not_configured`. `GET /health` reports `ai: ready \| not_configured` |
| `POST /worlds/{id}/assets` | implemented for GLB (`model/gltf-binary`) and self-contained .gltf (`model/gltf+json`): raw body, parsed in a child process (see "GLB and glTF import" below). The S3 presigned-upload flow is specified, not built |
| `POST /worlds/{id}/simulations`, `GET /worlds/{id}/simulations`, `GET /worlds/{id}/simulations/{scenario_id}` | implemented: synchronous exit-accessibility what-if (see below). Running needs editor or owner |
| splat / Draco / thumbnail upload, jobs, S3 presigned upload | not implemented |

Storage: `WORLDOS_STORAGE_BACKEND=memory` (default, data disappears when the server stops) or `sqlite` (local file at `WORLDOS_SQLITE_PATH`, ADR 0002). PostgreSQL/PostGIS is specified, not implemented.

## Public read-only demo (`WORLDOS_PUBLIC_DEMO=true`)
Off by default and only allowed with `WORLDOS_AUTH_MODE=cognito` (startup fails otherwise). At startup the SYNTHETIC factory (`factory_demo.json`, fixed ids) is stored once, owned by the reserved account `system:public-demo`; `GET /health` then adds `public_demo: "enabled"` and `demo_world_id`.

A request with **no `Authorization` header** acts as an anonymous visitor. A request with any `Authorization` header is verified as usual (bad or expired token: 401; unconfigured pool: 503) and never falls back to the visitor.

| Visitor request | Result |
|---|---|
| `GET /worlds` | only the demo world |
| `GET` the demo world, its entities, zones, members, versions, simulations | 200 |
| `POST /worlds/{demo}/queries` | 200 |
| `POST /worlds/{demo}/simulations` | 201 with results; **nothing is stored** (no simulation record, snapshot or history entry) |
| `POST /worlds/{demo}/ai-query` | 403 (no model calls in the demo) |
| create a world, add entities or zones, import, rename, delete, change or remove members | 403 `forbidden` |
| any other world | 404 |

Visitor queries and simulations share one budget of `WORLDOS_PUBLIC_DEMO_RATE_PER_MINUTE` (default 60) per API process; over it they get `429` with `Retry-After`. The budget is shared, not per address, because addresses behind a proxy can be forged. Registered users are not affected by it. Tests: `apps/api/tests/test_public_demo.py`, including a check that every write route in the OpenAPI document has a visitor test.

## Authentication and roles
- **dev** (`WORLDOS_AUTH_MODE=dev`, allowed only with `WORLDOS_ENV=local`): requests act as `dev-user`; the header `X-Dev-User: alice` switches user. Local use only.
- **cognito** (the default): every protected endpoint needs `Authorization: Bearer <access token>`. Set `WORLDOS_COGNITO_USER_POOL_ID` (for example `eu-west-1_AbC123`) and `WORLDOS_COGNITO_APP_CLIENT_ID`; no AWS credentials are needed. The token is checked against the pool's published keys: RS256 only, signature, issuer, expiry (30 s leeway), `token_use=access`, and `client_id`. Failures are `401 unauthenticated` with `WWW-Authenticate: Bearer`; missing pool settings are `503 auth_not_configured`; an unreachable key set is `503 auth_unavailable`. Tested with locally generated keys (`apps/api/tests/test_cognito_auth.py`); **not run against a real Cognito pool**. The web app has no login screen, so with cognito mode it cannot sign in yet.
- **Roles per world:** owner (creator), editor, viewer. Viewers read, query and ask AI questions; editors also add entities, zones, imports and simulations; the owner also renames, deletes and manages members. Non-members get `404` (same as a missing world), members with too low a role `403 forbidden`.

## Examples (curl, bash-style quoting)
```
curl -s -X POST localhost:8000/api/v1/worlds -H 'Content-Type: application/json' \
  -d '{"name":"Example plant","metadata":{"site":"demo"}}'
```
`201`, header `Location: /api/v1/worlds/{id}`:
```json
{"id": "2623cef7-0f1d-4c8c-9f4f-e897804898fb", "name": "Example plant", "status": "created", "version": 1,
 "assets": [], "coordinate_system": {"up_axis": "y", "handedness": "right", "unit": "meter", "unit_scale_applied": 1.0},
 "capabilities": {"render": false, "metric_scale": true, "entities": false, "collision": false, "semantics": "none"},
 "metadata": {"site": "demo"}, "created_at": "2026-12-02T11:21:26.510994Z"}
```

Create an entity (server sets `id`, `world_id`, `source="user"`, `confidence=1.0`):
```
curl -s -X POST localhost:8000/api/v1/worlds/$WID/entities -H 'Content-Type: application/json' \
  -d '{"name":"Press 1","entity_type":"machine","position":[5,1,5],"bounding_box":{"min":[4,0,4],"max":[6,2,6]}}'
```
`201`:
```json
{"id": "ea52b5af-4779-42c2-aaf9-0f8857c6695a", "world_id": "2623cef7-...", "name": "Press 1", "entity_type": "machine",
 "position": [5.0, 1.0, 5.0], "rotation": [0.0, 0.0, 0.0, 1.0],
 "bounding_box": {"min": [4.0, 0.0, 4.0], "max": [6.0, 2.0, 6.0], "frame": "world"}, "footprint": null,
 "confidence": 1.0, "source": "user", "is_obstacle": true, "source_node": null, "metadata": {}}
```
After the first entity the world is `status: "ready"`, `version` increments on every entity or zone change, and `capabilities.entities`/`collision`/`semantics` are recomputed from the stored data.

Create a zone:
```
curl -s -X POST localhost:8000/api/v1/worlds/$WID/zones -H 'Content-Type: application/json' \
  -d '{"name":"Restricted Zone","kind":"restricted","footprint":[[26,6],[34,6],[34,12],[26,12]],"y_min":0,"y_max":4}'
```

Structured spatial query ("machines within 5 m of the exit"), real response:
```
curl -s -X POST localhost:8000/api/v1/worlds/$WID/queries -H 'Content-Type: application/json' -d '{
  "query_type": "find_within_distance",
  "target_entity": {"kind": "entity_type", "value": "machine"},
  "spatial_constraints": [{"kind": "within_distance", "of": {"kind": "entity_name", "value": "Exit"}, "distance_m": 5}]}'
```
```json
{"query": {"query_type": "find_within_distance", "target_entity": {"kind": "entity_type", "value": "machine"},
           "spatial_constraints": [{"kind": "within_distance", "of": {"kind": "entity_name", "value": "Exit"}, "distance_m": 5.0, "measure": "footprint"}],
           "filters": {"entity_types": null, "name_contains": null, "min_confidence": null, "max_results": 50}},
 "items": [{"entity_id": "ea52b5af-...", "name": "Press 1", "entity_type": "machine", "distance_m": 3.5, "position": [5.0, 1.0, 5.0], "confidence": 1.0}],
 "geometry": {"route": null, "markers": [{"position": [0.25, 1.0, 5.0], "label": "Exit", "entity_id": "a31b3d4d-..."}], "zone_footprint": null},
 "excluded": [], "warnings": [],
 "method": {"engine_version": "0.1.0", "world_version": 3, "snapshot_hash": "034d6f7f85e028abba071d1bca5dfca8b530504a22cef1e5a67bc5d4f0ace036", "distance_measure": "footprint"}}
```
The distance 3.5 is the gap between the Exit's right face (x = 0.5) and Press 1's left face (x = 4).

## The synthetic factory
```
uv run python -m worldos_api.seed_demo          # server must be running with dev auth
```
creates a world from `tests/fixtures/factory/factory_demo.json` (marked synthetic). Answers measured live against that world, matching the hand calculations in the fixture:

| Question | Query | Live result |
|---|---|---|
| Machines within 5 m of the emergency exit | `find_within_distance`, machine, `Emergency Exit`, 5 | Machine A, 2.6 m |
| Machine closest to the entrance | `find_nearest`, machine, `Factory Entrance`, max_results 1 | Machine B, 14.204225 m |
| Objects intersecting the restricted zone | `objects_in_zone`, `Restricted Zone`, `overlaps` | Hazmat Cabinet, Machine C (sensor reported as `no_geometry`) |
| Objects inside the storage zone | `objects_in_zone`, `Storage Zone`, `fully_inside` | Pallet Rack 1, Pallet Rack 2 |
| Objects nearest to Machine A | `find_nearest`, `Machine A`, max_results 3 | Emergency Exit 2.6, Machine B 4.0, Conveyor Belt 4.472136 |

## GLB and glTF import (`POST /worlds/{id}/assets`)
```
curl -s -X POST localhost:8000/api/v1/worlds/$WORLD/assets \
  -H 'Content-Type: model/gltf-binary' --data-binary @apps/web/public/demo/factory_demo.glb
curl -s -X POST localhost:8000/api/v1/worlds/$WORLD/assets \
  -H 'Content-Type: model/gltf+json' --data-binary @scene.gltf     # self-contained .gltf only
```
A `.gltf` (JSON) goes through the same node walk. It must have `asset.version` "2.0", be at most `WORLDOS_MAX_GLTF_BYTES` (20 MiB), and may only use embedded `data:` URIs (which are counted, never decoded); a reference to a separate `.bin` or image file is rejected with `422 invalid_asset`. Roles: editor and owner.
Returns `201 AssetImportResult` (`entities_created`, `entities_without_geometry`, `skipped`, `warnings`, `world`). One entity is created per mesh node, in one atomic write that bumps the world version once.
- Bounds come from the POSITION accessor `min`/`max` and the node transforms (matrix or translation/rotation/scale, composed through the node tree). A node without bounds is created with `bounding_box: null`, never at the origin.
- `source` is `gltf_node`, `source_node` is the node path. A type is guessed from the node name only for a fixed keyword list (machine, exit, conveyor, rack, ...) with `confidence` 0.6; other nodes are `unknown` with `confidence` null. Names are stored as plain text.
- The file is read only in a child process (30 s limit; 1 GiB address-space limit on POSIX), which reads just the GLB header and JSON chunk. It rejects: bad magic or version, lengths that disagree with the file size, JSON over 8 MiB, over 5 000 nodes, trees deeper than 64 or with cycles, and any `uri` in buffers or images. At most 2 000 entities per import.
- `413` over `WORLDOS_MAX_GLB_BYTES` (200 MiB), `415` for another content type, `422 invalid_asset` for a rejected file (message is safe to show).
- The GLB itself is not stored; only the extracted entities are. The browser can still preview a local GLB from Explorer → Layers.

## Errors (problem+json)
Real examples:

Ambiguous name, `422`:
```json
{"type": "urn:worldos:error:ambiguous_reference", "status": 422, "code": "ambiguous_reference",
 "detail": "entity reference 'Machine' matches several objects; use an id", "request_id": "49d055a1f03c...",
 "errors": [], "candidates": [{"id": "0cfbba60-...", "name": "Machine A", "entity_type": "machine"}, "..."]}
```
Invalid input, `422`:
```json
{"type": "urn:worldos:error:validation_failed", "status": 422, "code": "validation_failed",
 "detail": "Input should be greater than 0", "request_id": "a107dcd37c95...",
 "errors": [{"field": "spatial_constraints.0.within_distance.distance_m", "message": "Input should be greater than 0", "code": "greater_than"}],
 "candidates": []}
```
Codes in use: `bad_request` 400, `not_found` 404, `world_not_ready` 409, `capability_missing` 409, `payload_too_large` 413, `unsupported_media_type` 415, `invalid_asset` 422, `rate_limited` 429 (with `Retry-After`), `llm_unavailable` 502, `llm_not_configured` 503, `llm_rate_limited` 503 (with `Retry-After` when the provider sends one), `validation_failed` / `invalid_geometry` / `missing_geometry` / `invalid_query` / `reference_not_found` / `ambiguous_reference` / `limit_exceeded` 422, `not_implemented` / `auth_not_implemented` 501, `internal_error` 500. Every response carries `X-Request-ID` and `X-API-Version`.

## Validation rules in force
- Contracts reject unknown fields, NaN/infinity, blank names (trimmed), bad entity types, non-unit quaternions, `min > max` boxes, polygons with fewer than 3 points, metadata over 16 KiB, bodies over 1 MiB.
- Entities: `position` must lie inside `bounding_box` (1e-6 tolerance); footprints must be simple polygons with at most 1000 vertices; at most 20 000 entities and 2 000 zones per world; at most 100 worlds per user.
- Zones: simple polygon, positive area, `y_min < y_max`.
- Pagination: `limit` 1..200 (default 50), opaque `cursor`, bad cursor is `400`.

## Not implemented yet (from the contract)
Rate limiting on routes other than `ai-query`, `Idempotency-Key`, share links, restoring a version, S3 presigned upload, splat/Draco/thumbnail assets, `.gltf` with external files, the `bbox` entity filter, PostgreSQL/PostGIS storage, a login flow in the web app.
