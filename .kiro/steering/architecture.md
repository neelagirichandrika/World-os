---
inclusion: always
---

# WORLDOS architecture rules

Read `docs/ARCHITECTURE.md` before structural changes. Contracts are in `docs/DATA_CONTRACTS.md` and `docs/API_CONTRACT.md`.

- Modular monolith. Do not add services, queues, or datastores without an ADR in `docs/decisions/`.
- Spatial results come only from `packages/spatial-engine`. Never compute distances, containment, or routes in the API, the web app, SQL, or the LLM path.
- The LLM only produces a `SpatialQuery` (validated by `worldos_contracts`) or explanatory text. `/ai-query` must reuse `run_query()`, never a separate execution path.
- Import rules: `ai-engine` and `spatial-engine` do not import each other. Packages never import `apps/*`. Only `apps/api` touches the database, S3, Cognito.
- Coordinates: right-handed, Y-up, meters. Rotations are `[x, y, z, w]` quaternions. Unknown values are `null`, never `0`.
- Do not claim a feature exists because it is specified. Mark specification-only items clearly in docs.
- Keep changes scoped to the task. Update the relevant doc in the same change when behavior or contracts change.
