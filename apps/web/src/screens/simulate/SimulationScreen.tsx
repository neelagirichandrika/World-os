import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Play, Plus, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import { useAccess, useFeatures } from "../../api/hooks";
import type { Simulation, SimulationRequest, Vec3 } from "../../api/types";
import { fmtDate, fmtMeters, shortId } from "../../lib/format";
import { entityRef, zoneRef } from "../../lib/queries";
import {
  buildScenarioPreview,
  describeModification,
  metricChange,
  orderZonesForBlocking,
  runBlockedReason,
  suggestScenarios,
  type Modification,
} from "../../lib/simulation";
import { useUi } from "../../state/store";
import {
  Badge,
  Button,
  Empty,
  ErrorNotice,
  Field,
  InfoNotice,
  Loading,
  Pending,
  Unavailable,
} from "../../ui/primitives";
import { useWorldData } from "../explorer/useWorldData";
import { Viewport } from "../explorer/Viewport";
import { CoordinateReadout, NavigationHint, ViewToolbar } from "../explorer/ViewToolbar";

type Kind = Modification["kind"];
const KINDS: { kind: Kind; label: string }[] = [
  { kind: "disable_exit", label: "Disable an exit" },
  { kind: "block_zone", label: "Block a zone or pathway" },
  { kind: "remove_entity", label: "Remove an object" },
  { kind: "move_entity", label: "Move an object" },
];

