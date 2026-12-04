import { ArrowUp, CircleSlash, Sparkles, X } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAccess, useAiRunner, useFeatures } from "../../api/hooks";
import type { SpatialEntity, SpatialQuery, World, Zone } from "../../api/types";
import { statusLabel, statusTone } from "../../lib/ai";
import { fmtMeters, fmtNum, fmtTime, shortId } from "../../lib/format";
import { buildSuggestions } from "../../lib/queries";
import { getEngine } from "../../scene/registry";
import { useUi, type QueryRun } from "../../state/store";
import { Badge, ErrorNotice, IconButton, Pending, Unavailable } from "../../ui/primitives";

interface Props {
  world: World;
  entities: SpatialEntity[];
  zones: Zone[];
  runQuery: (q: SpatialQuery) => Promise<QueryRun | null>;
}

export function CommandBar({ world, entities, zones, runQuery }: Props) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  const askAi = useAiRunner(world, entities, zones);
  const { features, aiState } = useFeatures();
  const { publicDemo } = useAccess();
  const selectedId = useUi((s) => s.selectedEntityId);
  const selected = useMemo(
    () => entities.find((e) => e.id === selectedId) ?? null,
    [entities, selectedId],
  );
  const suggestions = useMemo(
    () => buildSuggestions(entities, zones, selected),
    [entities, zones, selected],
  );

  async function submit() {
    const question = text.trim();
    if (!question || busy) return;
    setBusy(true);
    await askAi(question);
    setBusy(false);
    setText("");
  }

  return (
    <div className="hud command-wrap" data-testid="command-wrap">
      <ResultsCard entities={entities} />
      <div className="suggestions" aria-label="Quick spatial queries">
        {suggestions.slice(0, 8).map((s) => (
          <button
            key={s.id}
            type="button"
            title={s.hint}
            onClick={() => {
              if (s.action === "simulate-block")
                navigate(`/worlds/${world.id}/simulate?block=${s.zoneId}`);
              else if (s.query) void runQuery(s.query);
            }}
          >
            {s.label}
          </button>
        ))}
      </div>
      <form
        className="glass command"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        <Sparkles size={16} color="var(--accent-2)" />
        <input
          aria-label="Ask WORLDOS"
          placeholder={
            features.aiQuery
              ? "Ask about this world… e.g. which machines are within 5 m of the exit?"
              : "Ask about this world…"
          }
          value={text}
          onChange={(e) => setText(e.target.value)}
          maxLength={1000}
        />
        {publicDemo ? (
          <Badge tone="warn" title="AI questions are not available in the public demo">
            AI off in demo
          </Badge>
        ) : (
          !features.aiQuery && (
            <Badge
              tone="warn"
              title={
                aiState === "missing"
                  ? "POST /worlds/{id}/ai-query is not available on this backend"
                  : "No language model is configured on the server (see DEVELOPMENT.md)"
              }
            >
              {aiState === "missing" ? "AI offline" : "AI not configured"}
            </Badge>
          )
        )}
        <button
          type="submit"
          className="btn primary"
          style={{ width: 34, padding: 0, justifyContent: "center" }}
          disabled={busy || text.trim().length < 3}
          aria-label="Send question"
        >
          {busy ? <span className="spinner" /> : <ArrowUp size={16} />}
        </button>
      </form>
    </div>
  );
}

function dependencyOf(run: QueryRun): { feature: string; endpoint: string; text: string } {
  if (run.source === "ai") {
    return {
      feature: "AI queries",
      endpoint: "POST /worlds/{id}/ai-query (backend task B7)",
      text: "Your question was not sent anywhere. Use the quick queries above, which run structured spatial queries on the backend, until natural-language translation exists.",
    };
  }
  if (run.query?.query_type === "route" || run.query?.query_type === "obstacles_on_route") {
    return {
      feature: "Route finding",
      endpoint: "route / obstacles_on_route query types (backend task B2, routing)",
      text: "The spatial engine can measure distances and containment but cannot plan routes yet.",
    };
  }
  return { feature: "This operation", endpoint: "backend", text: run.error?.message ?? "" };
}

