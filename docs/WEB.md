# Web app (implemented)

`apps/web`: React 18, TypeScript (strict), Vite 5, Three.js 0.170, TanStack Query, Zustand, React Router, lucide icons, self-hosted fonts (IBM Plex Mono for text, Archivo Black for poster headings, Shrikhand for the wordmark).

## Visual design
The look is a printed field journal: cream paper with grain and a dot grid, ink outlines, hot pink and forest green accents, and risograph-style offset shadows. Other features:
- Folder tabs on the inspector.
- Pill-shaped chips and buttons.
- Ruled key/value rows.
- A rubber-stamp logo.

The tokens are in `src/styles/tokens.css`, with the same token names as before, so components needed no layout changes. The 3D scene uses the same palette (`src/scene/theme.ts`) with neutral tone mapping and warm lighting.

Contrast was checked by calculation against WCAG AA (4.5:1) for the main text pairs:
- Small text on pink fills is ink, not white.
- Pink text uses `--accent-ink` (#9e1c5b), not the fill pink (#ec4f97). Status per task: `docs/ANTIGRAVITY_TASKS.md`.

## Screens
| Route | Screen | Backend calls |
|---|---|---|
| `/` | Home: world library, recent environments (local), recent simulations, system activity, import and new-workspace dialogs | `GET /health`, `GET /openapi.json`, `GET /worlds` |
| `/worlds/:id` | Explorer: hierarchy, 3D viewport, inspector / queries / layers tabs, activity timeline, command bar | `GET /worlds/{id}`, `/entities`, `/zones`, `POST /queries` |
| `/worlds/:id/simulate` | Simulation workspace: suggested scenarios built from the world's walkways and exits, scenario builder (walkway zones listed first), before/after preview, run (with the reason shown whenever it is disabled), metrics table, route comparison drawn in 3D (grey = before, pink = selected state), findings and assumptions, history that reopens stored results without re-running (signed-in only; public-demo results are not saved) | `POST /simulations`, `GET /simulations` |
| `/worlds/:id/manage` | World details, capabilities, rename, delete, history, sharing, import; an Entities section (table of every entity, plus an Add entity form: name, type, position, optional size, obstacle flag, checked against the `EntityCreate` rules before sending; the API's 403 or 422 is shown as returned); a Zones table and Add zone form. Entities cannot be edited or deleted because the API has no endpoint for it. In the public demo a read-only version with creation explained as off | `GET /worlds/{id}`, `/entities`, `/zones`, `/versions`, `PATCH`, `DELETE`, `POST /entities`, `POST /zones` |

## Rules the code follows
- **No fabricated data.** Every entity, distance, match and exclusion shown comes from an API response. The browser never computes a spatial answer. It only draws, picks and frames the camera.
- **Feature detection.** `useFeatures()` reads the live OpenAPI document and `GET /health`. AI queries are enabled only when the route exists and the server reports `ai: ready`; simulations, rename, version history, sharing and upload are enabled only when their route exists. Otherwise the UI names the missing endpoint or says no model is configured. A question typed while no model is configured is not sent anywhere (the e2e suite checks this when the server reports `ai: not_configured`).
- **AI answers are labelled.** The result card shows how the question was understood (derived from the validated query, not from the model), the answer text with its source (written by the engine, or by the model and checked against the result), evidence lines, assumptions, warnings, matched objects you can click, and "did you mean" candidates for ambiguous names. `needs_clarification` and `unsupported` answers are shown as such and never as results.
- **Unknown is not zero.** `null` values render as "unknown". Entities without a bounding box are drawn as a hollow marker, are labelled "no geometry", and use the centroid measure in the inspector.
- **One HTTP module.** `src/api/client.ts` handles base URL, problem+json errors (`ApiError` with status, code, request id, field errors), network failures and cursor pagination.
- **Contract types are generated.** `src/api/generated/` comes from `npm run gen:types`. The schema exporter rewrites fixed-length tuples so positions type as `[number, number, number]`.

## 3D engine (`src/scene`)
`SceneEngine` is framework-independent. React talks to it through `setWorld`, `setContent` and camera methods.
- **Layers:** ground and grid, zones, query-zone outline, entities, model, overlays (selection, hover, query highlight, scenario), markers, route, labels. Each layer owns and disposes its GPU resources.
- **Controls:**
  - Orbit drag, right-drag pan, wheel zoom, WASD and arrow-key movement, Q/E for down/up, Shift for faster.
  - F focuses the selection, R frames the world, Esc clears.
  - The camera can't go below the floor.
- **Picking and readouts:** a click without dragging selects, and hover shows a pointer cursor and a label. A readout shows ground X/Z under the pointer and the camera position.
- **Rendering:** on demand. An idle viewport does not re-render. Content changes are applied incrementally, so hovering does not rebuild geometry.
- **Cleanup:** the viewport is keyed by world id, so switching worlds disposes the renderer, controls, listeners and every layer, then builds a fresh one. The e2e suite checks that 12 round trips leave zero live engines.
- **glTF:**
  - Display only. Sub-resources are restricted to blob:, data: and same-origin URLs.
  - Draco and meshopt files are not supported yet.
  - The bundled `public/demo/factory_demo.glb` is synthetic, generated from the fixture.

## Procedural factory model
For worlds with machines, conveyors or racks, the viewport adds decoration built from the entity bounding boxes (`src/scene/factory.ts`, pure and unit-tested): a floor slab and translucent perimeter walls, machine plinths, control cabinets and beacons, conveyor rollers, rails and legs, rack uprights and shelves, exit and entrance signs, cart wheels. A note in the viewport says "Procedural demonstration model". It is decoration only: parts are not pickable, and queries, routes and simulations use the stored entity geometry, never these parts. The Factory toolbar button turns it off.

## Configuration
`apps/web/.env.example`: `VITE_API_BASE_URL` (default `/api/v1`), `VITE_API_PROXY_TARGET` (dev/preview proxy, default `http://127.0.0.1:8000`), `VITE_DEV_USER` (dev-auth backends only). `VITE_EXPOSE_TEST_HOOKS=true` exposes the engine on `window` for the e2e suite. Use it for test builds only.

## Tests
- `npm test`: 73 vitest unit tests covering the Add entity form checks (`lib/entityForm.ts`), the API client (errors, network failure, pagination, missing-endpoint detection), query builders and suggestions, formatting, simulation preview and metric comparison, feature detection, the store, the AI response mapping (`lib/ai.ts`: not-configured, clarify, unsupported, Retry-After, no raw server text) and the procedural factory parts (`scene/factory.ts`).
- `npm run scan:bundle`: fails if `dist/` contains key-like strings or the test hooks.
- `node e2e/shots.mjs`: captures the main screens to `e2e/out/shot-*.png` with no assertions, for visual review. It has the same prerequisites as the browser suite.
- `npm run test:e2e`: 29 browser checks against a real backend (setup in `DEVELOPMENT.md`). Last run: 29 of 29 with a real local model (`qwen3.5:4b`), no console errors:
  - Home and import, 3D render, orbit/zoom/pan/WASD, coordinate readout, selection and inspector values, highlight and deselect.
  - Structured queries with checked distances, uncertainty reporting and the route; a real natural-language question answered (Machine A, 2.6 m, engine evidence, highlighted in 3D) and an off-topic question refused. With no model configured the same step checks the "not configured" message and that nothing was sent.
  - Reopening results from the timeline; GLB load and remove, local and broken file.
  - Simulation: build a scenario, run it on the backend, metrics table, before/after routes drawn in 3D, history reopens a stored result without a new run.
  - Manage: add an entity (it appears in the Entities table and is stored with `source=user`), add a zone, rename, import a GLB through the worker, delete a world, invalid entity input refused in the form with no request sent, and a viewer's attempt shown with the API's 403 and nothing stored.
  - WebGL cleanup across world switches, recents, resize at 1920, 1280 and 1000 px, not-found, and backend outage with retry.
  - It fails on any unexpected console error or warning.

## Known limitations
- **Not built:**
  - Re-running a query by choosing one of the "did you mean" candidates (they select the object).
  - Version history and sharing (no backend endpoints).
  - Cognito login.
  - The AI answer is not streamed; a local model can take up to two minutes and the card shows a pending state.
- **Performance:**
  - Large scenes are untested beyond the 11-entity fixture.
  - Entities are one mesh each with shared geometry and materials. Thousands of entities would need instancing.
  - The three.js chunk is 557 kB (143 kB gzip).
- **Layout:** under 860 px wide the explorer stacks vertically. It is usable but not designed for phones.
- **Accessibility:** keyboard focus and labels are in place, but no formal WCAG audit has been done.
