import { describe, expect, it } from "vitest";
import { FULL_ACCESS, accessOf } from "./access";

const ID = "9c31d43d-3f13-5ac9-83a3-7abd69a653d9";

describe("accessOf", () => {
  it("is the public demo only when the server says so", () => {
    expect(accessOf({ public_demo: "enabled", demo_world_id: ID }, false)).toEqual({
      publicDemo: true,
      demoWorldId: ID,
    });
    expect(accessOf({}, false)).toEqual(FULL_ACCESS);
    expect(accessOf(undefined, false)).toEqual(FULL_ACCESS);
    expect(accessOf({ public_demo: "disabled", demo_world_id: ID }, false)).toEqual(FULL_ACCESS);
  });

  it("is never the demo for a browser that sends credentials", () => {
    expect(accessOf({ public_demo: "enabled", demo_world_id: ID }, true)).toEqual(FULL_ACCESS);
  });

  it("ignores a malformed world id", () => {
    expect(accessOf({ public_demo: "enabled", demo_world_id: "../x" }, false)).toEqual({
      publicDemo: true,
      demoWorldId: null,
    });
  });
});
