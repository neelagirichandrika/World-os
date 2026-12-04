---
inclusion: fileMatch
fileMatchPattern: "{packages/contracts/**,apps/api/**,docs/API_CONTRACT.md,docs/DATA_CONTRACTS.md}"
---

# API and data contract rules

- `packages/contracts` is the source of truth. Edit models there, then run `uv run python -m worldos_contracts.export_schema` and commit `schema/`. CI fails on stale schema (`--check`).
- Models use `extra="forbid"`, finite numbers, bounded strings and lists. Unknown is `null`.
- Additive changes only within `/api/v1`. Renames, removals, new required fields, or stricter input validation need `/api/v2`.
- Update `docs/DATA_CONTRACTS.md` and `docs/API_CONTRACT.md` in the same change as a contract change, and adjust `tests/fixtures/factory/world.json` if affected.
- Errors are RFC 9457 `Problem` bodies with a stable `code`. Add new codes to the table in `docs/API_CONTRACT.md`.
- Routers parse and return contracts models only. Business logic belongs in services and packages.
- Pagination is cursor based with `limit` <= 200.
- Changes to contracts require review from both backend and web owners.
