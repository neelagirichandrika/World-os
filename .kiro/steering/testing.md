---
inclusion: always
---

# Testing rules

- Every task has acceptance criteria; a task is done when tests prove them. Write tests with the change.
- Python: pytest. Unit tests live in `packages/*/tests` and `apps/api/tests`. Cross-package and fixture tests live in `tests/`.
- Spatial and simulation tests use `tests/fixtures/factory/world.json`, whose expected results are hand-verifiable. Add new fixtures instead of loosening assertions.
- Property/edge cases required for spatial code: touching vs overlapping boxes, entities without geometry, ties in distance, ambiguous names, empty results.
- Determinism tests: same input twice gives identical output and identical `results_hash`.
- The AI engine is tested with a `FakeProvider`. CI never calls a real LLM. Include adversarial cases (instruction-like entity names, invalid JSON, wrong schema).
- API tests use FastAPI `TestClient` and a test database. Cover auth (401/403/404), validation (422), and the problem+json shape.
- Web: type check, unit tests (vitest, `npm test`) for pure logic, and the browser suite (`npm run test:e2e`) against a real dev-auth backend. There is no mock-API mode. Never add canned responses to make UI work.
- Do not mark a test skipped to make CI pass. Do not weaken an assertion without recording why.
- Report what was actually run. If a tool is missing, say so.
