import * as THREE from "three";
import { clearChildren, type Layer } from "./layer";

export interface LabelSpec {
  key: string;
  text: string;
  position: [number, number, number];
  tone?: "default" | "selected" | "highlight" | "marker";
}

const TONES = {
  default: { bg: "rgba(248,242,230,0.96)", fg: "#241c15", border: "#2b221a" },
  selected: { bg: "#ec4f97", fg: "#241c15", border: "#2b221a" },
  highlight: { bg: "#3f6b47", fg: "#ffffff", border: "#2b221a" },
  marker: { bg: "#f4e2b8", fg: "#241c15", border: "#2b221a" },
} as const;

const MAX_CACHE = 96;

/** Text labels as screen-size-constant sprites. Textures are cached per text and tone. */
export class LabelLayer implements Layer {
  readonly group = new THREE.Group();
  private readonly cache = new Map<string, THREE.SpriteMaterial>();
  private readonly textures = new Map<string, THREE.CanvasTexture>();

  private materialFor(
    text: string,
    tone: keyof typeof TONES,
  ): { mat: THREE.SpriteMaterial; aspect: number } {
    const key = `${tone}|${text}`;
    const cached = this.cache.get(key);
    const tex = this.textures.get(key);
    if (cached && tex) return { mat: cached, aspect: tex.image.width / tex.image.height };

    if (this.cache.size >= MAX_CACHE) this.evict();
    const scale = 2;
    const font = `600 ${12 * scale}px 'IBM Plex Mono', ui-monospace, monospace`;
    const measure = document.createElement("canvas").getContext("2d");
    if (!measure) throw new Error("2D canvas unavailable");
    measure.font = font;
    const padX = 10 * scale;
    const height = 26 * scale;
    const width = Math.ceil(measure.measureText(text).width + padX * 2);
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("2D canvas unavailable");
    const t = TONES[tone];
    ctx.fillStyle = t.bg;
    ctx.strokeStyle = t.border;
    ctx.lineWidth = 1.5 * scale;
    const r = (height - 2) / 2; // pill shape
    ctx.beginPath();
    ctx.roundRect(1, 1, width - 2, height - 2, r);
    ctx.fill();
    ctx.stroke();
    ctx.font = font;
    ctx.fillStyle = t.fg;
    ctx.textBaseline = "middle";
    ctx.fillText(text, padX, height / 2 + scale);
    const texture = new THREE.CanvasTexture(canvas);
    texture.colorSpace = THREE.SRGBColorSpace;
    const mat = new THREE.SpriteMaterial({
      map: texture,
      depthTest: false,
      transparent: true,
      sizeAttenuation: false,
    });
    this.cache.set(key, mat);
    this.textures.set(key, texture);
    return { mat, aspect: width / height };
  }

  private evict(): void {
    // Labels currently on screen are rebuilt right after, so dropping the cache is safe.
    clearChildren(this.group);
    this.release();
  }

  private release(): void {
    for (const t of this.textures.values()) t.dispose();
    for (const m of this.cache.values()) m.dispose();
    this.textures.clear();
    this.cache.clear();
  }

  setLabels(labels: LabelSpec[]): void {
    clearChildren(this.group);
    for (const l of labels) {
      const { mat, aspect } = this.materialFor(l.text, l.tone ?? "default");
      const sprite = new THREE.Sprite(mat);
      const h = 0.032;
      sprite.scale.set(h * aspect, h, 1);
      sprite.center.set(0.5, 0);
      sprite.position.set(...l.position);
      sprite.renderOrder = 20;
      this.group.add(sprite);
    }
  }

  dispose(): void {
    clearChildren(this.group);
    this.release();
  }
}
