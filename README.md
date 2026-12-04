# WORLDOS

AI-powered spatial intelligence for 3D environments. First demo: an industrial factory, with an
emergency-exit accessibility what-if. Walkthrough: [`DEMO.md`](DEMO.md).

## What works today (all of it tested)
- **Spatial engine** (`packages/spatial-engine`): deterministic distance, nearest, radius, bounding
  boxes, footprints, intersections, zone containment, relationships, grid routing with blocked
  zones. Hand-checked on a synthetic factory fixture.
- **Natural-language questions** (`packages/ai-engine`, `POST /ai-query`): a model turns the question
  into a validated `SpatialQuery`; the spatial engine computes the answer. Works with any
  OpenAI-compatible server. Verified with a real local model (`qwen3.5:4b` on Ollama): 7 of 7 live
  questions and the browser flow. CI never calls a model (a `FakeProvider` is used).
- **Simulation** (`packages/simulation-engine`, `POST /simulations`): block a zone, disable an exit,
  remove or move an object, then compare each machine's route to its nearest exit before and after.
  Deterministic, replayable from a stored snapshot, never changes the world. Route lengths are
  hand-verified on `tests/fixtures/corridor` (3.0, 8.0 and 4.0 m gaps, "no route" cases).
  Geometric reachability only, not an evacuation analysis.
- **API** (`apps/api`): worlds (create, rename, delete), members with owner/editor/viewer roles,
  a change log, entities, zones, queries, AI queries, simulations, GLB and .gltf import. Storage in
  memory or a local SQLite file. Auth: local dev mode, or Cognito access tokens verified against the
  pool's keys (tested with locally generated keys, not against a real pool).
- **Model import** (`packages/world-loader`): one object per mesh node using its real bounds,
  parsed in a child process with time and memory limits (memory limit on Windows and POSIX).
- **Web app** (`apps/web`): world library, 3D explorer with a procedural factory model, inspector,
  query and AI results, simulation workspace with routes drawn in 3D, world management with
  sharing and history.

## Not built (specified in `docs/`, marked as such there)
PostgreSQL/PostGIS, a login screen in the web app, share links, restoring an old version, S3
upload and AWS deployment, splat and Draco assets, `.gltf` with separate files. The Docker images,
the compose `app` profile, the AWS bucket script and the CI browser job were written but never run
(no Docker, AWS account or GitHub Actions here). See `docs/SECURITY.md` section 0.

## Run it
```powershell
uv sync
npm --prefix apps/web install
$env:WORLDOS_ENV='local'; $env:WORLDOS_AUTH_MODE='dev'
$env:WORLDOS_STORAGE_BACKEND='sqlite'     # omit for in-memory
uv run uvicorn worldos_api.main:app --app-dir apps/api
npm --prefix apps/web run dev             # http://localhost:5173, then Import world
```
AI is optional and off unless `WORLDOS_LLM_*` is set (see `.env.example` and `DEMO.md`). Without it
the command bar says so and everything else works. Setup, tests and troubleshooting:
[`DEVELOPMENT.md`](DEVELOPMENT.md).

## Verified results (last full run)
| Check | Result |
|---|---|
| `uv run pytest` | 675 passed (contracts 17, spatial 138, AI 86, simulation 18, loader 36, API 375, cross-package 5) |
| `ruff`, `mypy --strict`, pyright, schema check | clean |
| `npm test` (vitest) | 73 passed |
| `npm run test:e2e` (real backend, real local model) | 30 of 30 checks, no console errors |
| `npm run build` + `npm run scan:bundle` | builds; no key patterns or test hooks in the bundle |

## Repository
```
apps/web/              React + TypeScript + Vite + Three.js            (docs/WEB.md)
apps/api/              FastAPI: HTTP, storage, orchestration           (docs/API.md)
packages/contracts/    Pydantic models and JSON Schema (source of truth for shapes)
packages/spatial-engine/   Deterministic geometry and routing          (docs/SPATIAL_ENGINE.md)
packages/ai-engine/    Question -> validated query, grounded answers
packages/simulation-engine/  What-if scenarios
packages/world-loader/ GLB validation and extraction
infrastructure/        docker/ (untested images), aws/ (templates, not deployed)
docs/                  Architecture, contracts, security, ADRs (docs/decisions/)
tests/                 Cross-package tests and shared fixtures
```
Documents: `docs/ARCHITECTURE.md`, `docs/API.md` (what runs), `docs/API_CONTRACT.md`,
`docs/DATA_CONTRACTS.md`, `docs/SECURITY.md`, `docs/WEB.md`, `docs/decisions/`.
