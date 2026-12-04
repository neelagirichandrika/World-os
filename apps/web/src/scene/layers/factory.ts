import * as THREE from "three";
import type { SpatialEntity } from "../../api/types";
import { buildFactoryParts, type Part } from "../factory";
import { clearChildren, type Layer } from "./layer";

/**
 * Renders the procedural factory dressing (see ../factory.ts). Parts are never pickable: the
 * entity layer owns picking, so clicks still select the real objects. Geometries are shared and
 * materials are cached by colour and role; both are released in dispose().
 */
export class FactoryLayer implements Layer {
  readonly group = new THREE.Group();
  private readonly box = new THREE.BoxGeometry(1, 1, 1);
  private readonly cylinder = new THREE.CylinderGeometry(0.5, 0.5, 1, 20);
  private readonly materials = new Map<string, THREE.MeshStandardMaterial>();
  private count = 0;

  /** Number of parts currently built (for tests and the status line). */
  get partCount(): number {
    return this.count;
  }

  private material(part: Part): THREE.MeshStandardMaterial {
    const glass = part.role === "wall";
    const key = `${part.color}:${glass ? "g" : "s"}`;
    let m = this.materials.get(key);
    if (!m) {
      m = new THREE.MeshStandardMaterial({
        color: part.color,
        roughness: 0.85,
        metalness: part.role === "roller" || part.role === "rail" ? 0.35 : 0,
        transparent: glass,
        opacity: glass ? 0.3 : 1,
        depthWrite: !glass,
        emissive: part.role === "beacon" ? part.color : 0x000000,
        emissiveIntensity: part.role === "beacon" ? 0.45 : 0,
      });
      this.materials.set(key, m);
    }
    return m;
  }

  setEntities(entities: SpatialEntity[]): void {
    clearChildren(this.group);
    const parts = buildFactoryParts(entities);
    this.count = parts.length;
    for (const p of parts) {
      const isBox = p.shape === "box";
      const mesh = new THREE.Mesh(isBox ? this.box : this.cylinder, this.material(p));
      mesh.position.set(...p.center);
      const [sx, sy, sz] = p.size;
      if (isBox) mesh.scale.set(sx, sy, sz);
      else if (p.shape === "cylinder-y") mesh.scale.set(sx, sy, sz);
      else if (p.shape === "cylinder-x") {
        mesh.rotation.z = Math.PI / 2;
        mesh.scale.set(sy, sx, sz);
      } else {
        mesh.rotation.x = Math.PI / 2;
        mesh.scale.set(sx, sz, sy);
      }
      mesh.castShadow = p.role !== "floor" && p.role !== "wall";
      mesh.receiveShadow = true;
      mesh.userData.decoration = true;
      // Decoration is never a pick target.
      mesh.raycast = () => undefined;
      this.group.add(mesh);
    }
  }

  setVisible(visible: boolean): void {
    this.group.visible = visible;
  }

  dispose(): void {
    clearChildren(this.group);
    this.box.dispose();
    this.cylinder.dispose();
    for (const m of this.materials.values()) m.dispose();
    this.materials.clear();
  }
}
