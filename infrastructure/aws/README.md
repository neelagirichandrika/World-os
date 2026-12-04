# AWS templates

These are policy templates and notes, not deployed infrastructure. Nothing here requires or assumes an AWS account. Replace `<PLACEHOLDERS>` when an environment is created. Terraform will be added in a later phase.

| File | Purpose |
|---|---|
| `s3-bucket-policy.json` | Denies non-TLS access. Public access is blocked at bucket level (Block Public Access), not in this policy |
| `s3-cors.json` | Browser access from the web origin only: presigned POST to `quarantine/`, GET for assets |
| `iam-api-task-policy.json` | API role: sign uploads to `quarantine/`, read `worlds/` |
| `iam-worker-task-policy.json` | Worker role: read/delete `quarantine/`, write `worlds/` and `snapshots/` |
| `s3-lifecycle.json` | Expires `quarantine/` after 1 day |
| `provision-bucket.sh` | Applies the bucket settings above with the AWS CLI. **Never run**: no AWS account was available. Dry run by default; `--yes` applies it. Needs your own credentials (SSO or role) |

The application does not use S3 yet: GLB import goes through `POST /worlds/{id}/assets` and storage is memory or SQLite. These templates are for the specified presigned-upload path (`docs/SECURITY.md` sections 4 and 5), which is not built.

Bucket layout: `quarantine/{world_id}/{asset_id}`, `worlds/{world_id}/{asset_id}/{sha256}`, `snapshots/{sha256}.json`.

Required bucket settings: Block Public Access (all four), default encryption SSE-S3, lifecycle rule expiring `quarantine/` after 1 day, ownership "bucket owner enforced".

Not yet specified (needs an account decision): VPC layout, RDS parameter groups, CloudFront key group for signed URLs, Cognito domain, Terraform state backend.
