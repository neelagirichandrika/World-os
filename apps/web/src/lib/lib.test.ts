import { describe, expect, it } from "vitest";
import { boundsOf, detectFeatures } from "../api/features";
import type { SpatialEntity, Zone } from "../api/types";
import { fmtMeters, fmtNum, fmtVec, quaternionToEulerDeg } from "./format";
import {
  buildSuggestions,
  describeQuery,
  inZone,
  makeLookup,
  nearestTo,
  routeBetween,
  withinDistance,
} from "./queries";
import {
  buildScenarioPreview,
  describeModification,
  metricChange,
  orderZonesForBlocking,
  runBlockedReason,
  suggestScenarios,
  type Modification,
} from "./simulation";

const entity = (over: Partial<SpatialEntity> & { id: string; name: string }): SpatialEntity => ({
  world_id: "w",
  entity_type: "machine",
  position: [0, 0, 0],
  rotation: [0, 0, 0, 1],
  source: "user",
  confidence: 1,
  bounding_box: { min: [0, 0, 0], max: [2, 2, 2] },
  ...over,
});
const zone = (id: string, name: string, kind: Zone["kind"]): Zone => ({
  id,
  world_id: "w",
  name,
  kind,
  footprint: [
    [0, 0],
    [4, 0],
    [4, 4],
    [0, 4],
  ],
  y_min: 0,
  y_max: 3,
});

describe("format", () => {
  it("never shows unknown as zero", () => {
    expect(fmtNum(null)).toBe("unknown");
    expect(fmtNum(undefined)).toBe("unknown");
    expect(fmtNum(NaN)).toBe("unknown");
    expect(fmtMeters(null)).toBe("unknown");
    expect(fmtVec(null)).toBe("unknown");
    expect(fmtNum(0)).toBe("0");
    expect(fmtNum(-0.0001)).toBe("0");
    expect(fmtMeters(2.6)).toBe("2.6 m");
  });
  it("converts quaternions to degrees for display", () => {
    const half = Math.SQRT1_2;
    const [x, y, z] = quaternionToEulerDeg([0, half, 0, half]);
    expect(Math.round(x)).toBe(0);
    expect(Math.round(y)).toBe(90);
    expect(Math.round(z)).toBe(0);
    expect(quaternionToEulerDeg([0, 0, 0, 1]).map(Math.round)).toEqual([0, 0, 0]);
  });
});

describe("query builders", () => {
  it("builds the wire format the backend contract expects", () => {
    expect(withinDistance("e1", 5, { target: "machine" })).toEqual({
      query_type: "find_within_distance",
      target_entity: { kind: "entity_type", value: "machine" },
      spatial_constraints: [
        {
          kind: "within_distance",
          of: { kind: "entity_id", value: "e1" },
          distance_m: 5,
          measure: "footprint",
        },
      ],
      filters: { max_results: 50 },
    });
    expect(nearestTo("e1", { count: 3, excludeIds: ["e2"] }).spatial_constraints).toHaveLength(2);
    expect(inZone("z1", "fully_inside").spatial_constraints[0]).toMatchObject({
      kind: "inside_zone",
      mode: "fully_inside",
    });
  });

  it("describes queries in words using real names", () => {
    const lookup = makeLookup([entity({ id: "e1", name: "Emergency Exit" })], []);
    expect(describeQuery(withinDistance("e1", 5, { target: "machine" }), lookup)).toBe(
      "machine objects within 5 m of Emergency Exit (footprint distance)",
    );
  });

  it("only suggests commands the loaded world can answer", () => {
    const empty = buildSuggestions([], [], null);
    expect(empty).toEqual([]);
    const ents = [
      entity({ id: "x", name: "Emergency Exit", entity_type: "exit" }),
      entity({ id: "m", name: "Machine A" }),
    ];
    const ids = buildSuggestions(ents, [zone("z", "Pathway", "walkway")], null).map((s) => s.id);
    expect(ids).toContain("machines-near-exit");
    expect(ids).toContain("simulate-blocked-pathway");
    expect(ids).not.toContain("machine-nearest-entrance");
    expect(ids).not.toContain("restricted-objects");
  });

  it("builds route and straight-line obstacle queries", () => {
    const lookup = makeLookup(
      [entity({ id: "a", name: "Gate" }), entity({ id: "b", name: "Exit B", entity_type: "exit" })],
      [],
    );
    const route = routeBetween("a", "b");
    expect(route.query_type).toBe("route");
    expect(route.target_entity).toBeNull();
    expect(route.spatial_constraints[0]).toMatchObject({
      kind: "route_between",
      agent_radius_m: 0.4,
    });
    const obstacles = routeBetween("a", "b", "obstacles_on_route");
    expect(obstacles.query_type).toBe("obstacles_on_route");
    expect(describeQuery(obstacles, lookup)).toBe(
      "obstacles on the straight line from Gate to Exit B (agent radius 0.4 m)",
    );
    const ids = buildSuggestions(
      [
        entity({ id: "a", name: "Gate", entity_type: "entrance" }),
        entity({ id: "b", name: "Exit B", entity_type: "exit" }),
      ],
      [],
      null,
    ).map((s) => s.id);
    expect(ids).toEqual(expect.arrayContaining(["alternative-route", "obstacles-direct-line"]));
  });

  it("does not suggest distance queries for an anchor without geometry", () => {
    const ents = [
      entity({ id: "x", name: "Exit", entity_type: "exit", bounding_box: null }),
      entity({ id: "m", name: "Machine A" }),
    ];
    expect(buildSuggestions(ents, [], null).map((s) => s.id)).not.toContain("machines-near-exit");
  });
});

