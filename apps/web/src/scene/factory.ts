/**
 * Procedural factory dressing: extra visual parts derived from entity bounding boxes.
 *
 * This is decoration only. It is not scan data and is never used for queries, routes or
 * simulations (those use the stored entity geometry). Every part lies on or around a real
 * bounding box, so the picture stays truthful about where objects are. Pure and deterministic:
 * the same entities always give the same parts, which makes it unit-testable without WebGL.
 */
import type { SpatialEntity, Vec3 } from "../api/types";

export type PartShape = "box" | "cylinder-x" | "cylinder-y" | "cylinder-z";

export interface Part {
  shape: PartShape;
  /** Center in world meters (Y-up). */
  center: Vec3;
  /** Full world-axis extents [x, y, z] in meters. A cylinder's axis is the named axis, so its
   * length is the extent on that axis and the other two extents are its diameter. */
  size: Vec3;
  color: number;
  /** Visual role, used for materials and tests. */
  role:
    | "floor"
    | "wall"
    | "plinth"
    | "cabinet"
    | "beacon"
    | "roller"
    | "rail"
    | "leg"
    | "upright"
    | "shelf"
    | "sign"
    | "wheel"
    | "lid";
}

const C = {
  steel: 0x6a5d50,
  darkSteel: 0x3d342b,
  kraft: 0xb88f55,
  floor: 0xd9cdb4,
  wall: 0xcbbfa5,
  rack: 0x4d6f8f,
  shelf: 0xd9a441,
  exitGreen: 0x2f8f6a,
  entrancePink: 0xec4f97,
  beacon: 0xd9a441,
  cabinet: 0x8a7d6c,
} as const;

export const FLOOR_MARGIN_M = 2;
export const WALL_HEIGHT_M = 1.6;
const WALL_THICKNESS_M = 0.15;
const ROLLER_PITCH_M = 0.3;
const LEG_PITCH_M = 1.5;

interface Box {
  min: Vec3;
  max: Vec3;
}

function boxOf(e: SpatialEntity): Box | null {
  const b = e.bounding_box;
  return b ? { min: [...b.min], max: [...b.max] } : null;
}

const mid = (a: number, b: number) => (a + b) / 2;
const part = (
  role: Part["role"],
  shape: PartShape,
  center: Vec3,
  size: Vec3,
  color: number,
): Part => ({ role, shape, center, size, color });

function machine(b: Box): Part[] {
  const w = b.max[0] - b.min[0];
  const h = b.max[1] - b.min[1];
  const d = b.max[2] - b.min[2];
  const cx = mid(b.min[0], b.max[0]);
  const cz = mid(b.min[2], b.max[2]);
  const out: Part[] = [
    part("plinth", "box", [cx, b.min[1] + 0.06, cz], [w + 0.1, 0.12, d + 0.1], C.darkSteel),
  ];
  const cabW = Math.min(0.4, w * 0.35);
  const cabD = Math.min(0.3, d * 0.3);
  const cabH = Math.min(0.7, h * 0.5);
  out.push(
    part(
      "cabinet",
      "box",
      [b.max[0] - cabW / 2 + 0.02, b.max[1] + cabH / 2 - 0.02, b.max[2] - cabD / 2 + 0.02],
      [cabW, cabH, cabD],
      C.cabinet,
    ),
  );
  out.push(
    part(
      "beacon",
      "cylinder-y",
      [b.min[0] + 0.15, b.max[1] + 0.2, b.min[2] + 0.15],
      [0.12, 0.4, 0.12],
      C.beacon,
    ),
  );
  return out;
}

