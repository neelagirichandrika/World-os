import type { Ref, SimulationRequest, SpatialEntity, Vec3, Zone } from "../api/types";
import type { ScenarioPreview } from "../scene/engine";
import type { Lookup } from "./queries";

export type Modification = SimulationRequest["modifications"][number];

const byEntityId = (ref: Ref) => (ref.kind === "entity_id" ? ref.value : null);
const byZoneId = (ref: Ref) => (ref.kind === "zone_id" ? ref.value : null);

export function describeModification(m: Modification, lookup: Lookup): string {
  switch (m.kind) {
    case "remove_entity":
      return `Remove ${lookup.entities.get(byEntityId(m.entity) ?? "")?.name ?? m.entity.value}`;
    case "disable_exit":
      return `Disable exit ${lookup.entities.get(byEntityId(m.entity) ?? "")?.name ?? m.entity.value}`;
    case "move_entity": {
      const [x, y, z] = m.new_position;
      return `Move ${lookup.entities.get(byEntityId(m.entity) ?? "")?.name ?? m.entity.value} to (${x}, ${y}, ${z})`;
    }
    case "block_zone":
      return `Block ${lookup.zones.get(byZoneId(m.zone) ?? "")?.name ?? m.zone.value}`;
  }
}

/** What the "after" view draws for a list of modifications. Pure and deterministic. */
export function buildScenarioPreview(
  mods: Modification[],
  entities: SpatialEntity[],
  zones: Zone[],
): ScenarioPreview {
  const byId = new Map(entities.map((e) => [e.id, e]));
  const zoneIds = new Set(zones.map((z) => z.id));
  const preview: ScenarioPreview = { hiddenIds: [], amberIds: [], ghosts: [], blockedZoneIds: [] };
  for (const m of mods) {
    if (m.kind === "block_zone") {
      const id = byZoneId(m.zone);
      if (id && zoneIds.has(id)) preview.blockedZoneIds.push(id);
      continue;
    }
    const id = byEntityId(m.entity);
    const entity = id ? byId.get(id) : undefined;
    if (!entity) continue;
    if (m.kind === "remove_entity") {
      preview.hiddenIds.push(entity.id);
      preview.amberIds.push(entity.id);
    } else if (m.kind === "disable_exit") {
      preview.amberIds.push(entity.id);
    } else if (m.kind === "move_entity" && entity.bounding_box) {
      const box = entity.bounding_box;
      const delta: Vec3 = [
        m.new_position[0] - entity.position[0],
        m.new_position[1] - entity.position[1],
        m.new_position[2] - entity.position[2],
      ];
      preview.hiddenIds.push(entity.id);
      preview.ghosts.push({
        center: [
          (box.min[0] + box.max[0]) / 2 + delta[0],
          (box.min[1] + box.max[1]) / 2 + delta[1],
          (box.min[2] + box.max[2]) / 2 + delta[2],
        ],
        size: [box.max[0] - box.min[0], box.max[1] - box.min[1], box.max[2] - box.min[2]],
      });
    }
  }
  return preview;
}

export type MetricChange =
  | { kind: "unchanged" }
  | { kind: "changed"; delta: number }
  | { kind: "lost" } // had a value before, none after (for example no route any more)
  | { kind: "gained" } // had none before, has one after
  | { kind: "unknown" }; // not computable before or after

/** Compare one metric's before/after values. `null` always means "not computable", never zero. */
export function metricChange(before: number | null, after: number | null): MetricChange {
  if (before === null && after === null) return { kind: "unknown" };
  if (before !== null && after === null) return { kind: "lost" };
  if (before === null && after !== null) return { kind: "gained" };
  const delta = (after as number) - (before as number);
  return Math.abs(delta) < 1e-9 ? { kind: "unchanged" } : { kind: "changed", delta };
}
