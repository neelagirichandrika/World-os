import { Crosshair, Eraser, Ruler, ScanSearch } from "lucide-react";
import { useMemo, useState } from "react";
import { useSpatialQuery } from "../../api/hooks";
import type { QueryResult, SpatialEntity, World, Zone } from "../../api/types";
import {
  UNKNOWN,
  fmtMeters,
  fmtNum,
  fmtVec,
  quaternionToEulerDeg,
  shortId,
  titleCase,
} from "../../lib/format";
import { inZone, intersectsWith, nearestTo, withinDistance } from "../../lib/queries";
import { getEngine } from "../../scene/registry";
import { colorForType, colorForZone } from "../../scene/theme";
import { useUi } from "../../state/store";
import { Badge, Button, Empty, ErrorNotice, InfoNotice, Pending } from "../../ui/primitives";

const hex = (n: number) => `#${n.toString(16).padStart(6, "0")}`;

interface Props {
  world: World;
  entities: SpatialEntity[];
  zones: Zone[];
  onRun: (q: ReturnType<typeof nearestTo>) => void;
}

export function Inspector({ world, entities, zones, onRun }: Props) {
  const selectedId = useUi((s) => s.selectedEntityId);
  const selectedZoneId = useUi((s) => s.selectedZoneId);
  const entity = useMemo(
    () => entities.find((e) => e.id === selectedId) ?? null,
    [entities, selectedId],
  );
  const zone = useMemo(
    () => zones.find((z) => z.id === selectedZoneId) ?? null,
    [zones, selectedZoneId],
  );

  if (entity)
    return (
      <EntityInspector
        world={world}
        entity={entity}
        entities={entities}
        zones={zones}
        onRun={onRun}
      />
    );
  if (zone) return <ZoneInspector world={world} zone={zone} entities={entities} onRun={onRun} />;
  return (
    <Empty icon={ScanSearch} title="Nothing selected">
      Click an object in the viewport or the hierarchy to see its measured geometry, nearby objects
      and spatial relationships.
    </Empty>
  );
}

function Vec({
  label,
  value,
  digits = 2,
}: {
  label: string;
  value: readonly number[] | null | undefined;
  digits?: number;
}) {
  return (
    <>
      <dt>{label}</dt>
      <dd className="mono">{value ? `[${fmtVec(value, digits)}]` : UNKNOWN}</dd>
    </>
  );
}

