/** Colors used by the 3D scene. Palette matches styles/tokens.css (cream paper, ink, hot pink,
 * forest green, kraft and mustard). */
export const SCENE = {
  background: 0xece2cf,
  floor: 0xe6dac3,
  gridMinor: 0xd9cbb0,
  gridMajor: 0xc4b08b,
  edge: 0x2b221a,
  selection: 0xec4f97,
  highlight: 0x3f6b47,
  hover: 0x2b221a,
  marker: 0x3f6b47,
  route: 0xec4f97,
  scenario: 0xd9a441,
  blocked: 0xc2264f,
  ghost: 0x6a5d50,
} as const;

const TYPE_COLORS: Record<string, number> = {
  machine: 0x7fa77a, // sage
  conveyor: 0xc9a36b, // kraft
  exit: 0x3f6b47, // forest
  entrance: 0xec4f97, // pink
  storage_rack: 0xb7a688,
  cart: 0xd9a441, // mustard
  cabinet: 0xe07a96, // rose
  sensor: 0x978a7b,
  wall: 0x8c7f70,
  floor: 0xe2d6bf,
};
export const DEFAULT_TYPE_COLOR = 0xa89a86;

export function colorForType(entityType: string): number {
  return TYPE_COLORS[entityType] ?? DEFAULT_TYPE_COLOR;
}

const ZONE_COLORS: Record<string, number> = {
  restricted: 0xec4f97,
  walkway: 0x3f6b47,
  work_area: 0xd9a441,
  exit_zone: 0x2f8f6a,
  custom: 0x978a7b,
};
export function colorForZone(kind: string): number {
  return ZONE_COLORS[kind] ?? 0x978a7b;
}
