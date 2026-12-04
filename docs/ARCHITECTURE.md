# WORLDOS Architecture (v2, validated)

Status: specification, partly implemented. Built and tested: `packages/contracts`, `spatial-engine` (including routing), `ai-engine`, `simulation-engine`, `world-loader` (GLB only), the API (worlds, entities, zones, queries, `ai-query`, simulations, GLB import) on in-memory or SQLite storage, and the web app. Not built: PostgreSQL/PostGIS, Cognito, S3 and the job queue, the worker as a separate process (the GLB parser runs in a child process of the API instead), splats. Where this document describes those, it is a plan. What runs today is in `docs/API.md`, `docs/SECURITY.md` (section 0) and the ADRs in `docs/decisions/`.

## 1. Principles, ownership, dependency rules

- Modular monolith. One API process, one worker process (same codebase, different command), one web app. No further services.
- The LLM never produces spatial facts. It translates language into a `SpatialQuery` and later describes results. All coordinates, distances and routes come from `worldos_spatial`.
- One computation engine. `worldos_spatial` is the only place spatial results are computed, for queries, relationships and simulations. PostGIS stores and indexes geometry and serves list/filter endpoints. It does not compute query answers. (The earlier draft split computation between PostGIS and Python, which could produce different answers for the same question.)
- Capability-based import: a world records what its source supports (`WorldCapabilities`). Features degrade by capability.

### Directory ownership

| Path | Responsibility | Depends on | Owner |
|---|---|---|---|
| `packages/contracts` | Pydantic models, JSON Schema export. Source of truth for all shapes. | pydantic | Shared. Changes need both teams' review |
| `packages/spatial-engine` | Execute `SpatialQuery`, relationships, routing on a `WorldSnapshot`. Pure, no I/O. | contracts, shapely | Backend |
| `packages/world-loader` | Validate GLB/glTF, extract entities/bounding boxes. Worker only. | contracts, pygltflib | Backend |
| `packages/ai-engine` | NL to `SpatialQuery`, explanation, `LLMProvider` protocol. | contracts | Backend |
| `packages/simulation-engine` | Apply modifications to a snapshot copy, compute metrics. | contracts, spatial-engine | Backend |
| `apps/api` | HTTP, auth, rate limits, persistence, storage, job queue, orchestration. No spatial or AI logic. | all packages | Backend |
| `apps/web` | Rendering, interaction, UI. Talks to the API only. | generated types from `packages/contracts/schema` | Frontend |
| `infrastructure/docker` | Local dev compose, API Dockerfile | | Backend |
| `infrastructure/aws` | Bucket policy, CORS, IAM policy templates, deployment notes | | Backend |
| `tests/` | Cross-package contract tests and shared fixtures (`fixtures/factory`) | | Shared |
| `docs/`, `.kiro/` | Specs, handoff, steering | | Shared |

Import rules (enforced by review and a test in `tests/`):
- `ai-engine` must not import `spatial-engine`, and `spatial-engine` must not import `ai-engine`.
- Packages never import from `apps/`.
- `apps/web` never imports Python-defined shapes by hand. It generates types from `schema/*.json`.
- Only `apps/api` touches the database, S3 and Cognito.

`packages/contracts` is an addition to the requested layout. It is justified because `ai-engine` and `spatial-engine` must share the query shape without importing each other, and the web app needs one schema source.

## 2. Pipelines and format capabilities

| Pipeline | Input | Output | Runs in |
|---|---|---|---|
| Visual rendering | GLB/glTF or splat | Asset delivered via signed CloudFront/S3 URL | Browser (Three.js, Spark.js) |
| Geometry processing | validated GLB/glTF | Entities with position, rotation, bounding box, footprint | worker (`world-loader`) |
| Semantic understanding | node names, glTF `extras`, user edits | `entity_type`, confidence, source | worker (rules), user (review) |
| Spatial reasoning | snapshot of entities + zones | query results, relationships, simulations | API (`spatial-engine`) |

| Capability | GLB/glTF | Gaussian splat |
|---|---|---|
| Render | yes | yes (Spark.js, where compatible) |
| Metric coordinates | yes (glTF is meters; `unit_scale_applied` recorded) | no. User must calibrate |
| Object boundaries | per node/mesh | no |
| Collision geometry | from meshes | no. Needs a proxy GLB or user-drawn entities |
| Semantics | node names/extras only | none |