function EntityInspector({
  world,
  entity,
  entities,
  zones,
  onRun,
}: {
  world: World;
  entity: SpatialEntity;
  entities: SpatialEntity[];
  zones: Zone[];
  onRun: (q: ReturnType<typeof nearestTo>) => void;
}) {
  const [radius, setRadius] = useState(3);
  const selectEntity = useUi((s) => s.selectEntity);
  const hover = useUi((s) => s.hoverEntity);
  const box = entity.bounding_box ?? null;
  const hasGeometry = box !== null;
  const measure = hasGeometry ? "footprint" : "centroid";
  const type = entity.entity_type ?? "unknown";
  const rotation = entity.rotation ?? [0, 0, 0, 1];
  const euler = quaternionToEulerDeg(rotation);
  const size = box
    ? ([box.max[0] - box.min[0], box.max[1] - box.min[1], box.max[2] - box.min[2]] as const)
    : null;

  const nearby = useSpatialQuery(
    world,
    withinDistance(entity.id, radius, { measure, maxResults: 12 }),
    ["nearby", entity.id, radius, measure],
  );
  const overlapping = useSpatialQuery(world, hasGeometry ? intersectsWith(entity.id) : null, [
    "overlap",
    entity.id,
  ]);

  const byId = useMemo(() => new Map(entities.map((e) => [e.id, e])), [entities]);

  return (
    <div>
      <div className="section">
        <div className="row" style={{ marginBottom: 6 }}>
          <span
            className="swatch"
            style={{ background: hex(colorForType(type)), width: 12, height: 12 }}
          />
          <h3 style={{ margin: 0, fontSize: 16, flex: 1 }} data-testid="inspector-name">
            {entity.name}
          </h3>
        </div>
        <div className="row wrap">
          <Badge tone="accent">{titleCase(type)}</Badge>
          <Badge title="Where this entity came from">{entity.source}</Badge>
          {entity.metadata?.synthetic === true && <Badge tone="violet">synthetic</Badge>}
          {!hasGeometry && <Badge tone="warn">no geometry</Badge>}
          {entity.is_obstacle === false && <Badge>not an obstacle</Badge>}
        </div>
        <div className="mono faint" style={{ marginTop: 8, fontSize: 11 }}>
          {entity.id}
        </div>
      </div>

      <div className="section">
        <div className="section-title">Spatial data</div>
        <dl className="kv">
          <Vec label="Position" value={entity.position} />
          <Vec label="Rotation (quat)" value={rotation} digits={3} />
          <dt>Rotation (deg)</dt>
          <dd className="mono">[{fmtVec(euler, 1)}]</dd>
          <Vec label="Box min" value={box?.min} />
          <Vec label="Box max" value={box?.max} />
          <Vec label="Box size" value={size} />
          <dt>Footprint</dt>
          <dd>
            {entity.footprint ? `${entity.footprint.length} vertices` : "none (uses bounding box)"}
          </dd>
          <dt>Confidence</dt>
          <dd>
            {entity.confidence === null || entity.confidence === undefined ? (
              <span className="dim">unknown</span>
            ) : (
              <span className="row">
                <span className="mono">{fmtNum(entity.confidence, 2)}</span>
                <span className="bar" style={{ width: 80 }}>
                  <i style={{ width: `${Math.round(entity.confidence * 100)}%` }} />
                </span>
              </span>
            )}
          </dd>
          <dt>Source node</dt>
          <dd className="mono">{entity.source_node ?? UNKNOWN}</dd>
        </dl>
        <div className="faint" style={{ marginTop: 8, fontSize: 11 }}>
          Meters, right-handed, Y-up. Values shown exactly as stored by the backend.
        </div>
      </div>

      {!hasGeometry && (
        <div className="section">
          <InfoNotice title="Position only">
            This entity has no bounding box. Distance results use its position (centroid measure)
            and it is excluded from intersection and containment results.
          </InfoNotice>
        </div>
      )}

      <div className="section">
        <div className="section-title">
          Nearby
          <span className="spacer" />
          <select
            className="select"
            style={{ width: 84, height: 24 }}
            aria-label="Nearby radius"
            value={radius}
            onChange={(e) => setRadius(Number(e.target.value))}
          >
            {[1, 2, 3, 5, 10, 20].map((r) => (
              <option key={r} value={r}>
                {r} m
              </option>
            ))}
          </select>
        </div>
        <QueryList
          state={nearby}
          emptyText={`Nothing within ${radius} m (${measure} distance).`}
          onPick={selectEntity}
          onHover={hover}
          showDistance
        />
        {nearby.data && (
          <div className="faint" style={{ fontSize: 11, marginTop: 6 }}>
            {measure} distance · engine {nearby.data.method.engine_version} · world v
            {nearby.data.method.world_version}
            {(nearby.data.excluded ?? []).length > 0 &&
              ` · ${(nearby.data.excluded ?? []).length} without geometry not measured`}
          </div>
        )}
      </div>

      <div className="section">
        <div className="section-title">Spatial relationships</div>
        <div className="stack" style={{ gap: 8 }}>
          <div>
            <div className="dim" style={{ marginBottom: 4 }}>
              Intersects
            </div>
            {hasGeometry ? (
              <QueryList
                state={overlapping}
                emptyText="Overlaps no other object."
                onPick={selectEntity}
                onHover={hover}
              />
            ) : (
              <span className="faint">Needs geometry.</span>
            )}
          </div>
          <div>
            <div className="dim" style={{ marginBottom: 4 }}>
              Zones
            </div>
            <ZoneMembership world={world} entity={entity} zones={zones} hasGeometry={hasGeometry} />
          </div>
          <div className="faint" style={{ fontSize: 11 }}>
            Computed on demand with backend spatial queries ({byId.size} objects in this world). A
            dedicated relationships endpoint is not exposed yet.
          </div>
        </div>
      </div>

      <div className="section">
        <div className="section-title">Operations</div>
        <div className="row wrap">
          <Button small icon={Crosshair} onClick={() => getEngine()?.focusEntity(entity.id)}>
            Focus
          </Button>
          <Button
            small
            icon={Ruler}
            onClick={() => onRun(nearestTo(entity.id, { count: 5, measure }))}
          >
            5 nearest
          </Button>
          <Button small onClick={() => onRun(withinDistance(entity.id, 5, { measure }))}>
            Within 5 m
          </Button>
          <Button small disabled={!hasGeometry} onClick={() => onRun(intersectsWith(entity.id))}>
            Intersections
          </Button>
          <Button small icon={Eraser} onClick={() => selectEntity(null)}>
            Deselect
          </Button>
        </div>
      </div>

      {entity.metadata && Object.keys(entity.metadata).length > 0 && (
        <div className="section">
          <div className="section-title">Metadata</div>
          <dl className="kv">
            {Object.entries(entity.metadata).map(([k, v]) => (
              <Meta key={k} k={k} v={v} />
            ))}
          </dl>
        </div>
      )}
    </div>
  );
}

function Meta({ k, v }: { k: string; v: unknown }) {
  return (
    <>
      <dt>{k}</dt>
      <dd className="mono">{typeof v === "string" ? v : JSON.stringify(v)}</dd>
    </>
  );
}

