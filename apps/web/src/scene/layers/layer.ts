import * as THREE from "three";

export interface Layer {
  readonly group: THREE.Group;
  /** Release every GPU resource the layer owns. Called when the viewport unmounts. */
  dispose(): void;
}

/** Dispose geometries, materials and textures below `root` (not shared resources). */
export function disposeObject(root: THREE.Object3D): void {
  root.traverse((obj) => {
    const mesh = obj as THREE.Mesh;
    mesh.geometry?.dispose();
    const mats = Array.isArray(mesh.material)
      ? mesh.material
      : mesh.material
        ? [mesh.material]
        : [];
    for (const mat of mats) {
      for (const value of Object.values(mat)) {
        if (value instanceof THREE.Texture) value.dispose();
      }
      mat.dispose();
    }
  });
}

export function clearChildren(group: THREE.Group): void {
  for (const child of [...group.children]) group.remove(child);
}
