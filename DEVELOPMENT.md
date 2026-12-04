# Development

## Prerequisites
- Node.js 20+ and npm (verified with Node 26 on Windows)
- Python 3.11+ and [uv](https://docs.astral.sh/uv/) (verified with uv 0.13, Python 3.12)
- Optional: an OpenAI-compatible model server for natural-language questions (for example
  [Ollama](https://ollama.com) with a pulled model)
- Optional: Docker, only for the untested `app` compose profile and a future PostgreSQL
- No AWS account or credentials are needed for local development

## First-time setup
```
uv sync                                  # all Python packages, editable
npm --prefix apps/web install
```
`cp .env.example .env` (Windows: `Copy-Item .env.example .env`) is optional. The API reads `.env`
and `WORLDOS_*` environment variables; process variables win.

## Run the backend
```powershell
# PowerShell
$env:WORLDOS_ENV='local'; $env:WORLDOS_AUTH_MODE='dev'
$env:WORLDOS_STORAGE_BACKEND='sqlite'; $env:WORLDOS_SQLITE_PATH='./data/worldos.db'   # persistent
uv run uvicorn worldos_api.main:app --app-dir apps/api
```
```bash
# bash
WORLDOS_ENV=local WORLDOS_AUTH_MODE=dev WORLDOS_STORAGE_BACKEND=sqlite \
  uv run uvicorn worldos_api.main:app --app-dir apps/api
```
API on http://127.0.0.1:8000, docs at `/api/v1/docs`. `dev` auth is refused unless
`WORLDOS_ENV=local`; without it only `/health` works. Without `WORLDOS_STORAGE_BACKEND=sqlite` data
lives in memory and is lost on restart. `./data/` is gitignored.

Settings (all `WORLDOS_*`, see `apps/api/worldos_api/config.py`): `ENV`, `AUTH_MODE`,
`STORAGE_BACKEND` (`memory` | `sqlite`), `SQLITE_PATH`, `CORS_ORIGINS` (explicit list, `*` refused),
`MAX_GLB_BYTES`, and the AI settings below.

### Cognito authentication (optional, untested against a real pool)
```powershell
$env:WORLDOS_AUTH_MODE='cognito'
$env:WORLDOS_COGNITO_USER_POOL_ID='eu-west-1_AbC123xyz'   # your pool; region is the prefix
$env:WORLDOS_COGNITO_APP_CLIENT_ID='your-app-client-id'
```
Requests then need `Authorization: Bearer <Cognito access token>`. These are ids, not secrets;
no AWS credentials are needed. The web app has no login screen yet, so it can only be used with
`dev` auth today.

### Sharing a world
`PUT /api/v1/worlds/{id}/members/{user_sub}` with `{"role": "viewer"}` or `"editor"` (owner only),
or Manage Ã¢â€ â€™ Share in the web app. With dev auth the user id is the `X-Dev-User` name; with Cognito
it is the user's `sub`.

### Enable natural-language questions (optional)
```powershell
$env:WORLDOS_LLM_PROVIDER='openai_compatible'
$env:WORLDOS_LLM_BASE_URL='http://127.0.0.1:11434/v1'   # https required unless localhost
$env:WORLDOS_LLM_MODEL='qwen3.5:4b'                      # a model you have pulled
$env:WORLDOS_LLM_REASONING_EFFORT='none'                 # local reasoning models: skip "thinking"
$env:WORLDOS_LLM_TIMEOUT_S='240'                         # a 4B model takes 25 to 120 s per question
# WORLDOS_LLM_API_KEY only if the server needs one. Never commit it.
```
`GET /health` then reports `ai: ready`. Check it end to end against the running API (needs the
model; takes several minutes):
```
uv run python -u -m worldos_api.live_check
```
Load the synthetic factory without the UI: `uv run python -m worldos_api.seed_demo`.

## Run the web app
```
npm --prefix apps/web run dev          # http://localhost:5173, proxies /api to 127.0.0.1:8000
```
On the home screen choose **Import world**. Configuration is in `apps/web/.env.example`
(`VITE_API_BASE_URL`, `VITE_API_PROXY_TARGET`, `VITE_DEV_USER`). Details: `docs/WEB.md`.

## Tests and checks
```
uv run pytest                            # 675: contracts 17, spatial 138, AI 86, simulation 18,
                                         #      loader 36, API 375 (each test runs on both stores), cross-package 5
uv run ruff check . && uv run ruff format --check .
uv run mypy                              # strict, six source packages
npx -y pyright@1.1.408                   # 0 errors with the config in pyproject.toml
uv run python -m worldos_contracts.export_schema --check   # fails if packages/contracts/schema is stale
npm --prefix apps/web run typecheck
npm --prefix apps/web run format:check
npm --prefix apps/web test               # 73 vitest unit tests
npm --prefix apps/web run build
npm --prefix apps/web run scan:bundle    # no key patterns or test hooks in dist/
npm --prefix apps/web run gen:types      # after any contract change
```
API tests ignore ambient `WORLDOS_*` variables, so they behave the same on every machine. CI
(`.github/workflows/ci.yml`) runs the Python checks and the web format, unit, build and bundle-scan
steps. It never calls a real model.

### Browser end-to-end suite (29 checks)
Real backend, headless Edge or Chrome, WebGL through SwiftShader. It follows what the server says
about AI: with a configured model it asks real questions; without one it checks the "not
configured" state.
```powershell
# 1. backend on :8000 with dev auth (see above), optionally with the LLM settings
# 2. a build that exposes the test hooks, served on :4173
cd apps/web
$env:VITE_EXPOSE_TEST_HOOKS='true'; npm run build; Remove-Item Env:VITE_EXPOSE_TEST_HOOKS
npx vite preview --host 127.0.0.1 --port 4173 --strictPort
# 3. another terminal
npm run test:e2e                          # E2E_BROWSER=chrome to use Chrome instead of Edge
```
Screenshots go to `apps/web/e2e/out/` (gitignored). A run takes about 6 minutes with a real model,
mostly the model's answers and the 12 world-switch round trips. Rebuild without the variable before
shipping: a test-hook build exposes the scene engine on `window` (`npm run scan:bundle` fails on it).
The e2e run creates and deletes worlds, so use a scratch database (`WORLDOS_SQLITE_PATH`).

`node e2e/inspect-live.mjs https://your-frontend.example` opens a deployed site anonymously, visits
the main screens and deep links without writing anything, and saves screenshots to
`apps/web/e2e/out/live/`.

## Public read-only demo deployment (for example Render + Vercel)
API environment (never `WORLDOS_AUTH_MODE=dev` on a public server; startup refuses it with `WORLDOS_ENV=prod`):
```
WORLDOS_ENV=prod
WORLDOS_PUBLIC_DEMO=true
WORLDOS_CORS_ORIGINS=["https://your-frontend.example"]
# WORLDOS_AUTH_MODE is left unset (cognito). Add WORLDOS_COGNITO_* only if you run a pool.
# WORLDOS_STORAGE_BACKEND unset = memory: the demo world is re-created on every restart.
```
Web build: `VITE_API_BASE_URL=https://your-api.example/api/v1`, and **no** `VITE_DEV_USER`.

Vercel: `apps/web/vercel.json` rewrites every path that is not a static file to `index.html`, so
deep links such as `/worlds/{id}/simulate` and page refreshes load the app instead of a 404.
Vercel reads this file from the project's Root Directory, so the project's Root Directory must be
`apps/web` (move the file if your project is configured differently).

Check after deploying:
```
curl -s https://your-api.example/api/v1/health            # public_demo: "enabled", demo_world_id
curl -s https://your-api.example/api/v1/worlds            # exactly the demo world
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://your-api.example/api/v1/worlds \
  -H 'Content-Type: application/json' -d '{"name":"x"}'   # 403
```
Local rehearsal: run the API with `WORLDOS_ENV=prod WORLDOS_PUBLIC_DEMO=true`, build the web app with test hooks and no `VITE_DEV_USER`, serve it on :4173, then `npm --prefix apps/web run test:e2e:demo` (8 checks: banner, 3D, query, AI not sent, unsaved simulation, read-only Manage, writes refused, no credentials sent).

## Conventions
- Python: ruff (format + lint), line length 100, mypy strict for packages, type hints on public APIs,
  engines are pure (no network, no database, no global state).
- TypeScript: strict, Prettier, no `any`; one HTTP client in `src/api/`; no spatial computation in
  the browser.
- Spatial results come only from `packages/spatial-engine`. The LLM only produces a `SpatialQuery`.
- Contract changes follow `.kiro/steering/api-contracts.md`: edit `packages/contracts`, run the
  schema export, update `docs/DATA_CONTRACTS.md` and `docs/API_CONTRACT.md`, run `gen:types`.
- Commits: small, imperative subject. CI must pass.
- Never commit `.env`, keys or tokens. Use placeholders in docs.

## Shared test worlds (SYNTHETIC)
- `tests/fixtures/factory/factory_demo.json`: invented 40 m x 30 m factory. Expected answers are
  hand-calculated in `tests/fixtures/factory/build_factory_demo.py` and recomputed by
  `tests/independent.py`. Regenerate with `uv run python tests/fixtures/factory/build_factory_demo.py`;
  a test fails if the committed JSON differs.
- `tests/fixtures/factory/world.json`: contract-conformance fixture.
- `apps/web/public/demo/factory_demo.glb`: synthetic GLB built from the JSON (one box per entity).
  Regenerate with `node tests/fixtures/factory/build_factory_glb.mjs`. A loader test checks that
  importing it reproduces the fixture's boxes.

## Known limitations
Storage is memory or SQLite (no PostgreSQL/PostGIS), auth is dev-only, no roles, sharing or version
history, GLB only (no `.gltf`, splats or Draco), no S3 or AWS deployment, Docker images untested.
See `docs/API.md`, `docs/SECURITY.md` section 0 and `docs/decisions/`.

## Troubleshooting
- `uv: command not found`: install uv, or use `python -m venv .venv` and `pip install -e packages/contracts -e packages/spatial-engine -e packages/world-loader -e packages/ai-engine -e packages/simulation-engine -e apps/api pytest httpx ruff mypy`.
- Command bar says "AI not configured": the API process has no `WORLDOS_LLM_*` variables. Environment
  variables set in one terminal do not reach a server started in another.
- A question takes minutes: local reasoning models think before answering; set
  `WORLDOS_LLM_REASONING_EFFORT=none` and raise `WORLDOS_LLM_TIMEOUT_S`.
- Port 8000 or 5173 in use: stop the other process, or change `--port` and `VITE_API_PROXY_TARGET`.
- GLB import answers `422 invalid_asset`: the message says why (not a GLB, external URI, too large).