Rules:
- Splat-only worlds have `render=true` and everything else false until a `proxy_glb` asset is linked (its transform aligns it to the splat) or entities are drawn by the user. Spatial endpoints return `409 capability_missing` for them.
- Semantic labelling is rule based in the MVP (class dictionary applied to node names/extras, confidence 0.9 on exact match, `source="rule"`). Vision labelling is **post-MVP**. The earlier draft assumed server-side rendering of views, which needs headless GPU rendering and is not justified for MVP. If added, the browser renders views and uploads them.
- `source="user"` values are never overwritten by automated passes.

## 3. Asset lifecycle

```
POST assets (API) -> presigned POST to quarantine/{world_id}/{asset_id}   status: pending_upload
client uploads directly to S3                                             status: quarantined
POST assets/{id}/complete -> job queued                                    status: validating
worker: validate, hash, parse, extract entities                            
  ok     -> copy to worlds/{world_id}/{asset_id}/{sha256}, delete quarantine  status: ready
  reject -> delete quarantine object, store reason                          status: rejected
```
- Clients can only write to `quarantine/` with a presigned POST that fixes key, content-length range and content type. Only the worker role can read `quarantine/` and write `worlds/`.
- Clients read assets through short-lived signed URLs (CloudFront signed URL in AWS, presigned GET locally). The bucket is private.
- Deleting a world deletes its DB rows and `worlds/{world_id}/` objects in a job. Quarantine objects older than 24 h are removed by an S3 lifecycle rule.
- `jobs` is a Postgres table claimed with `SELECT ... FOR UPDATE SKIP LOCKED`, with attempt count, timeout and a dead-letter status. Behind a `JobQueue` interface so SQS can replace it.

## 4. world-loader (interface)

```python
def validate_asset(path: Path, kind: AssetKind, limits: LoadLimits) -> ValidationReport   # no parsing of geometry beyond headers
def extract_entities(path: Path, world_id: UUID, rules: ClassRules) -> ExtractionResult   # entities, bounds, warnings
```
- Validation: magic bytes (`glTF` header, version 2) or JSON for `.gltf`; declared length equals file length; reject external URIs and `data:` URIs over 1 MiB; limits on node count (20 000), triangle count (5 000 000), texture dimensions and accessor ranges; reject extensions not on an allow list (Draco and meshopt allowed).
- Every call runs in a child process with a wall-clock timeout (60 s) and memory limit (Linux `RLIMIT_AS`), so a hostile file cannot hang or exhaust the worker.
- Bounding boxes are computed in world space from node transforms and mesh accessors min/max (exact for the AABB of transformed corners). Footprint is the convex hull of the mesh vertices projected to XZ, simplified to at most 64 points, or the box rectangle when unavailable.
- Output entities have `source="gltf_node"` (geometry) and `source="rule"` for class labels.
- Capability derivation: `render` true if validated; `metric_scale` true for glTF; `entities` true if at least one entity has a bounding box; `collision` true if more than 50 percent of entities flagged as obstacles have footprints or boxes; `semantics` from the share of entities with a non-`unknown` type (none = 0, partial < 80 percent, full otherwise).

## 5. spatial-engine (interface)

```python
@dataclass(frozen=True)
class WorldSnapshot:            # immutable, canonical JSON -> sha256 = snapshot_hash
    world_id: UUID; world_version: int
    entities: tuple[SpatialEntity, ...]; zones: tuple[Zone, ...]
    nav: NavConfig              # bounds, grid_cell_m, agent_radius_m

class SpatialEngine:
    def __init__(self, snapshot: WorldSnapshot) -> None: ...
    def resolve(self, ref: Ref) -> list[Resolved]                       # entity/zone candidates
    def execute(self, query: SpatialQuery) -> QueryResult              # raises AmbiguousReference, NotFound, CapabilityMissing
    def relationships(self, thresholds: RelationThresholds) -> list[SpatialRelationship]
    def route(self, origin: Resolved, destination: Resolved, agent_radius_m: float) -> Route | None
    def with_modifications(self, mods: Sequence[Modification]) -> "SpatialEngine"   # returns a new engine, never mutates
```
Behaviours that must be fixed in code and tests:
- Geometry: footprint polygon per entity (footprint, else bounding-box rectangle) in the XZ plane via shapely. Vertical overlap uses `bounding_box.min.y/max.y`. Engine uses a shapely `STRtree` for candidate search.
- Distance: `footprint` = minimum distance between footprints (0 if touching or overlapping); `centroid` = distance between `position` projected to XZ. Result states the measure used. Vertical distance is ignored in MVP and noted in `warnings`.
- Entities with `bounding_box is None` and `footprint is None` are never used geometrically. They appear in `excluded` with `no_geometry` when they would otherwise match by type/name. `min_confidence` filter excludes `confidence is None` entities and reports `unknown_confidence`.
- Reference resolution: `*_id` must exist. `*_name` is a case-insensitive exact match, then an unambiguous prefix match. Multiple matches where one is required raise `AmbiguousReference` with candidates. `entity_type` refs may match many.
- Ordering is deterministic: by distance, then name, then id. Floats are rounded to 1e-6 in outputs.
- Routing: grid covering `nav.bounds` at `grid_cell_m` (default 0.25 m). Cell blocked if it intersects an obstacle footprint buffered by `agent_radius_m`, or a blocked zone. Origin/destination cells are the nearest free cells to the entity's footprint boundary. 8-connected A* with octile heuristic, tie-break by (f, h, cell index) so results are deterministic. `nav.bounds` = union of entity footprints expanded by 1 m unless an entity of type `floor` exists. Path is simplified by line-of-sight smoothing.
- Relationships: `near` (footprint distance <= `near_m`, default 3), `inside` (entity within zone), `adjacent_to` (distance <= 0.3), `intersects` (footprints overlap and vertical ranges overlap), `blocks` (entity footprint intersects a route corridor). Each carries `Evidence`.
- Limits: `max_results`, candidate-count cap (50 000), cooperative timeout checks in grid search.