function QueryList({
  state,
  emptyText,
  onPick,
  onHover,
  showDistance,
}: {
  state: {
    isPending: boolean;
    isError: boolean;
    error: unknown;
    data?: QueryResult;
    fetchStatus: string;
  };
  emptyText: string;
  onPick: (id: string) => void;
  onHover: (id: string | null) => void;
  showDistance?: boolean;
}) {
  if (state.isPending && state.fetchStatus !== "idle") return <Pending label="Querying…" />;
  if (state.isError) return <ErrorNotice error={state.error} title="Query failed" />;
  if (!state.data) return <span className="faint">—</span>;
  if (state.data.items.length === 0) return <span className="dim">{emptyText}</span>;
  return (
    <div>
      {state.data.items.map((i) => (
        <button
          key={i.entity_id}
          type="button"
          className="list-row"
          onClick={() => onPick(i.entity_id)}
          onMouseEnter={() => onHover(i.entity_id)}
          onMouseLeave={() => onHover(null)}
        >
          <span className="swatch" style={{ background: hex(colorForType(i.entity_type)) }} />
          <span className="grow">{i.name}</span>
          {showDistance && <span className="mono dim">{fmtMeters(i.distance_m)}</span>}
        </button>
      ))}
    </div>
  );
}

/** Zone membership from objects_in_zone queries. The same query is cached for every entity. */
function ZoneMembership({
  world,
  entity,
  zones,
  hasGeometry,
}: {
  world: World;
  entity: SpatialEntity;
  zones: Zone[];
  hasGeometry: boolean;
}) {
  if (zones.length === 0) return <span className="faint">This world has no zones.</span>;
  if (!hasGeometry) return <span className="faint">Needs geometry.</span>;
  return (
    <div className="stack" style={{ gap: 4 }}>
      {zones.map((z) => (
        <ZoneRow key={z.id} world={world} zone={z} entityId={entity.id} />
      ))}
    </div>
  );
}

function ZoneRow({ world, zone, entityId }: { world: World; zone: Zone; entityId: string }) {
  const overlaps = useSpatialQuery(world, inZone(zone.id, "overlaps"), [
    "zone",
    zone.id,
    "overlaps",
  ]);
  const inside = useSpatialQuery(world, inZone(zone.id, "fully_inside"), [
    "zone",
    zone.id,
    "inside",
  ]);
  const loading = overlaps.isPending || inside.isPending;
  const failed = overlaps.error ?? inside.error;
  const isOverlap = overlaps.data?.items.some((i) => i.entity_id === entityId);
  const isInside = inside.data?.items.some((i) => i.entity_id === entityId);
  return (
    <div className="row">
      <span className="swatch" style={{ background: hex(colorForZone(zone.kind ?? "custom")) }} />
      <span style={{ flex: 1 }}>{zone.name}</span>
      {loading ? (
        <span className="faint">…</span>
      ) : failed ? (
        <Badge tone="err">query failed</Badge>
      ) : isInside ? (
        <Badge tone="ok">fully inside</Badge>
      ) : isOverlap ? (
        <Badge tone="warn">overlaps</Badge>
      ) : (
        <span className="faint">outside</span>
      )}
    </div>
  );
}

function ZoneInspector({
  world,
  zone,
  entities,
  onRun,
}: {
  world: World;
  zone: Zone;
  entities: SpatialEntity[];
  onRun: (q: ReturnType<typeof nearestTo>) => void;
}) {
  const overlaps = useSpatialQuery(world, inZone(zone.id, "overlaps"), [
    "zone",
    zone.id,
    "overlaps",
  ]);
  const selectEntity = useUi((s) => s.selectEntity);
  const hover = useUi((s) => s.hoverEntity);
  void entities;
  return (
    <div>
      <div className="section">
        <div className="row" style={{ marginBottom: 6 }}>
          <span
            className="swatch"
            style={{ background: hex(colorForZone(zone.kind ?? "custom")), width: 12, height: 12 }}
          />
          <h3 style={{ margin: 0, fontSize: 16 }}>{zone.name}</h3>
        </div>
        <div className="row wrap">
          <Badge tone="accent">Zone</Badge>
          <Badge>{titleCase(zone.kind ?? "custom")}</Badge>
          <Badge>{zone.source ?? "user"}</Badge>
        </div>
        <div className="mono faint" style={{ marginTop: 8, fontSize: 11 }}>
          {zone.id} · {shortId(zone.id)}
        </div>
      </div>
      <div className="section">
        <div className="section-title">Spatial data</div>
        <dl className="kv">
          <dt>Vertices</dt>
          <dd className="mono">{zone.footprint.length}</dd>
          <dt>Outline (x, z)</dt>
          <dd className="mono">{zone.footprint.map((p) => `(${fmtVec(p, 1)})`).join(" ")}</dd>
          <dt>Height range</dt>
          <dd className="mono">
            {fmtNum(zone.y_min ?? 0)} to {fmtNum(zone.y_max ?? 3)} m
          </dd>
        </dl>
      </div>
      <div className="section">
        <div className="section-title">Objects overlapping this zone</div>
        <QueryList
          state={overlaps}
          emptyText="No object overlaps this zone."
          onPick={selectEntity}
          onHover={hover}
        />
      </div>
      <div className="section">
        <Button small onClick={() => onRun(inZone(zone.id, "overlaps"))}>
          Highlight in viewport
        </Button>
      </div>
    </div>
  );
}
