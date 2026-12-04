---
inclusion: fileMatch
fileMatchPattern: "**/*.py"
---

# Python rules

- Python 3.11+. Type hints on all public functions. `mypy --strict` must pass for `packages/*`.
- Format and lint with ruff (`ruff format`, `ruff check`), line length 100. Config is in the root `pyproject.toml`.
- Pydantic v2 models for anything crossing a boundary. Use `model_validate`, never trust raw dicts.
- Engines (`spatial`, `sim`, `loader`, `ai`) are pure functions/classes with no global state, no network, no database. Inject providers and clocks.
- Determinism: no `random` without an explicit seed, no iteration over sets/dicts for ordered output, sort with explicit tie-breakers (distance, name, id).
- Use `uuid.UUID`, timezone-aware `datetime`. No naive datetimes.
- SQL only through SQLAlchemy with bound parameters. No string-built SQL.
- Raise typed domain errors (`AmbiguousReference`, `ReferenceNotFound`, `CapabilityMissing`); the API maps them to problem+json.
- Never log secrets, tokens, presigned URLs, or full prompts.
- Dependencies are managed with uv from the root workspace. Add dependencies to the package that uses them.