PostGIS role: persistence of `position`, `bbox`, `footprint`; GiST index for `GET /entities?bbox=` and for loading the snapshot. A differential test in `tests/` compares engine distances to `ST_Distance` on the fixture to detect drift.

## 6. ai-engine (interface)

```python
def translate(question: str, catalog: EntityCatalog, provider: LLMProvider) -> Translation
# Translation = Ok(query: SpatialQuery) | NeedsClarification(question: str) | Unsupported(reason: str)
def explain(result: QueryResult, question: str, provider: LLMProvider) -> str
```
- `EntityCatalog` is supplied by the API: entity types in the world and a capped list of `(id, name, type)`. The engine does not touch spatial-engine or the database.
- The LLM response is parsed only through `SpatialQuery.model_validate`. Failure triggers at most one repair retry with the validation error, then returns `Unsupported`.
- Entity names and any user text go into the prompt as quoted data fields in a separate block. The system prompt states they are data. No tools beyond the output schema are given to the model.
- There is one execution path. `POST /ai-query` calls `translate`, then the same `run_query()` function used by `POST /queries`. Validation (contract, reference resolution, capability check, limits) lives in `run_query()`, so the LLM has no path around it.
- `explain` receives only the serialized `QueryResult` and must state numbers as given. The response always includes the structured result. Explanations are non-authoritative and the UI labels them as generated.
- Provider adapters live in `packages/ai-engine/worldos_ai/providers/` (none chosen yet, see section 12). A `FakeProvider` with canned outputs is required for tests so CI never calls a network.
- Every request is logged in `query_log` (question, produced query, status, token counts). Question text is user data and is retained per the retention setting.

## 7. simulation-engine (interface)

```python
def run(snapshot: WorldSnapshot, request: SimulationRequest) -> Simulation
```
- Reproducibility: the result is a pure function of snapshot, modifications, parameters, seed and engine versions. The API stores the snapshot as canonical JSON at `snapshots/{sha256}.json` (immutable, content addressed) and records `snapshot_hash` and `engine_versions`. `results_hash` is the sha256 of canonical results JSON. Replaying a stored simulation must reproduce `results_hash` (tested).
- Modifications operate on an engine copy (`with_modifications`). The stored world is never changed.
- Metrics (MVP): for each entity of type `machine` (and each `workstation`), shortest route length to the nearest enabled exit before and after; count of entities with no route after; change in number of blocked relationships. `before`/`after` is `null` when no route exists.
- `assumptions` are produced by code: agent radius, grid size, entities ignored for missing geometry, whether capability limits applied.
- `findings` are templated strings generated from metrics (for example "3 machines have no route to an exit after disabling Exit A"). They are not LLM output. An LLM may rephrase them via `explain` later.
- Execution is synchronous within the request for MVP, bounded by `query_timeout_ms * 6`. If it exceeds that, the API returns `408`/`503 problem` and a job-based flow is a post-MVP change.

## 8. API app responsibilities
- Routers are thin: parse with contracts models, authorize, call a service, return contracts models.
- Services: `WorldService`, `EntityService`, `QueryService.run_query`, `AiQueryService`, `SimulationService`, `AssetService`, `SnapshotService` (DB to `WorldSnapshot`, cached by `(world_id, version)`).
- Auth, rate limiting, error mapping to problem+json and request ids live in middleware/dependencies.
- Contracts: see `docs/API_CONTRACT.md`. Data contracts: `docs/DATA_CONTRACTS.md`. Storage schema: `docs/DATA_MODEL.md`.

