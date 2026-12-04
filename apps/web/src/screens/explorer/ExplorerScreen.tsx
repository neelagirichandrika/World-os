import { Boxes, SearchX } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError } from "../../api/client";
import { useQueryRunner } from "../../api/hooks";
import { getEngine } from "../../scene/registry";
import { useUi } from "../../state/store";
import { Button, Empty, ErrorNotice, Loading } from "../../ui/primitives";
import { CommandBar } from "./CommandBar";
import { Hierarchy } from "./Hierarchy";
import { Inspector } from "./Inspector";
import { HistoryPanel, LayersPanel } from "./SidePanels";
import { Timeline } from "./Timeline";
import { CoordinateReadout, NavigationHint, ViewToolbar } from "./ViewToolbar";
import { Viewport } from "./Viewport";
import { useWorldData } from "./useWorldData";

type Tab = "inspector" | "queries" | "layers";

export function ExplorerScreen() {
  const { worldId } = useParams();
  const data = useWorldData(worldId);
  const { world, entities, zones, entityList, zoneList } = data;
  const [tab, setTab] = useState<Tab>("inspector");
  const runQuery = useQueryRunner(world.data, entityList, zoneList);
  const selectedId = useUi((s) => s.selectedEntityId);
  const selectedZoneId = useUi((s) => s.selectedZoneId);

  // Selecting something brings the inspector forward.
  useEffect(() => {
    if (selectedId || selectedZoneId) setTab("inspector");
  }, [selectedId, selectedZoneId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement | null;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (el && (el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName)))
        return;
      const ui = useUi.getState();
      if (e.code === "KeyF" && ui.selectedEntityId) getEngine()?.focusEntity(ui.selectedEntityId);
      else if (e.code === "KeyR") getEngine()?.frameAll(true);
      else if (e.code === "Escape") {
        ui.selectEntity(null);
        ui.clearHighlight();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (world.isPending) return <Loading label="Opening world…" />;
  if (world.isError) {
    const missing = world.error instanceof ApiError && world.error.status === 404;
    return (
      <div style={{ padding: 28, maxWidth: 560, margin: "0 auto" }}>
        {missing ? (
          <Empty icon={SearchX} title="World not found">
            This world does not exist, or you do not have access to it. If the server keeps data in
            memory, a restart also removes worlds created since it started.
            <div style={{ marginTop: 10 }}>
              <Link to="/">
                <Button>Back to the world library</Button>
              </Link>
            </div>
          </Empty>
        ) : (
          <ErrorNotice error={world.error} title="Could not open the world" />
        )}
      </div>
    );
  }

  const w = world.data;
  const loadingData = entities.isPending || zones.isPending;
  const dataError = entities.error ?? zones.error;
  const empty = !loadingData && !dataError && entityList.length === 0 && zoneList.length === 0;

  return (
    <div className="explorer">
      <aside className="left" aria-label="Navigation">
        {loadingData ? (
          <Loading label="Loading objects…" />
        ) : (
          <Hierarchy world={w} entities={entityList} zones={zoneList} />
        )}
      </aside>

      <div className="center">
        <Viewport key={w.id} entities={entityList} zones={zoneList} />
        <div className="hud hud-top">
          <ViewToolbar />
          <CoordinateReadout />
        </div>
        <NavigationHint />
        {loadingData && (
          <div className="state-overlay">
            <Loading label="Loading entities and zones…" />
          </div>
        )}
        {dataError != null && (
          <div className="state-overlay">
            <div style={{ maxWidth: 460 }}>
              <ErrorNotice error={dataError} title="Could not load the world's contents" />
              <div style={{ marginTop: 10 }}>
                <Button
                  onClick={() => {
                    void entities.refetch();
                    void zones.refetch();
                  }}
                >
                  Retry
                </Button>
              </div>
            </div>
          </div>
        )}
        {empty && (
          <div
            className="state-overlay"
            style={{ background: "transparent", pointerEvents: "none" }}
          >
            <div className="glass" style={{ pointerEvents: "auto", maxWidth: 380 }}>
              <Empty icon={Boxes} title="This world is empty">
                Add entities and zones from Manage, or import the synthetic factory from the home
                screen.
                <div style={{ marginTop: 10 }}>
                  <Link to={`/worlds/${w.id}/manage`}>
                    <Button variant="primary">Open Manage</Button>
                  </Link>
                </div>
              </Empty>
            </div>
          </div>
        )}
        {!loadingData && !dataError && !empty && (
          <CommandBar world={w} entities={entityList} zones={zoneList} runQuery={runQuery} />
        )}
      </div>

      <aside className="right" aria-label="Spatial intelligence">
        <div className="tabs" role="tablist">
          {(
            [
              ["inspector", "Inspector"],
              ["queries", "Queries"],
              ["layers", "Layers"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              onClick={() => setTab(id)}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="tab-body" role="tabpanel">
          {tab === "inspector" && (
            <Inspector
              world={w}
              entities={entityList}
              zones={zoneList}
              onRun={(q) => void runQuery(q)}
            />
          )}
          {tab === "queries" && <HistoryPanel />}
          {tab === "layers" && <LayersPanel world={w} entities={entityList} />}
        </div>
      </aside>

      <Timeline />
    </div>
  );
}
