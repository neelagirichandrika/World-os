import { useEffect, useRef, useState } from "react";
import type { SpatialEntity, Vec3, Zone } from "../../api/types";
import { SceneEngine, type ScenarioPreview } from "../../scene/engine";
import { looksLikeFactory } from "../../scene/factory";
import { setEngine } from "../../scene/registry";
import { useCursor, useUi } from "../../state/store";
import { ErrorNotice } from "../../ui/primitives";

interface Props {
  entities: SpatialEntity[];
  zones: Zone[];
  scenario?: ScenarioPreview | null;
  /** Simulation routes: `route` replaces the query route, `baseline` is drawn in grey. */
  simRoutes?: { route: Vec3[] | null; baseline: Vec3[] | null } | null;
}

const TEST_HOOKS = import.meta.env.DEV || import.meta.env.VITE_EXPOSE_TEST_HOOKS === "true";

interface TestWindow {
  __worldos?: unknown;
  __worldosLive?: () => number;
}

/**
 * React wrapper around SceneEngine. Mounted with `key={worldId}` by the explorer, so switching
 * worlds disposes the whole WebGL context and builds a fresh one (no state leaks between worlds).
 */
export function Viewport({ entities, zones, scenario = null, simRoutes = null }: Props) {
  const host = useRef<HTMLDivElement>(null);
  const [engine, setEngineState] = useState<SceneEngine | null>(null);
  const [failure, setFailure] = useState<Error | null>(null);
  const framed = useRef(false);

  const selectedId = useUi((s) => s.selectedEntityId);
  const hoveredId = useUi((s) => s.hoveredEntityId);
  const selectedZoneId = useUi((s) => s.selectedZoneId);
  const highlight = useUi((s) => s.highlight);
  const view = useUi((s) => s.view);

  useEffect(() => {
    if (!host.current) return;
    const ui = useUi.getState();
    let e: SceneEngine;
    try {
      e = new SceneEngine(host.current, {
        onSelect: (id) => ui.selectEntity(id),
        onHover: (id) => ui.hoverEntity(id),
        onPointer: (ground, camera) => useCursor.getState().set(ground, camera),
      });
    } catch (err) {
      setFailure(err instanceof Error ? err : new Error(String(err)));
      return;
    }
    setFailure(null);
    setEngine(e);
    setEngineState(e);
    if (TEST_HOOKS) {
      const w = window as unknown as TestWindow;
      w.__worldos = {
        engine: e,
        stats: () => e.stats(),
        screenPositionOf: (id: string) => e.screenPositionOf(id),
        cameraPosition: () => e.cameraPosition(),
      };
      w.__worldosLive = () => SceneEngine.live;
    }
    return () => {
      setEngine(null);
      setEngineState(null);
      useCursor.getState().set(null, null);
      // A loaded model lives in this engine only; reset its UI state with it.
      useUi.getState().setModel({ status: "idle" });
      useUi.getState().setView({ model: false });
      e.dispose();
      if (TEST_HOOKS) delete (window as unknown as TestWindow).__worldos;
    };
  }, []);

  useEffect(() => {
    if (!engine) return;
    engine.setWorld(entities, zones);
    if (!framed.current && (entities.length > 0 || zones.length > 0)) {
      framed.current = true;
      engine.frameAll(false);
    }
  }, [engine, entities, zones]);

  useEffect(() => {
    engine?.setContent({
      selectedId,
      hoveredId,
      highlightIds: highlight.ids,
      markers: highlight.markers,
      route: simRoutes ? simRoutes.route : (highlight.route as Vec3[] | null),
      baselineRoute: simRoutes?.baseline ?? null,
      zoneOutline: highlight.zoneFootprint,
      selectedZoneId,
      view,
      scenario,
    });
  }, [
    engine,
    selectedId,
    hoveredId,
    selectedZoneId,
    highlight,
    view,
    scenario,
    simRoutes,
    entities,
    zones,
  ]);

  return (
    <>
      <div className="viewport" ref={host} data-testid="viewport" />
      {view.factory && looksLikeFactory(entities) && (
        <div className="glass model-badge" data-testid="procedural-badge">
          Procedural demonstration model. Objects sit on their real bounding boxes; the details are
          decoration, not scan data.
        </div>
      )}
      {failure && (
        <div className="state-overlay">
          <div style={{ maxWidth: 440 }}>
            <ErrorNotice
              error={failure}
              title="The 3D view could not start (WebGL is unavailable)"
            />
          </div>
        </div>
      )}
    </>
  );
}
