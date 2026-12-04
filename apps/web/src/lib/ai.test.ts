import { describe, expect, it } from "vitest";
import { ApiError } from "../api/client";
import type { AiQueryResponse } from "../api/types";
import type { QueryRun } from "../state/store";
import {
  aiStateOf,
  failureRun,
  runFromResponse,
  statusLabel,
  statusTone,
  unavailableRun,
} from "./ai";

const base: QueryRun = {
  id: "run-1",
  at: 1,
  worldId: "w",
  question: "which machines are near the exit?",
  description: "which machines are near the exit?",
  status: "pending",
  source: "ai",
};

function response(over: Partial<AiQueryResponse>): AiQueryResponse {
  return {
    query_id: "q1",
    status: "ok",
    question: base.question as string,
    intent: "find_within_distance",
    explanation: "Machine A is 2.60 m from the Emergency Exit.",
    ...over,
  } as AiQueryResponse;
}

describe("aiStateOf", () => {
  it("is missing when the route does not exist, whatever health says", () => {
    expect(aiStateOf(false, "ready")).toBe("missing");
  });
  it("needs the server to report a configured model", () => {
    expect(aiStateOf(true, "ready")).toBe("ready");
    expect(aiStateOf(true, "not_configured")).toBe("not_configured");
    expect(aiStateOf(true, undefined)).toBe("not_configured");
  });
});

describe("unavailableRun", () => {
  it("explains configuration when the route exists but no model is set", () => {
    const run = unavailableRun(base, "not_configured");
    expect(run.status).toBe("unavailable");
    expect(run.error?.code).toBe("llm_not_configured");
    expect(run.error?.endpointMissing).toBe(false);
    expect(run.error?.message).toContain("WORLDOS_LLM_PROVIDER");
  });
  it("names the missing endpoint otherwise", () => {
    const run = unavailableRun(base, "missing");
    expect(run.error?.code).toBe("not_implemented");
    expect(run.error?.endpointMissing).toBe(true);
  });
});

describe("runFromResponse", () => {
  it("keeps explanation, evidence and matched ids exactly as sent", () => {
    const run = runFromResponse(
      base,
      response({
        explanation_source: "engine_summary",
        evidence: ["engine 0.1.0 on world v15"],
        assumptions: ["distance measured edge to edge"],
        matched_entity_ids: ["a"],
      }),
      "machines within 5 m of Emergency Exit",
    );
    expect(run.status).toBe("ok");
    expect(run.explanation).toBe("Machine A is 2.60 m from the Emergency Exit.");
    expect(run.ai?.evidence).toEqual(["engine 0.1.0 on world v15"]);
    expect(run.ai?.matchedEntityIds).toEqual(["a"]);
    expect(run.interpretation).toBe("machines within 5 m of Emergency Exit");
  });

  it("maps needs_clarification to clarify with candidates", () => {
    const run = runFromResponse(
      base,
      response({
        status: "needs_clarification",
        clarification: "Which Machine do you mean?",
        candidates: [{ id: "1", name: "Machine A", entity_type: "machine" }],
      }),
      undefined,
    );
    expect(run.status).toBe("clarify");
    expect(run.clarification).toBe("Which Machine do you mean?");
    expect(run.ai?.candidates[0]?.name).toBe("Machine A");
    expect(statusLabel(run)).toBe("needs detail");
  });

  it("maps unsupported and keeps the reason", () => {
    const run = runFromResponse(
      base,
      response({ status: "unsupported", reason: "That is not a spatial question." }),
      undefined,
    );
    expect(run.status).toBe("unsupported");
    expect(run.error?.message).toBe("That is not a spatial question.");
  });
});

describe("failureRun", () => {
  it("treats llm_not_configured as unavailable, not an error", () => {
    const err = new ApiError("x", { status: 503, code: "llm_not_configured" });
    expect(failureRun(base, err).status).toBe("unavailable");
  });

  it("adds the Retry-After wait and never shows raw server text for known codes", () => {
    const err = new ApiError("Provider said: internal key abc", {
      status: 429,
      code: "rate_limited",
      retryAfterS: 12,
    });
    const run = failureRun(base, err);
    expect(run.status).toBe("error");
    expect(run.error?.message).toContain("12 s");
    expect(run.error?.message).not.toContain("internal key");
  });

  it("shows the network message for unreachable servers", () => {
    const err = new ApiError("Cannot reach the WORLDOS API", { status: 0, code: "network_error" });
    expect(failureRun(base, err).error?.message).toBe("Cannot reach the WORLDOS API");
  });

  it("handles non-API errors", () => {
    expect(failureRun(base, new Error("boom")).error?.code).toBe("unexpected");
  });
});

describe("status helpers", () => {
  it("labels results and tones statuses", () => {
    expect(statusLabel({ ...base, status: "ok" })).toBe("0 found");
    expect(statusTone("ok")).toBe("ok");
    expect(statusTone("clarify")).toBe("warn");
    expect(statusTone("error")).toBe("err");
  });
});
