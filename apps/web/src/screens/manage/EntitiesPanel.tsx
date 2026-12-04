import { Boxes, Plus, X } from "lucide-react";
import { useId, useMemo, useState, type FormEvent } from "react";
import { ApiError } from "../../api/client";
import { useCreateEntity } from "../../api/hooks";
import type { SpatialEntity } from "../../api/types";
import {
  NAME_MAX,
  entityTypeSuggestions,
  validateEntityForm,
  type EntityFormErrors,
  type EntityFormInput,
} from "../../lib/entityForm";
import { useUi } from "../../state/store";
import { Badge, Button, ErrorNotice, Field, Loading } from "../../ui/primitives";

const AXES = ["X", "Y", "Z"] as const;

const EMPTY_FORM: EntityFormInput = {
  name: "",
  entityType: "machine",
  position: ["", "", ""],
  hasSize: true,
  size: ["1", "1", "1"],
  isObstacle: true,
};

function fmtSize(e: SpatialEntity): string {
  const b = e.bounding_box;
  if (!b) return "unknown";
  return [0, 1, 2].map((i) => ((b.max[i] ?? 0) - (b.min[i] ?? 0)).toFixed(2)).join(" × ") + " m";
}

/**
 * The world's entities and, for users who may write, a form that creates one through
 * POST /worlds/{id}/entities. The backend decides who may write (editor role or owner); a refused
 * request is shown as returned. The backend has no update or delete endpoint for entities, so
 * this panel offers neither.
 */
