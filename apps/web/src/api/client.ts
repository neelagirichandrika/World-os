/**
 * The only module that talks HTTP to the WORLDOS API. Components use hooks (./hooks.ts).
 * Errors are normalised into ApiError; no response is ever fabricated here.
 */
import { authHeaders, config } from "../config";
import type {
  AiQueryResponse,
  AssetImportResult,
  EntityCreate,
  Member,
  MemberUpdate,
  Page,
  Problem,
  QueryResult,
  Simulation,
  SimulationRequest,
  SpatialEntity,
  SpatialQuery,
  World,
  WorldChange,
  WorldCreate,
  Zone,
  ZoneCreate,
} from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly problem?: Problem;
  readonly requestId?: string;
  /** Seconds to wait before retrying, from the Retry-After header (429 and 503 only). */
  readonly retryAfterS?: number;

  constructor(
    message: string,
    opts: {
      status: number;
      code: string;
      problem?: Problem;
      requestId?: string;
      retryAfterS?: number;
    },
  ) {
    super(message);
    this.name = "ApiError";
    this.status = opts.status;
    this.code = opts.code;
    this.problem = opts.problem;
    this.requestId = opts.requestId;
    this.retryAfterS = opts.retryAfterS;
  }

  /** The server could not be reached at all (no HTTP response). */
  get isNetwork(): boolean {
    return this.status === 0;
  }

  /** The route itself does not exist or is a stub on this backend version. */
  get isEndpointMissing(): boolean {
    return (
      this.code === "not_implemented" ||
      this.code === "method_not_allowed" ||
      (this.status === 404 && this.code === "not_found" && this.message === "Not Found")
    );
  }
}

interface RequestOptions {
  body?: unknown;
  /** A binary body (file upload) sent as-is with its own content type. */
  raw?: { data: Blob; type: string };
  query?: Record<string, string | number | boolean | string[] | undefined | null>;
  signal?: AbortSignal;
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = `${config.apiBase}${path}`;
  if (!query) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value === undefined || value === null) continue;
    if (Array.isArray(value)) value.forEach((v) => params.append(key, v));
    else params.set(key, String(value));
  }
  const qs = params.toString();
  return qs ? `${url}?${qs}` : url;
}

export async function request<T>(
  method: "GET" | "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  opts: RequestOptions = {},
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(buildUrl(path, opts.query), {
      method,
      headers: {
        Accept: "application/json, application/problem+json",
        ...(opts.raw
          ? { "Content-Type": opts.raw.type }
          : opts.body !== undefined
            ? { "Content-Type": "application/json" }
            : {}),
        ...authHeaders(),
      },
      body: opts.raw
        ? opts.raw.data
        : opts.body !== undefined
          ? JSON.stringify(opts.body)
          : undefined,
      signal: opts.signal,
    });
  } catch (cause) {
    if (cause instanceof DOMException && cause.name === "AbortError") throw cause;
    throw new ApiError(
      `Cannot reach the WORLDOS API at ${config.apiBase}. Is the backend running?`,
      {
        status: 0,
        code: "network_error",
      },
    );
  }

  const requestId = response.headers.get("X-Request-ID") ?? undefined;
  const text = await response.text();
  let data: unknown;
  try {
    data = text ? JSON.parse(text) : undefined;
  } catch {
    data = undefined;
  }

  if (!response.ok) {
    const problem = isProblem(data) ? data : undefined;
    throw new ApiError(problem?.detail ?? problem?.title ?? `HTTP ${response.status}`, {
      status: response.status,
      code: problem?.code ?? "http_error",
      problem,
      requestId: problem?.request_id ?? requestId,
      retryAfterS: parseRetryAfter(response.headers.get("Retry-After")),
    });
  }
  return data as T;
}

function parseRetryAfter(value: string | null): number | undefined {
  if (value === null || !/^\d{1,4}$/.test(value)) return undefined;
  return Number(value);
}

function isProblem(value: unknown): value is Problem {
  return (
    typeof value === "object" &&
    value !== null &&
    typeof (value as Problem).code === "string" &&
    typeof (value as Problem).status === "number"
  );
}