export function SimulationScreen() {
  const { worldId } = useParams();
  const [params] = useSearchParams();
  const { world, entities, zones, entityList, zoneList, lookup } = useWorldData(worldId);
  const { features, checking, error: featureError, retry: retryFeatures } = useFeatures();
  const readOnly = useAccess().publicDemo;
  const log = useUi((s) => s.log);
  const qc = useQueryClient();

  const [mods, setMods] = useState<Modification[]>([]);
  const [kind, setKind] = useState<Kind>("block_zone");
  const [targetId, setTargetId] = useState("");
  const [pos, setPos] = useState<[string, string, string]>(["0", "0", "0"]);
  const [agent, setAgent] = useState("0.4");
  const [cell, setCell] = useState("0.25");
  const [phase, setPhase] = useState<"before" | "after">("after");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [result, setResult] = useState<Simulation | null>(null);
  const [subjectId, setSubjectId] = useState<string | null>(null);

  // Show the route of the object whose route changed most (or the first one) when a result opens.
  useEffect(() => {
    const routes = result?.results?.routes ?? [];
    const changed = routes.find((r) => r.before_exit_id !== r.after_exit_id) ?? routes[0];
    setSubjectId(changed?.subject_id ?? null);
    if (result) setPhase("after");
  }, [result]);

  const simRoutes = useMemo(() => {
    const cmp = result?.results?.routes?.find((r) => r.subject_id === subjectId);
    if (!cmp) return null;
    const before = (cmp.before_route ?? null) as Vec3[] | null;
    const after = (cmp.after_route ?? null) as Vec3[] | null;
    return phase === "before"
      ? { route: before, baseline: null }
      : { route: after, baseline: before };
  }, [result, subjectId, phase]);

  // Query highlights from the explorer would be mistaken for scenario changes here.
  useEffect(() => {
    useUi.getState().clearHighlight();
  }, []);

  // Arrive from the explorer's "Simulate blocked pathway" command with the zone preselected.
  const preset = params.get("block");
  useEffect(() => {
    if (preset && zoneList.some((z) => z.id === preset) && mods.length === 0) {
      setMods([{ kind: "block_zone", zone: zoneRef(preset) }]);
    }
    // only when the world data arrives
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preset, zoneList]);

  const suggestions = useMemo(() => suggestScenarios(entityList, zoneList), [entityList, zoneList]);
  const validNumbers =
    Number(agent) > 0 &&
    Number.isFinite(Number(agent)) &&
    Number(cell) > 0 &&
    Number.isFinite(Number(cell));
  const blockedReason = runBlockedReason({
    checking,
    available: features.simulations,
    modifications: mods.length,
    running,
    validNumbers,
  });

  const candidates = useMemo(() => {
    if (kind === "block_zone")
      return orderZonesForBlocking(zoneList).map((z) => ({ id: z.id, name: z.name }));
    if (kind === "disable_exit")
      return entityList
        .filter((e) => e.entity_type === "exit")
        .map((e) => ({ id: e.id, name: e.name }));
    if (kind === "move_entity")
      return entityList.filter((e) => e.bounding_box).map((e) => ({ id: e.id, name: e.name }));
    return entityList.map((e) => ({ id: e.id, name: e.name }));
  }, [kind, entityList, zoneList]);

  // Keep the user's pick when the lists refetch; fall back to the first candidate otherwise.
  useEffect(
    () =>
      setTargetId((prev) =>
        candidates.some((c) => c.id === prev) ? prev : (candidates[0]?.id ?? ""),
      ),
    [candidates],
  );

  const preview = useMemo(
    () => (phase === "after" ? buildScenarioPreview(mods, entityList, zoneList) : null),
    [phase, mods, entityList, zoneList],
  );

  const history = useQuery({
    queryKey: ["simulations", worldId],
    queryFn: ({ signal }) => api.listSimulations(worldId as string, signal),
    enabled: features.simulationList && Boolean(worldId) && !readOnly,
    retry: false,
  });

  function add() {
    if (!targetId) return;
    let m: Modification;
    if (kind === "block_zone") m = { kind, zone: zoneRef(targetId) };
    else if (kind === "move_entity") {
      const nums = pos.map(Number);
      if (nums.some((n) => !Number.isFinite(n))) return;
      m = { kind, entity: entityRef(targetId), new_position: nums as [number, number, number] };
    } else m = { kind, entity: entityRef(targetId) };
    setMods((prev) => [...prev, m].slice(0, 50));
  }

  async function run() {
    if (!world.data || blockedReason !== null) return;
    setRunning(true);
    setError(null);
    setResult(null);
    const body: SimulationRequest = {
      modifications: mods as SimulationRequest["modifications"],
      agent_radius_m: Number(agent),
      grid_cell_m: Number(cell),
      seed: 0,
    };
    const evt = log({
      kind: "simulation",
      status: "pending",
      title: `Simulation: ${mods.length} modification(s)`,
    });
    try {
      const sim = await api.runSimulation(world.data.id, body);
      setResult(sim);
      log({
        kind: "simulation",
        status: "ok",
        title: `Simulation ${shortId(sim.scenario_id)} completed`,
      });
      void qc.invalidateQueries({ queryKey: ["simulations", worldId] });
    } catch (err) {
      setError(err);
      const missing = err instanceof ApiError && err.isEndpointMissing;
      log({
        kind: missing ? "system" : "error",
        status: missing ? "unavailable" : "error",
        title: `Simulation failed`,
        detail: err instanceof Error ? err.message : String(err),
      });
    } finally {
      void evt;
      setRunning(false);
    }
  }

  if (world.isPending) return <Loading label="Opening world…" />;
  if (world.isError)
    return (
      <div style={{ padding: 28 }}>
        <ErrorNotice error={world.error} title="Could not open the world" />
      </div>
    );
  const loadingData = entities.isPending || zones.isPending;

  return (
    <div className="workspace">
      <aside aria-label="Scenario configuration">
        {suggestions.length > 0 && (
          <div className="section" data-testid="suggested-scenarios">
            <div className="section-title">Suggested scenarios</div>
            <div className="stack" style={{ gap: 6 }}>
              {suggestions.map((s) => (
                <button
                  key={s.id}
                  type="button"
                  className="list-row"
                  title={s.hint}
                  onClick={() => {
                    setMods(s.modifications);
                    setResult(null);
                    setError(null);
                  }}
                >
                  <span className="grow">{s.label}</span>
                  <span className="faint">use</span>
                </button>
              ))}
            </div>
            <div className="faint" style={{ marginTop: 6, fontSize: 11 }}>
              Built from this world's walkways and exits. Pick one, then press Run.
            </div>
          </div>
        )}
        <div className="section">
          <div className="section-title">
            <FlaskConical size={14} /> Scenario
          </div>
          <div className="stack">
            <Field label="Change to apply">
              <select
                className="select"
                data-testid="sim-kind"
                value={kind}
                onChange={(e) => setKind(e.target.value as Kind)}
              >
                {KINDS.map((k) => (
                  <option key={k.kind} value={k.kind}>
                    {k.label}
                  </option>
                ))}
              </select>
            </Field>
            <Field label={kind === "block_zone" ? "Zone" : "Object"}>
              <select
                className="select"
                data-testid="sim-target"
                value={targetId}
                onChange={(e) => setTargetId(e.target.value)}
                disabled={candidates.length === 0}
              >
                {candidates.length === 0 && (
                  <option value="">
                    {loadingData ? "Loading…" : "None available in this world"}
                  </option>
                )}
                {candidates.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </Field>
            {kind === "move_entity" && (
              <div className="grid-3">
                {(["X", "Y", "Z"] as const).map((axis, i) => (
                  <Field key={axis} label={`New ${axis} (m)`}>
                    <input
                      className="input mono"
                      inputMode="decimal"
                      value={pos[i]}
                      onChange={(e) =>
                        setPos(
                          (p) =>
                            p.map((v, j) => (j === i ? e.target.value : v)) as [
                              string,
                              string,
                              string,
                            ],
                        )
                      }
                    />
                  </Field>
                ))}
              </div>
            )}
            <Button icon={Plus} disabled={!targetId} onClick={add}>
              Add to scenario
            </Button>
          </div>
        </div>

        <div className="section" data-testid="modifications">
          <div className="section-title">Modifications ({mods.length})</div>
          {mods.length === 0 ? (
            <span className="dim">Nothing yet. Add at least one change.</span>
          ) : (
            <div className="stack" style={{ gap: 4 }}>
              {mods.map((m, i) => (
                <div key={i} className="row">
                  <span style={{ flex: 1 }}>{describeModification(m, lookup)}</span>
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label={`Remove modification ${i + 1}`}
                    onClick={() => setMods((p) => p.filter((_, j) => j !== i))}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="section">
          <div className="section-title">Configuration</div>
          <div className="grid-2">
            <Field label="Agent radius (m)">
              <input
                className="input mono"
                inputMode="decimal"
                value={agent}
                onChange={(e) => setAgent(e.target.value)}
              />
            </Field>
            <Field label="Grid cell (m)">
              <input
                className="input mono"
                inputMode="decimal"
                value={cell}
                onChange={(e) => setCell(e.target.value)}
              />
            </Field>
          </div>
          <div className="faint" style={{ marginTop: 8, fontSize: 11 }}>
            Deterministic: the same snapshot, changes and parameters always give the same result.
          </div>
        </div>

        <div className="section">
          {!checking && !features.simulations && (
            <div style={{ marginBottom: 10 }}>
              {featureError ? (
                <>
                  <ErrorNotice
                    error={featureError}
                    title="Could not read what this server supports"
                  />
                  <div style={{ marginTop: 8 }}>
                    <Button small onClick={retryFeatures}>
                      Try again
                    </Button>
                  </div>
                </>
              ) : (
                <Unavailable feature="Running simulations" endpoint="POST /worlds/{id}/simulations">
                  You can build and preview a scenario here, but this server does not offer the
                  simulation endpoint.
                </Unavailable>
              )}
            </div>
          )}
          <Button
            variant="primary"
            icon={Play}
            disabled={blockedReason !== null}
            onClick={() => void run()}
            aria-describedby="run-reason"
          >
            {running ? "Running…" : "Run simulation"}
          </Button>
          <div
            id="run-reason"
            className="faint"
            style={{ marginTop: 6, fontSize: 11 }}
            data-testid="run-reason"
          >
            {blockedReason ??
              (readOnly
                ? "Runs on the backend engine. In the public demo the result is shown but not saved."
                : "Runs on the backend engine and is saved to this world's history.")}
          </div>
        </div>

        <div className="section">
          <div className="section-title">History</div>
          {readOnly ? (
            <span className="dim" data-testid="demo-sim-note">
              Public demo: simulations are computed for you and not saved, so there is no history.
            </span>
          ) : !features.simulationList ? (
            <Unavailable feature="Simulation history" endpoint="GET /worlds/{id}/simulations" />
          ) : history.isPending ? (
            <Pending label="Loading…" />
          ) : history.isError ? (
            <ErrorNotice error={history.error} />
          ) : history.data.length === 0 ? (
            <span className="dim">No simulations have been run on this world.</span>
          ) : (
            history.data.map((s) => (
              <button
                key={s.scenario_id}
                type="button"
                className="list-row"
                onClick={() => setResult(s)}
              >
                <span className="grow">
                  <span className="mono">{shortId(s.scenario_id)}</span> · {s.modifications.length}{" "}
                  change(s)
                </span>
                <span className="faint">{fmtDate(s.created_at)}</span>
              </button>
            ))
          )}
        </div>
      </aside>

      <div className="stage">
        <div className="center" style={{ position: "relative", minHeight: 0 }}>
          <Viewport
            key={world.data.id}
            entities={entityList}
            zones={zoneList}
            scenario={preview}
            simRoutes={simRoutes}
          />
          <div className="hud hud-top">
            <div className="row">
              <ViewToolbar />
              <div className="glass toolbar">
                <div className="segmented" role="group" aria-label="Scenario state">
                  <button
                    type="button"
                    aria-pressed={phase === "before"}
                    onClick={() => setPhase("before")}
                  >
                    Before
                  </button>
                  <button
                    type="button"
                    aria-pressed={phase === "after"}
                    onClick={() => setPhase("after")}
                  >
                    After (preview)
                  </button>
                </div>
              </div>
            </div>
            <CoordinateReadout />
          </div>
          <NavigationHint />
          {loadingData && (
            <div className="state-overlay">
              <Loading label="Loading world…" />
            </div>
          )}
        </div>
        <div className="results-pane">
          {error != null && (
            <div style={{ padding: 12 }}>
              {error instanceof ApiError && error.isEndpointMissing ? (
                <Unavailable
                  feature="Running simulations"
                  endpoint="POST /worlds/{id}/simulations"
                />
              ) : (
                <ErrorNotice error={error} title="Simulation failed" />
              )}
            </div>
          )}
          {running && (
            <div style={{ padding: 14 }}>
              <Pending label="Running scenario…" />
            </div>
          )}
          {result && (
            <div style={{ padding: "12px 14px 0" }} data-testid="sim-done">
              <InfoNotice
                title={`Simulation ${shortId(result.scenario_id)} computed by the backend engine`}
              >
                {readOnly
                  ? "Public demo: this result is shown to you only and was not saved. The world was not changed."
                  : "Saved to this world's simulation history. The world itself was not changed."}
              </InfoNotice>
            </div>
          )}
          {result ? (
            <SimulationResults
              sim={result}
              nameOf={(id) => lookup.entities.get(id)?.name ?? shortId(id)}
              subjectId={subjectId}
              onShowRoute={setSubjectId}
            />
          ) : (
            !running &&
            error == null && (
              <div style={{ padding: 14 }}>
                <InfoNotice title="Preview shows what you configured, not computed results">
                  Amber marks changed objects and red marks blocked zones in the "After" view. Route
                  comparisons and metrics appear here after you run the simulation on the backend.
                </InfoNotice>
              </div>
            )
          )}
        </div>
      </div>
    </div>
  );
}

function SimulationResults({
  sim,
  nameOf,
  subjectId,
  onShowRoute,
}: {
  sim: Simulation;
  nameOf: (id: string) => string;
  subjectId: string | null;
  onShowRoute: (id: string) => void;
}) {
  const r = sim.results;
  const select = useUi((s) => s.selectEntity);
  if (!r) {
    return (
      <div style={{ padding: 14 }}>
        <Empty icon={FlaskConical} title="No results">
          This simulation has status {sim.status} and no results.
        </Empty>
      </div>
    );
  }
  return (
    <div data-testid="sim-results">
      <div className="section">
        <div className="section-title">Routes to the nearest exit</div>
        <div className="faint" style={{ marginBottom: 6, fontSize: 11 }}>
          Pick an object to draw its route. Pink is the route for the selected state (Before or
          After); grey is the route before the change.
        </div>
        <div className="row wrap" data-testid="sim-routes">
          {(r.routes ?? []).map((c) => (
            <button
              key={c.subject_id}
              type="button"
              className="chip-link"
              aria-pressed={c.subject_id === subjectId}
              style={c.subject_id === subjectId ? { background: "var(--blush)" } : undefined}
              onClick={() => onShowRoute(c.subject_id)}
              title={`${c.before_exit_name ?? "no exit"} → ${c.after_exit_name ?? "no exit"}`}
            >
              {c.subject_name}
              {c.after_route === null || c.after_route === undefined ? " (no route)" : ""}
            </button>
          ))}
        </div>
      </div>
      <div className="section">
        <div className="section-title">Route comparison</div>
        <table className="table">
          <thead>
            <tr>
              <th>Metric</th>
              <th>Subject</th>
              <th>Before</th>
              <th>After</th>
              <th>Change</th>
            </tr>
          </thead>
          <tbody>
            {r.metrics.map((m, i) => {
              const c = metricChange(m.before, m.after);
              const fmt = (v: number | null) =>
                v === null ? "no route" : m.unit === "m" ? fmtMeters(v) : String(v);
              return (
                <tr key={i}>
                  <td>{m.name}</td>
                  <td>{m.subject ? nameOf(m.subject) : "—"}</td>
                  <td className="mono">{fmt(m.before)}</td>
                  <td className="mono">{fmt(m.after)}</td>
                  <td>
                    {c.kind === "changed" ? (
                      <Badge tone={c.delta > 0 ? "warn" : "ok"}>
                        {c.delta > 0 ? "+" : ""}
                        {c.delta.toFixed(2)}
                      </Badge>
                    ) : c.kind === "lost" ? (
                      <Badge tone="err">route lost</Badge>
                    ) : c.kind === "gained" ? (
                      <Badge tone="ok">route found</Badge>
                    ) : c.kind === "unknown" ? (
                      <span className="faint">not computable</span>
                    ) : (
                      <span className="faint">unchanged</span>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {(r.newly_unreachable ?? []).length > 0 && (
        <div className="section">
          <div className="section-title">Newly unreachable</div>
          <div className="row wrap">
            {(r.newly_unreachable ?? []).map((id) => (
              <button key={id} type="button" className="chip-link" onClick={() => select(id)}>
                {nameOf(id)}
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="section">
        <div className="section-title">Findings</div>
        {(r.findings ?? []).length === 0 ? (
          <span className="dim">None.</span>
        ) : (
          <ul style={{ margin: 0, paddingLeft: 18 }}>
            {(r.findings ?? []).map((f, i) => (
              <li key={i}>{f}</li>
            ))}
          </ul>
        )}
      </div>
      <div className="section">
        <div className="section-title">Assumptions</div>
        <ul style={{ margin: 0, paddingLeft: 18 }}>
          {sim.assumptions.map((a, i) => (
            <li key={i}>{a}</li>
          ))}
        </ul>
        <div className="faint mono" style={{ marginTop: 8, fontSize: 11 }}>
          world v{sim.initial_conditions.world_version} · snapshot{" "}
          {shortId(sim.initial_conditions.snapshot_hash)} · results {shortId(r.results_hash)} ·
          spatial {r.engine_versions.spatial} / simulation {r.engine_versions.simulation}
        </div>
      </div>
    </div>
  );
}
