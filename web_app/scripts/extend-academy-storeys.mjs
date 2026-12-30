import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { Matrix4, Quaternion, Vector3 } from 'three';
import { decodePrimitive, loadDracoDecoder, readGlb } from './optimize-web-assets.mjs';

const [input, output, layout] = process.argv.slice(2);
assert(input && output && layout, 'Usage: extend-academy-storeys.mjs INPUT.glb OUTPUT.glb LAYOUT.json');
const sections = JSON.parse(readFileSync(layout, 'utf8'));
const { gltf, bin } = readGlb(resolve(input));
const draco = await loadDracoDecoder();
const binary = [bin.subarray(0, gltf.buffers[0].byteLength)];
let offset = binary[0].length;
const transforms = new Map();
const rewritten = new Set();

function scan(index, parent) {
  const node = gltf.nodes[index];
  const local = node.matrix ? new Matrix4().fromArray(node.matrix) : new Matrix4().compose(
    new Vector3(...(node.translation ?? [0, 0, 0])), new Quaternion(...(node.rotation ?? [0, 0, 0, 1])),
    new Vector3(...(node.scale ?? [1, 1, 1])),
  );
  const world = local.premultiply(parent);
  transforms.set(index, world);
  for (const child of node.children ?? []) scan(child, world);
}

function writeAccessor(array, componentType, type, count, target, bounds = {}) {
  const padding = (4 - offset % 4) % 4;
  if (padding) binary.push(Buffer.alloc(padding));
  offset += padding;
  const contents = Buffer.from(array.buffer, array.byteOffset, array.byteLength);
  const bufferView = gltf.bufferViews.length;
  gltf.bufferViews.push({ buffer: 0, byteOffset: offset, byteLength: contents.length, target });
  binary.push(contents);
  offset += contents.length;
  return gltf.accessors.push({ bufferView, componentType, type, count, ...bounds }) - 1;
}

function primitiveFor(vertices, material, inverse) {
  const position = new Float32Array(vertices.length * 3);
  const normals = vertices[0].normal ? new Float32Array(vertices.length * 3) : null;
  const uvs = vertices[0].uv ? new Float32Array(vertices.length * 2) : null;
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  const point = new Vector3();
  vertices.forEach((v, i) => {
    point.fromArray(v.point).applyMatrix4(inverse).toArray(position, i * 3);
    for (let k = 0; k < 3; k++) {
      min[k] = Math.min(min[k], position[i * 3 + k]);
      max[k] = Math.max(max[k], position[i * 3 + k]);
    }
    if (normals) normals.set(v.normal, i * 3);
    if (uvs) uvs.set(v.uv, i * 2);
  });
  const attributes = { POSITION: writeAccessor(position, 5126, 'VEC3', vertices.length, 34962, { min, max }) };
  if (normals) attributes.NORMAL = writeAccessor(normals, 5126, 'VEC3', vertices.length, 34962);
  if (uvs) attributes.TEXCOORD_0 = writeAccessor(uvs, 5126, 'VEC2', vertices.length, 34962);
  const sequence = Uint32Array.from({ length: vertices.length }, (_, i) => i);
  return {
    attributes, indices: writeAccessor(sequence, 5125, 'SCALAR', vertices.length, 34963), mode: 4,
    ...(material === undefined ? {} : { material }),
  };
}

const within = ([x, , z], [x0, z0, x1, z1], pad = .035) =>
  x >= x0 - pad && x <= x1 + pad && z >= z0 - pad && z <= z1 + pad;

function intersection(a, b, height) {
  const f = (height - a.point[1]) / (b.point[1] - a.point[1]);
  const mix = (p, q) => p?.map((v, i) => v + f * (q[i] - v));
  return { point: mix(a.point, b.point), normal: mix(a.normal, b.normal), uv: mix(a.uv, b.uv) };
}

function clip(poly, height, upper) {
  return poly.flatMap((b, i) => {
    const a = poly[(i + poly.length - 1) % poly.length];
    const keep = v => upper ? v.point[1] <= height : v.point[1] >= height;
    return [...(keep(a) !== keep(b) ? [intersection(a, b, height)] : []), ...(keep(b) ? [b] : [])];
  });
}

function append(target, polygon, dy) {
  for (let i = 2; i < polygon.length; i++) {
    for (const v of [polygon[0], polygon[i - 1], polygon[i]]) {
      const [x, y, z] = v.point;
      target.push({ ...v, point: [x, y + dy, z] });
    }
  }
}

