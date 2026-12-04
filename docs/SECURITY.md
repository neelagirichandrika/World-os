# Security

Status: policy and design, plus the table below that says what the code enforces today. Sections 1 to 11 describe the target policy; a control that is not in the "Enforced today" column is specified but not built. Implementation tasks are in `CODEX_TASKS.md`.

## 0. Implementation status

| Control | Enforced today (tested) | Specified, not built |
|---|---|---|
| Authentication | Cognito access tokens verified locally against the pool JWKS: RS256 only (alg `none` and HS256 rejected), signature, `iss`, `exp`, `token_use=access`, `client_id`, bounded token size; unconfigured cognito mode refuses everything (503). Tested with locally generated RSA keys (`test_cognito_auth.py`) | Run against a real Cognito pool; a login flow in the web app |
| Authorization | Roles owner / editor / viewer per world, checked on every world route; non-members get 404 identical to a missing world; too-low roles get 403 (`test_members.py`, `test_security.py`) | Share links |
| Input validation | Contract models with `extra="forbid"`, finite numbers, bounded strings and lists, 1 MiB body cap, `limit` <= 200, typed path ids | Per-user storage quotas |
| SQL | SQLAlchemy Core with bound parameters only; names with SQL metacharacters are stored and filtered as data (tested on both repositories) | PostgreSQL |
| Errors | problem+json with request id; unhandled errors return `internal_error` with no message or trace (tested) | |
| CORS | Explicit origin list, no credentials, `*` refused at startup (tested) | |
| Secrets | No secrets in code or fixtures; `.env` ignored; API key held as `SecretStr`; Cognito settings are ids, not secrets; production bundle scanned for key patterns in CI (`npm run scan:bundle`) | `gitleaks` in CI |
| LLM | Output accepted only through `SpatialQuery.model_validate` and the shared `run_query()` path; aliases hide real ids; entity names are quoted data; provider error text is never returned; per-user rate limit | Daily token budget |
| Model import | GLB and self-contained .gltf parsed only in a child process with a time limit, a scrubbed environment (no `WORLDOS_*`, `AWS_*`, token/key variables) and a memory limit: RLIMIT_AS on POSIX, a job object with a per-process memory limit on Windows (tested: a 900 MB allocation fails under a 300 MB limit and succeeds under 4 GB). If the limit cannot be applied the import fails. Magic, version and length checks before parsing; GLB allows no `uri`, .gltf only embedded `data:`; node, depth, JSON and entity caps | Network egress block and read-only filesystem (container/task settings), splats, thumbnails |
| Uploads | Raw-body GLB import with size checked from the declared length and again while reading | S3 presigned POST to `quarantine/`, lifecycle rules |
| Dev auth | `auth_mode=dev` refused unless `env=local`; header value restricted to a safe pattern | |
| Public demo | Off by default; refused at startup unless `auth_mode=cognito`. Only requests without an `Authorization` header become the anonymous visitor; any header is verified normally. The visitor has an implied, never-stored viewer role on the demo world only: reads, queries and simulations whose results are never stored; every write route, AI and other worlds refused (403/404). One shared rate limit for visitor compute. Demo owner `system:public-demo` cannot be taken through `X-Dev-User` or a Cognito `sub` (`test_public_demo.py`) | Per-address limits behind the proxy |

## 1. Secrets
- No secrets in the repo. `.env` is gitignored; `.env.example` has placeholders and local-only values.
- Local: `.env` file. AWS: Secrets Manager (database credentials, LLM API key) injected into ECS tasks as environment variables by the task definition.
- No AWS access keys. The API and worker use IAM task roles. Developers use their own SSO/profile only if they choose to test against AWS. Nothing assumes an account exists.
- Secret scanning (planned): `gitleaks` in CI and as an optional pre-commit hook.
- Settings validation refuses to start with `auth_mode=dev` outside `env=local`, and with wildcard CORS.
- Logs must not contain tokens, presigned URLs/fields, secrets, or full prompts. Question text is logged only in `query_log`.

## 2. Authentication and authorization
- Cognito user pool; API verifies JWT signature against the pool JWKS (cached), `iss`, `aud`/`client_id`, `token_use=access`, `exp`. Algorithm pinned to RS256.
- Authorization on every world-scoped endpoint through `world_members` role. Missing membership returns 404.
- Roles: viewer (read, query), editor (+ entities, zones, assets, simulations), owner (+ delete, members).
- IDs are UUIDs, never sequential. All SQL uses bound parameters via SQLAlchemy.

## 3. Input validation
- Every request body is parsed by a contracts model with `extra="forbid"`. Numbers must be finite. Strings have max lengths. Lists have max sizes. Metadata is capped at 16 KiB.
- Path/query parameters are typed (UUID, bounded ints, enumerations). `limit` capped at 200.
- Zone polygons: at most 1 000 vertices, valid and simple.
- Query execution limits: `max_results`, candidate cap, per-request timeout.
- Responses never contain stack traces. Errors use problem+json with request id.