/** Follow `next_cursor` until the list is complete (bounded to keep a bad server from looping). */
export async function fetchAll<T>(
  path: string,
  query: RequestOptions["query"] = {},
  signal?: AbortSignal,
): Promise<T[]> {
  const out: T[] = [];
  let cursor: string | undefined;
  for (let page = 0; page < 200; page += 1) {
    const res = await request<Page<T>>("GET", path, {
      query: { ...query, limit: 200, cursor },
      signal,
    });
    out.push(...res.items);
    if (!res.next_cursor) return out;
    cursor = res.next_cursor;
  }
  throw new ApiError("Pagination did not terminate", { status: 0, code: "pagination_overflow" });
}

export const api = {
  health: (signal?: AbortSignal) =>
    request<{
      status: string;
      env: string;
      ai?: "ready" | "not_configured";
      /** "enabled" when the server offers the read-only public demo (WORLDOS_PUBLIC_DEMO). */
      public_demo?: string;
      demo_world_id?: string;
    }>("GET", "/health", { signal }),
  openapi: (signal?: AbortSignal) =>
    request<{ paths: Record<string, Record<string, unknown>> }>("GET", "/openapi.json", { signal }),

  listWorlds: (signal?: AbortSignal) => fetchAll<World>("/worlds", {}, signal),
  getWorld: (id: string, signal?: AbortSignal) =>
    request<World>("GET", `/worlds/${id}`, { signal }),
  createWorld: (body: WorldCreate) => request<World>("POST", "/worlds", { body }),
  renameWorld: (id: string, name: string) =>
    request<World>("PATCH", `/worlds/${id}`, { body: { name } }),
  deleteWorld: (id: string) => request<void>("DELETE", `/worlds/${id}`),
  /** Import a binary GLB or a self-contained .gltf (the server rejects external file references). */
  importModel: (id: string, file: Blob, kind: "glb" | "gltf") =>
    request<AssetImportResult>("POST", `/worlds/${id}/assets`, {
      raw: { data: file, type: kind === "gltf" ? "model/gltf+json" : "model/gltf-binary" },
    }),

  listEntities: (id: string, signal?: AbortSignal) =>
    fetchAll<SpatialEntity>(`/worlds/${id}/entities`, {}, signal),
  createEntity: (id: string, body: EntityCreate) =>
    request<SpatialEntity>("POST", `/worlds/${id}/entities`, { body }),

  listZones: (id: string, signal?: AbortSignal) =>
    fetchAll<Zone>(`/worlds/${id}/zones`, {}, signal),
  createZone: (id: string, body: ZoneCreate) =>
    request<Zone>("POST", `/worlds/${id}/zones`, { body }),

  runQuery: (id: string, body: SpatialQuery, signal?: AbortSignal) =>
    request<QueryResult>("POST", `/worlds/${id}/queries`, { body, signal }),

  // The UI checks `useFeatures()` (OpenAPI document and GET /health) before calling aiQuery.
  aiQuery: (id: string, question: string, explain = false) =>
    request<AiQueryResponse>("POST", `/worlds/${id}/ai-query`, { body: { question, explain } }),
  runSimulation: (id: string, body: SimulationRequest) =>
    request<Simulation>("POST", `/worlds/${id}/simulations`, { body }),
  listSimulations: (id: string, signal?: AbortSignal) =>
    fetchAll<Simulation>(`/worlds/${id}/simulations`, {}, signal),
  listChanges: (id: string, signal?: AbortSignal) =>
    request<Page<WorldChange>>("GET", `/worlds/${id}/versions`, {
      query: { limit: 50 },
      signal,
    }),
  listMembers: (id: string, signal?: AbortSignal) =>
    request<Member[]>("GET", `/worlds/${id}/members`, { signal }),
  setMember: (id: string, sub: string, role: MemberUpdate["role"]) =>
    request<Member>("PUT", `/worlds/${id}/members/${encodeURIComponent(sub)}`, {
      body: { role },
    }),
  removeMember: (id: string, sub: string) =>
    request<void>("DELETE", `/worlds/${id}/members/${encodeURIComponent(sub)}`),
  getSimulation: (id: string, scenarioId: string, signal?: AbortSignal) =>
    request<Simulation>("GET", `/worlds/${id}/simulations/${scenarioId}`, { signal }),
};
