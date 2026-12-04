import { api } from "../api/client";
import type { EntityCreate, World, ZoneCreate } from "../api/types";
// The same SYNTHETIC dataset the backend tests use (tests/fixtures/factory). Bundled so the UI
// can create a demo world through the real API; it is never shown as if it came from a server.
import factory from "@fixtures/factory/factory_demo.json";

interface FixtureEntity extends EntityCreate {
  id: string;
}
interface FixtureZone extends ZoneCreate {
  id: string;
}

export const DEMO_ENTITY_COUNT = factory.entities.length;
export const DEMO_ZONE_COUNT = factory.zones.length;

/**
 * Create the synthetic factory through the public API (POST /worlds, /zones, /entities).
 * The server assigns ids, `source=user` and `confidence=1.0`.
 */
export async function loadSyntheticFactory(
  onProgress?: (done: number, total: number) => void,
): Promise<World> {
  const total = factory.zones.length + factory.entities.length;
  let done = 0;
  const world = await api.createWorld({
    name: `${factory.world.name}`,
    metadata: { synthetic: true, source: "factory_demo.json" },
  });
  for (const z of factory.zones as unknown as FixtureZone[]) {
    await api.createZone(world.id, {
      name: z.name,
      kind: z.kind,
      footprint: z.footprint,
      y_min: z.y_min,
      y_max: z.y_max,
      metadata: z.metadata,
    });
    onProgress?.((done += 1), total);
  }
  for (const e of factory.entities as unknown as FixtureEntity[]) {
    await api.createEntity(world.id, {
      name: e.name,
      entity_type: e.entity_type,
      position: e.position,
      rotation: e.rotation,
      bounding_box: e.bounding_box ?? null,
      is_obstacle: e.is_obstacle,
      metadata: e.metadata,
    });
    onProgress?.((done += 1), total);
  }
  return api.getWorld(world.id);
}