export function EntitiesPanel({
  worldId,
  entities,
  loading,
  loadError,
  readOnly,
}: {
  worldId: string;
  entities: SpatialEntity[];
  loading: boolean;
  loadError: unknown;
  readOnly: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [added, setAdded] = useState<SpatialEntity | null>(null);
  const sorted = useMemo(
    () =>
      [...entities].sort(
        (a, b) =>
          (a.entity_type ?? "").localeCompare(b.entity_type ?? "") ||
          a.name.localeCompare(b.name) ||
          a.id.localeCompare(b.id),
      ),
    [entities],
  );

  return (
    <section className="panel" data-testid="entities">
      <div className="panel-head">
        <Boxes size={15} className="dim" />
        <h2 style={{ flex: 1 }}>Entities</h2>
        <Badge>{entities.length}</Badge>
        {!readOnly && (
          <Button
            small
            variant={open ? "ghost" : "primary"}
            icon={open ? X : Plus}
            aria-expanded={open}
            aria-controls="add-entity-form"
            onClick={() => {
              setOpen((o) => !o);
              setAdded(null);
            }}
          >
            {open ? "Cancel" : "Add entity"}
          </Button>
        )}
      </div>

      {open && !readOnly && (
        <AddEntityForm
          worldId={worldId}
          existingTypes={entities.map((e) => e.entity_type)}
          onCreated={(e) => {
            setAdded(e);
            setOpen(false);
          }}
        />
      )}

      {added && !open && (
        <div className="section">
          <div className="notice info" role="status" data-testid="entity-added">
            <Plus size={16} />
            <div>
              <div className="title">Added {added.name}</div>
              <div className="dim">
                Saved on the server and listed below. The explorer, queries and simulations use it
                right away.
              </div>
            </div>
          </div>
        </div>
      )}

      <div className="section" style={{ maxHeight: 360, overflow: "auto" }}>
        {loading ? (
          <Loading label="Loading entities…" />
        ) : loadError ? (
          <ErrorNotice error={loadError} title="Could not load the entities" />
        ) : sorted.length === 0 ? (
          <span className="dim">This world has no entities yet.</span>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Name</th>
                <th>Type</th>
                <th>Position (m)</th>
                <th>Size</th>
                <th>Obstacle</th>
                <th>Source</th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((e) => (
                <tr key={e.id} aria-current={added?.id === e.id ? "true" : undefined}>
                  <td>{e.name}</td>
                  <td>{e.entity_type ?? "unknown"}</td>
                  <td className="mono">{e.position.map((v) => v.toFixed(2)).join(", ")}</td>
                  <td className="mono">{fmtSize(e)}</td>
                  <td>{e.is_obstacle === false ? "no" : "yes"}</td>
                  <td className="faint">{e.source ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}

function AddEntityForm({
  worldId,
  existingTypes,
  onCreated,
}: {
  worldId: string;
  existingTypes: (string | null | undefined)[];
  onCreated: (e: SpatialEntity) => void;
}) {
  const create = useCreateEntity(worldId);
  const log = useUi((s) => s.log);
  const [form, setForm] = useState<EntityFormInput>(EMPTY_FORM);
  const [errors, setErrors] = useState<EntityFormErrors>({});
  const ids = useId();
  const suggestions = useMemo(() => entityTypeSuggestions(existingTypes), [existingTypes]);

  const set = <K extends keyof EntityFormInput>(key: K, value: EntityFormInput[K]) =>
    setForm((f) => ({ ...f, [key]: value }));
  const setAxis = (key: "position" | "size", i: number, value: string) =>
    setForm((f) => {
      const next = [...f[key]] as [string, string, string];
      next[i] = value;
      return { ...f, [key]: next };
    });

  function submit(ev: FormEvent) {
    ev.preventDefault();
    if (create.isPending) return;
    const r = validateEntityForm(form);
    if (!r.ok) {
      setErrors(r.errors);
      return;
    }
    setErrors({});
    create.mutate(r.body, {
      onSuccess: (e) => {
        log({ kind: "world", status: "ok", title: `Added entity ${e.name}` });
        setForm(EMPTY_FORM);
        onCreated(e);
      },
    });
  }

  const forbidden = create.error instanceof ApiError && create.error.status === 403;
  const errId = (f: keyof EntityFormErrors) => `${ids}-${f}-error`;
  const invalid = (f: keyof EntityFormErrors) =>
    errors[f] ? { "aria-invalid": true, "aria-describedby": errId(f) } : {};
  const fieldError = (f: keyof EntityFormErrors) =>
    errors[f] ? (
      <span id={errId(f)} className="field-error" role="alert">
        {errors[f]}
      </span>
    ) : null;

  return (
    <form
      id="add-entity-form"
      className="section stack"
      data-testid="add-entity"
      aria-label="Add an entity"
      noValidate
      onSubmit={submit}
    >
      <div className="grid-2">
        <div className="stack" style={{ gap: 4 }}>
          <Field label="Entity name">
            <input
              className="input"
              value={form.name}
              maxLength={NAME_MAX}
              autoFocus
              {...invalid("name")}
              onChange={(e) => set("name", e.target.value)}
            />
          </Field>
          {fieldError("name")}
        </div>
        <div className="stack" style={{ gap: 4 }}>
          <Field label="Entity type">
            <input
              className="input mono"
              value={form.entityType}
              list={`${ids}-types`}
              maxLength={40}
              autoCapitalize="none"
              spellCheck={false}
              {...invalid("entityType")}
              onChange={(e) => set("entityType", e.target.value)}
            />
          </Field>
          <datalist id={`${ids}-types`}>
            {suggestions.map((t) => (
              <option key={t} value={t} />
            ))}
          </datalist>
          {fieldError("entityType")}
        </div>
      </div>

      <div className="stack" style={{ gap: 4 }}>
        <Field label="Position X, Y, Z (m)">
          <div className="grid-3">
            {AXES.map((axis, i) => (
              <input
                key={axis}
                className="input mono"
                inputMode="decimal"
                placeholder={axis}
                aria-label={`Position ${axis}`}
                value={form.position[i]}
                {...invalid("position")}
                onChange={(e) => setAxis("position", i, e.target.value)}
              />
            ))}
          </div>
        </Field>
        {fieldError("position")}
        <span className="faint" style={{ fontSize: 11 }}>
          World space: Y is up, meters. The position is the center of the entity.
        </span>
      </div>

      <label className="row" style={{ gap: 8 }}>
        <input
          type="checkbox"
          checked={form.hasSize}
          onChange={(e) => set("hasSize", e.target.checked)}
        />
        <span>Size is known (adds a bounding box)</span>
      </label>
      {form.hasSize ? (
        <div className="stack" style={{ gap: 4 }}>
          <Field label="Size X, Y, Z (m)">
            <div className="grid-3">
              {AXES.map((axis, i) => (
                <input
                  key={axis}
                  className="input mono"
                  inputMode="decimal"
                  placeholder={axis}
                  aria-label={`Size ${axis}`}
                  value={form.size[i]}
                  {...invalid("size")}
                  onChange={(e) => setAxis("size", i, e.target.value)}
                />
              ))}
            </div>
          </Field>
          {fieldError("size")}
        </div>
      ) : (
        <span className="faint" style={{ fontSize: 11 }}>
          Without a size the entity has no geometry. Distance, containment and route answers will
          list it as excluded instead of guessing.
        </span>
      )}

      <label className="row" style={{ gap: 8 }}>
        <input
          type="checkbox"
          checked={form.isObstacle}
          onChange={(e) => set("isObstacle", e.target.checked)}
        />
        <span>Blocks movement (routes and simulations go around it)</span>
      </label>

      {create.isError && (
        <ErrorNotice
          error={create.error}
          title={
            forbidden
              ? "You are not allowed to add entities to this world"
              : "Could not add the entity"
          }
        />
      )}

      <div className="row" style={{ gap: 8 }}>
        <Button type="submit" variant="primary" icon={Plus} disabled={create.isPending}>
          {create.isPending ? "Creating…" : "Create entity"}
        </Button>
        {create.isPending && <span className="dim">Saving on the server…</span>}
      </div>
    </form>
  );
}
