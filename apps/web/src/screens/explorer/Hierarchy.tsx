import { ChevronDown, ChevronRight, CircleSlash, Layers, Search } from "lucide-react";
import { useMemo, useState } from "react";
import type { SpatialEntity, World, Zone } from "../../api/types";
import { titleCase } from "../../lib/format";
import { getEngine } from "../../scene/registry";
import { colorForType, colorForZone } from "../../scene/theme";
import { useUi } from "../../state/store";
import { Badge, Empty } from "../../ui/primitives";

const hex = (n: number) => `#${n.toString(16).padStart(6, "0")}`;

export function Hierarchy({
  world,
  entities,
  zones,
}: {
  world: World;
  entities: SpatialEntity[];
  zones: Zone[];
}) {
  const [filter, setFilter] = useState("");
  const [closed, setClosed] = useState<Set<string>>(new Set());
  const selectedId = useUi((s) => s.selectedEntityId);
  const selectedZoneId = useUi((s) => s.selectedZoneId);
  const highlightIds = useUi((s) => s.highlight.ids);
  const selectEntity = useUi((s) => s.selectEntity);
  const selectZone = useUi((s) => s.selectZone);
  const hover = useUi((s) => s.hoverEntity);

  const groups = useMemo(() => {
    const needle = filter.trim().toLowerCase();
    const map = new Map<string, SpatialEntity[]>();
    for (const e of entities) {
      if (
        needle &&
        !e.name.toLowerCase().includes(needle) &&
        !(e.entity_type ?? "").includes(needle)
      )
        continue;
      const t = e.entity_type ?? "unknown";
      map.set(t, [...(map.get(t) ?? []), e]);
    }
    return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [entities, filter]);

  const visibleZones = zones.filter(
    (z) => !filter.trim() || z.name.toLowerCase().includes(filter.trim().toLowerCase()),
  );
  const toggle = (key: string) =>
    setClosed((prev) => {
      const next = new Set(prev);
      if (!next.delete(key)) next.add(key);
      return next;
    });
  const highlightSet = useMemo(() => new Set(highlightIds), [highlightIds]);

  return (
    <nav aria-label="World hierarchy">
      <div className="section">
        <div className="section-title">World</div>
        <div style={{ fontWeight: 600 }}>{world.name}</div>
        <div className="dim mono" style={{ marginTop: 2 }}>
          v{world.version} · {entities.length} entities · {zones.length} zones
        </div>
        <label className="row" style={{ marginTop: 10, position: "relative" }}>
          <Search size={14} className="dim" style={{ position: "absolute", left: 9 }} />
          <input
            className="input"
            style={{ paddingLeft: 28 }}
            placeholder="Filter objects…"
            aria-label="Filter objects"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </label>
      </div>

      <div className="section" style={{ padding: "8px 8px" }}>
        {groups.length === 0 && visibleZones.length === 0 && (
          <Empty icon={Search} title={entities.length === 0 ? "No objects" : "No matches"}>
            {entities.length === 0
              ? "This world has no entities yet. Add some from Manage, or import the demo factory."
              : "Nothing matches the filter."}
          </Empty>
        )}
        {groups.map(([type, list]) => {
          const isClosed = closed.has(type);
          return (
            <div key={type}>
              <button
                type="button"
                className="list-row"
                aria-expanded={!isClosed}
                onClick={() => toggle(type)}
                style={{ fontWeight: 600 }}
              >
                {isClosed ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
                <span className="swatch" style={{ background: hex(colorForType(type)) }} />
                <span className="grow">{titleCase(type)}</span>
                <span className="faint mono">{list.length}</span>
              </button>
              {!isClosed &&
                list.map((e) => (
                  <button
                    key={e.id}
                    type="button"
                    className="list-row"
                    style={{ paddingLeft: 32 }}
                    aria-current={e.id === selectedId}
                    onClick={() => selectEntity(e.id)}
                    onDoubleClick={() => getEngine()?.focusEntity(e.id)}
                    onMouseEnter={() => hover(e.id)}
                    onMouseLeave={() => hover(null)}
                    data-entity-id={e.id}
                  >
                    <span className="grow">{e.name}</span>
                    {!e.bounding_box && (
                      <span title="No bounding box: position only">
                        <CircleSlash size={13} className="faint" />
                      </span>
                    )}
                    {highlightSet.has(e.id) && <Badge tone="violet">match</Badge>}
                  </button>
                ))}
            </div>
          );
        })}

        {visibleZones.length > 0 && (
          <div style={{ marginTop: 6 }}>
            <button
              type="button"
              className="list-row"
              aria-expanded={!closed.has("__zones")}
              onClick={() => toggle("__zones")}
              style={{ fontWeight: 600 }}
            >
              {closed.has("__zones") ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
              <Layers size={13} className="dim" />
              <span className="grow">Zones</span>
              <span className="faint mono">{visibleZones.length}</span>
            </button>
            {!closed.has("__zones") &&
              visibleZones.map((z) => (
                <button
                  key={z.id}
                  type="button"
                  className="list-row"
                  style={{ paddingLeft: 32 }}
                  aria-current={z.id === selectedZoneId}
                  onClick={() => selectZone(z.id)}
                  onDoubleClick={() => {
                    const pts = z.footprint;
                    const cx = pts.reduce((s, p) => s + p[0], 0) / pts.length;
                    const cz = pts.reduce((s, p) => s + p[1], 0) / pts.length;
                    getEngine()?.focusPoint(cx, cz);
                  }}
                >
                  <span
                    className="swatch"
                    style={{ background: hex(colorForZone(z.kind ?? "custom")) }}
                  />
                  <span className="grow">{z.name}</span>
                  <span className="faint">{titleCase(z.kind ?? "custom")}</span>
                </button>
              ))}
          </div>
        )}
      </div>
    </nav>
  );
}
