# ADR 0002: SQLite repository for local persistence

Status: accepted. Supersedes the "in-memory only" part of ADR 0001. PostgreSQL/PostGIS is still specified and still not implemented.

## Context
ADR 0001 left the API with data that disappears on restart. Docker is still unavailable on the development machine, so a PostgreSQL repository could not be run or tested.

## Decision
- `SqliteRepository` (`apps/api/worldos_api/sqlite_repository.py`) implements the same `WorldRepository` protocol with SQLAlchemy Core and bound parameters. It adds no service, queue or server: it is one local file.
- Worlds, entities, zones, simulations and content-addressed snapshots are stored as validated JSON documents beside lookup columns. Rows are read back through `model_validate_json`.
- Selected by `WORLDOS_STORAGE_BACKEND=sqlite` and `WORLDOS_SQLITE_PATH` (default `./data/worldos.db`, gitignored). The default stays `memory`.
- The API test suite runs against both repositories (parametrised `app` fixture). A test closes the repository, opens the file again with a new app and checks that worlds, entities, zones, query results and simulations are identical.

## Consequences
- Local and single-instance use is persistent. SQLite is not the deployment target for several API instances; use PostgreSQL there (not implemented, no differential PostGIS test yet).
- Entity filters run in Python after reading rows. The 20 000 entity cap bounds the work. The `bbox` filter still returns 501.
- No schema migrations exist. The tables are created if missing; a future schema change needs a migration step.