export function ResultsCard({ entities }: { entities: SpatialEntity[] }) {
  const run = useUi((s) => s.runs.find((r) => r.id === s.activeRunId) ?? null);
  const clear = useUi((s) => s.clearHighlight);
  const selectEntity = useUi((s) => s.selectEntity);
  const byId = useMemo(() => new Map(entities.map((e) => [e.id, e])), [entities]);
  if (!run) return null;
  const result = run.result;
  const candidates = run.error?.code === "ambiguous_reference";

  return (
    <section className="glass results" aria-label="Query result" data-testid="results">
      <div className="results-head">
        <Sparkles size={15} color="var(--accent-2)" />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div
            style={{
              fontWeight: 600,
              overflow: "hidden",
              textOverflow: "ellipsis",
              whiteSpace: "nowrap",
            }}
          >
            {run.description}
          </div>
          <div className="faint" style={{ fontSize: 11 }}>
            {run.source === "ai" ? "natural language" : "structured query"} ·{" "}
            {fmtTime(new Date(run.at))}
          </div>
        </div>
        <Badge tone={statusTone(run.status)}>{statusLabel(run)}</Badge>
        <IconButton icon={X} label="Dismiss result" onClick={clear} />
      </div>

      {run.status === "pending" && (
        <div style={{ padding: 14 }}>
          <Pending label="Running on the spatial engine…" />
        </div>
      )}

      {run.status === "unavailable" && (
        <div style={{ padding: 12 }} data-testid="unavailable">
          {run.source === "ai" && run.error?.code === "public_demo" ? (
            <div className="notice info" role="status" data-testid="ai-public-demo">
              <div>
                <div className="title">Read-only public demo</div>
                <div>{run.error.message}</div>
              </div>
            </div>
          ) : run.source === "ai" && run.error?.code === "llm_not_configured" ? (
            <div className="notice warn" role="status">
              <div>
                <div className="title">No language model is configured</div>
                <div>{run.error.message}</div>
              </div>
            </div>
          ) : (
            <Unavailable {...dependencyOf(run)}>{dependencyOf(run).text}</Unavailable>
          )}
        </div>
      )}

      {(run.status === "clarify" || run.status === "unsupported") && (
        <div style={{ padding: 12 }} data-testid={`ai-${run.status}`}>
          <div className="notice info" role="status">
            <div>
              <div className="title">
                {run.status === "clarify" ? "More detail needed" : "Cannot answer this"}
              </div>
              <div>
                {run.status === "clarify"
                  ? (run.clarification ?? run.explanation)
                  : (run.error?.message ?? run.explanation)}
              </div>
            </div>
          </div>
          <AiDetails run={run} entities={entities} />
        </div>
      )}

      {run.status === "error" && run.error && (
        <div style={{ padding: 12 }}>
          <ErrorNotice
            error={Object.assign(new Error(run.error.message), { name: "Error" })}
            title={
              run.error.code === "ambiguous_reference"
                ? "Ambiguous reference"
                : `Query failed (${run.error.code})`
            }
          />
          {candidates && (
            <div className="dim" style={{ marginTop: 6 }}>
              Several objects match that name. Use an id.
            </div>
          )}
          {run.clarification && <div style={{ marginTop: 6 }}>{run.clarification}</div>}
        </div>
      )}

      {result && run.status === "ok" && (
        <>
          {result.items.length === 0 ? (
            <div className="dim" style={{ padding: "12px 14px" }}>
              <CircleSlash size={14} style={{ verticalAlign: -2 }} />{" "}
              {run.query?.query_type === "route"
                ? "No route found. See the note below for the reason."
                : "No objects matched. The query ran successfully; the answer is empty."}
            </div>
          ) : (
            result.items.slice(0, 50).map((i) => (
              <button
                key={i.entity_id}
                type="button"
                className="result-row"
                onClick={() => {
                  selectEntity(i.entity_id);
                  getEngine()?.focusEntity(i.entity_id);
                }}
              >
                <span>
                  <span style={{ fontWeight: 500 }}>{i.name}</span>{" "}
                  <span className="faint">{i.entity_type}</span>
                </span>
                <span className="mono dim">
                  {i.distance_m !== null && i.distance_m !== undefined
                    ? fmtMeters(i.distance_m)
                    : ""}
                  {i.confidence !== null && i.confidence !== undefined
                    ? `  conf ${fmtNum(i.confidence, 2)}`
                    : ""}
                </span>
              </button>
            ))
          )}
          <div className="evidence" data-testid="evidence">
            {run.query?.query_type === "route" && result.geometry?.route && (
              <div>
                <b className="dim">Route</b> · {fmtMeters(result.items[0]?.distance_m)} walking
                distance from edge to edge, {result.geometry.route.length} waypoints, drawn in the
                viewport
              </div>
            )}
            <div>
              <b className="dim">Evidence</b> · computed by spatial engine{" "}
              {result.method.engine_version} on world v{result.method.world_version} · snapshot{" "}
              <span className="mono">{shortId(result.method.snapshot_hash)}</span>
              {result.method.distance_measure
                ? ` · ${result.method.distance_measure} distance`
                : ""}
            </div>
            {(result.excluded ?? []).length > 0 && (
              <div>
                <b className="dim">Uncertainty</b> · {(result.excluded ?? []).length} object(s)
                could not be evaluated:{" "}
                {(result.excluded ?? [])
                  .map(
                    (x) =>
                      `${byId.get(x.entity_id)?.name ?? shortId(x.entity_id)} (${x.reason.replace(/_/g, " ")})`,
                  )
                  .join(", ")}
              </div>
            )}
            {(result.warnings ?? []).map((w) => (
              <div key={w}>
                <b style={{ color: "var(--warn)" }}>Note</b> · {w}
              </div>
            ))}
            {run.explanation && run.source !== "ai" && (
              <div>
                <b className="dim">Generated explanation</b> (not authoritative): {run.explanation}
              </div>
            )}
          </div>
          {run.source === "ai" && <AiDetails run={run} entities={entities} />}
        </>
      )}

      {run.status === "error" && run.source === "ai" && <AiDetails run={run} entities={entities} />}
    </section>
  );
}

