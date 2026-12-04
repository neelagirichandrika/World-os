import { create } from "zustand";
import type { Marker, QueryResult, SpatialQuery } from "../api/types";

export type BoxMode = "solid" | "wire" | "hidden";

export interface ViewOptions {
  boxes: BoxMode;
  labels: boolean;
  zones: boolean;
  grid: boolean;
  model: boolean;
  /** Procedural factory dressing (floor, walls, conveyor rollers...). Decoration only. */
  factory: boolean;
}

export const DEFAULT_VIEW: ViewOptions = {
  boxes: "solid",
  labels: true,
  zones: true,
  grid: true,
  model: false,
  factory: true,
};

export type ActivityKind = "world" | "query" | "ai" | "simulation" | "system" | "error";
/** clarify: the system needs more detail from the user. unsupported: it cannot do what was asked. */
export type ActivityStatus = "ok" | "pending" | "error" | "unavailable" | "clarify" | "unsupported";

/** What the AI endpoint returned besides the engine result. All of it is derived or labelled. */
export interface AiMeta {
  queryId: string;
  intent: string;
  model: string | null;
  explanationSource: "engine_summary" | "model_checked";
  evidence: string[];
  assumptions: string[];
  warnings: string[];
  candidates: { id: string; name: string; entity_type?: string | null }[];
  matchedEntityIds: string[];
}

export interface ActivityEvent {
  id: string;
  at: number;
  kind: ActivityKind;
  status: ActivityStatus;
  title: string;
  detail?: string;
  /** Present for queries so the result can be reopened from the timeline. */
  runId?: string;
}

export interface QueryRun {
  id: string;
  at: number;
  worldId: string;
  /** Absent for AI questions that could not be translated. */
  query?: SpatialQuery;
  /** The natural-language question, for AI runs. */
  question?: string;
  description: string;
  status: ActivityStatus;
  result?: QueryResult;
  error?: { code: string; message: string; requestId?: string; endpointMissing?: boolean };
  source: "structured" | "ai";
  /** AI only: text produced by the backend, labelled as generated in the UI. */
  explanation?: string | null;
  clarification?: string | null;
  /** AI only: how the structured query reads in words (derived from the query, not the model). */
  interpretation?: string;
  ai?: AiMeta;
}

export interface HighlightState {
  ids: string[];
  markers: Marker[];
  route: [number, number, number][] | null;
  zoneFootprint: [number, number][] | null;
  label: string | null;
}

export interface ModelState {
  status: "idle" | "loading" | "ready" | "error";
  label?: string;
  detail?: string;
  error?: string;
}

export const NO_HIGHLIGHT: HighlightState = {
  ids: [],
  markers: [],
  route: null,
  zoneFootprint: null,
  label: null,
};

interface UiState {
  scopeWorldId: string | null;
  selectedEntityId: string | null;
  selectedZoneId: string | null;
  hoveredEntityId: string | null;
  highlight: HighlightState;
  view: ViewOptions;
  runs: QueryRun[];
  activeRunId: string | null;
  activity: ActivityEvent[];
  model: ModelState;

  selectEntity: (id: string | null) => void;
  selectZone: (id: string | null) => void;
  hoverEntity: (id: string | null) => void;
  setView: (patch: Partial<ViewOptions>) => void;
  setHighlight: (h: HighlightState) => void;
  clearHighlight: () => void;
  upsertRun: (run: QueryRun) => void;
  openRun: (id: string | null) => void;
  log: (e: Omit<ActivityEvent, "id" | "at">) => string;
  patchEvent: (id: string, patch: Partial<ActivityEvent>) => void;
  setModel: (m: ModelState) => void;
  /** Returns true when this is a different world than before (scope was reset). */
  enterWorld: (id: string) => boolean;
}

let counter = 0;
export const nextId = (prefix: string) => `${prefix}-${Date.now().toString(36)}-${(counter += 1)}`;

const MAX_RUNS = 30;
const MAX_ACTIVITY = 200;

export const useUi = create<UiState>((set, get) => ({
  scopeWorldId: null,
  selectedEntityId: null,
  selectedZoneId: null,
  hoveredEntityId: null,
  highlight: NO_HIGHLIGHT,
  view: DEFAULT_VIEW,
  runs: [],
  activeRunId: null,
  activity: [],
  model: { status: "idle" },

  selectEntity: (id) => set({ selectedEntityId: id, selectedZoneId: null }),
  selectZone: (id) => set({ selectedZoneId: id, selectedEntityId: null }),
  hoverEntity: (id) => {
    if (get().hoveredEntityId !== id) set({ hoveredEntityId: id });
  },
  setView: (patch) => set({ view: { ...get().view, ...patch } }),
  setHighlight: (highlight) => set({ highlight }),
  clearHighlight: () => set({ highlight: NO_HIGHLIGHT, activeRunId: null }),
  upsertRun: (run) => {
    const rest = get().runs.filter((r) => r.id !== run.id);
    set({ runs: [run, ...rest].slice(0, MAX_RUNS) });
  },
  openRun: (id) => set({ activeRunId: id }),
  log: (e) => {
    const id = nextId("evt");
    set({ activity: [{ ...e, id, at: Date.now() }, ...get().activity].slice(0, MAX_ACTIVITY) });
    return id;
  },
  patchEvent: (id, patch) =>
    set({ activity: get().activity.map((e) => (e.id === id ? { ...e, ...patch } : e)) }),
  setModel: (model) => set({ model }),
  /** Selections and highlights belong to one world only, so they reset when the world changes. */
  enterWorld: (id) => {
    if (get().scopeWorldId === id) return false;
    set({
      scopeWorldId: id,
      selectedEntityId: null,
      selectedZoneId: null,
      hoveredEntityId: null,
      highlight: NO_HIGHLIGHT,
      activeRunId: null,
      runs: [],
      model: { status: "idle" },
    });
    return true;
  },
}));

/** Cursor coordinates update many times a second, so they live outside the main store. */
interface CursorState {
  ground: [number, number] | null;
  camera: [number, number, number] | null;
  set: (ground: [number, number] | null, camera: [number, number, number] | null) => void;
}
export const useCursor = create<CursorState>((set) => ({
  ground: null,
  camera: null,
  set: (ground, camera) => set({ ground, camera }),
}));
