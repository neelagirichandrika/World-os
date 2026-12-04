import type { EntityCreate } from "../api/types";

/**
 * Client-side checks for the Manage "Add entity" form. They mirror the `EntityCreate` contract
 * (packages/contracts/worldos_contracts/entity.py) so obvious mistakes are caught before a request
 * is sent. The API validates again and stays the authority.
 */
export interface EntityFormInput {
  name: string;
  entityType: string;
  position: [string, string, string];
  /** Off = the size is unknown: no bounding box is sent (never a zero-size box). */
  hasSize: boolean;
  size: [string, string, string];
  isObstacle: boolean;
}

export type EntityFormField = "name" | "entityType" | "position" | "size";
export type EntityFormErrors = Partial<Record<EntityFormField, string>>;
export type EntityFormResult =
  { ok: true; body: EntityCreate } | { ok: false; errors: EntityFormErrors };

/** Same pattern as `EntityType` in the contracts. */
export const ENTITY_TYPE_PATTERN = /^[a-z][a-z0-9_]{1,39}$/;
export const NAME_MAX = 200;
export const COMMON_ENTITY_TYPES = [
  "machine",
  "exit",
  "entrance",
  "shelf",
  "wall",
  "workstation",
  "forklift",
  "unknown",
] as const;

/** Empty text is not a number here: an unknown coordinate must never become 0. */
function parse(text: string): number {
  const t = text.trim();
  return t === "" ? NaN : Number(t);
}

export function validateEntityForm(input: EntityFormInput): EntityFormResult {
  const errors: EntityFormErrors = {};
  const name = input.name.trim();
  if (name === "") errors.name = "Enter a name.";
  else if (name.length > NAME_MAX) errors.name = `Use at most ${NAME_MAX} characters.`;

  const entityType = input.entityType.trim();
  if (!ENTITY_TYPE_PATTERN.test(entityType))
    errors.entityType =
      "Use 2 to 40 lowercase letters, digits or _, starting with a letter (for example machine).";

  const position = input.position.map(parse);
  if (position.some((v) => !Number.isFinite(v)))
    errors.position = "Enter a number for X, Y and Z (meters).";

  const size = input.size.map(parse);
  if (input.hasSize && size.some((v) => !Number.isFinite(v) || v <= 0))
    errors.size = "Each size must be a number greater than 0 (meters).";

  if (Object.keys(errors).length > 0) return { ok: false, errors };

  const [px, py, pz] = position as [number, number, number];
  const body: EntityCreate = {
    name,
    entity_type: entityType,
    position: [px, py, pz],
    is_obstacle: input.isObstacle,
  };
  if (input.hasSize) {
    // The position is the box center, so it always lies inside the box (an API rule).
    const [sx, sy, sz] = size as [number, number, number];
    body.bounding_box = {
      min: [px - sx / 2, py - sy / 2, pz - sz / 2],
      max: [px + sx / 2, py + sy / 2, pz + sz / 2],
    };
  }
  return { ok: true, body };
}

/** Types to suggest: the common vocabulary plus whatever this world already uses, sorted. */
export function entityTypeSuggestions(existing: readonly (string | null | undefined)[]): string[] {
  const set = new Set<string>(COMMON_ENTITY_TYPES);
  for (const t of existing) if (t && ENTITY_TYPE_PATTERN.test(t)) set.add(t);
  return [...set].sort((a, b) => a.localeCompare(b));
}
