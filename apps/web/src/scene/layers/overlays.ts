import * as THREE from "three";
import { SCENE } from "../theme";
import type { EntityVisual } from "./entities";
import { clearChildren, type Layer } from "./layer";

type Style = "selected" | "highlight" | "hover" | "scenario";

/**
 * Selection, query-result and hover overlays. Each overlay is a slightly enlarged translucent box
 * with bright edges, placed on top of the entity mesh it belongs to. Geometry and materials are
 * shared by all overlays.
 */
export class OverlayLayer implements Layer {
  readonly group = new THREE.Group();
  private readonly box = new THREE.BoxGeometry(1, 1, 1);
  private readonly edges = new THREE.EdgesGeometry(this.box);
  private readonly fill: Record<Style, THREE.MeshBasicMaterial> = {
    selected: this.fillMat(SCENE.selection, 0.18),
    highlight: this.fillMat(SCENE.highlight, 0.34),
    hover: this.fillMat(SCENE.hover, 0.08),
    scenario: this.fillMat(SCENE.scenario, 0.3),
  };
  private readonly line: Record<Style, THREE.LineBasicMaterial> = {
    selected: new THREE.LineBasicMaterial({ color: SCENE.selection }),
    highlight: new THREE.LineBasicMaterial({ color: SCENE.highlight }),
    hover: new THREE.LineBasicMaterial({ color: SCENE.hover, transparent: true, opacity: 0.7 }),
    scenario: new THREE.LineBasicMaterial({ color: SCENE.scenario }),
  };
  private readonly markerGeo = new THREE.SphereGeometry(0.5, 16, 12);

  private fillMat(color: number, opacity: number): THREE.MeshBasicMaterial {
    return new THREE.MeshBasicMaterial({
      color,
      transparent: true,
      opacity,
      depthWrite: false,
    });
  }

  private overlayFor(v: EntityVisual, style: Style): THREE.Object3D {
    const holder = new THREE.Group();
    holder.position.copy(v.center);
    if (v.hasGeometry) {
      const grow = 1.04;
      holder.scale.set(v.size.x * grow + 0.02, v.size.y * grow + 0.02, v.size.z * grow + 0.02);
      holder.add(new THREE.Mesh(this.box, this.fill[style]));
      holder.add(new THREE.LineSegments(this.edges, this.line[style]));
    } else {
      holder.scale.setScalar(0.9);
      holder.add(new THREE.Mesh(this.markerGeo, this.fill[style]));
    }
    holder.renderOrder = 5;
    return holder;
  }

  /** Replace all overlays. Unknown ids are ignored (entity may not be in the scene). */
  set(
    visuals: Map<string, EntityVisual>,
    spec: {
      selected: string | null;
      highlight: string[];
      hover: string | null;
      scenario?: {
        ids: string[];
        ghosts: { center: [number, number, number]; size: [number, number, number] }[];
      } | null;
    },
  ): void {
    clearChildren(this.group);
    const add = (id: string | null, style: Style) => {
      if (!id) return;
      const v = visuals.get(id);
      if (v) this.group.add(this.overlayFor(v, style));
    };
    for (const id of spec.scenario?.ids ?? []) add(id, "scenario");
    for (const g of spec.scenario?.ghosts ?? []) {
      const holder = new THREE.Group();
      holder.position.set(...g.center);
      holder.scale.set(g.size[0] + 0.04, g.size[1] + 0.04, g.size[2] + 0.04);
      holder.add(
        new THREE.Mesh(this.box, this.fill.scenario),
        new THREE.LineSegments(this.edges, this.line.scenario),
      );
      holder.renderOrder = 6;
      this.group.add(holder);
    }
    for (const id of spec.highlight) add(id, "highlight");
    if (spec.hover && spec.hover !== spec.selected) add(spec.hover, "hover");
    add(spec.selected, "selected");
  }

  dispose(): void {
    clearChildren(this.group);
    this.box.dispose();
    this.edges.dispose();
    this.markerGeo.dispose();
    for (const m of Object.values(this.fill)) m.dispose();
    for (const m of Object.values(this.line)) m.dispose();
  }
}