describe("simulation preview", () => {
  const ents = [
    entity({ id: "exit", name: "Exit A", entity_type: "exit", position: [1, 1, 1] }),
    entity({ id: "m", name: "Machine", position: [1, 1, 1] }),
  ];
  const zones = [zone("z", "Pathway", "walkway")];

  it("maps each modification kind to what the viewport draws", () => {
    const mods: Modification[] = [
      { kind: "block_zone", zone: { kind: "zone_id", value: "z" } },
      { kind: "disable_exit", entity: { kind: "entity_id", value: "exit" } },
      { kind: "remove_entity", entity: { kind: "entity_id", value: "m" } },
    ];
    const p = buildScenarioPreview(mods, ents, zones);
    expect(p.blockedZoneIds).toEqual(["z"]);
    expect(p.amberIds).toEqual(["exit", "m"]);
    expect(p.hiddenIds).toEqual(["m"]);
  });

  it("moves a ghost by the position delta", () => {
    const p = buildScenarioPreview(
      [
        {
          kind: "move_entity",
          entity: { kind: "entity_id", value: "m" },
          new_position: [11, 1, 1],
        },
      ],
      ents,
      zones,
    );
    expect(p.ghosts[0]?.center).toEqual([11, 1, 1]);
    expect(p.ghosts[0]?.size).toEqual([2, 2, 2]);
    expect(p.hiddenIds).toEqual(["m"]);
  });

  it("ignores references that do not exist", () => {
    const p = buildScenarioPreview(
      [{ kind: "remove_entity", entity: { kind: "entity_id", value: "nope" } }],
      ents,
      zones,
    );
    expect(p).toEqual({ hiddenIds: [], amberIds: [], ghosts: [], blockedZoneIds: [] });
  });

  it("describes modifications with names", () => {
    const lookup = makeLookup(ents, zones);
    expect(
      describeModification({ kind: "block_zone", zone: { kind: "zone_id", value: "z" } }, lookup),
    ).toBe("Block Pathway");
  });

  it("treats null metrics as 'no route', never zero", () => {
    expect(metricChange(3, 5)).toEqual({ kind: "changed", delta: 2 });
    expect(metricChange(3, 3)).toEqual({ kind: "unchanged" });
    expect(metricChange(3, null)).toEqual({ kind: "lost" });
    expect(metricChange(null, 3)).toEqual({ kind: "gained" });
    expect(metricChange(null, null)).toEqual({ kind: "unknown" });
  });
});

