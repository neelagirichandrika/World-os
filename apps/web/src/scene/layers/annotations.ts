import * as THREE from "three";
import type { Zone } from "../../api/types";
import { SCENE, colorForZone } from "../theme";
import { clearChildren, disposeObject, type Layer } from "./layer";

/** Spatial markers: a ground ring, a stem and a diamond at the marked position. */
export class MarkerLayer implements Layer {
  readonly group = new THREE.Group();
  private readonly ring = new THREE.RingGeometry(0.45, 0.6, 32).rotateX(-Math.PI / 2);
  private readonly stem = new THREE.CylinderGeometry(0.025, 0.025, 1, 6);
  private readonly gem = new THREE.OctahedronGeometry(0.22);
  private readonly mat = new THREE.MeshBasicMaterial({
    color: SCENE.marker,
    transparent: true,
    opacity: 0.95,
    side: THREE.DoubleSide,
    depthWrite: false,
  });

  setMarkers(positions: [number, number, number][]): void {
    clearChildren(this.group);
    for (const [x, y, z] of positions) {
      const g = new THREE.Group();
      const ring = new THREE.Mesh(this.ring, this.mat);
      ring.position.set(x, 0.03, z);
      const height = Math.max(y, 0.6) + 0.9;
      const stem = new THREE.Mesh(this.stem, this.mat);
      stem.scale.y = height;
      stem.position.set(x, height / 2, z);
      const gem = new THREE.Mesh(this.gem, this.mat);
      gem.position.set(x, height + 0.2, z);
      g.add(ring, stem, gem);
      g.renderOrder = 8;
      this.group.add(g);
    }
  }

  dispose(): void {
    clearChildren(this.group);
    this.ring.dispose();
    this.stem.dispose();
    this.gem.dispose();
    this.mat.dispose();
  }
}

/** A route as a tube through its waypoints, with end caps. Waypoints come from the backend. */
export class RouteLayer implements Layer {
  readonly group = new THREE.Group();
  private readonly mat: THREE.MeshBasicMaterial;
  private readonly cap = new THREE.SphereGeometry(0.2, 16, 12);

  constructor(color: number = SCENE.route) {
    this.mat = new THREE.MeshBasicMaterial({ color });
  }

  setRoute(points: [number, number, number][] | null): void {
    for (const child of [...this.group.children]) {
      this.group.remove(child);
      const geometry = (child as THREE.Mesh).geometry;
      if (geometry && geometry !== this.cap) geometry.dispose();
    }
    if (!points || points.length < 2) return;
    const pts = points.map(([x, y, z]) => new THREE.Vector3(x, Math.max(y, 0) + 0.08, z));
    const path = new THREE.CurvePath<THREE.Vector3>();
    for (let i = 1; i < pts.length; i += 1) {
      const a = pts[i - 1];
      const b = pts[i];
      if (a && b) path.add(new THREE.LineCurve3(a, b));
    }
    const tube = new THREE.Mesh(
      new THREE.TubeGeometry(path, Math.max(8, pts.length * 8), 0.08, 8, false),
      this.mat,
    );
    this.group.add(tube);
    for (const p of [pts[0], pts[pts.length - 1]]) {
      if (!p) continue;
      const end = new THREE.Mesh(this.cap, this.mat);
      end.position.copy(p);
      this.group.add(end);
    }
    this.group.renderOrder = 9;
  }

  dispose(): void {
    this.setRoute(null);
    this.cap.dispose();
    this.mat.dispose();
  }
}

/** Zones as translucent floor polygons with outlines. */
export class ZoneLayer implements Layer {
  readonly group = new THREE.Group();
  private readonly resources: { dispose(): void }[] = [];
  private readonly outlineGroup = new THREE.Group();

  constructor() {
    this.group.add(this.outlineGroup);
  }

  setZones(
    zones: Zone[],
    selectedId: string | null,
    blocked: ReadonlySet<string> = new Set(),
  ): void {
    this.clear();
    for (const z of zones) {
      const isBlocked = blocked.has(z.id);
      const color = isBlocked ? SCENE.blocked : colorForZone(z.kind ?? "custom");
      const selected = z.id === selectedId || isBlocked;
      const shape = new THREE.Shape(z.footprint.map(([x, zz]) => new THREE.Vector2(x, -zz)));
      const fillGeo = new THREE.ShapeGeometry(shape);
      fillGeo.rotateX(-Math.PI / 2);
      const fillMat = new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity: selected ? 0.3 : 0.13,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      const fill = new THREE.Mesh(fillGeo, fillMat);
      fill.position.y = (z.y_min ?? 0) + 0.02;
      fill.renderOrder = 1;
      const outline = this.outline(z.footprint, (z.y_min ?? 0) + 0.03, color, selected ? 1 : 0.75);
      const top = this.outline(z.footprint, z.y_max ?? 3, color, selected ? 0.55 : 0.18);
      this.outlineGroup.add(fill, outline, top);
      this.resources.push(fillGeo, fillMat);
    }
  }

  private outline(
    points: [number, number][],
    y: number,
    color: number,
    opacity: number,
  ): THREE.LineLoop {
    const pts = points.map(([x, z]) => new THREE.Vector3(x, y, z));
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    const mat = new THREE.LineBasicMaterial({ color, transparent: true, opacity });
    this.resources.push(geo, mat);
    return new THREE.LineLoop(geo, mat);
  }

  private clear(): void {
    clearChildren(this.outlineGroup);
    for (const r of this.resources) r.dispose();
    this.resources.length = 0;
  }

  dispose(): void {
    this.clear();
    disposeObject(this.group);
  }
}

/** Outline of the zone used by the current query, drawn brighter than ordinary zones. */
export class QueryZoneLayer implements Layer {
  readonly group = new THREE.Group();
  private readonly mat = new THREE.LineBasicMaterial({ color: SCENE.highlight });
  private geo: THREE.BufferGeometry | null = null;

  setOutline(points: [number, number][] | null): void {
    clearChildren(this.group);
    this.geo?.dispose();
    this.geo = null;
    if (!points || points.length < 3) return;
    this.geo = new THREE.BufferGeometry().setFromPoints(
      points.map(([x, z]) => new THREE.Vector3(x, 0.06, z)),
    );
    this.group.add(new THREE.LineLoop(this.geo, this.mat));
  }

  dispose(): void {
    this.setOutline(null);
    this.mat.dispose();
  }
}
