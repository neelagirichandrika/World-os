/**
 * Maps the backend's POST /ai-query response (or failure) onto a QueryRun for the UI.
 * Pure functions: nothing here calls the network or invents data. Every field shown comes from
 * the response; the only text written here is labels and the hint for each error code.
 */
import { ApiError } from "../api/client";
import type { AiQueryResponse } from "../api/types";
import type { QueryRun } from "../state/store";

export type AiState = "ready" | "not_configured" | "missing";

/** `route` = the OpenAPI document lists /ai-query; `health` = what GET /health says. */
export function aiStateOf(route: boolean, health: "ready" | "not_configured" | undefined): AiState {
  if (!route) return "missing";
  return health === "ready" ? "ready" : "not_configured";
}

export const NOT_CONFIGURED_HELP =
  "No language model is configured on the server. Set WORLDOS_LLM_PROVIDER, WORLDOS_LLM_BASE_URL and WORLDOS_LLM_MODEL (see DEVELOPMENT.md), then restart the API. Your question was not sent anywhere.";

export function unavailableRun(base: QueryRun, state: AiState): QueryRun {
  const missing = state === "missing";
  return {
    ...base,
    status: "unavailable",
    error: {
      code: missing ? "not_implemented" : "llm_not_configured",
      message: missing
        ? "This backend does not expose POST /worlds/{id}/ai-query."
        : NOT_CONFIGURED_HELP,
      endpointMissing: missing,
    },
  };
}

export function runFromResponse(
  base: QueryRun,
  res: AiQueryResponse,
  interpretation: string | undefined,
): QueryRun {
  const ai = {
    queryId: res.query_id,
    intent: res.intent,
    model: res.model ?? null,
    explanationSource: res.explanation_source ?? "engine_summary",
    evidence: res.evidence ?? [],
    assumptions: res.assumptions ?? [],
    warnings: res.warnings ?? [],
    candidates: (res.candidates ?? []).map((c) => ({
      id: c.id,
      name: c.name,
      entity_type: c.entity_type ?? null,
    })),
    matchedEntityIds: res.matched_entity_ids ?? [],
  };
  const common: QueryRun = {
    ...base,
    description: res.question,
    interpretation,
    query: res.query ?? undefined,
    result: res.result ?? undefined,
    explanation: res.explanation,
    ai,
  };
  if (res.status === "ok") return { ...common, status: "ok" };
  if (res.status === "needs_clarification") {
    return { ...common, status: "clarify", clarification: res.clarification ?? res.explanation };
  }
  return {
    ...common,
    status: "unsupported",
    error: { code: "unsupported", message: res.reason ?? res.explanation },
  };
}

/** What each failure code means for the user, in one sentence. Server text is never trusted. */
const HINTS: Record<string, string> = {
  llm_not_configured: NOT_CONFIGURED_HELP,
  llm_unavailable: "The language model did not give a usable answer. Try again in a moment.",
  llm_rate_limited: "The language model service is rate limiting requests.",
  rate_limited: "You are asking too quickly.",
  validation_failed: "The question was not accepted (3 to 1000 characters).",
  world_not_ready: "This world is still processing.",
  capability_missing: "This world lacks what the question needs (for example collision geometry).",
};

export function failureRun(base: QueryRun, err: unknown): QueryRun {
  if (err instanceof ApiError) {
    const wait = err.retryAfterS ? ` Try again in ${err.retryAfterS} s.` : "";
    const notConfigured = err.code === "llm_not_configured";
    return {
      ...base,
      status: notConfigured || err.isEndpointMissing ? "unavailable" : "error",
      error: {
        code: err.code,
        message: err.isNetwork ? err.message : `${HINTS[err.code] ?? err.message}${wait}`,
        requestId: err.requestId,
        endpointMissing: err.isEndpointMissing,
      },
    };
  }
  return {
    ...base,
    status: "error",
    error: { code: "unexpected", message: err instanceof Error ? err.message : String(err) },
  };
}

export function statusLabel(run: QueryRun): string {
  switch (run.status) {
    case "ok":
      return `${run.result?.items.length ?? 0} found`;
    case "clarify":
      return "needs detail";
    default:
      return run.status;
  }
}

export function statusTone(
  status: QueryRun["status"],
): "ok" | "warn" | "err" | "accent" | undefined {
  switch (status) {
    case "ok":
      return "ok";
    case "pending":
      return "accent";
    case "unavailable":
    case "clarify":
    case "unsupported":
      return "warn";
    default:
      return "err";
  }
}
