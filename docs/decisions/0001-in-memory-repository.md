# ADR 0001: In-memory repository for milestone 1

Status: accepted for milestone 1. Revisit in the next persistence milestone.

## Context
`ARCHITECTURE.md` and `DATA_MODEL.md` specify PostgreSQL/PostGIS. The Docker daemon was not running on the development machine when milestone 1 was built, and no local PostgreSQL exists. A PostgreSQL repository could be written but not run or tested here.

## Decision
- Services depend on a `WorldRepository` protocol (`apps/api/worldos_api/repository.py`).
- Milestone 1 ships `InMemoryRepository` only. Data is lost when the process stops.
- No SQL, Alembic migration or PostGIS code was written, because untested persistence code would give a false impression of working storage.
- The spatial engine does not depend on the repository. It consumes a `WorldSnapshot`, which matches the architecture rule that PostGIS stores and indexes while `worldos_spatial` computes.

## Consequences
- "Entities can be stored and retrieved" is true within a running process only.
- The `bbox` filter on `GET /entities` returns 501 until the PostGIS repository exists.
- Next persistence milestone: implement `PostgresRepository` against the schema in `DATA_MODEL.md`, run the existing API test-suite against both repositories (parametrise the `app` fixture), add Alembic, and add the PostGIS differential test (engine distance vs `ST_Distance`).

## Other decisions made in milestone 1
- `target_entity` is optional for `find_within_distance`, `find_nearest` and `intersections` (meaning any entity); only `distance` requires it. This was needed for "which objects are nearest to Machine A".
- A separate `factory_demo.json` fixture was added for the Phase 3 dataset. The older `world.json` stays as the contract-conformance fixture.
- Auth: only `dev` mode exists. `cognito` mode answers 501 `auth_not_implemented` instead of letting requests through.
- Capabilities of an API-authored world are derived from stored data. `metric_scale` is true at creation because coordinates are authored in meters.