function conveyor(b: Box): Part[] {
  const w = b.max[0] - b.min[0];
  const d = b.max[2] - b.min[2];
  const alongX = w >= d;
  const length = alongX ? w : d;
  const across = alongX ? d : w;
  const top = b.max[1];
  const out: Part[] = [];
  const count = Math.max(1, Math.floor(length / ROLLER_PITCH_M));
  for (let i = 0; i < count; i += 1) {
    const t = (i + 0.5) / count;
    const along = (alongX ? b.min[0] : b.min[2]) + t * length;
    out.push(
      alongX
        ? part(
            "roller",
            "cylinder-z",
            [along, top - 0.06, mid(b.min[2], b.max[2])],
            [0.1, 0.1, across - 0.12],
            C.steel,
          )
        : part(
            "roller",
            "cylinder-x",
            [mid(b.min[0], b.max[0]), top - 0.06, along],
            [across - 0.12, 0.1, 0.1],
            C.steel,
          ),
    );
  }
  for (const side of [-1, 1] as const) {
    out.push(
      alongX
        ? part(
            "rail",
            "box",
            [
              mid(b.min[0], b.max[0]),
              top - 0.04,
              mid(b.min[2], b.max[2]) + (side * (across - 0.06)) / 2,
            ],
            [length, 0.1, 0.06],
            C.darkSteel,
          )
        : part(
            "rail",
            "box",
            [
              mid(b.min[0], b.max[0]) + (side * (across - 0.06)) / 2,
              top - 0.04,
              mid(b.min[2], b.max[2]),
            ],
            [0.06, 0.1, length],
            C.darkSteel,
          ),
    );
  }
  const legs = Math.max(2, Math.floor(length / LEG_PITCH_M) + 1);
  const legH = Math.max(top - b.min[1] - 0.1, 0.05);
  for (let i = 0; i < legs; i += 1) {
    const t = legs === 1 ? 0.5 : i / (legs - 1);
    const along = (alongX ? b.min[0] : b.min[2]) + 0.05 + t * (length - 0.1);
    for (const side of [-1, 1] as const) {
      const offset = (side * (across - 0.1)) / 2;
      out.push(
        alongX
          ? part(
              "leg",
              "box",
              [along, b.min[1] + legH / 2, mid(b.min[2], b.max[2]) + offset],
              [0.06, legH, 0.06],
              C.darkSteel,
            )
          : part(
              "leg",
              "box",
              [mid(b.min[0], b.max[0]) + offset, b.min[1] + legH / 2, along],
              [0.06, legH, 0.06],
              C.darkSteel,
            ),
      );
    }
  }
  return out;
}

function rack(b: Box): Part[] {
  const w = b.max[0] - b.min[0];
  const h = b.max[1] - b.min[1];
  const d = b.max[2] - b.min[2];
  const out: Part[] = [];
  const t = 0.06;
  for (const sx of [0, 1] as const) {
    for (const sz of [0, 1] as const) {
      out.push(
        part(
          "upright",
          "box",
          [
            sx ? b.max[0] - t / 2 : b.min[0] + t / 2,
            mid(b.min[1], b.max[1]),
            sz ? b.max[2] - t / 2 : b.min[2] + t / 2,
          ],
          [t, h, t],
          C.rack,
        ),
      );
    }
  }
  for (const f of [0.1, 0.4, 0.7]) {
    out.push(
      part(
        "shelf",
        "box",
        [mid(b.min[0], b.max[0]), b.min[1] + f * h, mid(b.min[2], b.max[2])],
        [w - 0.04, 0.05, d - 0.04],
        C.shelf,
      ),
    );
  }
  return out;
}

function door(b: Box, color: number): Part[] {
  const w = b.max[0] - b.min[0];
  const d = b.max[2] - b.min[2];
  const alongX = w >= d;
  const size: Vec3 = alongX ? [w, 0.35, 0.06] : [0.06, 0.35, d];
  return [
    part(
      "sign",
      "box",
      [mid(b.min[0], b.max[0]), b.max[1] + 0.25, mid(b.min[2], b.max[2])],
      size,
      color,
    ),
  ];
}

