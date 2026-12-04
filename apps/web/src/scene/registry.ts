import type { SceneEngine } from "./engine";

/** The viewport that is currently mounted, so toolbars and lists can drive the camera. */
let current: SceneEngine | null = null;

export const setEngine = (engine: SceneEngine | null): void => {
  current = engine;
};
export const getEngine = (): SceneEngine | null => current;
