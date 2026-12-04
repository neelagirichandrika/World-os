import { describe, expect, it } from "vitest";
import { entityTypeSuggestions, validateEntityForm, type EntityFormInput } from "./entityForm";

const valid: EntityFormInput = {
  name: "  Press 4 ",
  entityType: "machine",
  position: ["10", "1", "-2.5"],
  hasSize: true,
  size: ["2", "2", "1"],
  isObstacle: true,
};

describe("validateEntityForm", () => {
  it("builds an EntityCreate body with a box centered on the position", () => {
    const r = validateEntityForm(valid);
    expect(r).toEqual({
      ok: true,
      body: {
        name: "Press 4",
        entity_type: "machine",
        position: [10, 1, -2.5],
        is_obstacle: true,
        bounding_box: { min: [9, 0, -3], max: [11, 2, -2] },
      },
    });
  });

  it("sends no bounding box when the size is unknown (never a zero box)", () => {
    const r = validateEntityForm({ ...valid, hasSize: false, size: ["", "", ""] });
    expect(r.ok).toBe(true);
    if (r.ok) expect("bounding_box" in r.body).toBe(false);
  });

  it("keeps the non-obstacle flag", () => {
    const r = validateEntityForm({ ...valid, isObstacle: false });
    expect(r.ok && r.body.is_obstacle).toBe(false);
  });

  it("rejects a blank or too long name", () => {
    for (const name of ["", "   ", "x".repeat(201)]) {
      const r = validateEntityForm({ ...valid, name });
      expect(r.ok).toBe(false);
      if (!r.ok) expect(Object.keys(r.errors)).toEqual(["name"]);
    }
  });

  it.each(["Machine", "not valid!", "a", "1machine", "x".repeat(41), ""])(
    "rejects entity type %j (contract pattern)",
    (entityType) => {
      const r = validateEntityForm({ ...valid, entityType });
      expect(r.ok).toBe(false);
      if (!r.ok) expect(r.errors.entityType).toBeDefined();
    },
  );

  it("accepts snake_case types", () => {
    expect(validateEntityForm({ ...valid, entityType: "fire_door_2" }).ok).toBe(true);
  });

  it.each([
    ["", "0", "0"],
    ["abc", "0", "0"],
    ["1e999", "0", "0"],
    ["0", " ", "0"],
  ])("rejects position %j: empty is unknown, not 0", (...position) => {
    const r = validateEntityForm({ ...valid, position: position as [string, string, string] });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.errors.position).toBeDefined();
  });

  it.each([
    ["0", "1", "1"],
    ["-1", "1", "1"],
    ["x", "1", "1"],
    ["", "1", "1"],
  ])("rejects size %j", (...size) => {
    const r = validateEntityForm({ ...valid, size: size as [string, string, string] });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.errors.size).toBeDefined();
  });

  it("reports every invalid field at once", () => {
    const r = validateEntityForm({
      name: "",
      entityType: "BAD",
      position: ["", "", ""],
      hasSize: true,
      size: ["0", "0", "0"],
      isObstacle: true,
    });
    expect(r.ok).toBe(false);
    if (!r.ok)
      expect(Object.keys(r.errors).sort()).toEqual(["entityType", "name", "position", "size"]);
  });
});

describe("entityTypeSuggestions", () => {
  it("merges the world's valid types with the common ones, sorted and unique", () => {
    const s = entityTypeSuggestions(["conveyor", "machine", null, "Bad Type", undefined]);
    expect(s).toContain("conveyor");
    expect(s).not.toContain("Bad Type");
    expect(s.filter((t) => t === "machine")).toHaveLength(1);
    expect([...s].sort((a, b) => a.localeCompare(b))).toEqual(s);
  });
});
