import * as THREE from "three";
import { SCENE } from "../theme";
import { clearChildren, type Layer } from "./layer";

/** Floor plane and measurement grid, sized to the world's extent (visual framing only). */
export class GroundLayer implements Layer {
  readonly group = new THREE.Group();
  private readonly floorGeo = new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
  private readonly floorMat = new THREE.MeshStandardMaterial({
    color: SCENE.floor,
    roughness: 0.95,
    metalness: 0,
  });
  private grid: THREE.GridHelper | null = null;
  private readonly floor = new THREE.Mesh(this.floorGeo, this.floorMat);

  constructor() {
    this.floor.receiveShadow = true;
    this.floor.position.y = -0.01;
    this.group.add(this.floor);
  }

  /** `min`/`max` are XZ extents in meters. Grid lines every 1 m, brighter every 5 m. */
  setExtent(min: [number, number], max: [number, number]): void {
    const pad = 6;
    const x0 = Math.floor(min[0] - pad);
    const z0 = Math.floor(min[1] - pad);
    const x1 = Math.ceil(max[0] + pad);
    const z1 = Math.ceil(max[1] + pad);
    const size = Math.max(x1 - x0, z1 - z0);
    this.floor.scale.set(size * 3, 1, size * 3);
    this.floor.position.set((x0 + x1) / 2, -0.01, (z0 + z1) / 2);
    if (this.grid) {
      this.group.remove(this.grid);
      this.grid.geometry.dispose();
      this.disposeGridMaterials(this.grid);
    }
    const grid = new THREE.GridHelper(size, size, SCENE.gridMajor, SCENE.gridMinor);
    grid.position.set((x0 + x1) / 2, 0, (z0 + z1) / 2);
    const mats = (
      Array.isArray(grid.material) ? grid.material : [grid.material]
    ) as THREE.LineBasicMaterial[];
    mats.forEach((m) => {
      m.transparent = true;
      m.opacity = 0.7;
    });
    this.grid = grid;
    this.group.add(grid);
  }

  private disposeGridMaterials(grid: THREE.GridHelper): void {
    const mats = Array.isArray(grid.material) ? grid.material : [grid.material];
    mats.forEach((m) => m.dispose());
  }

  setGridVisible(visible: boolean): void {
    if (this.grid) this.grid.visible = visible;
  }

  dispose(): void {
    clearChildren(this.group);
    if (this.grid) {
      this.grid.geometry.dispose();
      this.disposeGridMaterials(this.grid);
    }
    this.floorGeo.dispose();
    this.floorMat.dispose();
  }
}
