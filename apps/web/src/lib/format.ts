/** Formatting helpers. Unknown values are shown as "unknown", never as zero. */

export const UNKNOWN = "unknown";

export function fmtNum(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return UNKNOWN;
  const rounded = Number(value.toFixed(digits));
  return Object.is(rounded, -0) ? "0" : String(rounded);
}

export function fmtVec(v: readonly number[] | null | undefined, digits = 2): string {
  if (!v) return UNKNOWN;
  return `${v.map((n) => fmtNum(n, digits)).join(", ")}`;
}

export function fmtMeters(value: number | null | undefined, digits = 2): string {
  const n = fmtNum(value, digits);
  return n === UNKNOWN ? n : `${n} m`;
}

/** Unit quaternion (x, y, z, w) to Euler degrees (XYZ order, Y-up), for display only. */
export function quaternionToEulerDeg(q: readonly number[]): [number, number, number] {
  const [x = 0, y = 0, z = 0, w = 1] = q;
  const sinr = 2 * (w * x + y * z);
  const cosr = 1 - 2 * (x * x + y * y);
  const sinp = Math.max(-1, Math.min(1, 2 * (w * y - z * x)));
  const siny = 2 * (w * z + x * y);
  const cosy = 1 - 2 * (y * y + z * z);
  const deg = (r: number) => (r * 180) / Math.PI;
  // At +-90 degrees about Y the X and Z angles are not separable; report all of it as Z.
  if (Math.abs(sinp) > 0.99999)
    return [0, deg(Math.asin(sinp)), deg(2 * Math.atan2(z, w) * Math.sign(sinp))];
  return [deg(Math.atan2(sinr, cosr)), deg(Math.asin(sinp)), deg(Math.atan2(siny, cosy))];
}

export function fmtTime(date: Date): string {
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
}

export function fmtDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? UNKNOWN
    : d.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

export function shortId(id: string): string {
  return id.slice(0, 8);
}

export function titleCase(snake: string): string {
  return snake.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}
