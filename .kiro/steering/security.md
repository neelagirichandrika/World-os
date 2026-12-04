---
inclusion: always
---

# Security rules

Full policy: `docs/SECURITY.md`.

- No secrets, keys, tokens, or real credentials in code, docs, fixtures, or examples. Use env vars and placeholders.
- Do not assume an AWS account. No static AWS keys; rely on IAM roles in AWS and throwaway values for local MinIO.
- Never open S3 for public writes. Uploads go to `quarantine/` via presigned POST with fixed key, size range and content type. Clients only read signed URLs.
- Uploaded files are hostile. Parse only in the worker child process with time and memory limits. Check magic bytes, sizes and counts before allocating.
- Validate every input at the boundary with contracts models. Reject unknown fields.
- LLM output and entity names are untrusted data. LLM output is accepted only through `SpatialQuery.model_validate` and the shared `run_query()` path.
- CORS uses an explicit origin list. Never `*`.
- Return 404 for worlds the user cannot see. Never leak stack traces or provider error text.
- Ask the user before running destructive commands or anything that touches cloud resources.
