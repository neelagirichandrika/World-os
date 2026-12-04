# Database Model (PostgreSQL + PostGIS)

Storage mapping for the contracts in `DATA_CONTRACTS.md`. Geometry uses SRID 0 (local Cartesian, meters). Horizontal footprints are stored as 2D geometry with `X = x`, `Y = z` of world space. Vertical extent lives in the `bbox_min_y/bbox_max_y` columns.

```sql
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  cognito_sub text UNIQUE NOT NULL,
  email text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE worlds (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES users(id),
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
  status text NOT NULL DEFAULT 'created' CHECK (status IN ('created','processing','ready','failed')),
  unit_scale_applied double precision NOT NULL DEFAULT 1.0 CHECK (unit_scale_applied > 0),
  capabilities jsonb NOT NULL DEFAULT '{}',
  metadata jsonb NOT NULL DEFAULT '{}',
  version int NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE world_assets (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  world_id uuid NOT NULL REFERENCES worlds(id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('glb','gltf','splat','proxy_glb','thumbnail')),
  status text NOT NULL DEFAULT 'pending_upload',
  s3_key text NOT NULL,
  size_bytes bigint,
  sha256 text,
  transform jsonb NOT NULL DEFAULT '{"position":[0,0,0],"rotation":[0,0,0,1],"scale":[1,1,1]}',
  rejection_reason text,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE entities (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  world_id uuid NOT NULL REFERENCES worlds(id) ON DELETE CASCADE,
  name text NOT NULL,
  entity_type text NOT NULL DEFAULT 'unknown',
  position_x double precision NOT NULL,
  position_y double precision NOT NULL,
  position_z double precision NOT NULL,
  rotation double precision[4] NOT NULL DEFAULT '{0,0,0,1}',
  bbox_min double precision[3],            -- NULL = unknown
  bbox_max double precision[3],
  bbox_min_y double precision,
  bbox_max_y double precision,
  footprint geometry(Polygon, 0),          -- NULL = unknown; falls back to bbox rectangle in the engine
  confidence real CHECK (confidence IS NULL OR confidence BETWEEN 0 AND 1),
  source text NOT NULL CHECK (source IN ('gltf_node','rule','vision','user','import')),
  is_obstacle boolean NOT NULL DEFAULT true,
  source_node text,
  metadata jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((bbox_min IS NULL) = (bbox_max IS NULL))
);
CREATE INDEX entities_world_idx ON entities(world_id);
CREATE INDEX entities_type_idx ON entities(world_id, entity_type);
CREATE INDEX entities_footprint_gix ON entities USING gist(footprint);
CREATE INDEX entities_name_trgm ON entities USING gin (name gin_trgm_ops);

CREATE TABLE zones (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  world_id uuid NOT NULL REFERENCES worlds(id) ON DELETE CASCADE,
  name text NOT NULL,
  kind text NOT NULL DEFAULT 'custom',
  footprint geometry(Polygon, 0) NOT NULL CHECK (ST_IsValid(footprint)),
  y_min double precision NOT NULL DEFAULT 0,
  y_max double precision NOT NULL DEFAULT 3,
  source text NOT NULL DEFAULT 'user',
  metadata jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX zones_footprint_gix ON zones USING gist(footprint);

CREATE TABLE spatial_relationships (
  world_id uuid NOT NULL REFERENCES worlds(id) ON DELETE CASCADE,
  source_entity uuid NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  target_entity uuid NOT NULL,
  target_kind text NOT NULL DEFAULT 'entity',
  relationship_type text NOT NULL,
  distance double precision,
  evidence jsonb NOT NULL,
  world_version int NOT NULL,
  PRIMARY KEY (source_entity, relationship_type, target_entity)
);

CREATE TABLE world_members (
  world_id uuid REFERENCES worlds(id) ON DELETE CASCADE,
  user_id uuid REFERENCES users(id) ON DELETE CASCADE,
  role text NOT NULL CHECK (role IN ('owner','editor','viewer')),
  PRIMARY KEY (world_id, user_id)
);

CREATE TABLE jobs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  world_id uuid REFERENCES worlds(id) ON DELETE CASCADE,
  type text NOT NULL,                      -- validate_asset|extract_entities|relationships|delete_world
  status text NOT NULL DEFAULT 'queued',   -- queued|running|done|failed|dead
  attempts int NOT NULL DEFAULT 0,
  payload jsonb NOT NULL DEFAULT '{}',
  error text,
  run_after timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  started_at timestamptz,
  finished_at timestamptz
);
CREATE INDEX jobs_claim_idx ON jobs(status, run_after);

CREATE TABLE query_log (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  world_id uuid NOT NULL REFERENCES worlds(id) ON DELETE CASCADE,
  user_id uuid REFERENCES users(id),
  question text,                            -- NULL for non-AI queries
  structured_query jsonb,
  status text NOT NULL,                     -- ok|needs_clarification|unsupported|invalid|error
  tokens_in int, tokens_out int,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE simulations (
  scenario_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  world_id uuid NOT NULL REFERENCES worlds(id) ON DELETE CASCADE,
  snapshot_hash text NOT NULL,              -- S3: snapshots/{hash}.json
  initial_conditions jsonb NOT NULL,
  modifications jsonb NOT NULL,
  results jsonb,
  assumptions jsonb NOT NULL,
  status text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
```

Rules:
- `worlds.version` increments in the same transaction as any entity or zone change. Snapshot cache keys use `(world_id, version)`.
- Sharing by link is out of MVP scope (members only). Add `share_links` with hashed tokens when needed.
- Migrations: Alembic. This SQL is the target of the first migration.
- Authorization is enforced in the API for every query (`world_members` join). Row-level security is not used in MVP.
