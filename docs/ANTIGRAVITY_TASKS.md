# Antigravity Tasks: web app

Scope: `apps/web` only. Do not edit `packages/*` or `apps/api`; request contract changes from the backend owner.
Read first: `docs/ARCHITECTURE.md` (sections 1, 2, 9), `docs/DATA_CONTRACTS.md`, `docs/API_CONTRACT.md`, `docs/SECURITY.md` (sections 5, 6), `.kiro/steering/typescript.md`.
Shared contracts: generated types in `src/api/generated/` come from `packages/contracts/schema/*.json` (`npm run gen:types`). Never hand-write types that exist there. Shared fixture: `tests/fixtures/factory/world.json`.
Conventions that must match the backend: Y-up, right-handed, meters; quaternion `[x,y,z,w]`; footprints `[x,z]`; `null` means unknown; distance measure is stated in `QueryResult.method`.
Every task ends with `npm run typecheck`, `npm run format:check`, `npm run build` passing, plus unit tests where logic exists.

Dependency overview:
```
(B0 from CODEX_TASKS) -> W1 -> W2 -> W3 -> W6
W1 -> W4 (needs B6 for real assets) ; W2 -> W5 (needs B4) ; W3 -> W7 (needs B8) ; W4 -> W8
```
Tasks W1 to W3 run against the mock API, so they do not wait for the backend beyond B0.

## Status (frontend milestone 1)
Evidence for every "done" item: `npm test` (25 unit tests) and `npm run test:e2e` (23 browser checks against the real backend, passing in three consecutive runs). See `docs/WEB.md`.

| Task | Status |
|---|---|
| W1 | **Done, with one deviation.** Typed client, layered Three.js scene, picking, inspector and entity index all work. **No MSW mock server:** backend B1/B4/B5 already existed, so the app runs against the real API. The demo factory is created through `POST /worlds`, `/zones` and `/entities`. Criterion 2 holds: 10 boxes plus the hollow "no geometry" marker for the sensor, and 3 zones |
| W2 | **Done.** Design tokens, buttons, badges, notices, empty and error states, and a three-column explorer layout. Restyled at the user's request from the dark navy theme to a printed field-journal look (see `docs/WEB.md`, Visual design). CSS approach: one global stylesheet with tokens (`src/styles`), no UI framework. Main text pairs meet WCAG AA by calculation; there has been no full audit |
| W3 | **Done.** Items, markers, zone outline and backend routes are drawn (checked in the browser suite). Ambiguous references are shown with candidates. Choosing a candidate selects the object; re-running the query from it is not built |
| W4 | **Partly done.** `ModelLayer` loads GLB/glTF from a local file or the bundled synthetic GLB, blocks cross-origin sub-resources, and reports a broken file as an error. **Not done:** signed-URL loading (needs B6), Draco/meshopt decoders, the 100 MB performance measurement |
| W5 | **Partly done.** No login (Cognito is not built, dev auth only). GLB import works through `POST /assets` with a file picker in the Import dialog. Not done: signed-URL upload, `.gltf` |
| W6 | **Done and verified with a real model.** The command bar calls `POST /ai-query` when the route exists and `/health` reports a configured model. Shows understood-as, the labelled answer, evidence, assumptions, warnings, matched objects and candidates; clarify, unsupported, not-configured and rate-limit states. Browser suite asks real questions |
| W7 | **Done.** Scenario builder, preview, run, metrics table with "no route" for null, before/after routes drawn in 3D, findings, assumptions, history that reopens stored results. Verified against the real backend in the browser suite |
| W8 | Not started |

---
## W1. Viewer shell and mock API (first implementation task)
Depends: B0 (generated schema). Add `src/api/` typed client, MSW mock server serving the factory fixture (`/worlds`, `/worlds/{id}`, `/worlds/{id}/entities`, `/worlds/{id}/zones`) selected by `VITE_API_MODE=mock`. Build `SceneView` into layered Three.js scene with orbit controls, and a `FixtureWorldLayer` that renders each entity's `bounding_box` as a box mesh (colored by `entity_type`) and zones as translucent floor polygons. Entity picking (raycast) selects an entity and shows a detail panel (name, type, position, confidence, source, `null` shown as "unknown").
Acceptance criteria:
1. `npm run gen:types` output is used; no hand-written duplicates of contract types.
2. Loading the mock world displays 9 boxes (3 doors/entrances, 6 machines) and one zone; the "Legacy Tag" entity (no geometry) appears in an entity list but not in the 3D scene, with a visible "no geometry" marker in the list.
3. Click on a box selects it; click on empty space clears selection; selected box is visibly highlighted.
4. Camera frames the world on load; resizing the window resizes the canvas without distortion.
5. Unmounting the scene disposes renderer, geometries, materials (verified by a unit test with spy counts or a documented manual check).
6. An `entityId -> Object3D` index exists and is unit tested.
7. With `VITE_API_MODE` unset the client targets `/api/v1` via the Vite proxy.

