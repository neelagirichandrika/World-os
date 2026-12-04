import {
  Box,
  Boxes,
  Crosshair,
  Eraser,
  Factory,
  Grid3x3,
  Layers,
  Maximize,
  SquareDashed,
  Tag,
} from "lucide-react";
import { fmtNum } from "../../lib/format";
import { getEngine } from "../../scene/registry";
import { useCursor, useUi, type BoxMode } from "../../state/store";
import { IconButton } from "../../ui/primitives";

const NEXT_MODE: Record<BoxMode, BoxMode> = { solid: "wire", wire: "hidden", hidden: "solid" };
const MODE_LABEL: Record<BoxMode, string> = {
  solid: "Objects: solid (click for bounding boxes)",
  wire: "Objects: bounding boxes (click to hide)",
  hidden: "Objects: hidden, still selectable (click for solid)",
};

export function ViewToolbar() {
  const view = useUi((s) => s.view);
  const setView = useUi((s) => s.setView);
  const selected = useUi((s) => s.selectedEntityId);
  const highlighted = useUi((s) => s.highlight.ids.length > 0 || s.highlight.markers.length > 0);
  const clearHighlight = useUi((s) => s.clearHighlight);

  return (
    <div className="glass toolbar" role="toolbar" aria-label="Viewport controls">
      <IconButton
        icon={Maximize}
        label="Frame whole world (R)"
        onClick={() => getEngine()?.frameAll(true)}
      />
      <IconButton
        icon={Crosshair}
        label="Focus selection (F)"
        disabled={!selected}
        onClick={() => selected && getEngine()?.focusEntity(selected)}
      />
      <span className="sep" />
      <IconButton
        icon={view.boxes === "solid" ? Box : view.boxes === "wire" ? SquareDashed : Boxes}
        label={MODE_LABEL[view.boxes]}
        onClick={() => setView({ boxes: NEXT_MODE[view.boxes] })}
        pressed={view.boxes !== "solid"}
      />
      <IconButton
        icon={Tag}
        label="Labels"
        pressed={view.labels}
        onClick={() => setView({ labels: !view.labels })}
      />
      <IconButton
        icon={Layers}
        label="Zones"
        pressed={view.zones}
        onClick={() => setView({ zones: !view.zones })}
      />
      <IconButton
        icon={Grid3x3}
        label="Grid"
        pressed={view.grid}
        onClick={() => setView({ grid: !view.grid })}
      />
      <IconButton
        icon={Factory}
        label="Procedural factory model (decoration, not scan data)"
        pressed={view.factory}
        onClick={() => setView({ factory: !view.factory })}
      />
      <span className="sep" />
      <IconButton
        icon={Eraser}
        label="Clear highlights"
        disabled={!highlighted}
        onClick={clearHighlight}
      />
    </div>
  );
}

/** Live pointer coordinates on the ground plane (meters, world frame) and the camera position. */
export function CoordinateReadout() {
  const ground = useCursor((s) => s.ground);
  const camera = useCursor((s) => s.camera);
  return (
    <div className="glass coords mono" aria-label="Coordinates" data-testid="coords">
      <span>
        X <b>{ground ? fmtNum(ground[0], 2) : "—"}</b>
      </span>
      <span>
        Z <b>{ground ? fmtNum(ground[1], 2) : "—"}</b>
      </span>
      <span className="faint">|</span>
      <span>
        cam <b>{camera ? camera.map((n) => fmtNum(n, 1)).join(" ") : "—"}</b>
      </span>
      <span className="faint">m</span>
    </div>
  );
}

export function NavigationHint() {
  return (
    <div className="glass hud hud-hint" aria-hidden="true">
      <span>
        <span className="kbd">drag</span> orbit
      </span>
      <span>
        <span className="kbd">right-drag</span> pan
      </span>
      <span>
        <span className="kbd">scroll</span> zoom
      </span>
      <span>
        <span className="kbd">W A S D</span> move
      </span>
      <span>
        <span className="kbd">Q E</span> down / up
      </span>
      <span>
        <span className="kbd">Shift</span> faster
      </span>
    </div>
  );
}
