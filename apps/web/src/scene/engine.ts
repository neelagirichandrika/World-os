import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { Marker, SpatialEntity, Vec3, Zone } from "../api/types";
import type { ViewOptions } from "../state/store";
import { MarkerLayer, QueryZoneLayer, RouteLayer, ZoneLayer } from "./layers/annotations";
import { EntityLayer } from "./layers/entities";
import { GroundLayer } from "./layers/ground";
import { LabelLayer, type LabelSpec } from "./layers/labels";
import type { Layer } from "./layers/layer";
import { ModelLayer, type ModelInfo } from "./layers/model";
import { OverlayLayer } from "./layers/overlays";
import { looksLikeFactory } from "./factory";
import { FactoryLayer } from "./layers/factory";
import { SCENE } from "./theme";

export interface EngineEvents {
  onSelect(id: string | null): void;
  onHover(id: string | null): void;
  /** Ground (y = 0) coordinates under the pointer, or null when it is off the ground. */
  onPointer(ground: [number, number] | null, camera: Vec3): void;
}

export interface SceneContent {
  selectedId: string | null;
  hoveredId: string | null;
  highlightIds: string[];
  markers: Marker[];
  route: Vec3[] | null;
  zoneOutline: [number, number][] | null;
  selectedZoneId: string | null;
  view: ViewOptions;
  /** Simulation scenario preview (the fter state). Null = show the world as stored. */
  scenario?: ScenarioPreview | null;
  /** Simulation baseline route (before the change), drawn in grey beside `route`. */
  baselineRoute?: Vec3[] | null;
}

export interface ScenarioPreview {
  hiddenIds: string[];
  amberIds: string[];
  ghosts: { center: Vec3; size: Vec3 }[];
  blockedZoneIds: string[];
}

export interface EngineStats {
  geometries: number;
  textures: number;
  drawCalls: number;
  triangles: number;
  entities: number;
  frames: number;
  rendered: number;
}

interface Tween {
  fromPos: THREE.Vector3;
  toPos: THREE.Vector3;
  fromTarget: THREE.Vector3;
  toTarget: THREE.Vector3;
  start: number;
  duration: number;
}

const MOVE_KEYS = new Set([
  "KeyW",
  "KeyA",
  "KeyS",
  "KeyD",
  "KeyQ",
  "KeyE",
  "ArrowUp",
  "ArrowDown",
  "ArrowLeft",
  "ArrowRight",
]);

/**
 * Owns the renderer, camera, controls and layers. Framework independent: React talks to it only
 * through the setters below and the EngineEvents callbacks. Rendering is on demand, so an idle
 * viewport costs no GPU time.
 */
export class SceneEngine {
  /** Engines created and not yet disposed. Lets tests prove a world switch frees its WebGL context. */
  static live = 0;

  readonly scene = new THREE.Scene();
  readonly camera: THREE.PerspectiveCamera;
  readonly renderer: THREE.WebGLRenderer;
  readonly controls: OrbitControls;

  readonly entities = new EntityLayer();
  readonly zones = new ZoneLayer();
  readonly queryZone = new QueryZoneLayer();
  readonly overlays = new OverlayLayer();
  readonly markers = new MarkerLayer();
  readonly route = new RouteLayer();
  /** Simulation "before" route, drawn in grey under the main route. */
  readonly baselineRoute = new RouteLayer(SCENE.ghost);
  readonly labels = new LabelLayer();
  readonly ground = new GroundLayer();
  readonly model = new ModelLayer();
  readonly factory = new FactoryLayer();
  /** True when the loaded world looks like a factory, so the dressing can be shown. */
  factoryAvailable = false;
  private readonly layers: Layer[];

  private readonly host: HTMLElement;
  private readonly events: EngineEvents;
  private readonly raycaster = new THREE.Raycaster();
  private readonly groundPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  private readonly resizeObserver: ResizeObserver;
  private readonly keys = new Set<string>();
  private readonly sun: THREE.DirectionalLight;
  private readonly fog: THREE.Fog;

  private raf = 0;
  private disposed = false;
  private dirty = true;
  private lastTime = performance.now();
  private tween: Tween | null = null;
  private pointer = { x: 0, y: 0, inside: false, moved: false };
  private downAt: { x: number; y: number } | null = null;
  private hoverId: string | null = null;
  private zoneList: Zone[] = [];
  private content: SceneContent | null = null;
  private applied: SceneContent | null = null;
  private sceneRadius = 20;
  private sceneCenter = new THREE.Vector3();
  private frames = 0;
  private rendered = 0;