function cart(b: Box): Part[] {
  const out: Part[] = [];
  for (const sx of [0, 1] as const) {
    for (const sz of [0, 1] as const) {
      out.push(
        part(
          "wheel",
          "cylinder-x",
          [
            sx ? b.max[0] - 0.08 : b.min[0] + 0.08,
            b.min[1] + 0.06,
            sz ? b.max[2] - 0.08 : b.min[2] + 0.08,
          ],
          [0.05, 0.12, 0.12],
          C.darkSteel,
        ),
      );
    }
  }
  return out;
}

function cabinet(b: Box): Part[] {
  return [
    part(
      "lid",
      "box",
      [mid(b.min[0], b.max[0]), b.max[1] + 0.02, mid(b.min[2], b.max[2])],
      [b.max[0] - b.min[0] + 0.04, 0.04, b.max[2] - b.min[2] + 0.04],
      C.darkSteel,
    ),
  ];
}

/** Union of all entity boxes, or null when nothing has geometry. */
export function worldBounds(entities: SpatialEntity[]): Box | null {
  let min: Vec3 | null = null;
  let max: Vec3 | null = null;
  for (const e of entities) {
    const b = boxOf(e);
    if (!b) continue;
    min = min
      ? [Math.min(min[0], b.min[0]), Math.min(min[1], b.min[1]), Math.min(min[2], b.min[2])]
      : [...b.min];
    max = max
      ? [Math.max(max[0], b.max[0]), Math.max(max[1], b.max[1]), Math.max(max[2], b.max[2])]
      : [...b.max];
  }
  return min && max ? { min, max } : null;
}

/** Floor slab and perimeter walls around everything that has a bounding box. */
function shell(bounds: Box): Part[] {
  const x0 = bounds.min[0] - FLOOR_MARGIN_M;
  const x1 = bounds.max[0] + FLOOR_MARGIN_M;
  const z0 = bounds.min[2] - FLOOR_MARGIN_M;
  const z1 = bounds.max[2] + FLOOR_MARGIN_M;
  const w = x1 - x0;
  const d = z1 - z0;
  const cx = mid(x0, x1);
  const cz = mid(z0, z1);
  const t = WALL_THICKNESS_M;
  const h = WALL_HEIGHT_M;
  return [
    part("floor", "box", [cx, -0.06, cz], [w, 0.1, d], C.floor),
    part("wall", "box", [cx, h / 2, z0 - t / 2], [w + 2 * t, h, t], C.wall),
    part("wall", "box", [cx, h / 2, z1 + t / 2], [w + 2 * t, h, t], C.wall),
    part("wall", "box", [x0 - t / 2, h / 2, cz], [t, h, d], C.wall),
    part("wall", "box", [x1 + t / 2, h / 2, cz], [t, h, d], C.wall),
  ];
}

/** Whether this world looks like a factory: it has at least one machine, conveyor or rack. */
export function looksLikeFactory(entities: SpatialEntity[]): boolean {
  return entities.some(
    (e) =>
      Boolean(e.bounding_box) &&
      ["machine", "conveyor", "storage_rack"].includes(e.entity_type ?? ""),
  );
}

/** All dressing parts for the world, in a stable order (sorted by entity name, then id). */
export function buildFactoryParts(entities: SpatialEntity[]): Part[] {
  const sorted = [...entities].sort(
    (a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id),
  );
  const bounds = worldBounds(sorted);
  if (!bounds) return [];
  const parts: Part[] = shell(bounds);
  for (const e of sorted) {
    const b = boxOf(e);
    if (!b) continue;
    switch (e.entity_type) {
      case "machine":
      case "workstation":
        parts.push(...machine(b));
        break;
      case "conveyor":
        parts.push(...conveyor(b));
        break;
      case "storage_rack":
        parts.push(...rack(b));
        break;
      case "exit":
        parts.push(...door(b, C.exitGreen));
        break;
      case "entrance":
        parts.push(...door(b, C.entrancePink));
        break;
      case "cart":
        parts.push(...cart(b));
        break;
      case "cabinet":
        parts.push(...cabinet(b));
        break;
      default:
        break;
    }
  }
  return parts;
}
