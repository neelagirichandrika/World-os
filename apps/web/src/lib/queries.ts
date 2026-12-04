/**
 * Builders for structured SpatialQuery requests (docs/DATA_CONTRACTS.md). Every query built here
 * is sent to the backend as-is; the browser never computes spatial answers.
 */
import type { Ref, SpatialEntity, SpatialQuery, Zone } from "../api/types";

export type Measure = "footprint" | "centroid";

type Constraints = SpatialQuery["spatial_constraints"];
/** The generated type expands the 1..10 list into a tuple; build normal arrays and narrow here. */
const constraints = (...items: Constraints[number][]): Constraints => items as Constraints;

export const entityRef = (id: string): Ref => ({ kind: "entity_id", value: id });
export const typeRef = (entityType: string): Ref => ({ kind: "entity_type", value: entityType });
export const zoneRef = (id: string): Ref => ({ kind: "zone_id", value: id });

export function withinDistance(
  anchorId: string,
  distanceM: number,
  opts: { target?: string | null; measure?: Measure; maxResults?: number } = {},
): SpatialQuery {
  return {
    query_type: "find_within_distance",
    target_entity: opts.target ? typeRef(opts.target) : null,
    spatial_constraints: constraints({
      kind: "within_distance",
      of: entityRef(anchorId),
      distance_m: distanceM,
      measure: opts.measure ?? "footprint",
    }),
    filters: { max_results: opts.maxResults ?? 50 },
  };
}

export function nearestTo(
  anchorId: string,
  opts: { target?: string | null; measure?: Measure; count?: number; excludeIds?: string[] } = {},
): SpatialQuery {
  return {
    query_type: "find_nearest",
    target_entity: opts.target ? typeRef(opts.target) : null,
    spatial_constraints: constraints(
      { kind: "nearest_to", of: entityRef(anchorId), measure: opts.measure ?? "footprint" },
      ...(opts.excludeIds?.length
        ? [{ kind: "exclude" as const, refs: opts.excludeIds.map(entityRef) as [Ref, ...Ref[]] }]
        : []),
    ),
    filters: { max_results: opts.count ?? 1 },
  };
}

export function inZone(
  zoneId: string,
  mode: "overlaps" | "fully_inside" | "centroid_inside" = "overlaps",
): SpatialQuery {
  return {
    query_type: "objects_in_zone",
    target_entity: null,
    spatial_constraints: constraints({ kind: "inside_zone", zone: zoneRef(zoneId), mode }),
    filters: { max_results: 200 },
  };
}

export function intersectsWith(anchorId: string): SpatialQuery {
  return {
    query_type: "intersections",
    target_entity: null,
    spatial_constraints: constraints({ kind: "intersects_with", of: entityRef(anchorId) }),
    filters: { max_results: 50 },
  };
}

export function routeBetween(
  originId: string,
  destinationId: string,
  queryType: "route" | "obstacles_on_route" = "route",
): SpatialQuery {
  return {
    query_type: queryType,
    target_entity: null,
    spatial_constraints: constraints({
      kind: "route_between",
      origin: entityRef(originId),
      destination: entityRef(destinationId),
      agent_radius_m: 0.4,
    }),
    filters: { max_results: 1 },
  };
}

// ---------------------------------------------------------------- description

export interface Lookup {
  entities: Map<string, SpatialEntity>;
  zones: Map<string, Zone>;
}

export function makeLookup(entities: SpatialEntity[], zones: Zone[]): Lookup {
  return {
    entities: new Map(entities.map((e) => [e.id, e])),
    zones: new Map(zones.map((z) => [z.id, z])),
  };
}

function refText(ref: Ref | null | undefined, lookup: Lookup): string {
  if (!ref) return "any object";
  switch (ref.kind) {
    case "entity_id":
      return lookup.entities.get(ref.value)?.name ?? `entity ${ref.value.slice(0, 8)}`;
    case "zone_id":
      return lookup.zones.get(ref.value)?.name ?? `zone ${ref.value.slice(0, 8)}`;
    case "entity_type":
      return `${ref.value} objects`;
    default:
      return ref.value;
  }
}