  constructor(host: HTMLElement, events: EngineEvents) {
    this.host = host;
    this.events = events;

    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      powerPreference: "high-performance",
    });
    SceneEngine.live += 1;
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    // Neutral keeps the printed palette true; ACES would desaturate the pinks.
    this.renderer.toneMapping = THREE.NeutralToneMapping;
    this.renderer.toneMappingExposure = 1.0;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    const canvas = this.renderer.domElement;
    canvas.style.display = "block";
    canvas.style.width = "100%";
    canvas.style.height = "100%";
    canvas.tabIndex = 0;
    canvas.setAttribute("aria-label", "3D viewport");
    host.appendChild(canvas);

    this.scene.background = new THREE.Color(SCENE.background);
    this.fog = new THREE.Fog(SCENE.background, 80, 260);
    this.scene.fog = this.fog;

    this.camera = new THREE.PerspectiveCamera(48, 1, 0.1, 1200);
    this.camera.position.set(28, 22, 34);

    const hemi = new THREE.HemisphereLight(0xfff6e8, 0xcdb894, 1.35);
    this.sun = new THREE.DirectionalLight(0xfff1dc, 1.7);
    this.sun.position.set(30, 50, 20);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    this.sun.shadow.bias = -0.0004;
    this.sun.shadow.normalBias = 0.03;
    this.scene.add(hemi, this.sun, this.sun.target);

    this.layers = [
      this.ground,
      this.zones,
      this.queryZone,
      this.factory,
      this.entities,
      this.model,
      this.overlays,
      this.markers,
      this.baselineRoute,
      this.route,
      this.labels,
    ];
    for (const l of this.layers) this.scene.add(l.group);
    this.model.setVisible(false);

    this.controls = new OrbitControls(this.camera, canvas);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.09;
    this.controls.maxPolarAngle = Math.PI / 2 - 0.015;
    this.controls.minDistance = 1.5;
    this.controls.screenSpacePanning = false;
    this.controls.target.set(20, 0, 15);
    this.controls.addEventListener("change", () => this.invalidate());

    canvas.addEventListener("pointermove", this.onPointerMove);
    canvas.addEventListener("pointerdown", this.onPointerDown);
    canvas.addEventListener("pointerup", this.onPointerUp);
    canvas.addEventListener("pointerleave", this.onPointerLeave);
    canvas.addEventListener("contextmenu", this.onContext);
    window.addEventListener("keydown", this.onKeyDown);
    window.addEventListener("keyup", this.onKeyUp);
    window.addEventListener("blur", this.onBlur);

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(host);
    this.resize();
    this.raf = requestAnimationFrame(this.loop);
  }

  // ------------------------------------------------------------------ content

  setWorld(entities: SpatialEntity[], zones: Zone[]): void {
    this.zoneList = zones;
    this.entities.setEntities(entities);
    this.factory.setEntities(entities);
    this.factoryAvailable = looksLikeFactory(entities);
    this.fitScene();
    this.rebuild(true);
    this.invalidate();
  }

  setContent(content: SceneContent): void {
    this.content = content;
    this.rebuild();
    this.invalidate();
  }

  /** Apply only what changed since the last call, so hovering does not rebuild geometry. */
  private rebuild(force = false): void {
    const c = this.content;
    if (!c) return;
    const p = force ? null : this.applied;
    const view = c.view;
    const sameIds = p !== null && sameList(p.highlightIds, c.highlightIds);

    if (!p || p.view.boxes !== view.boxes || p.view.model !== view.model || !sameIds) {
      this.entities.setMode(
        view.model && this.model.loaded
          ? view.boxes === "solid"
            ? "wire"
            : view.boxes
          : view.boxes,
      );
      this.entities.setDimmed(c.highlightIds.length > 0);
    }
    if (!p || p.selectedZoneId !== c.selectedZoneId || p.scenario !== c.scenario) {
      this.zones.setZones(
        this.zoneList,
        c.selectedZoneId,
        new Set(c.scenario?.blockedZoneIds ?? []),
      );
    }
    if (!p || p.scenario !== c.scenario)
      this.entities.setHidden(new Set(c.scenario?.hiddenIds ?? []));
    this.zones.group.visible = view.zones;
    this.factory.setVisible(view.factory && this.factoryAvailable);
    this.ground.setGridVisible(view.grid);
    this.model.setVisible(view.model && this.model.loaded);
    if (!p || p.zoneOutline !== c.zoneOutline) this.queryZone.setOutline(c.zoneOutline);
    if (
      !p ||
      p.selectedId !== c.selectedId ||
      p.hoveredId !== c.hoveredId ||
      !sameIds ||
      p.scenario !== c.scenario
    ) {
      this.overlays.set(this.entities.visuals, {
        selected: c.selectedId,
        highlight: c.highlightIds,
        hover: c.hoveredId,
        scenario: c.scenario ? { ids: c.scenario.amberIds, ghosts: c.scenario.ghosts } : null,
      });
    }
    if (!p || p.markers !== c.markers)
      this.markers.setMarkers(c.markers.map((m) => m.position as Vec3));
    if (!p || p.route !== c.route) this.route.setRoute(c.route);
    if (!p || p.baselineRoute !== c.baselineRoute)
      this.baselineRoute.setRoute(c.baselineRoute ?? null);
    this.labels.group.visible = view.labels;
    if (
      !p ||
      p.selectedId !== c.selectedId ||
      p.hoveredId !== c.hoveredId ||
      p.markers !== c.markers ||
      !sameIds
    ) {
      this.labels.setLabels(this.labelSpecs(c));
    }
    this.applied = c;
  }
  private labelSpecs(c: SceneContent): LabelSpec[] {
    const specs: LabelSpec[] = [];
    const seen = new Set<string>();
    const add = (id: string | null, tone: LabelSpec["tone"]) => {
      if (!id || seen.has(id)) return;
      const v = this.entities.visuals.get(id);
      if (!v) return;
      seen.add(id);
      specs.push({
        key: id,
        text: v.entity.name,
        position: [v.center.x, v.center.y + v.size.y / 2 + 0.25, v.center.z],
        tone,
      });
    };
    add(c.selectedId, "selected");
    for (const id of c.highlightIds.slice(0, 24)) add(id, "highlight");
    add(c.hoveredId, "default");
    for (const m of c.markers) {
      if (!m.label) continue;
      specs.push({
        key: `m-${m.label}`,
        text: m.label,
        position: [m.position[0], Math.max(m.position[1], 0.6) + 1.6, m.position[2]],
        tone: "marker",
      });
    }
    return specs;
  }

  /** Compute extent for the floor, shadows, fog and camera limits. Visual framing only. */
  private fitScene(): void {
    const box = new THREE.Box3();
    for (const v of this.entities.visuals.values()) {
      box.expandByPoint(v.center.clone().sub(v.size.clone().multiplyScalar(0.5)));
      box.expandByPoint(v.center.clone().add(v.size.clone().multiplyScalar(0.5)));
    }
    for (const z of this.zoneList)
      for (const [x, zz] of z.footprint) box.expandByPoint(new THREE.Vector3(x, 0, zz));
    if (box.isEmpty()) box.set(new THREE.Vector3(0, 0, 0), new THREE.Vector3(20, 3, 20));
    const size = box.getSize(new THREE.Vector3());
    box.getCenter(this.sceneCenter);
    this.sceneRadius = Math.max(size.length() / 2, 5);
    this.ground.setExtent([box.min.x, box.min.z], [box.max.x, box.max.z]);

    const r = this.sceneRadius;
    this.sun.position.set(this.sceneCenter.x + r * 0.8, r * 1.5, this.sceneCenter.z + r * 0.5);
    this.sun.target.position.copy(this.sceneCenter);
    const cam = this.sun.shadow.camera;
    cam.left = -r * 1.1;
    cam.right = r * 1.1;
    cam.top = r * 1.1;
    cam.bottom = -r * 1.1;
    cam.near = 1;
    cam.far = r * 5;
    cam.updateProjectionMatrix();
    this.fog.near = r * 3;
    this.fog.far = r * 9;
    this.controls.maxDistance = r * 6;
    this.camera.far = r * 14;
    this.camera.updateProjectionMatrix();
  }

  // ------------------------------------------------------------------ camera

  frameAll(animate = true): void {
    const dir = new THREE.Vector3(0.75, 0.62, 0.95).normalize();
    const dist =
      (this.sceneRadius / Math.sin(THREE.MathUtils.degToRad(this.camera.fov / 2))) * 0.85;
    this.flyTo(
      this.sceneCenter.clone().addScaledVector(dir, dist),
      this.sceneCenter.clone(),
      animate,
    );
  }

  focusEntity(id: string): void {
    const v = this.entities.visuals.get(id);
    if (!v) return;
    const dir = this.camera.position.clone().sub(this.controls.target).normalize();
    if (dir.y < 0.25) dir.y = 0.25;
    dir.normalize();
    const dist = Math.max(v.size.length() * 1.6, 6);
    this.flyTo(v.center.clone().addScaledVector(dir, dist), v.center.clone(), true);
  }

  focusPoint(x: number, z: number): void {
    const target = new THREE.Vector3(x, 0, z);
    const dir = this.camera.position.clone().sub(this.controls.target).normalize();
    this.flyTo(
      target.clone().addScaledVector(dir, Math.max(this.sceneRadius * 0.6, 8)),
      target,
      true,
    );
  }

  private flyTo(pos: THREE.Vector3, target: THREE.Vector3, animate: boolean): void {
    if (!animate) {
      this.camera.position.copy(pos);
      this.controls.target.copy(target);
      this.controls.update();
      this.invalidate();
      return;
    }
    this.tween = {
      fromPos: this.camera.position.clone(),
      toPos: pos,
      fromTarget: this.controls.target.clone(),
      toTarget: target,
      start: performance.now(),
      duration: 520,
    };
    this.invalidate();
  }

  cameraPosition(): Vec3 {
    const p = this.camera.position;
    return [p.x, p.y, p.z];
  }

  // ------------------------------------------------------------------ model

  loadModel(source: string | File, label?: string): Promise<ModelInfo> {
    return this.model.load(source, label).then((info) => {
      this.rebuild();
      this.invalidate();
      return info;
    });
  }

  clearModel(): void {
    this.model.clear();
    this.rebuild();
    this.invalidate();
  }

  // ------------------------------------------------------------------ input

  private setPointer(e: PointerEvent): void {
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointer.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointer.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
    this.pointer.inside = true;
    this.pointer.moved = true;
    this.invalidate();
  }

  private readonly onPointerMove = (e: PointerEvent) => this.setPointer(e);
  private readonly onPointerDown = (e: PointerEvent) => {
    this.downAt = { x: e.clientX, y: e.clientY };
    this.renderer.domElement.focus({ preventScroll: true });
  };
  private readonly onPointerUp = (e: PointerEvent) => {
    const down = this.downAt;
    this.downAt = null;
    if (!down || e.button !== 0) return;
    // A press that did not travel is a click; anything else was a camera drag.
    if (Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) return;
    this.setPointer(e);
    this.events.onSelect(this.pick());
  };
  private readonly onPointerLeave = () => {
    this.pointer.inside = false;
    this.pointer.moved = true;
    this.invalidate();
  };
  private readonly onContext = (e: Event) => e.preventDefault();

  private readonly onKeyDown = (e: KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey || e.altKey || isEditable(e.target)) return;
    if (MOVE_KEYS.has(e.code)) {
      this.keys.add(e.code);
      this.tween = null;
      e.preventDefault();
      this.invalidate();
    } else if (e.code === "ShiftLeft" || e.code === "ShiftRight") {
      this.keys.add("Shift");
    }
  };
  private readonly onKeyUp = (e: KeyboardEvent) => {
    this.keys.delete(e.code);
    if (e.code === "ShiftLeft" || e.code === "ShiftRight") this.keys.delete("Shift");
  };
  private readonly onBlur = () => this.keys.clear();

  private pick(): string | null {
    this.raycaster.setFromCamera(new THREE.Vector2(this.pointer.x, this.pointer.y), this.camera);
    const hit = this.raycaster.intersectObjects(this.entities.pickables(), false)[0];
    const id = hit?.object.userData.entityId;
    return typeof id === "string" ? id : null;
  }

  private groundPoint(): [number, number] | null {
    this.raycaster.setFromCamera(new THREE.Vector2(this.pointer.x, this.pointer.y), this.camera);
    const out = new THREE.Vector3();
    return this.raycaster.ray.intersectPlane(this.groundPlane, out) ? [out.x, out.z] : null;
  }

  // ------------------------------------------------------------------ loop

  invalidate(): void {
    this.dirty = true;
  }

  private moveCamera(dt: number): boolean {
    if (this.keys.size === 0) return false;
    const forward = new THREE.Vector3();
    this.camera.getWorldDirection(forward);
    forward.y = 0;
    if (forward.lengthSq() < 1e-6) forward.set(0, 0, -1);
    forward.normalize();
    const right = new THREE.Vector3().crossVectors(forward, new THREE.Vector3(0, 1, 0)).normalize();
    const move = new THREE.Vector3();
    const k = this.keys;
    if (k.has("KeyW") || k.has("ArrowUp")) move.add(forward);
    if (k.has("KeyS") || k.has("ArrowDown")) move.sub(forward);
    if (k.has("KeyD") || k.has("ArrowRight")) move.add(right);
    if (k.has("KeyA") || k.has("ArrowLeft")) move.sub(right);
    if (k.has("KeyE")) move.y += 1;
    if (k.has("KeyQ")) move.y -= 1;
    if (move.lengthSq() === 0) return false;
    const speed = Math.max(this.sceneRadius * 0.35, 4) * (k.has("Shift") ? 3 : 1);
    move.normalize().multiplyScalar(speed * dt);
    this.camera.position.add(move);
    this.controls.target.add(move);
    if (this.camera.position.y < 0.3) {
      const lift = 0.3 - this.camera.position.y;
      this.camera.position.y += lift;
      this.controls.target.y += lift;
    }
    return true;
  }

  private readonly loop = (now: number) => {
    if (this.disposed) return;
    this.raf = requestAnimationFrame(this.loop);
    this.frames += 1;
    const dt = Math.min((now - this.lastTime) / 1000, 0.1);
    this.lastTime = now;

    let active = this.moveCamera(dt);
    if (this.tween) {
      const t = Math.min((now - this.tween.start) / this.tween.duration, 1);
      const e = 1 - Math.pow(1 - t, 3);
      this.camera.position.lerpVectors(this.tween.fromPos, this.tween.toPos, e);
      this.controls.target.lerpVectors(this.tween.fromTarget, this.tween.toTarget, e);
      if (t >= 1) this.tween = null;
      active = true;
    }
    if (this.controls.update(dt)) active = true;

    if (this.pointer.moved) {
      this.pointer.moved = false;
      const id = this.pointer.inside && this.downAt === null ? this.pick() : this.hoverId;
      if (id !== this.hoverId) {
        this.hoverId = id;
        this.renderer.domElement.style.cursor = id ? "pointer" : "default";
        this.events.onHover(id);
      }
      this.events.onPointer(this.pointer.inside ? this.groundPoint() : null, this.cameraPosition());
    } else if (active) {
      this.events.onPointer(this.pointer.inside ? this.groundPoint() : null, this.cameraPosition());
    }

    if (active || this.dirty) {
      this.dirty = false;
      this.renderer.render(this.scene, this.camera);
      this.rendered += 1;
    }
  };

  private resize(): void {
    const w = Math.max(this.host.clientWidth, 1);
    const h = Math.max(this.host.clientHeight, 1);
    this.renderer.setSize(w, h, false);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.invalidate();
  }

  // ------------------------------------------------------------------ diagnostics

  /** Screen position (px, relative to the viewport) of an entity's center. For tests and tooling. */
  screenPositionOf(id: string): { x: number; y: number } | null {
    const v = this.entities.visuals.get(id);
    if (!v) return null;
    const p = v.center.clone().project(this.camera);
    if (p.z > 1) return null;
    const rect = this.renderer.domElement.getBoundingClientRect();
    return { x: ((p.x + 1) / 2) * rect.width, y: ((1 - p.y) / 2) * rect.height };
  }

  stats(): EngineStats {
    const info = this.renderer.info;
    return {
      geometries: info.memory.geometries,
      textures: info.memory.textures,
      drawCalls: info.render.calls,
      triangles: info.render.triangles,
      entities: this.entities.visuals.size,
      frames: this.frames,
      rendered: this.rendered,
    };
  }

  // ------------------------------------------------------------------ teardown

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    SceneEngine.live -= 1;
    cancelAnimationFrame(this.raf);
    this.resizeObserver.disconnect();
    const canvas = this.renderer.domElement;
    canvas.removeEventListener("pointermove", this.onPointerMove);
    canvas.removeEventListener("pointerdown", this.onPointerDown);
    canvas.removeEventListener("pointerup", this.onPointerUp);
    canvas.removeEventListener("pointerleave", this.onPointerLeave);
    canvas.removeEventListener("contextmenu", this.onContext);
    window.removeEventListener("keydown", this.onKeyDown);
    window.removeEventListener("keyup", this.onKeyUp);
    window.removeEventListener("blur", this.onBlur);
    this.controls.dispose();
    for (const l of this.layers) {
      this.scene.remove(l.group);
      l.dispose();
    }
    this.sun.shadow.map?.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    canvas.remove();
  }
}

function sameList(a: readonly string[], b: readonly string[]): boolean {
  return a === b || (a.length === b.length && a.every((v, i) => v === b[i]));
}

function isEditable(target: EventTarget | null): boolean {
  const el = target as HTMLElement | null;
  if (!el || !el.tagName) return false;
  return el.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName);
}
