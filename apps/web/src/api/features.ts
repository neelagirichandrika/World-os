import type { QueryResult, SpatialEntity, Vec3 } from "./types";

/**
 * Which backend capabilities exist, read from the server's live OpenAPI document.
 * The UI enables a feature only when the matching route exists, so connecting a new backend
 * endpoint needs no frontend change to start using it.
 */
export interface Features {
  aiQuery: boolean;
  simulations: boolean;
  simulationList: boolean;
  worldRename: boolean;
  assetUpload: boolean;
  versionHistory: boolean;
  share: boolean;
  relationships: boolean;
}

export const NO_FEATURES: Features = {
  aiQuery: false,
  simulations: false,
  simulationList: false,
  worldRename: false,
  assetUpload: false,
  versionHistory: false,
  share: false,
  relationships: false,
};

const has = (paths: Record<string, Record<string, unknown>>, suffix: string, method: string) =>
  Object.entries(paths).some(([p, ops]) => p.endsWith(suffix) && method in ops);

export function detectFeatures(paths: Record<string, Record<string, unknown>>): Features {
  return {
    aiQuery: has(paths, "/worlds/{world_id}/ai-query", "post"),
    simulations: has(paths, "/worlds/{world_id}/simulations", "post"),
    simulationList: has(paths, "/worlds/{world_id}/simulations", "get"),
    worldRename: has(paths, "/worlds/{world_id}", "patch"),
    assetUpload: has(paths, "/worlds/{world_id}/assets", "post"),
    versionHistory: has(paths, "/worlds/{world_id}/versions", "get"),
    share:
      has(paths, "/worlds/{world_id}/members", "get") &&
      has(paths, "/worlds/{world_id}/members/{user_sub}", "put"),
    relationships: has(paths, "/worlds/{world_id}/relationships", "get"),
  };
}

/** Axis-aligned bounds of everything with a bounding box. Visual framing only. */
export function boundsOf(entities: SpatialEntity[]): { min: Vec3; max: Vec3 } | null {
  let min: Vec3 | null = null;
  let max: Vec3 | null = null;
  for (const e of entities) {
    const box = e.bounding_box;
    if (!box) continue;
    min = min
      ? [Math.min(min[0], box.min[0]), Math.min(min[1], box.min[1]), Math.min(min[2], box.min[2])]
      : [...box.min];
    max = max
      ? [Math.max(max[0], box.max[0]), Math.max(max[1], box.max[1]), Math.max(max[2], box.max[2])]
      : [...box.max];
  }
  return min && max ? { min, max } : null;
}

export function resultIds(result: QueryResult | null | undefined): string[] {
  return result ? result.items.map((i) => i.entity_id) : [];
}