describe("feature detection from OpenAPI", () => {
  const base = { "/api/v1/worlds/{world_id}/queries": { post: {} } };
  it("reports nothing for the milestone-1 backend", () => {
    const f = detectFeatures(base);
    expect(f.aiQuery).toBe(false);
    expect(f.simulations).toBe(false);
    expect(f.worldRename).toBe(false);
  });
  it("turns features on as routes appear", () => {
    const f = detectFeatures({
      ...base,
      "/api/v1/worlds/{world_id}/ai-query": { post: {} },
      "/api/v1/worlds/{world_id}/simulations": { post: {}, get: {} },
      "/api/v1/worlds/{world_id}": { get: {}, patch: {} },
    });
    expect(f).toMatchObject({
      aiQuery: true,
      simulations: true,
      simulationList: true,
      worldRename: true,
    });
  });
  it("needs both member routes for sharing, and the versions route for history", () => {
    const listOnly = detectFeatures({ ...base, "/api/v1/worlds/{world_id}/members": { get: {} } });
    expect(listOnly.share).toBe(false);
    const f = detectFeatures({
      ...base,
      "/api/v1/worlds/{world_id}/members": { get: {} },
      "/api/v1/worlds/{world_id}/members/{user_sub}": { put: {}, delete: {} },
      "/api/v1/worlds/{world_id}/versions": { get: {} },
      "/api/v1/worlds/{world_id}/assets": { post: {} },
    });
    expect(f).toMatchObject({ share: true, versionHistory: true, assetUpload: true });
  });
});

describe("boundsOf", () => {
  it("unions bounding boxes and ignores entities without geometry", () => {
    const b = boundsOf([
      entity({ id: "a", name: "a", bounding_box: { min: [0, 0, 0], max: [1, 1, 1] } }),
      entity({ id: "b", name: "b", bounding_box: { min: [5, 0, -2], max: [6, 3, 1] } }),
      entity({ id: "c", name: "c", bounding_box: null }),
    ]);
    expect(b).toEqual({ min: [0, 0, -2], max: [6, 3, 1] });
    expect(boundsOf([])).toBeNull();
  });
});

describe("simulation helpers", () => {
  const z = (id: string, name: string, kind: string) =>
    ({
      id,
      world_id: "w",
      name,
      kind,
      footprint: [
        [0, 0],
        [1, 0],
        [1, 1],
      ],
    }) as unknown as Zone;
  const e = (id: string, name: string, type: string) =>
    ({
      id,
      world_id: "w",
      name,
      entity_type: type,
      position: [0, 0, 0],
    }) as unknown as SpatialEntity;

  it("suggests blocking walkways and disabling exits from the world's own data", () => {
    const s = suggestScenarios(
      [e("x2", "West Exit", "exit"), e("m", "Press", "machine"), e("x1", "East Exit", "exit")],
      [z("z1", "Storage", "work_area"), z("z2", "Main Pathway", "walkway")],
    );
    expect(s.map((x) => x.label)).toEqual([
      "Block Main Pathway",
      "Disable East Exit",
      "Disable West Exit",
    ]);
    expect(s[0]?.modifications).toEqual([
      { kind: "block_zone", zone: { kind: "zone_id", value: "z2" } },
    ]);
    expect(
      suggestScenarios([e("m", "Press", "machine")], [z("z1", "Storage", "work_area")]),
    ).toEqual([]);
  });

  it("lists walkway zones first for blocking", () => {
    const ordered = orderZonesForBlocking([
      z("a", "Storage", "work_area"),
      z("b", "Main Pathway", "walkway"),
      z("c", "Restricted", "restricted"),
    ]);
    expect(ordered.map((x) => x.name)).toEqual(["Main Pathway", "Restricted", "Storage"]);
  });

  it("explains why Run is disabled", () => {
    const ok = {
      checking: false,
      available: true,
      modifications: 1,
      running: false,
      validNumbers: true,
    };
    expect(runBlockedReason(ok)).toBeNull();
    expect(runBlockedReason({ ...ok, modifications: 0 })).toMatch(/Add at least one change/);
    expect(runBlockedReason({ ...ok, checking: true })).toMatch(/Checking/);
    expect(runBlockedReason({ ...ok, available: false })).toMatch(/does not offer/);
    expect(runBlockedReason({ ...ok, validNumbers: false })).toMatch(/positive numbers/);
    expect(runBlockedReason({ ...ok, running: true })).toBe("Running…");
  });
});
