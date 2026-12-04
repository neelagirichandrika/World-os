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

export interface SuggestedScenario {
  id: string;
  label: string;
  hint: string;
  modifications: Modification[];
}

/**
 * Ready-made scenarios built from the world's own data: block each walkway zone, disable each
 * exit. They only fill in the scenario; the result always comes from the backend engine.
 * Ordered by kind, then name, so the list is stable.
 */
export function suggestScenarios(entities: SpatialEntity[], zones: Zone[]): SuggestedScenario[] {
  const byName = (a: { name: string }, b: { name: string }) => a.name.localeCompare(b.name);
  const walkways = zones.filter((z) => z.kind === "walkway").sort(byName);
  const exits = entities.filter((e) => e.entity_type === "exit").sort(byName);
  const out: SuggestedScenario[] = walkways.map((z) => ({
    id: `block-${z.id}`,
    label: `Block ${z.name}`,
    hint: "How do routes to the exits change if this walkway is closed?",
    modifications: [{ kind: "block_zone", zone: { kind: "zone_id", value: z.id } }],
  }));
  for (const e of exits) {
    out.push({
      id: `exit-${e.id}`,
      label: `Disable ${e.name}`,
      hint: "Which objects still reach an exit if this one is unusable?",
      modifications: [{ kind: "disable_exit", entity: { kind: "entity_id", value: e.id } }],
    });
  }
  return out;
}

/** Zones for the "Block a zone" picker: walkways first (the ones routes use), then by name. */
export function orderZonesForBlocking(zones: Zone[]): Zone[] {
  return [...zones].sort(
    (a, b) =>
      Number(b.kind === "walkway") - Number(a.kind === "walkway") || a.name.localeCompare(b.name),
  );
}

/** Why "Run simulation" cannot be pressed right now, or null when it can. */
export function runBlockedReason(state: {
  checking: boolean;
  available: boolean;
  modifications: number;
  running: boolean;
  validNumbers: boolean;
}): string | null {
  if (state.running) return "Running…";
  if (state.checking) return "Checking what this server supports…";
  if (!state.available) return "This server does not offer simulations.";
  if (state.modifications === 0)
    return "Add at least one change above, or pick a suggested scenario.";
  if (!state.validNumbers) return "Agent radius and grid cell must be positive numbers.";
  return null;
}