/** Everything the AI endpoint returned besides the engine result, each part labelled. */
function AiDetails({ run, entities }: { run: QueryRun; entities: SpatialEntity[] }) {
  const selectEntity = useUi((s) => s.selectEntity);
  const byId = useMemo(() => new Map(entities.map((e) => [e.id, e])), [entities]);
  const ai = run.ai;
  if (!ai && !run.explanation && !run.interpretation) return null;
  const matched = (ai?.matchedEntityIds ?? []).map((id) => byId.get(id)).filter(Boolean);
  return (
    <div className="evidence" data-testid="ai-details">
      {run.interpretation && (
        <div>
          <b className="dim">Understood as</b> · {run.interpretation}
        </div>
      )}
      {run.explanation && (
        <div data-testid="ai-explanation">
          <b className="dim">Answer</b>{" "}
          <span className="faint">
            (
            {ai?.explanationSource === "model_checked"
              ? "written by the model, checked against the result"
              : "written by the engine from the result"}
            )
          </span>
          : {run.explanation}
        </div>
      )}
      {(ai?.evidence ?? [])
        // The engine evidence line is already shown above the answer when a result exists.
        .filter((line) => !(run.result && /^computed by spatial engine/i.test(line)))
        .map((line) => (
          <div key={line}>
            <b className="dim">Evidence</b> · {line}
          </div>
        ))}
      {(ai?.assumptions ?? []).map((line) => (
        <div key={line}>
          <b className="dim">Assumption</b> · {line}
        </div>
      ))}
      {(ai?.warnings ?? []).map((line) => (
        <div key={line}>
          <b style={{ color: "var(--warn)" }}>Note</b> · {line}
        </div>
      ))}
      {matched.length > 0 && (
        <div>
          <b className="dim">Matched</b> ·{" "}
          {matched.map((e) =>
            e ? (
              <button
                key={e.id}
                type="button"
                className="chip-link"
                onClick={() => {
                  selectEntity(e.id);
                  getEngine()?.focusEntity(e.id);
                }}
              >
                {e.name}
              </button>
            ) : null,
          )}
        </div>
      )}
      {(ai?.candidates ?? []).length > 0 && (
        <div data-testid="ai-candidates">
          <b className="dim">Did you mean</b> ·{" "}
          {(ai?.candidates ?? []).map((c) => (
            <button
              key={c.id}
              type="button"
              className="chip-link"
              onClick={() => selectEntity(c.id)}
            >
              {c.name}
              {c.entity_type ? ` (${c.entity_type})` : ""}
            </button>
          ))}
        </div>
      )}
      {ai?.model && (
        <div className="faint">
          Interpreted by {ai.model}. The model only proposes a query; the engine computes the
          answer.
        </div>
      )}
    </div>
  );
}
