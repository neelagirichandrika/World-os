const KEY = "worldos.recent";
const MAX = 6;

export function getRecent(): string[] {
  try {
    const raw = window.localStorage.getItem(KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function pushRecent(worldId: string): void {
  try {
    const next = [worldId, ...getRecent().filter((id) => id !== worldId)].slice(0, MAX);
    window.localStorage.setItem(KEY, JSON.stringify(next));
  } catch {
    /* storage unavailable (private mode): recents are a convenience only */
  }
}