function rebuild(part, transform, site, selection, stats, contents) {
  const { positions, indices, normals, uvs } = decodePrimitive(draco, gltf, contents, part, 'TEXCOORD_0');
  const point = new Vector3();
  const vertices = Array.from({ length: positions.length / 3 }, (_, i) => ({
    point: point.fromArray(positions, i * 3).applyMatrix4(transform).toArray(),
    normal: normals ? Array.from(normals.subarray(i * 3, i * 3 + 3)) : undefined,
    uv: uvs ? Array.from(uvs.subarray(i * 2, i * 2 + 2)) : undefined,
  }));
  const keep = [];
  const shifted = [];
  const copied = [];
  for (let i = 0; i < indices.length; i += 3) {
    const tri = [vertices[indices[i]], vertices[indices[i + 1]], vertices[indices[i + 2]]];
    const [a, b, c] = tri.map(v => v.point);
    const midpoint = a.map((v, k) => (v + b[k] + c[k]) / 3);
    const minY = Math.min(a[1], b[1], c[1]);
    if (selection.roof && (selection.roofs ?? site.roofs).some(({ outline, sill, cap = Infinity }) =>
      minY >= sill - .018 && Math.max(a[1], b[1], c[1]) <= cap && within(midpoint, outline) && tri.every(v => within(v.point, outline, .18)))) {
      append(shifted, tri, site.rise);
      continue;
    }
    keep.push(...tri);
    if (selection.roofOnly) continue;
    const lower = selection.lowerExtension;
    if (lower && lower.areas.some(area => within(midpoint, area))
      && tri.every(v => lower.areas.some(area => within(v.point, area, .09)))
      && minY >= lower.from - .052 && Math.max(a[1], b[1], c[1]) <= site.from + .24) {
      append(copied, clip(tri, site.from, true), site.rise);
    }
    const range = site;
    if (Math.max(a[1], b[1], c[1]) < range.from || minY > range.to) continue;
    if (!range.areas.some(area => within(midpoint, area))) continue;
    if (range.exclude?.some(area => within(midpoint, area))) continue;
    append(copied, clip(clip(tri, range.from, false), range.to, true), site.rise);
  }
  const inverse = transform.clone().invert();
  const next = shifted.length ? [] : [part];
  if (shifted.length && keep.length) next.push(primitiveFor(keep, part.material, inverse));
  if (shifted.length) next.push(primitiveFor(shifted, part.material, inverse));
  if (copied.length) next.push(primitiveFor(copied, part.material, inverse));
  stats.roof_triangles += shifted.length / 3;
  stats.new_floor_triangles += copied.length / 3;
  return next;
}

for (const index of gltf.scenes[gltf.scene ?? 0].nodes) scan(index, new Matrix4());
for (const site of sections) {
  for (const selection of site.meshes) {
    const candidates = [...transforms.keys()].filter(i => {
      const node = gltf.nodes[i];
      return node.mesh !== undefined && (node.extras?.source_object ?? node.name).replace(/\.\d+$/u, '') === selection.name;
    });
    if (!candidates.length && selection.optional) continue;
    assert.equal(candidates.length, 1, 'Expected one academy mesh: ' + selection.name);
    const [index] = candidates;
    const mesh = gltf.meshes[gltf.nodes[index].mesh];
    const stats = { name: selection.name, roof_triangles: 0, new_floor_triangles: 0 };
    const contents = rewritten.has(mesh) ? Buffer.concat(binary) : bin;
    mesh.primitives = mesh.primitives.flatMap(part => rebuild(part, transforms.get(index), site, selection, stats, contents));
    rewritten.add(mesh);
    assert(selection.optional || stats.roof_triangles || stats.new_floor_triangles, 'No geometry for ' + selection.name);
    console.log(JSON.stringify(stats));
  }
}

if (offset % 4) binary.push(Buffer.alloc(4 - offset % 4));
gltf.buffers[0].byteLength = offset;
const payload = Buffer.concat(binary);
let document = Buffer.from(JSON.stringify(gltf));
if (document.length % 4) document = Buffer.concat([document, Buffer.alloc(4 - document.length % 4, 32)]);
const header = Buffer.alloc(20);
header.write('glTF');
header.writeUInt32LE(2, 4);
header.writeUInt32LE(28 + document.length + payload.length, 8);
header.writeUInt32LE(document.length, 12);
header.write('JSON', 16);
const buffer = Buffer.alloc(8);
buffer.writeUInt32LE(payload.length);
buffer.write('BIN\0', 4);
writeFileSync(resolve(output), Buffer.concat([header, document, buffer, payload]), { flag: 'wx' });
