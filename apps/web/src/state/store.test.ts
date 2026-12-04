import { beforeEach, describe, expect, it } from "vitest";
import { DEFAULT_VIEW, NO_HIGHLIGHT, useUi } from "./store";

beforeEach(() => {
  useUi.setState({
    scopeWorldId: null,
    selectedEntityId: null,
    selectedZoneId: null,
    highlight: NO_HIGHLIGHT,
    view: DEFAULT_VIEW,
    runs: [],
    activeRunId: null,
    activity: [],
  });
});

describe("ui store", () => {
  it("selecting an entity clears the zone selection and vice versa", () => {
    const s = useUi.getState();
    s.selectZone("z1");
    s.selectEntity("e1");
    expect(useUi.getState()).toMatchObject({ selectedEntityId: "e1", selectedZoneId: null });
    useUi.getState().selectZone("z2");
    expect(useUi.getState()).toMatchObject({ selectedEntityId: null, selectedZoneId: "z2" });
  });

  it("resets selections and highlights only when the world actually changes", () => {
    const s = useUi.getState();
    expect(s.enterWorld("w1")).toBe(true);
    useUi.getState().selectEntity("e1");
    useUi.getState().setHighlight({ ...NO_HIGHLIGHT, ids: ["e1"] });
    expect(useUi.getState().enterWorld("w1")).toBe(false);
    expect(useUi.getState().selectedEntityId).toBe("e1");
    expect(useUi.getState().enterWorld("w2")).toBe(true);
    expect(useUi.getState()).toMatchObject({ selectedEntityId: null, highlight: NO_HIGHLIGHT });
  });

  it("keeps a bounded, updatable activity log", () => {
    const id = useUi.getState().log({ kind: "query", status: "pending", title: "q" });
    useUi.getState().patchEvent(id, { status: "ok", detail: "3 results" });
    expect(useUi.getState().activity[0]).toMatchObject({ status: "ok", detail: "3 results" });
    for (let i = 0; i < 250; i += 1)
      useUi.getState().log({ kind: "system", status: "ok", title: `e${i}` });
    expect(useUi.getState().activity.length).toBe(200);
  });

  it("keeps the newest runs first and caps history", () => {
    const run = (id: string) => ({
      id,
      at: 0,
      worldId: "w",
      description: id,
      status: "ok" as const,
      source: "structured" as const,
    });
    for (let i = 0; i < 40; i += 1) useUi.getState().upsertRun(run(`r${i}`));
    expect(useUi.getState().runs).toHaveLength(30);
    expect(useUi.getState().runs[0]?.id).toBe("r39");
    useUi.getState().upsertRun({ ...run("r39"), description: "updated" });
    expect(useUi.getState().runs.filter((r) => r.id === "r39")).toHaveLength(1);
  });
});
