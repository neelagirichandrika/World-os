import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { describeQuery, makeLookup } from "../lib/queries";
import { nextId, useUi } from "../state/store";
import type { HighlightState, QueryRun } from "../state/store";
import { ApiError, api } from "./client";
import { DEMO_AI_NOTE, accessOf, type Access } from "../lib/access";
import { aiStateOf, failureRun, runFromResponse, unavailableRun } from "../lib/ai";
import { authHeaders } from "../config";
import { NO_FEATURES, detectFeatures } from "./features";
import type {
  EntityCreate,
  QueryResult,
  SpatialEntity,
  SpatialQuery,
  Vec3,
  World,
  Zone,
  ZoneCreate,
} from "./types";

export const keys = {
  worlds: ["worlds"] as const,
  world: (id: string) => ["world", id] as const,
  entities: (id: string, version: number) => ["entities", id, version] as const,
  zones: (id: string, version: number) => ["zones", id, version] as const,
  simulations: (id: string) => ["simulations", id] as const,
};

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => api.health(signal),
    refetchInterval: 10_000,
    retry: false,
  });
}

/**
 * Backend capabilities, detected from the live OpenAPI document. The AI feature is on only when
 * the route exists AND the server reports a configured model (GET /health `ai`).
 */
export function useFeatures() {
  const q = useQuery({
    queryKey: ["features"],
    queryFn: async ({ signal }) => detectFeatures((await api.openapi(signal)).paths),
    staleTime: 60_000,
    // A hosted backend that is waking up (cold start) can fail the first request. One failure
    // must not mark every feature as missing for the rest of the session.
    retry: 4,
    retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 15_000),
    refetchOnWindowFocus: true,
  });
  const health = useHealth();
  const detected = q.data ?? NO_FEATURES;
  const aiState = aiStateOf(detected.aiQuery, health.data?.ai);
  return {
    features: { ...detected, aiQuery: aiState === "ready" },
    aiState,
    /** Capabilities are known (the OpenAPI document was read). */
    loaded: q.isSuccess,
    /** Still asking the server (including retries). Not the same as "missing". */
    checking: q.isPending,
    error: q.error,
    retry: () => void q.refetch(),
  };
}

/** Read-only public demo or normal access, from GET /health (see lib/access.ts). */
export function useAccess(): Access {
  const health = useHealth();
  return accessOf(health.data, Object.keys(authHeaders()).length > 0);
}

export function useWorlds() {
  return useQuery({ queryKey: keys.worlds, queryFn: ({ signal }) => api.listWorlds(signal) });
}

export function useWorld(id: string | undefined) {
  return useQuery({
    queryKey: keys.world(id ?? ""),
    queryFn: ({ signal }) => api.getWorld(id as string, signal),
    enabled: Boolean(id),
    retry: (count, err) =>
      !(err instanceof ApiError && err.status >= 400 && err.status < 500) && count < 2,
  });
}

/** Entities and zones refetch when the world's `version` changes. */
export function useEntities(world: World | undefined) {
  return useQuery({
    queryKey: keys.entities(world?.id ?? "", world?.version ?? 0),
    queryFn: ({ signal }) => api.listEntities((world as World).id, signal),
    enabled: Boolean(world),
    staleTime: Infinity,
  });
}

export function useZones(world: World | undefined) {
  return useQuery({
    queryKey: keys.zones(world?.id ?? "", world?.version ?? 0),
    queryFn: ({ signal }) => api.listZones((world as World).id, signal),
    enabled: Boolean(world),
    staleTime: Infinity,
  });
}

export function useCreateEntity(worldId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: EntityCreate) => api.createEntity(worldId, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.world(worldId) });
      void qc.invalidateQueries({ queryKey: keys.worlds });
    },
  });
}

export function useCreateZone(worldId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ZoneCreate) => api.createZone(worldId, body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: keys.world(worldId) });
      void qc.invalidateQueries({ queryKey: keys.worlds });
    },
  });
}

/** Cached, read-only query used by inspector panels (nearby, overlaps, zone membership). */
export function useSpatialQuery(
  world: World | undefined,
  query: SpatialQuery | null,
  keyParts: unknown[],
) {
  return useQuery({
    queryKey: ["spatial", world?.id, world?.version, ...keyParts],
    queryFn: ({ signal }) => api.runQuery((world as World).id, query as SpatialQuery, signal),
    enabled: Boolean(world && query),
    staleTime: Infinity,
    retry: false,
  });
}

function toRunError(err: unknown): NonNullable<QueryRun["error"]> {
  if (err instanceof ApiError) {
    return {
      code: err.code,
      message: err.message,
      requestId: err.requestId,
      endpointMissing: err.isEndpointMissing,
    };
  }
  return { code: "unexpected", message: err instanceof Error ? err.message : String(err) };
}

function highlightFromResult(result: QueryResult, label: string): HighlightState {
  return {
    ids: result.items.map((i) => i.entity_id),
    markers: result.geometry?.markers ?? [],
    route: (result.geometry?.route as Vec3[] | null | undefined) ?? null,
    zoneFootprint: result.geometry?.zone_footprint ?? null,
    label,
  };
}

