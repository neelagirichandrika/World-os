import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Database, History, Pencil, Plus, Share2, Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../../api/client";
import { useAccess, useCreateEntity, useCreateZone, useFeatures } from "../../api/hooks";
import type { EntityCreate, SpatialEntity, Zone, ZoneCreate } from "../../api/types";
import { fmtDate } from "../../lib/format";
import { useUi } from "../../state/store";
import {
  Badge,
  Button,
  ErrorNotice,
  Field,
  InfoNotice,
  Loading,
  Unavailable,
} from "../../ui/primitives";
import { useWorldData } from "../explorer/useWorldData";
import { ImportDialog } from "../ImportDialogs";

const CHANGE_LABEL: Record<string, string> = {
  created: "created",
  entity_added: "object added",
  zone_added: "zone added",
  assets_imported: "GLB imported",
  renamed: "renamed",
  simulated: "simulation run",
};

/** The world's change log (newest 50). A record of what happened; restoring is not available. */
function ChangeLog({ worldId, version }: { worldId: string; version: number }) {
  const log = useQuery({
    queryKey: ["versions", worldId, version],
    queryFn: ({ signal }) => api.listChanges(worldId, signal),
    retry: false,
  });
  if (log.isPending) return <Loading label="Loading history…" />;
  if (log.isError) return <ErrorNotice error={log.error} title="Could not load history" />;
  return (
    <div
      className="stack"
      style={{ gap: 2, maxHeight: 260, overflow: "auto" }}
      data-testid="history"
    >
      {log.data.items.map((c, i) => (
        <div key={`${c.at}-${i}`} className="row" style={{ fontSize: 12 }}>
          <span className="mono faint" style={{ width: 42 }}>
            v{c.world_version}
          </span>
          <span style={{ flex: 1 }}>
            {CHANGE_LABEL[c.change] ?? c.change}
            {c.detail ? <span className="dim"> · {c.detail}</span> : null}
          </span>
          <span className="faint mono">{c.user_sub}</span>
          <span className="faint">{fmtDate(c.at)}</span>
        </div>
      ))}
      <div className="faint" style={{ fontSize: 11 }}>
        This is a log. Going back to an earlier version is not available.
      </div>
    </div>
  );
}

/** Members of the world. Everyone with access can see the list; only the owner can change it
 * (the API answers 403 otherwise, which is shown). Users are identified by their identity-provider
 * id (the Cognito `sub`, or the dev user name locally); there is no lookup by email. */
