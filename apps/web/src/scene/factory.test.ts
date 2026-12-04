import { describe, expect, it } from "vitest";
import type { SpatialEntity } from "../api/types";
import { FLOOR_MARGIN_M, buildFactoryParts, looksLikeFactory, worldBounds } from "./factory";

function ent(
  name: string,
  type: string,
  min: [number, number, number] | null,
  max: [number, number, number] | null,
): SpatialEntity {
  return {
    id: `id-${name}`,
    world_id: "w",
    name,
    entity_type: type,
    position: min && max ? [(min[0] + max[0]) / 2, min[1], (min[2] + max[2]) / 2] : [0, 0, 0],
    bounding_box: min && max ? { min, max } : null,
    is_obstacle: true,
  } as unknown as SpatialEntity;
}

const WORLD = [
  ent("Machine A", "machine", [0, 0, 0], [2, 2, 2]),
  ent("Belt", "conveyor", [4, 0, 0], [10, 0.8, 1]),
  ent("Rack 1", "storage_rack", [12, 0, 0], [13, 2.4, 1]),
  ent("Exit", "exit", [0, 0, 8], [2, 2.5, 8.2]),
  ent("Sensor", "sensor", null, null),
];

describe("buildFactoryParts", () => {
  it("is deterministic and independent of input order", () => {
    const a = buildFactoryParts(WORLD);
    const b = buildFactoryParts([...WORLD].reverse());
    expect(b).toEqual(a);
    expect(buildFactoryParts(WORLD)).toEqual(a);
  });

  it("returns nothing when no entity has geometry", () => {
    expect(buildFactoryParts([ent("Sensor", "sensor", null, null)])).toEqual([]);
    expect(buildFactoryParts([])).toEqual([]);
  });

  it("builds a floor and four walls around the entity bounds", () => {
    const parts = buildFactoryParts(WORLD);
    const bounds = worldBounds(WORLD);
    expect(bounds).toEqual({ min: [0, 0, 0], max: [13, 2.5, 8.2] });
    const floor = parts.find((p) => p.role === "floor");
    expect(floor?.size[0]).toBeCloseTo(13 + 2 * FLOOR_MARGIN_M);
    expect(floor?.size[2]).toBeCloseTo(8.2 + 2 * FLOOR_MARGIN_M);
    expect(parts.filter((p) => p.role === "wall")).toHaveLength(4);
  });

  it("dresses each type and skips entities without geometry", () => {
    const roles = (name: string) => buildFactoryParts(WORLD.filter((e) => e.name === name));
    expect(roles("Machine A").map((p) => p.role)).toEqual(
      expect.arrayContaining(["plinth", "cabinet", "beacon"]),
    );
    const belt = roles("Belt");
    expect(belt.filter((p) => p.role === "roller").length).toBeGreaterThanOrEqual(15);
    expect(belt.filter((p) => p.role === "rail")).toHaveLength(2);
    expect(roles("Rack 1").filter((p) => p.role === "upright")).toHaveLength(4);
    expect(roles("Rack 1").filter((p) => p.role === "shelf")).toHaveLength(3);
    expect(roles("Exit").some((p) => p.role === "sign")).toBe(true);
  });

  it("keeps conveyor rollers inside the belt's footprint along its length", () => {
    const belt = ent("Belt", "conveyor", [4, 0, 0], [10, 0.8, 1]);
    for (const p of buildFactoryParts([belt]).filter((q) => q.role === "roller")) {
      expect(p.center[0]).toBeGreaterThan(4);
      expect(p.center[0]).toBeLessThan(10);
      expect(p.center[2]).toBeCloseTo(0.5);
    }
  });

  it("never turns missing coordinates into zero-sized or NaN parts", () => {
    for (const p of buildFactoryParts(WORLD)) {
      expect(p.center.every(Number.isFinite)).toBe(true);
      expect(p.size.every((s) => Number.isFinite(s) && s > 0)).toBe(true);
    }
  });
});

describe("looksLikeFactory", () => {
  it("needs a machine, conveyor or rack with geometry", () => {
    expect(looksLikeFactory(WORLD)).toBe(true);
    expect(looksLikeFactory([ent("Exit", "exit", [0, 0, 0], [1, 1, 1])])).toBe(false);
    expect(looksLikeFactory([ent("M", "machine", null, null)])).toBe(false);
  });
});
