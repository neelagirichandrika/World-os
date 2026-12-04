// Builds apps/web/public/demo/factory_demo.glb from factory_demo.json.
// SYNTHETIC demonstration asset: one unit cube mesh per object type, one node per entity (named
// after the entity, scaled and placed from its bounding box) plus a floor slab.
// Run: node tests/fixtures/factory/build_factory_glb.mjs
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const data = JSON.parse(readFileSync(resolve(here, "factory_demo.json"), "utf8"));
const out = resolve(here, "../../../apps/web/public/demo/factory_demo.glb");

const COLORS = {
  machine: 0x4d6fe0,
  conveyor: 0x6c5fd0,
  exit: 0x1fb98f,
  entrance: 0x2aa4d6,
  storage_rack: 0x56657f,
  cart: 0xc08a2e,
  cabinet: 0xd0642b,
  floor: 0x1c2433,
};
const srgbToLinear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const rgba = (hex) => [
  srgbToLinear(((hex >> 16) & 255) / 255),
  srgbToLinear(((hex >> 8) & 255) / 255),
  srgbToLinear((hex & 255) / 255),
  1,
];

// Unit cube with per-face normals: 24 vertices, 36 indices.
const faces = [
  { n: [1, 0, 0], v: [[0.5, -0.5, -0.5], [0.5, 0.5, -0.5], [0.5, 0.5, 0.5], [0.5, -0.5, 0.5]] },
  { n: [-1, 0, 0], v: [[-0.5, -0.5, 0.5], [-0.5, 0.5, 0.5], [-0.5, 0.5, -0.5], [-0.5, -0.5, -0.5]] },
  { n: [0, 1, 0], v: [[-0.5, 0.5, -0.5], [-0.5, 0.5, 0.5], [0.5, 0.5, 0.5], [0.5, 0.5, -0.5]] },
  { n: [0, -1, 0], v: [[-0.5, -0.5, 0.5], [-0.5, -0.5, -0.5], [0.5, -0.5, -0.5], [0.5, -0.5, 0.5]] },
  { n: [0, 0, 1], v: [[-0.5, -0.5, 0.5], [0.5, -0.5, 0.5], [0.5, 0.5, 0.5], [-0.5, 0.5, 0.5]] },
  { n: [0, 0, -1], v: [[0.5, -0.5, -0.5], [-0.5, -0.5, -0.5], [-0.5, 0.5, -0.5], [0.5, 0.5, -0.5]] },
];
const positions = [];
const normals = [];
const indices = [];
faces.forEach((f, i) => {
  f.v.forEach((p) => {
    positions.push(...p);
    normals.push(...f.n);
  });
  const o = i * 4;
  indices.push(o, o + 1, o + 2, o, o + 2, o + 3);
});

const posBuf = Buffer.from(new Float32Array(positions).buffer);
const nrmBuf = Buffer.from(new Float32Array(normals).buffer);
const idxBuf = Buffer.from(new Uint16Array(indices).buffer);
const bin = Buffer.concat([posBuf, nrmBuf, idxBuf]);

const types = [...new Set(data.entities.filter((e) => e.bounding_box).map((e) => e.entity_type)), "floor"];
const materials = types.map((t) => ({
  name: t,
  pbrMetallicRoughness: { baseColorFactor: rgba(COLORS[t] ?? 0x5d6a85), metallicFactor: 0.15, roughnessFactor: 0.65 },
}));
const meshes = types.map((t, i) => ({
  name: `cube_${t}`,
  primitives: [{ attributes: { POSITION: 0, NORMAL: 1 }, indices: 2, material: i }],
}));

const nodes = [];
for (const e of data.entities) {
  const b = e.bounding_box;
  if (!b) continue;
  const size = b.max.map((hi, i) => Math.max(hi - b.min[i], 0.02));
  nodes.push({
    name: e.name,
    mesh: types.indexOf(e.entity_type),
    translation: b.min.map((lo, i) => (lo + b.max[i]) / 2),
    scale: size,
    extras: { entity_type: e.entity_type, synthetic: true },
  });
}
nodes.push({
  name: "Floor slab (synthetic)",
  mesh: types.indexOf("floor"),
  translation: [20, -0.1, 15],
  scale: [42, 0.2, 32],
  extras: { synthetic: true },
});

const gltf = {
  asset: { version: "2.0", generator: "worldos build_factory_glb.mjs (synthetic demo)" },
  scene: 0,
  scenes: [{ nodes: nodes.map((_, i) => i) }],
  nodes,
  meshes,
  materials,
  accessors: [
    { bufferView: 0, componentType: 5126, count: 24, type: "VEC3", min: [-0.5, -0.5, -0.5], max: [0.5, 0.5, 0.5] },
    { bufferView: 1, componentType: 5126, count: 24, type: "VEC3" },
    { bufferView: 2, componentType: 5123, count: 36, type: "SCALAR" },
  ],
  bufferViews: [
    { buffer: 0, byteOffset: 0, byteLength: posBuf.length, target: 34962 },
    { buffer: 0, byteOffset: posBuf.length, byteLength: nrmBuf.length, target: 34962 },
    { buffer: 0, byteOffset: posBuf.length + nrmBuf.length, byteLength: idxBuf.length, target: 34963 },
  ],
  buffers: [{ byteLength: bin.length }],
};

const pad = (buf, byte) => {
  const rem = buf.length % 4;
  return rem === 0 ? buf : Buffer.concat([buf, Buffer.alloc(4 - rem, byte)]);
};
const json = pad(Buffer.from(JSON.stringify(gltf), "utf8"), 0x20);
const binPadded = pad(bin, 0);
const total = 12 + 8 + json.length + 8 + binPadded.length;
const header = Buffer.alloc(12);
header.write("glTF", 0, "ascii");
header.writeUInt32LE(2, 4);
header.writeUInt32LE(total, 8);
const chunk = (len, type) => {
  const b = Buffer.alloc(8);
  b.writeUInt32LE(len, 0);
  b.writeUInt32LE(type, 4);
  return b;
};
mkdirSync(dirname(out), { recursive: true });
writeFileSync(out, Buffer.concat([header, chunk(json.length, 0x4e4f534a), json, chunk(binPadded.length, 0x004e4942), binPadded]));
console.log(`wrote ${out} (${total} bytes, ${nodes.length} nodes)`);