## 9. Web app responsibilities
- Render GLB (Three.js), optional splat layer (Spark.js), highlight/marker/route/zone layers.
- Build an `entityId -> Object3D` index on load using `source_node` from entity data.
- Server state in TanStack Query, UI state in Zustand. API types generated from contract schema.
- Offline development mode driven by `tests/fixtures/factory` through a mock API (MSW) so UI work does not wait for the backend.

## 10. Deployment (MVP-sized)
- Local: Postgres/PostGIS in Docker, optional MinIO for S3 behaviour, API and web on the host. No AWS account needed.
- AWS MVP: S3 (private) + CloudFront for web and assets, Cognito user pool, ECS Fargate with two services from one image (`api`, `worker`, desired count 1 each), RDS PostgreSQL single-AZ, Secrets Manager, CloudWatch. Multi-AZ, WAF and autoscaling come after the first users.
- No static AWS keys anywhere. Tasks use IAM roles. See `docs/SECURITY.md` and `infrastructure/aws/`.
- IaC is Terraform and is created in a later phase. Nothing in the repo assumes an account exists.

## 11. Corrections made to the Phase 1 design

| Issue found | Correction |
|---|---|
| Layout `backend/` + `frontend/` did not match the module boundaries | `apps/` + `packages/` layout, plus `packages/contracts` |
| Spatial answers could come from PostGIS or Python (two engines) | One engine (`worldos_spatial`); PostGIS is storage/index |
| NLQ code lived inside the backend app, coupling AI and spatial logic | Separate `ai-engine`, one shared `run_query()` path |
| Query schema was `op`-based and did not match the required `SpatialQuery` shape | Redefined as `query_type`, `target_entity`, `spatial_constraints`, `filters` with cross-field validation |
| Entities used `centroid`/`aabb`/`class`; required contract is `position`/`rotation`/`bounding_box`/`entity_type` | Renamed everywhere; `footprint` kept as optional extra |
| `geom3d PolyhedralSurfaceZ` with n-D GiST was unneeded complexity | Dropped. 2D footprint index plus box columns |
| `pg_trgm` index declared without the extension | Extension added to schema |
| Simulations "on an in-memory copy" with no immutable snapshot, so not reproducible | Content-addressed snapshots, hashes, engine versions |
| Direct upload to final S3 key | Quarantine prefix, validation, then promotion |
| Unvalidated assumption that vision labelling was feasible in the worker | Moved to post-MVP |
| Route planning had no walkable-area, grid, or tie-break definition | Defined in section 5 |
| CORS allowed all methods/headers in the scaffold | Explicit allow lists, wildcard rejected at startup |
| Multi-AZ RDS, Terraform and WAF implied for MVP | Deferred, see section 10 |
| No defined way to represent unknown values | `None` means unknown; exclusion reporting; see `DATA_CONTRACTS.md` |

## 12. Unresolved technical decisions
1. **LLM and vision provider.** The interface is fixed, the vendor is not. Needed before ai-engine integration tests with a real model.
2. **Auth provider details.** Cognito hosted UI vs custom login form in the web app (affects PKCE flow work in `apps/web`).
3. **Floor/bounds source.** Rule: use an entity of type `floor` if present. Real factory scans may lack one, so a world-level `bounds` override may be needed.
4. **Vertical reasoning.** MVP ignores multi-level buildings (distance is horizontal). Decide when a multi-floor model appears.
5. **Splat to proxy alignment.** Manual transform editing is assumed. Automatic registration is out of scope.
6. **Max world size.** Defaults (200 MB GLB, 20 000 nodes) are guesses until a real factory model is measured.
7. **Snapshot cache size.** In-process cache is enough for one API replica. Needs revisiting when scaling beyond one.
8. **Data retention** for `query_log` and uploaded assets.

## 13. Risks
- Poorly named GLB nodes give weak semantics. Mitigation: rule dictionary plus review UI.
- Wrong scale on import. Mitigation: `unit_scale_applied`, measuring tool, calibrate flow.
- LLM schema drift between providers. Mitigation: provider-independent contract, recorded-fixture tests.
- Large GLB load times. Mitigation: Draco/meshopt, CloudFront, LOD later.
- Grid routing cost on large floors. At 40 m x 30 m and 0.25 m cells the grid is 19 200 cells. A 400 m x 300 m floor is 1.9 million cells, which needs hierarchical or coarser cells. The 50 000-candidate and timeout limits protect the API meanwhile.