## 4. File uploads
Allowed kinds and limits (configurable, defaults):

| Kind | Extensions | Magic/format check | Max size |
|---|---|---|---|
| glb | `.glb` | first 4 bytes `glTF`, version 2, header length equals size | 200 MiB |
| gltf | `.gltf` | valid JSON, `asset.version == "2.0"`, no external URIs | 20 MiB (embedded buffers count) |
| splat | `.ply`, `.splat`, `.spz` | `.ply` header `ply` and format line; `.splat`/`.spz` size and structure checks | 400 MiB |
| proxy_glb | `.glb` | as glb | 200 MiB |
| thumbnail | `.png`, `.jpg`, `.webp` | magic bytes, decoded dimensions <= 4096 | 5 MiB |

- The declared extension, declared content type and detected type must agree. Mismatch rejects the asset. Filenames from the client are never used in object keys; keys are `quarantine/{world_id}/{asset_id}`.
- Limits per world: 10 assets; per user: 5 GiB total (planned).
- glTF content rules are in `ARCHITECTURE.md` section 4 (node/triangle caps, extension allow list, no external or oversized data URIs).

## 5. Signed upload and download
- **Upload:** API returns an S3 presigned POST with conditions: exact key, `content-length-range` [1, max for kind], exact `Content-Type`, `x-amz-server-side-encryption` set, expiry 5 minutes. The client has no other write access. No public-write bucket policy exists.
- **Download:** CloudFront signed URLs (or S3 presigned GET in local mode) with 5 to 15 minute expiry, issued only for `ready` assets after a membership check. Bucket is private with Block Public Access on; CloudFront reads through Origin Access Control.
- Bucket: SSE-S3 (or KMS) encryption, versioning off for quarantine prefix, lifecycle rule deleting `quarantine/` after 1 day, TLS-only policy (`aws:SecureTransport`).
- IAM: API role may `PutObject`-sign for `quarantine/*`, `GetObject` on `worlds/*`. Worker role may `GetObject`/`DeleteObject` on `quarantine/*`, `PutObject` on `worlds/*` and `snapshots/*`. Templates in `infrastructure/aws/`.
- S3 CORS: only the configured web origin(s), methods `POST` (quarantine) and `GET`, no wildcard origin.

## 6. Malicious asset protection
- Validation and parsing happen only in the worker, in a child process with timeout (60 s), memory limit, no network egress (security group / container network policy), non-root user, read-only root filesystem where possible.
- Declared sizes and counts are checked before allocation. Decompression (Draco/meshopt) is bounded by triangle/vertex caps.
- Rejected assets are deleted from quarantine; only a sanitized reason is stored.
- Assets are never executed or rendered server-side. In the browser, glTF is parsed by Three.js loaders with no external URI resolution (`LoadingManager` URL modifier blocks anything outside signed asset URLs).
- Antivirus scanning (ClamAV or equivalent) is optional post-MVP, since glTF is not an executable format.

## 7. CORS
- Explicit origin allow list from `WORLDOS_CORS_ORIGINS` (default `http://localhost:5173`). Methods `GET, POST, PATCH, DELETE`. Headers `Authorization, Content-Type`. `allow_credentials=false` (bearer tokens, no cookies).
- Production origin is the CloudFront domain of the web app.

## 8. Rate limiting and abuse
- Per-user limits (see API contract), keyed by Cognito `sub`. MVP uses an in-process limiter (single API replica). Multi-replica needs a shared store or WAF rate rules.
- `ai-query` also has a daily token budget per user (configurable) and a request timeout. Provider errors map to 502 without leaking provider messages.
- Unauthenticated endpoints: only `/health`. ALB-level request size cap.

## 9. LLM-specific controls
- LLM output is untrusted input: only accepted through `SpatialQuery.model_validate`. The same validation, reference resolution, capability check and limits apply as for client-built queries (one `run_query()` path).
- The LLM has no tools that read data or call APIs. It receives a capped entity catalog as quoted data. Entity names containing instruction-like text are data only.
- Explanations are generated only from the structured result and labeled as generated.
- No world data is sent to a provider without the deployment's explicit provider configuration. Provider choice and data-retention terms are an open decision (see `ARCHITECTURE.md` section 12).

## 10. Dependency and supply chain
- Lockfiles committed (`uv.lock`, `package-lock.json`). CI runs `pip-audit` and `npm audit --omit=dev` (planned). Docker images pin major versions and run as non-root.

## 11. Logging and audit
- Structured JSON logs with request id, user sub, world id, status, duration. Security events (auth failures, rate limits, rejected uploads) are logged at WARNING.