/** Plain-language rendering of a structured query, shown next to every result. */
export function describeQuery(q: SpatialQuery, lookup: Lookup): string {
  const c = q.spatial_constraints[0];
  if (!c) return q.query_type;
  const target = refText(q.target_entity, lookup);
  switch (c.kind) {
    case "within_distance":
      return `${target} within ${c.distance_m} m of ${refText(c.of, lookup)} (${c.measure} distance)`;
    case "nearest_to":
      return `${q.filters?.max_results ?? 1} nearest ${target} to ${refText(c.of, lookup)} (${c.measure} distance)`;
    case "inside_zone":
      return `${target} ${c.mode === "fully_inside" ? "fully inside" : c.mode === "centroid_inside" ? "centered in" : "overlapping"} ${refText(c.zone, lookup)}`;
    case "intersects_with":
      return `${target} intersecting ${refText(c.of, lookup)}`;
    case "distance_to":
      return `distance from ${target} to ${refText(c.of, lookup)}`;
    case "route_between":
      if (q.query_type === "obstacles_on_route")
        return `obstacles on the straight line from ${refText(c.origin, lookup)} to ${refText(c.destination, lookup)} (agent radius ${c.agent_radius_m} m)`;
      return `route from ${refText(c.origin, lookup)} to ${refText(c.destination, lookup)} (agent radius ${c.agent_radius_m} m)`;
    default:
      return q.query_type;
  }
}

// ---------------------------------------------------------------- suggestions

export interface Suggestion {
  id: string;
  label: string;
  /** What will be sent, in words. */
  hint: string;
  query?: SpatialQuery;
  /** Non-query action handled by the UI. */
  action?: "simulate-block";
  /** Zone id for the `simulate-block` action. */
  zoneId?: string;
}

const first = (entities: SpatialEntity[], type: string) =>
  entities.find((e) => e.entity_type === type);

/**
 * Quick commands derived from what actually exists in the loaded world. Nothing is suggested for
 * entity types or zones the world does not have.
 */
export function buildSuggestions(
  entities: SpatialEntity[],
  zones: Zone[],
  selected: SpatialEntity | null,
): Suggestion[] {
  const out: Suggestion[] = [];
  const hasType = (t: string) => entities.some((e) => e.entity_type === t);
  const exit = first(entities, "exit");
  const entrance = first(entities, "entrance");

  if (exit && hasType("machine") && exit.bounding_box) {
    out.push({
      id: "machines-near-exit",
      label: `Machines within 5 m of ${exit.name}`,
      hint: "find_within_distance, footprint",
      query: withinDistance(exit.id, 5, { target: "machine" }),
    });
  }
  if (entrance && hasType("machine") && entrance.bounding_box) {
    out.push({
      id: "machine-nearest-entrance",
      label: `Nearest machine to ${entrance.name}`,
      hint: "find_nearest, footprint",
      query: nearestTo(entrance.id, { target: "machine", count: 1 }),
    });
  }
  const restricted = zones.find((z) => z.kind === "restricted");
  if (restricted) {
    out.push({
      id: "restricted-objects",
      label: `Objects in ${restricted.name}`,
      hint: "objects_in_zone, overlaps",
      query: inZone(restricted.id, "overlaps"),
    });
  }
  const storage = zones.find((z) => z.kind === "work_area");
  if (storage) {
    out.push({
      id: "inside-work-area",
      label: `Objects fully inside ${storage.name}`,
      hint: "objects_in_zone, fully_inside",
      query: inZone(storage.id, "fully_inside"),
    });
  }
  if (entrance && exit) {
    out.push({
      id: "alternative-route",
      label: `Route from ${entrance.name} to ${exit.name}`,
      hint: "route, agent radius 0.4 m, edge to edge",
      query: routeBetween(entrance.id, exit.id),
    });
    out.push({
      id: "obstacles-direct-line",
      label: `Obstacles between ${entrance.name} and ${exit.name}`,
      hint: "obstacles_on_route: what blocks the straight line",
      query: routeBetween(entrance.id, exit.id, "obstacles_on_route"),
    });
  }
  const walkway = zones.find((z) => z.kind === "walkway");
  if (walkway) {
    out.push({
      id: "simulate-blocked-pathway",
      label: `Simulate blocked ${walkway.name}`,
      hint: "opens the simulation workspace",
      action: "simulate-block",
      zoneId: walkway.id,
    });
  }
  if (selected?.bounding_box) {
    out.unshift({
      id: "nearest-to-selection",
      label: `5 nearest to ${selected.name}`,
      hint: "find_nearest, footprint",
      query: nearestTo(selected.id, { count: 5 }),
    });
  }
  return out;
}