## W2. Layout and design system
Depends: W1. Create a small design system in `src/ui/`: tokens (color, spacing, type), dark theme, components: Button, IconButton (labelled), Panel, Tabs, List, Badge, Spinner, Toast, ErrorBanner (renders `Problem`). App layout: top bar, left entity/zone list, center viewport, right inspector with tabs (Selection, Query, Simulation). Decision to record in the PR: CSS approach (CSS modules recommended, no heavy UI framework unless justified).
Acceptance criteria: keyboard navigation reaches all controls with visible focus; contrast meets WCAG AA for text; layout works at 1280x720 and 1920x1080; `ErrorBanner` displays `title`, `detail`, `request_id` from a `Problem`; loading, empty and error states exist for every list.

## W3. Query visualization layers
Depends: W2 (real endpoint later from B5). Implement `HighlightLayer`, `MarkerLayer`, `RouteLayer`, `ZoneLayer` driven only by `QueryResult` (`items`, `geometry.markers`, `geometry.route`, `geometry.zone_footprint`). Add a structured query form (query_type, target, constraints) posting to `/worlds/{id}/queries`, and a results list with distance and measure.
Acceptance criteria:
1. Using mock responses built from the fixture `expected_queries`, the four non-route queries highlight exactly the expected entities; clicking a result item focuses the camera on it.
2. Route polyline renders from `geometry.route` and shows total length computed from the points; a `null` route shows a "no route" message.
3. `excluded` entries are listed with reason text ("no geometry", "confidence unknown", "confidence below threshold").
4. `warnings` are displayed. Clearing results removes all layers and disposes their resources.
5. `422 ambiguous_reference` displays the `candidates` as selectable choices that re-run the query with `entity_id` refs.
6. The UI never computes distances or containment itself.

## W4. GLB layer and secure asset loading
Depends: W1; real data needs B6. `ModelLayer` loads a GLB from a signed URL returned by `/assets/{id}/download-url`. Use `GLTFLoader` with Draco/meshopt decoders bundled locally. Block resolution of any URL that is not the signed asset URL. Map `source_node` to meshes to build the entity index. Fixture GLB `tests/fixtures/factory/factory.glb` arrives with B6; until then use any local test GLB with matching node names.
Acceptance criteria: model and entity boxes align (visual overlay toggle shows boxes over the model within 1e-3 m for the fixture); an external URI inside a test glTF is not fetched (unit test with loader manager); load progress and failure states shown; dispose on unmount; large model (100 MB test file) does not block the UI thread for more than 100 ms per frame during load (documented measurement).

## W5. Auth, worlds, and upload UI
Depends: W2, B4, B6. Cognito login (decision pending: hosted UI with PKCE recommended), token storage in memory (no localStorage for access tokens), world list/create, asset upload with presigned POST (progress, size and extension pre-checks that mirror the server limits, server remains authoritative), job status polling.
Acceptance criteria: 401 triggers re-authentication; upload rejects unsupported extension and oversize before sending; rejected asset shows the server's `rejection_reason`; no token appears in console logs or URLs; viewer role hides edit controls (server still enforces).

## W6. Natural-language query UI
Depends: W3, B7. Question input posting to `/ai-query`. Show the translated `SpatialQuery` in a readable, editable form ("what was asked"), the structured result, and the optional explanation labelled "generated explanation". Handle `needs_clarification` (show the question, accept answer, resubmit) and `unsupported` (show reason). Respect 429 with a countdown.
Acceptance criteria: with mock responses for the five product questions, results render through the W3 layers; explanation text is visually secondary to the structured result; editing the translated query and re-running uses `/queries`; empty/too-short question blocked client-side (3 to 1000 chars); no LLM output is parsed by the client, only contract fields.

## W7. Simulation UI
Depends: W3, B8. Scenario builder for the four modification kinds with entity pickers (click in 3D or choose in list), run via `/simulations`, results view with before/after metrics table, `newly_unreachable` highlighted in 3D, assumptions and findings shown, history list from `GET /simulations`.
Acceptance criteria: `null` metrics render as "no route" (not 0); `assumptions` always visible with results; run button disabled while pending; `409 capability_missing` shows a clear explanation; replaying a past scenario from history displays stored results without re-running.

## W8. Gaussian splat layer
Depends: W4. `SplatLayer` using Spark.js where compatible, aligned by asset `transform`; transform editing UI for proxy GLB alignment; capability banner for splat-only worlds ("view only: no spatial queries until a proxy model is linked").
Acceptance criteria: splat and GLB render together with independent visibility toggles; splat-only world disables query and simulation panels with the reason from `capabilities`; compatibility fallback message when WebGL features needed by Spark.js are missing.

---
## Open decisions affecting the web app
- Cognito hosted UI vs custom login form (W5). CSS approach and any component library (W2). Spark.js version and compatibility range (W8).
