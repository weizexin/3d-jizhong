import assert from 'node:assert/strict';
import { readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { Matrix4, Quaternion, Vector3 } from 'three';
import { decodePrimitive, loadDracoDecoder, readGlb } from './optimize-web-assets.mjs';

const [source, target, layout, scope] = process.argv.slice(2);
assert(source && target && layout && (scope === undefined || scope === '--retired-corridor-caps'),
  'Usage: remove-old-grade-one-classrooms.mjs SOURCE TARGET LAYOUT.json [--retired-corridor-caps]');
const capsOnly = scope === '--retired-corridor-caps';
const { rows, floor_elevations_m: levels } = JSON.parse(readFileSync(layout, 'utf8'));
assert(levels.length && levels.every(Number.isFinite), 'Expected measured Grade One floor elevations');
const classroomCeiling = levels.at(-1) + 3.29;
const { gltf, bin } = readGlb(resolve(source));
const draco = await loadDracoDecoder();
const chunks = [bin.subarray(0, gltf.buffers[0].byteLength)];
let length = chunks[0].length;
const keepNodes = new Set();
const oldRooms = new Set([
  '高一学堂 · 教室墙面地砖与门框',
  '高一学堂 · 教室家具与灯具',
  '高一学堂 · 教室家具和窗碰撞',
]);
const mixed = /^普通教室 · 走廊(?:两门两窗|侧门窗碰撞)$/u;
const volumes = rows.map(row => {
  const local = ([x, y, z]) => {
    const dx = x - row.origin_xz[0];
    const dz = z - row.origin_xz[1];
    return [dx * row.depth_axis_xz[0] + dz * row.depth_axis_xz[1], y,
      dx * row.width_axis_xz[0] + dz * row.width_axis_xz[1]];
  };
  const edge = side => row.width / 2 + (row.corridor_sides.includes(side) ? .705 : .355);
  const make = (low, high, roomKind) => [
    [0, low, 1], [0, high, -1],
    [1, .478, 1], [1, classroomCeiling, -1],
    [2, -edge(-1) - (roomKind === 'doors' ? .17 : 0), 1],
    [2, edge(1) + (roomKind === 'doors' ? .17 : 0), -1],
  ];
  const caps = make(-2.2, 33.2, 'doors');
  caps[2] = [1, classroomCeiling + .012, 1];
  caps[3] = [1, classroomCeiling + (levels[1] - levels[0]) + .20, -1];
  return {
    local,
    shell: make(row.start_m - .108, row.end_m + .108, 'shell'),
    doors: make(-1.55, 32.45, 'doors'),
    caps,
  };
});

function pad(byte = 0) {
  const n = (4 - length % 4) % 4;
  if (n) chunks.push(Buffer.alloc(n, byte));
  length += n;
}

function writeAccessor(array, componentType, type, count, target, bounds = {}) {
  const data = Buffer.from(array.buffer, array.byteOffset, array.byteLength);
  pad();
  const bufferView = gltf.bufferViews.push({ buffer: 0, byteOffset: length, byteLength: data.length, target }) - 1;
  chunks.push(data);
  length += data.length;
  return gltf.accessors.push({ bufferView, componentType, type, count, ...bounds }) - 1;
}

function rebuild(vertices, material) {
  const positions = new Float32Array(vertices.length * 3);
  const normals = vertices[0].normal ? new Float32Array(vertices.length * 3) : null;
  const uv = vertices[0].uv ? new Float32Array(vertices.length * 2) : null;
  const low = [Infinity, Infinity, Infinity];
  const high = [-Infinity, -Infinity, -Infinity];
  for (const [i, vertex] of vertices.entries()) {
    positions.set(vertex.point, i * 3);
    if (normals) normals.set(vertex.normal, i * 3);
    if (uv) uv.set(vertex.uv, i * 2);
    for (let k = 0; k < 3; k++) {
      low[k] = Math.min(low[k], positions[i * 3 + k]);
      high[k] = Math.max(high[k], positions[i * 3 + k]);
    }
  }
  const attributes = { POSITION: writeAccessor(positions, 5126, 'VEC3', vertices.length, 34962, { min: low, max: high }) };
  if (normals) attributes.NORMAL = writeAccessor(normals, 5126, 'VEC3', vertices.length, 34962);
  if (uv) attributes.TEXCOORD_0 = writeAccessor(uv, 5126, 'VEC2', vertices.length, 34962);
  const indices = Uint32Array.from({ length: vertices.length }, (_, i) => i);
  return { attributes, indices: writeAccessor(indices, 5125, 'SCALAR', indices.length, 34963), mode: 4,
    ...(material === undefined ? {} : { material }) };
}

function interpolate(a, b, t) {
  const lerp = (p, q) => p?.map((v, i) => v + (q[i] - v) * t);
  const normal = lerp(a.normal, b.normal);
  if (normal) {
    const mag = Math.hypot(...normal);
    if (mag > 0) for (let i = 0; i < normal.length; i++) normal[i] /= mag;
  }
  return { point: lerp(a.point, b.point), world: lerp(a.world, b.world), normal, uv: lerp(a.uv, b.uv) };
}

function split(poly, local, plane) {
  const [axis, limit, sign] = plane;
  const distances = poly.map(v => (local(v.world)[axis] - limit) * sign);
  const inside = [];
  const outside = [];
  for (const [i, end] of poly.entries()) {
    const j = (i + poly.length - 1) % poly.length;
    const a = distances[j];
    const b = distances[i];
    if ((a < 0) !== (b < 0)) {
      const border = interpolate(poly[j], end, a / (a - b));
      inside.push(border);
      outside.push(border);
    }
    (b < 0 ? outside : inside).push(end);
  }
  return [inside, outside];
}

function intersecting(poly, region, kind) {
  const coords = poly.map(v => region.local(v.world));
  return region[kind].every(([axis, limit, sign]) => coords.some(p => (p[axis] - limit) * sign >= 0));
}

function subtract(poly, volume, kind) {
  if (!intersecting(poly, volume, kind)) return [poly];
  let inside = poly;
  const outside = [];
  for (const plane of volume[kind]) {
    const [covered, remainder] = split(inside, volume.local, plane);
    if (remainder.length >= 3) outside.push(remainder);
    inside = covered;
    if (inside.length < 3) return [poly];
  }
  return outside;
}

function appendTriangles(dest, poly) {
  for (let j = 2; j < poly.length; j++) {
    const a = poly[0], b = poly[j - 1], c = poly[j];
    const [ux, uy, uz] = b.point.map((v, k) => v - a.point[k]);
    const [vx, vy, vz] = c.point.map((v, k) => v - a.point[k]);
    if (Math.hypot(uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx) > 1e-8) dest.push(a, b, c);
  }
}

function trim(mesh, matrix, kind) {
  const point = new Vector3();
  let changed = 0;
  mesh.primitives = mesh.primitives.flatMap(part => {
    const { positions, indices, normals, uvs } = decodePrimitive(draco, gltf, bin, part, 'TEXCOORD_0');
    const vertices = Array.from({ length: positions.length / 3 }, (_, i) => {
      const p = Array.from(positions.subarray(i * 3, i * 3 + 3));
      return { point: p, world: point.fromArray(p).applyMatrix4(matrix).toArray(),
        normal: normals ? Array.from(normals.subarray(i * 3, i * 3 + 3)) : null,
        uv: uvs ? Array.from(uvs.subarray(i * 2, i * 2 + 2)) : null };
    });
    let touched = 0;
    const kept = [];
    for (let k = 0; k < indices.length; k += 3) {
      const triangle = [vertices[indices[k]], vertices[indices[k + 1]], vertices[indices[k + 2]]];
      let polygons = [triangle];
      for (const volume of volumes) polygons = polygons.flatMap(p => subtract(p, volume, kind));
      touched += Number(polygons.length !== 1 || polygons[0] !== triangle);
      for (const polygon of polygons) appendTriangles(kept, polygon);
    }
    changed += touched;
    if (!touched) return [part];
    return kept.length ? [rebuild(kept, part.material)] : [];
  });
  assert(changed > 0, 'Expected existing Grade One meshes to be removed for ' + kind);
  console.log(JSON.stringify({ kind, changedTriangles: changed }));
}

let deactivated = 0;
function walk(index, parent) {
  const node = gltf.nodes[index];
  const name = node.extras?.source_object ?? node.name;
  if (!capsOnly && oldRooms.has(name)) {
    deactivated++;
    return;
  }
  keepNodes.add(index);
  const local = node.matrix ? new Matrix4().fromArray(node.matrix) : new Matrix4().compose(
    new Vector3(...(node.translation ?? [0, 0, 0])), new Quaternion(...(node.rotation ?? [0, 0, 0, 1])),
    new Vector3(...(node.scale ?? [1, 1, 1])),
  );
  const matrix = local.premultiply(parent);
  if (!capsOnly && name === '19 高一学堂 · v50') trim(gltf.meshes[node.mesh], matrix, 'shell');
  if (mixed.test(name)) trim(gltf.meshes[node.mesh], matrix, capsOnly ? 'caps' : 'doors');
  for (const child of node.children ?? []) walk(child, matrix);
}
for (const i of gltf.scenes[gltf.scene ?? 0].nodes) walk(i, new Matrix4());
assert(capsOnly ? deactivated === 0 : deactivated === 1 || deactivated === 2,
  'Unexpected number of old classroom nodes');
for (const scene of gltf.scenes) scene.nodes = scene.nodes.filter(i => keepNodes.has(i));
for (const node of gltf.nodes) if (node.children) node.children = node.children.filter(i => keepNodes.has(i));

pad();
const data = Buffer.concat(chunks);
gltf.buffers[0].byteLength = data.length;
let metadata = Buffer.from(JSON.stringify(gltf));
if (metadata.length % 4) metadata = Buffer.concat([metadata, Buffer.alloc(4 - metadata.length % 4, 32)]);
const header = Buffer.alloc(20);
header.write('glTF');
header.writeUInt32LE(2, 4);
header.writeUInt32LE(28 + metadata.length + data.length, 8);
header.writeUInt32LE(metadata.length, 12);
header.write('JSON', 16);
const buffer = Buffer.alloc(8);
buffer.writeUInt32LE(data.length);
buffer.write('BIN\0', 4);
writeFileSync(resolve(target), Buffer.concat([header, metadata, buffer, data]), { flag: 'wx' });
