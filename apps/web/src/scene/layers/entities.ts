import * as THREE from "three";
import type { SpatialEntity } from "../../api/types";
import type { BoxMode } from "../../state/store";
import { SCENE, colorForType } from "../theme";
import { clearChildren, type Layer } from "./layer";

export interface EntityVisual {
  mesh: THREE.Mesh;
  entity: SpatialEntity;
  hasGeometry: boolean;
  center: THREE.Vector3;
  size: THREE.Vector3;
}

/**
 * One mesh per entity, built from the entity's real bounding box. Entities with only a position
 * (no geometry) are drawn as a small hollow marker so they stay visible but are never mistaken for
 * measured geometry. Geometry and materials are shared and released in dispose().
 */
export class EntityLayer implements Layer {
  readonly group = new THREE.Group();
  readonly visuals = new Map<string, EntityVisual>();
  private readonly box = new THREE.BoxGeometry(1, 1, 1);
  private readonly edges = new THREE.EdgesGeometry(this.box);
  private readonly markerGeo = new THREE.OctahedronGeometry(0.32);
  private readonly markerEdges = new THREE.EdgesGeometry(this.markerGeo);
  private readonly materials = new Map<string, THREE.MeshStandardMaterial>();
  private readonly edgeMat = new THREE.LineBasicMaterial({
    color: SCENE.edge,
    transparent: true,
    opacity: 0.75,
  });
  private readonly wireMat = new THREE.LineBasicMaterial({
    color: SCENE.edge,
    transparent: true,
    opacity: 0.9,
  });
  private readonly pickMat = new THREE.MeshBasicMaterial({ visible: false });
  private readonly ghostMat = new THREE.MeshBasicMaterial({
    color: SCENE.ghost,
    wireframe: true,
    transparent: true,
    opacity: 0.8,
  });
  private mode: BoxMode = "solid";
  private dimmed = false;
  private hidden: ReadonlySet<string> = new Set();

  private material(entityType: string): THREE.MeshStandardMaterial {
    let m = this.materials.get(entityType);
    if (!m) {
      m = new THREE.MeshStandardMaterial({
        color: colorForType(entityType),
        roughness: 0.9,
        metalness: 0,
        transparent: this.dimmed,
        opacity: this.dimmed ? 0.22 : 1,
      });
      this.materials.set(entityType, m);
    }
    return m;
  }

  setEntities(entities: SpatialEntity[]): void {
    clearChildren(this.group);
    this.visuals.clear();
    for (const entity of entities) {
      const box = entity.bounding_box;
      let mesh: THREE.Mesh;
      let center: THREE.Vector3;
      let size: THREE.Vector3;
      if (box) {
        center = new THREE.Vector3(
          (box.min[0] + box.max[0]) / 2,
          (box.min[1] + box.max[1]) / 2,
          (box.min[2] + box.max[2]) / 2,
        );
        // A degenerate axis would give a zero scale, which breaks raycasting and normals.
        size = new THREE.Vector3(
          Math.max(box.max[0] - box.min[0], 0.02),
          Math.max(box.max[1] - box.min[1], 0.02),
          Math.max(box.max[2] - box.min[2], 0.02),
        );
        mesh = new THREE.Mesh(this.box, this.material(entity.entity_type ?? "unknown"));
        mesh.scale.copy(size);
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        const lines = new THREE.LineSegments(this.edges, this.edgeMat);
        lines.name = "edges";
        mesh.add(lines);
      } else {
        center = new THREE.Vector3(...entity.position);
        size = new THREE.Vector3(0.64, 0.64, 0.64);
        mesh = new THREE.Mesh(this.markerGeo, this.ghostMat);
        mesh.add(new THREE.LineSegments(this.markerEdges, this.wireMat));
      }
      mesh.position.copy(center);
      mesh.name = entity.name;
      mesh.userData.entityId = entity.id;
      this.group.add(mesh);
      this.visuals.set(entity.id, { mesh, entity, hasGeometry: Boolean(box), center, size });
    }
    this.applyMode();
    this.setHidden(this.hidden);
  }

  setMode(mode: BoxMode): void {
    this.mode = mode;
    this.applyMode();
  }

  private applyMode(): void {
    for (const v of this.visuals.values()) {
      if (!v.hasGeometry) continue;
      const lines = v.mesh.getObjectByName("edges") as THREE.LineSegments | undefined;
      if (this.mode === "solid") {
        v.mesh.material = this.material(v.entity.entity_type ?? "unknown");
        if (lines) {
          lines.material = this.edgeMat;
          lines.visible = true;
        }
      } else {
        // Invisible material keeps the mesh pickable while only the outline (or nothing) draws.
        v.mesh.material = this.pickMat;
        if (lines) {
          lines.material = this.wireMat;
          lines.visible = this.mode === "wire";
        }
      }
      v.mesh.castShadow = this.mode === "solid";
    }
  }

  /** Fade everything when a query highlight is active so results stand out. */
  setDimmed(dimmed: boolean): void {
    this.dimmed = dimmed;
    for (const m of this.materials.values()) {
      m.opacity = dimmed ? 0.22 : 1;
      m.transparent = dimmed;
      m.needsUpdate = true;
    }
  }

  /** Entities removed by a simulation scenario preview: not drawn and not pickable. */
  setHidden(ids: ReadonlySet<string>): void {
    this.hidden = ids;
    for (const v of this.visuals.values()) v.mesh.visible = !ids.has(v.entity.id);
  }

  pickables(): THREE.Object3D[] {
    return [...this.visuals.values()]
      .filter((v) => !this.hidden.has(v.entity.id))
      .map((v) => v.mesh);
  }

  dispose(): void {
    clearChildren(this.group);
    this.visuals.clear();
    this.box.dispose();
    this.edges.dispose();
    this.markerGeo.dispose();
    this.markerEdges.dispose();
    for (const m of this.materials.values()) m.dispose();
    this.materials.clear();
    this.edgeMat.dispose();
    this.wireMat.dispose();
    this.pickMat.dispose();
    this.ghostMat.dispose();
  }
}
