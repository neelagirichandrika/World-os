import { Box, FileBox, History, Trash2 } from "lucide-react";
import { useMemo, useRef } from "react";
import { useOpenRun } from "../../api/hooks";
import type { SpatialEntity, World } from "../../api/types";
import { fmtTime, titleCase } from "../../lib/format";
import { getEngine } from "../../scene/registry";
import { colorForType } from "../../scene/theme";
import { useUi, type BoxMode } from "../../state/store";
import { Badge, Button, Empty, InfoNotice, Pending } from "../../ui/primitives";

const hex = (n: number) => `#${n.toString(16).padStart(6, "0")}`;
const DEMO_GLB = `${import.meta.env.BASE_URL}demo/factory_demo.glb`;

export function LayersPanel({ world, entities }: { world: World; entities: SpatialEntity[] }) {
  const view = useUi((s) => s.view);
  const setView = useUi((s) => s.setView);
  const model = useUi((s) => s.model);
  const setModel = useUi((s) => s.setModel);
  const log = useUi((s) => s.log);
  const fileInput = useRef<HTMLInputElement>(null);
  const types = useMemo(
    () => [...new Set(entities.map((e) => e.entity_type ?? "unknown"))].sort(),
    [entities],
  );
  const synthetic = world.metadata?.synthetic === true;

  async function load(source: string | File, label: string) {
    const engine = getEngine();
    if (!engine) return;
    setModel({ status: "loading", label });
    try {
      const info = await engine.loadModel(source, label);
      const detail = `${info.meshes} meshes, ${info.triangles} triangles${info.blockedRequests.length ? `, ${info.blockedRequests.length} external request(s) blocked` : ""}`;
      setModel({ status: "ready", label: info.name, detail });
      setView({ model: true });
      log({ kind: "world", status: "ok", title: `Loaded model ${info.name}`, detail });
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setModel({ status: "error", label, error: message });
      log({
        kind: "error",
        status: "error",
        title: `Could not load model ${label}`,
        detail: message,
      });
    }
  }

  return (
    <div>
      <div className="section">
        <div className="section-title">Objects</div>
        <div className="segmented" role="group" aria-label="Object display">
          {(["solid", "wire", "hidden"] as BoxMode[]).map((m) => (
            <button
              key={m}
              type="button"
              aria-pressed={view.boxes === m}
              onClick={() => setView({ boxes: m })}
            >
              {m === "solid" ? "Solid" : m === "wire" ? "Bounding boxes" : "Hidden"}
            </button>
          ))}
        </div>
        <div className="stack" style={{ marginTop: 12, gap: 6 }}>
          {(
            [
              ["labels", "Labels"],
              ["zones", "Zones"],
              ["grid", "Grid"],
            ] as const
          ).map(([key, label]) => (
            <label key={key} className="row" style={{ cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={view[key]}
                onChange={(e) => setView({ [key]: e.target.checked })}
              />
              {label}
            </label>
          ))}
        </div>
      </div>

      <div className="section">
        <div className="section-title">3D model overlay</div>
        <div className="dim" style={{ marginBottom: 8 }}>
          Display-only glTF/GLB. Spatial answers always come from the backend's entities, not from
          the model.
        </div>
        <div className="row wrap">
          <Button small icon={FileBox} onClick={() => fileInput.current?.click()}>
            Open GLB / glTF…
          </Button>
          {synthetic && (
            <Button small onClick={() => void load(DEMO_GLB, "Synthetic factory (demo GLB)")}>
              Load demo GLB
            </Button>
          )}
          {model.status === "ready" && (
            <>
              <Button small icon={Box} onClick={() => setView({ model: !view.model })}>
                {view.model ? "Hide" : "Show"}
              </Button>
              <Button
                small
                icon={Trash2}
                onClick={() => {
                  getEngine()?.clearModel();
                  setModel({ status: "idle" });
                  setView({ model: false });
                }}
              >
                Remove
              </Button>
            </>
          )}
        </div>
        <input
          ref={fileInput}
          type="file"
          accept=".glb,.gltf,model/gltf-binary,model/gltf+json"
          hidden
          data-testid="glb-input"
          onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) void load(f, f.name);
          }}
        />
        <div style={{ marginTop: 10 }}>
          {model.status === "loading" && <Pending label={`Loading ${model.label}…`} />}
          {model.status === "ready" && (
            <div>
              <Badge tone="ok">loaded</Badge> <span>{model.label}</span>
              <div className="dim">{model.detail}</div>
            </div>
          )}
          {model.status === "error" && (
            <div className="notice err" role="alert">
              <div>
                <div className="title">Could not load {model.label}</div>
                <div>{model.error}</div>
                <div className="meta">
                  Draco and meshopt compressed files are not supported yet.
                </div>
              </div>
            </div>
          )}
          {!synthetic && model.status === "idle" && (
            <InfoNotice title="Local preview only">
              A model opened here is shown in this browser only; nothing is uploaded or saved. To
              turn a model into queryable objects, signed-in users can import it from the home
              screen.
            </InfoNotice>
          )}
        </div>
      </div>

      <div className="section">
        <div className="section-title">Legend</div>
        {types.length === 0 ? (
          <span className="faint">No objects.</span>
        ) : (
          <div className="stack" style={{ gap: 5 }}>
            {types.map((t) => (
              <div key={t} className="row">
                <span className="swatch" style={{ background: hex(colorForType(t)) }} />
                {titleCase(t)}
                <span className="spacer" />
                <span className="mono faint">
                  {entities.filter((e) => (e.entity_type ?? "unknown") === t).length}
                </span>
              </div>
            ))}
            <div className="row faint">
              <span
                className="swatch"
                style={{ background: "transparent", border: "1px dashed var(--ghost, #93a0bd)" }}
              />
              Hollow marker: position only, no geometry
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export function HistoryPanel() {
  const runs = useUi((s) => s.runs);
  const activeId = useUi((s) => s.activeRunId);
  const openRun = useOpenRun();
  if (runs.length === 0) {
    return (
      <Empty icon={History} title="No queries yet">
        Run a quick query or ask a question. Each result stays here for this session.
      </Empty>
    );
  }
  return (
    <div style={{ padding: 8 }}>
      {runs.map((r) => (
        <button
          key={r.id}
          type="button"
          className="list-row"
          aria-current={r.id === activeId}
          onClick={() => openRun(r)}
        >
          <span className="grow">
            {r.description}
            <span className="faint" style={{ display: "block", fontSize: 11 }}>
              {fmtTime(new Date(r.at))} · {r.source === "ai" ? "question" : "structured"}
            </span>
          </span>
          <Badge
            tone={
              r.status === "ok"
                ? "ok"
                : r.status === "pending"
                  ? "accent"
                  : r.status === "unavailable"
                    ? "warn"
                    : "err"
            }
          >
            {r.status === "ok" ? `${r.result?.items.length ?? 0}` : r.status}
          </Badge>
        </button>
      ))}
    </div>
  );
}