function activityDetail(query: SpatialQuery, result: QueryResult): string {
  const parts: string[] = [];
  if (query.query_type === "route") {
    const length = result.items[0]?.distance_m;
    parts.push(
      result.geometry?.route && length != null ? `route ${length.toFixed(2)} m` : "no route",
    );
  } else {
    parts.push(`${result.items.length} result(s)`);
    if (result.method.distance_measure) parts.push(`${result.method.distance_measure} distance`);
  }
  parts.push(`world v${result.method.world_version}`);
  return parts.join(" · ");
}

/** Re-show a past run (from the timeline or history) in the viewport. */
export function useOpenRun() {
  const { openRun, setHighlight, clearHighlight } = useUi();
  return useCallback(
    (run: QueryRun) => {
      openRun(run.id);
      if (run.result) setHighlight(highlightFromResult(run.result, run.description));
      else clearHighlight();
      openRun(run.id);
    },
    [openRun, setHighlight, clearHighlight],
  );
}

/**
 * Runs a structured query through POST /queries and records it in the session history.
 * Results (items, markers, zone outline, route) become the highlight state of the viewport.
 */
export function useQueryRunner(world: World | undefined, entities: SpatialEntity[], zones: Zone[]) {
  const { upsertRun, setHighlight, openRun, log, patchEvent } = useUi();

  return useCallback(
    async (query: SpatialQuery): Promise<QueryRun | null> => {
      if (!world) return null;
      const id = nextId("run");
      const description = describeQuery(query, makeLookup(entities, zones));
      const base: QueryRun = {
        id,
        at: Date.now(),
        worldId: world.id,
        query,
        description,
        status: "pending",
        source: "structured",
      };
      upsertRun(base);
      openRun(id);
      const evt = log({
        kind: "query",
        status: "pending",
        title: `Query: ${description}`,
        runId: id,
      });
      try {
        const result = await api.runQuery(world.id, query);
        const run: QueryRun = { ...base, status: "ok", result };
        upsertRun(run);
        setHighlight(highlightFromResult(result, description));
        patchEvent(evt, {
          status: "ok",
          detail: activityDetail(query, result),
        });
        return run;
      } catch (err) {
        const error = toRunError(err);
        const run: QueryRun = {
          ...base,
          status: error.endpointMissing ? "unavailable" : "error",
          error,
        };
        upsertRun(run);
        patchEvent(evt, {
          status: run.status,
          detail: error.message,
          kind: error.endpointMissing ? "system" : "error",
        });
        return run;
      }
    },
    [world, entities, zones, upsertRun, setHighlight, openRun, log, patchEvent],
  );
}

/**
 * Natural-language command: POST /ai-query. The server turns the question into a validated
 * structured query and runs it on the spatial engine; this hook only displays the outcome. When
 * no model is configured the question is not sent anywhere.
 */
export function useAiRunner(world: World | undefined, entities: SpatialEntity[], zones: Zone[]) {
  const { upsertRun, setHighlight, openRun, log, patchEvent } = useUi();
  const { aiState } = useFeatures();
  const { publicDemo } = useAccess();

  return useCallback(
    async (question: string): Promise<QueryRun | null> => {
      if (!world) return null;
      const id = nextId("run");
      const base: QueryRun = {
        id,
        at: Date.now(),
        worldId: world.id,
        question,
        description: question,
        status: "pending",
        source: "ai",
      };
      upsertRun(base);
      openRun(id);
      const evt = log({ kind: "ai", status: "pending", title: `Ask: ${question}`, runId: id });
      if (publicDemo) {
        // The server refuses AI for demo visitors (403); do not send the question at all.
        const run: QueryRun = {
          ...base,
          status: "unavailable",
          error: { code: "public_demo", message: DEMO_AI_NOTE },
        };
        upsertRun(run);
        patchEvent(evt, { status: "unavailable", detail: DEMO_AI_NOTE });
        return run;
      }
      if (aiState !== "ready") {
        const run = unavailableRun(base, aiState);
        upsertRun(run);
        patchEvent(evt, { status: "unavailable", detail: run.error?.message });
        return run;
      }
      try {
        const res = await api.aiQuery(world.id, question, false);
        const interpretation = res.query
          ? describeQuery(res.query, makeLookup(entities, zones))
          : undefined;
        const run = runFromResponse(base, res, interpretation);
        upsertRun(run);
        if (res.result) {
          setHighlight(highlightFromResult(res.result, interpretation ?? question));
        }
        patchEvent(evt, {
          status: run.status,
          detail:
            res.status === "ok"
              ? `${res.intent.replace(/_/g, " ")} · ${res.matched_entity_ids?.length ?? 0} matched`
              : res.status.replace(/_/g, " "),
        });
        return run;
      } catch (err) {
        const run = failureRun(base, err);
        upsertRun(run);
        patchEvent(evt, {
          status: run.status,
          detail: run.error?.message,
          kind: run.status === "unavailable" ? "system" : "error",
        });
        return run;
      }
    },
    [
      world,
      entities,
      zones,
      aiState,
      publicDemo,
      upsertRun,
      setHighlight,
      openRun,
      log,
      patchEvent,
    ],
  );
}