function Members({ worldId }: { worldId: string }) {
  const qc = useQueryClient();
  const members = useQuery({
    queryKey: ["members", worldId],
    queryFn: ({ signal }) => api.listMembers(worldId, signal),
    retry: false,
  });
  const [sub, setSub] = useState("");
  const [role, setRole] = useState<"editor" | "viewer">("viewer");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const validSub = /^[A-Za-z0-9_.:@-]{1,128}$/.test(sub.trim());

  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: ["members", worldId] });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack" data-testid="members">
      {members.isPending ? (
        <Loading label="Loading members…" />
      ) : members.isError ? (
        <ErrorNotice error={members.error} title="Could not load members" />
      ) : (
        <div className="stack" style={{ gap: 4 }}>
          {members.data.map((m) => (
            <div key={m.user_sub} className="row">
              <span className="mono" style={{ flex: 1 }}>
                {m.user_sub}
              </span>
              <Badge tone={m.role === "owner" ? "accent" : undefined}>{m.role}</Badge>
              {m.role !== "owner" && (
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={`Remove ${m.user_sub}`}
                  disabled={busy}
                  onClick={() => void act(() => api.removeMember(worldId, m.user_sub))}
                >
                  <Trash2 size={14} />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
      <div className="grid-2">
        <Field label="User id">
          <input
            className="input mono"
            value={sub}
            maxLength={128}
            placeholder="e.g. alice"
            onChange={(e) => setSub(e.target.value)}
          />
        </Field>
        <Field label="Role">
          <select
            className="select"
            value={role}
            onChange={(e) => setRole(e.target.value === "editor" ? "editor" : "viewer")}
          >
            <option value="viewer">viewer: read and query</option>
            <option value="editor">editor: also edit and simulate</option>
          </select>
        </Field>
      </div>
      <div>
        <Button
          icon={Share2}
          disabled={busy || !validSub}
          onClick={() =>
            void act(async () => {
              await api.setMember(worldId, sub.trim(), role);
              setSub("");
            })
          }
        >
          Share
        </Button>
      </div>
      <div className="faint" style={{ fontSize: 11 }}>
        Only the owner can share, rename or delete. Editors can add objects, zones, imports and
        simulations. Viewers can read and ask questions.
      </div>
      {error != null && <ErrorNotice error={error} title="Could not change members" />}
    </div>
  );
}

function RenameDelete({ worldId, name }: { worldId: string; name: string }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [draft, setDraft] = useState(name);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function rename() {
    setBusy(true);
    setError(null);
    try {
      await api.renameWorld(worldId, draft.trim());
      await qc.invalidateQueries({ queryKey: ["world", worldId] });
      await qc.invalidateQueries({ queryKey: ["worlds"] });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    setBusy(true);
    setError(null);
    try {
      await api.deleteWorld(worldId);
      qc.removeQueries({ queryKey: ["world", worldId] });
      await qc.invalidateQueries({ queryKey: ["worlds"] });
      navigate("/");
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <Field label="World name">
        <input
          className="input"
          value={draft}
          maxLength={200}
          onChange={(e) => setDraft(e.target.value)}
        />
      </Field>
      <div className="row">
        <Button
          variant="primary"
          disabled={busy || draft.trim().length === 0 || draft.trim() === name}
          onClick={() => void rename()}
        >
          Rename
        </Button>
        {!confirming ? (
          <Button icon={Trash2} disabled={busy} onClick={() => setConfirming(true)}>
            Delete world…
          </Button>
        ) : (
          <>
            <span className="dim">Delete this world and all its simulations?</span>
            <Button disabled={busy} onClick={() => void remove()}>
              Yes, delete
            </Button>
            <Button variant="ghost" disabled={busy} onClick={() => setConfirming(false)}>
              Cancel
            </Button>
          </>
        )}
      </div>
      {error != null && <ErrorNotice error={error} title="Could not update the world" />}
    </div>
  );
}

export function ManageScreen() {
  const { worldId } = useParams();
  const { world, entityList, zoneList } = useWorldData(worldId);
  const { features } = useFeatures();
  const readOnly = useAccess().publicDemo;
  const [importOpen, setImportOpen] = useState(false);

  if (world.isPending) return <Loading label="Opening world…" />;
  if (world.isError)
    return (
      <div style={{ padding: 28 }}>
        <ErrorNotice error={world.error} title="Could not open the world" />
      </div>
    );
  const w = world.data;
  const cs = w.coordinate_system;
  const caps = w.capabilities;

  return (
    <div className="manage">
      <div className="manage-inner">
        <section className="panel">
          <div className="panel-head">
            <Database size={15} className="dim" />
            <h2 style={{ flex: 1 }}>World details</h2>
            <Badge tone={w.status === "ready" ? "ok" : undefined}>{w.status}</Badge>
          </div>
          <div className="section">
            <dl className="kv" style={{ gridTemplateColumns: "150px 1fr" }}>
              <dt>Name</dt>
              <dd>{w.name}</dd>
              <dt>Id</dt>
              <dd className="mono">{w.id}</dd>
              <dt>Created</dt>
              <dd>{fmtDate(w.created_at)}</dd>
              <dt>Version</dt>
              <dd className="mono">v{w.version}</dd>
              <dt>Contents</dt>
              <dd>
                {entityList.length} entities · {zoneList.length} zones
              </dd>
              <dt>Coordinate system</dt>
              <dd>
                {cs?.handedness ?? "right"}-handed · {cs?.up_axis ?? "y"}-up · {cs?.unit ?? "meter"}
                s (scale applied {cs?.unit_scale_applied ?? 1})
              </dd>
              <dt>Capabilities</dt>
              <dd className="row wrap">
                {(["render", "metric_scale", "entities", "collision"] as const).map((k) => (
                  <Badge key={k} tone={caps?.[k] ? "ok" : undefined}>
                    {k.replace("_", " ")}: {caps?.[k] ? "yes" : "no"}
                  </Badge>
                ))}
                <Badge>semantics: {caps?.semantics ?? "none"}</Badge>
              </dd>
              <dt>Assets</dt>
              <dd>
                {(w.assets ?? []).length === 0 ? (
                  <span className="dim">none uploaded</span>
                ) : (
                  (w.assets ?? []).map((a) => (
                    <Badge key={a.asset_id}>
                      {a.kind}: {a.status}
                    </Badge>
                  ))
                )}
              </dd>
              {w.metadata && Object.keys(w.metadata).length > 0 && (
                <>
                  <dt>Metadata</dt>
                  <dd className="mono">{JSON.stringify(w.metadata)}</dd>
                </>
              )}
            </dl>
          </div>
        </section>

        <div className="grid-2" style={{ alignItems: "start" }}>
          <section className="panel">
            <div className="panel-head">
              <Pencil size={15} className="dim" />
              <h2>Rename and save</h2>
            </div>
            <div className="section stack">
              {readOnly ? (
                <InfoNotice title="Read-only public demo">
                  This world cannot be renamed, deleted or edited in the public demo.
                </InfoNotice>
              ) : features.worldRename ? (
                <RenameDelete worldId={w.id} name={w.name} />
              ) : (
                <Unavailable feature="Renaming" endpoint="PATCH /worlds/{id}">
                  Worlds cannot be renamed until the backend adds an update endpoint.
                </Unavailable>
              )}
              {!readOnly && (
                <div className="dim">
                  <b>Saving:</b> entities and zones you add are written to the backend immediately;
                  there is no separate save step. Whether they survive a backend restart depends on
                  the server's storage setting.
                </div>
              )}
            </div>
          </section>

          <section className="panel">
            <div className="panel-head">
              <History size={15} className="dim" />
              <h2>Version history</h2>
            </div>
            <div className="section stack">
              <div>
                Current version <span className="mono">v{w.version}</span>. It increases with every
                entity or zone change and identifies the exact snapshot used by queries.
              </div>
              {features.versionHistory ? (
                <ChangeLog worldId={w.id} version={w.version ?? 0} />
              ) : (
                <Unavailable feature="Version history" endpoint="GET /worlds/{id}/versions">
                  Past versions cannot be listed on this backend.
                </Unavailable>
              )}
            </div>
          </section>
        </div>

        <div className="grid-2" style={{ alignItems: "start" }}>
          <section className="panel">
            <div className="panel-head">
              <Upload size={15} className="dim" />
              <h2>Import</h2>
            </div>
            <div className="section stack">
              <div className="dim">
                Create a new world from the synthetic factory, or preview a local GLB in the
                explorer's Layers tab.
              </div>
              {!readOnly && (
                <div>
                  <Button icon={Upload} onClick={() => setImportOpen(true)}>
                    Import world…
                  </Button>
                </div>
              )}
            </div>
          </section>
          <section className="panel">
            <div className="panel-head">
              <Share2 size={15} className="dim" />
              <h2>Share</h2>
            </div>
            <div className="section">
              {readOnly ? (
                <InfoNotice title="Sharing is not available in the public demo" />
              ) : features.share ? (
                <Members worldId={w.id} />
              ) : (
                <Unavailable feature="Sharing" endpoint="GET/PUT /worlds/{id}/members">
                  Worlds are private to their owner on this backend.
                </Unavailable>
              )}
            </div>
          </section>
        </div>

        <Contents entities={entityList} zones={zoneList} />

        {readOnly ? (
          <section className="panel" data-testid="demo-add-disabled">
            <div className="panel-head">
              <Plus size={15} className="dim" />
              <h2>Add entities and zones</h2>
            </div>
            <div className="section">
              <InfoNotice title="Creation is off in the public demo">
                The public demo is read-only, so nothing can be added or saved here. You can still
                explore the factory, run spatial queries and run simulations; simulation results are
                computed for you and not stored.
              </InfoNotice>
            </div>
          </section>
        ) : (
          <div className="grid-2" style={{ alignItems: "start" }}>
            <AddEntity worldId={w.id} />
            <AddZone worldId={w.id} />
          </div>
        )}
      </div>
      {importOpen && !readOnly && <ImportDialog onClose={() => setImportOpen(false)} />}
    </div>
  );
}

const num = (s: string) => (s.trim() === "" ? NaN : Number(s));

/** Read-only list of what the world contains, straight from the API. */
function Contents({ entities, zones }: { entities: SpatialEntity[]; zones: Zone[] }) {
  const sorted = [...entities].sort(
    (a, b) =>
      (a.entity_type ?? "").localeCompare(b.entity_type ?? "") || a.name.localeCompare(b.name),
  );
  const fmtBox = (e: SpatialEntity) => {
    const b = e.bounding_box;
    if (!b) return "no geometry";
    const size = [0, 1, 2].map((i) => (b.max[i] ?? 0) - (b.min[i] ?? 0));
    return size.map((v) => v.toFixed(2)).join(" × ") + " m";
  };
  return (
    <section className="panel" data-testid="contents">
      <div className="panel-head">
        <Database size={15} className="dim" />
        <h2 style={{ flex: 1 }}>Contents</h2>
        <Badge>{entities.length} entities</Badge>
        <Badge>{zones.length} zones</Badge>
      </div>
      <div className="section" style={{ maxHeight: 320, overflow: "auto" }}>
        {entities.length === 0 && zones.length === 0 ? (
          <span className="dim">This world has no entities or zones yet.</span>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Type</th>
                <th>Position (m)</th>
                <th>Size</th>
                <th>Source</th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((e) => (
                <tr key={e.id}>
                  <td>{e.name}</td>
                  <td>{e.entity_type ?? "unknown"}</td>
                  <td className="mono">{e.position.map((v) => v.toFixed(2)).join(", ")}</td>
                  <td className="mono">{fmtBox(e)}</td>
                  <td className="faint">{e.source ?? "—"}</td>
                </tr>
              ))}
              {zones.map((z) => (
                <tr key={z.id}>
                  <td>{z.name}</td>
                  <td>zone · {z.kind ?? "custom"}</td>
                  <td className="mono">{z.footprint.length} corners</td>
                  <td className="mono">
                    height {(z.y_min ?? 0).toFixed(1)} to {(z.y_max ?? 3).toFixed(1)} m
                  </td>
                  <td className="faint">{z.source ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}

const ZONE_KINDS = ["walkway", "restricted", "work_area", "exit_zone", "custom"] as const;

function AddZone({ worldId }: { worldId: string }) {
  const create = useCreateZone(worldId);
  const log = useUi((s) => s.log);
  const [name, setName] = useState("");
  const [kind, setKind] = useState<(typeof ZONE_KINDS)[number]>("walkway");
  const [min, setMin] = useState(["0", "0"]);
  const [max, setMax] = useState(["5", "5"]);
  const [local, setLocal] = useState<string | null>(null);

  function submit() {
    const [x0, z0] = min.map(num);
    const [x1, z1] = max.map(num);
    if ([x0, z0, x1, z1].some((v) => v === undefined || Number.isNaN(v))) {
      setLocal("Corners need numbers for X and Z.");
      return;
    }
    if (!(x1! > x0! && z1! > z0!)) {
      setLocal("The second corner must be larger than the first in both X and Z.");
      return;
    }
    setLocal(null);
    const body: ZoneCreate = {
      name,
      kind,
      // Counter-clockwise rectangle in (x, z).
      footprint: [
        [x0!, z0!],
        [x1!, z0!],
        [x1!, z1!],
        [x0!, z1!],
      ],
    };
    create.mutate(body, {
      onSuccess: (z) => {
        log({ kind: "world", status: "ok", title: `Added zone ${z.name}` });
        setName("");
      },
    });
  }

  const corner = (label: string, v: string[], set: (f: (p: string[]) => string[]) => void) => (
    <Field label={label}>
      <div className="grid-2">
        {v.map((value, i) => (
          <input
            key={i}
            className="input mono"
            inputMode="decimal"
            aria-label={`${label} ${"XZ"[i]}`}
            value={value}
            onChange={(e) => set((p) => p.map((q, j) => (j === i ? e.target.value : q)))}
          />
        ))}
      </div>
    </Field>
  );

  return (
    <section className="panel" data-testid="add-zone">
      <div className="panel-head">
        <Plus size={15} className="dim" />
        <h2>Add a zone</h2>
      </div>
      <div className="section stack">
        <div className="grid-2">
          <Field label="Zone name">
            <input
              className="input"
              value={name}
              maxLength={200}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <Field label="Zone kind">
            <select
              className="select"
              value={kind}
              onChange={(e) => setKind(e.target.value as (typeof ZONE_KINDS)[number])}
            >
              {ZONE_KINDS.map((k) => (
                <option key={k} value={k}>
                  {k.replace("_", " ")}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <div className="grid-2">
          {corner("First corner", min, setMin)}
          {corner("Second corner", max, setMax)}
        </div>
        <div className="faint" style={{ fontSize: 11 }}>
          A rectangle on the floor, corners in meters (X, Z). Walkway zones can be blocked in
          simulations.
        </div>
        {local && (
          <div className="notice err" role="alert">
            <div>{local}</div>
          </div>
        )}
        {create.isError && <ErrorNotice error={create.error} title="Could not add the zone" />}
        {create.isSuccess && (
          <div className="dim" data-testid="zone-added">
            Zone added. The explorer and simulation screen show it immediately.
          </div>
        )}
        <div>
          <Button
            variant="primary"
            icon={Plus}
            disabled={create.isPending || name.trim() === ""}
            onClick={submit}
          >
            {create.isPending ? "Adding…" : "Add zone"}
          </Button>
        </div>
      </div>
    </section>
  );
}

function AddEntity({ worldId }: { worldId: string }) {
  const create = useCreateEntity(worldId);
  const log = useUi((s) => s.log);
  const [name, setName] = useState("");
  const [type, setType] = useState("machine");
  const [pos, setPos] = useState(["10", "1", "10"]);
  const [size, setSize] = useState(["2", "2", "2"]);
  const [local, setLocal] = useState<string | null>(null);

  function submit() {
    const p = pos.map(num);
    const s = size.map(num);
    if (p.some(Number.isNaN) || s.some((v) => Number.isNaN(v) || v <= 0)) {
      setLocal("Position needs three numbers and size three positive numbers.");
      return;
    }
    setLocal(null);
    const [px = 0, py = 0, pz = 0] = p;
    const [sx = 1, sy = 1, sz = 1] = s;
    const body: EntityCreate = {
      name,
      entity_type: type,
      position: [px, py, pz],
      bounding_box: {
        min: [px - sx / 2, py - sy / 2, pz - sz / 2],
        max: [px + sx / 2, py + sy / 2, pz + sz / 2],
      },
    };
    create.mutate(body, {
      onSuccess: (e) => {
        log({ kind: "world", status: "ok", title: `Added entity ${e.name}` });
        setName("");
      },
    });
  }

  return (
    <section className="panel">
      <div className="panel-head">
        <Plus size={15} className="dim" />
        <h2>Add an entity</h2>
      </div>
      <div className="section stack">
        <div className="grid-2">
          <Field label="Name">
            <input
              className="input"
              value={name}
              maxLength={200}
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <Field label="Type (lowercase, e.g. machine, exit, shelf)">
            <input
              className="input"
              value={type}
              onChange={(e) => setType(e.target.value.toLowerCase())}
            />
          </Field>
        </div>
        <div className="grid-2">
          <Field label="Center X, Y, Z (m)">
            <div className="grid-3">
              {pos.map((v, i) => (
                <input
                  key={i}
                  className="input mono"
                  inputMode="decimal"
                  aria-label={`Center ${"XYZ"[i]}`}
                  value={v}
                  onChange={(e) => setPos((p) => p.map((q, j) => (j === i ? e.target.value : q)))}
                />
              ))}
            </div>
          </Field>
          <Field label="Size X, Y, Z (m)">
            <div className="grid-3">
              {size.map((v, i) => (
                <input
                  key={i}
                  className="input mono"
                  inputMode="decimal"
                  aria-label={`Size ${"XYZ"[i]}`}
                  value={v}
                  onChange={(e) => setSize((p) => p.map((q, j) => (j === i ? e.target.value : q)))}
                />
              ))}
            </div>
          </Field>
        </div>
        {local && (
          <div className="notice err" role="alert">
            <div>{local}</div>
          </div>
        )}
        {create.isError && <ErrorNotice error={create.error} title="Could not add the entity" />}
        {create.isSuccess && <div className="dim">Added. The explorer shows it immediately.</div>}
        <div>
          <Button
            variant="primary"
            icon={Plus}
            disabled={create.isPending || name.trim() === ""}
            onClick={submit}
          >
            {create.isPending ? "Adding…" : "Add entity"}
          </Button>
        </div>
      </div>
    </section>
  );
}
