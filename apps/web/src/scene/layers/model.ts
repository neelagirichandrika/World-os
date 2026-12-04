import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { disposeObject, type Layer } from "./layer";

export interface ModelInfo {
  name: string;
  nodes: number;
  meshes: number;
  triangles: number;
  blockedRequests: string[];
}

/**
 * Optional glTF/GLB visual layer. It is display-only: spatial answers always come from the API's
 * entities. Sub-resources may only be blob:, data: or same-origin URLs (docs/SECURITY.md section 6),
 * so a hostile glTF cannot make the browser fetch arbitrary hosts.
 * Draco and meshopt compressed files are not supported yet (decoders are not bundled).
 */
export class ModelLayer implements Layer {
  readonly group = new THREE.Group();
  private model: THREE.Object3D | null = null;

  async load(source: string | File, label?: string): Promise<ModelInfo> {
    const isFile = typeof source !== "string";
    const url = isFile ? URL.createObjectURL(source) : source;
    const blocked: string[] = [];
    const manager = new THREE.LoadingManager();
    manager.setURLModifier((requested) => {
      if (requested.startsWith("blob:") || requested.startsWith("data:")) return requested;
      try {
        if (new URL(requested, window.location.href).origin === window.location.origin)
          return requested;
      } catch {
        /* fall through to block */
      }
      blocked.push(requested);
      return "data:application/octet-stream;base64,";
    });
    try {
      const gltf = await new GLTFLoader(manager).loadAsync(url);
      this.clear();
      this.model = gltf.scene;
      this.model.traverse((o) => {
        const mesh = o as THREE.Mesh;
        if (mesh.isMesh) {
          mesh.castShadow = true;
          mesh.receiveShadow = true;
        }
      });
      this.group.add(this.model);
      let nodes = 0;
      let meshes = 0;
      let triangles = 0;
      this.model.traverse((o) => {
        nodes += 1;
        const mesh = o as THREE.Mesh;
        if (mesh.isMesh) {
          meshes += 1;
          const idx = mesh.geometry.index;
          triangles += idx ? idx.count / 3 : (mesh.geometry.attributes.position?.count ?? 0) / 3;
        }
      });
      return {
        name: label ?? (isFile ? source.name : (url.split("/").pop() ?? "model")),
        nodes,
        meshes,
        triangles: Math.round(triangles),
        blockedRequests: blocked,
      };
    } finally {
      if (isFile) URL.revokeObjectURL(url);
    }
  }

  get loaded(): boolean {
    return this.model !== null;
  }

  setVisible(visible: boolean): void {
    this.group.visible = visible;
  }

  clear(): void {
    if (!this.model) return;
    this.group.remove(this.model);
    disposeObject(this.model);
    this.model = null;
  }

  dispose(): void {
    this.clear();
  }
}
