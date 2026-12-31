/** Open the existing green-tile rail and stone cap only at the two new stair doors. */
import assert from 'node:assert/strict';
import { writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [app, source, output, layer] = process.argv.slice(2);
assert(app && source && output && ['visible', 'collision'].includes(layer));
assert.notEqual(resolve(source), resolve(output), 'Need an independent candidate');
const { Matrix4, Quaternion, Vector3 } = await import(pathToFileURL(resolve(app, 'node_modules/three/build/three.module.js')));
const { readGlb, decodePrimitive, loadDracoDecoder } = await import(pathToFileURL(resolve(app, 'scripts/optimize-web-assets.mjs')));
const { gltf: document, bin } = readGlb(source);
const draco = await loadDracoDecoder();
const levels = [4.28, 7.83];
const centres = [-17.51, 17.27];
const label = '19 高一学堂 · v50';
const styles = new Set(['新校 · 赤陶砖 · 网页', '新校 · 青瓷瓦 · 网页', '南区 · 米白石材.003']);
const chunks = [bin];
let written = bin.length;
let edits = 0;
const nodeMin = new Vector3(), nodeMax = new Vector3();

function accessor(array, width, bounds) {
  const bytes = Buffer.from(array.buffer, array.byteOffset, array.byteLength);
  const view = document.bufferViews.push({
    buffer: 0, byteOffset: written, byteLength: bytes.length, target: width === 1 ? 34963 : 34962,
  }) - 1;
  chunks.push(bytes);
  written += bytes.length;
  return document.accessors.push({
    bufferView: view, componentType: width === 1 ? 5125 : 5126, count: array.length / width,
    type: width === 1 ? 'SCALAR' : 'VEC' + width, ...bounds,
  }) - 1;
}

function cut(points, axis, threshold, sign) {
  const retained = [], rejected = [];
  for (let i = 0; i < points.length; i += 1) {
    const a = points[i], b = points[(i + 1) % points.length];
    const da = (a.local[axis] - threshold) * sign;
    const db = (b.local[axis] - threshold) * sign;
    (da >= 0 ? retained : rejected).push(a);
    if ((da >= 0) === (db >= 0)) continue;
    const t = da / (da - db);
    const between = (x, y) => x.map((value, j) => value + (y[j] - value) * t);
    const crossing = { local: between(a.local, b.local), p: between(a.p, b.p),
      n: a.n && new Vector3(...between(a.n, b.n)).normalize().toArray(),
      uv: a.uv.map((set, j) => between(set, b.uv[j])) };
    retained.push(crossing);
    rejected.push(crossing);
  }
  return [retained, rejected];
}

function outside(points, level, centre) {
  let inside = points;
  const kept = [];
  for (const [axis, value, sign] of [[1, level+.009, 1], [1, level+1.20, -1],
    [2, centre-2.36, 1], [2, centre+2.36, -1]]) {
    const [yes, no] = cut(inside, axis, value, sign);
    if (yes.length < 3) return [points];
    if (no.length >= 3) kept.push(no);
    inside = yes;
  }
  edits += 1;
  return kept;
}

function rewrite(part, matrix) {
  const mat = document.materials?.[part.material]?.name;
  if (layer === 'visible' && !styles.has(mat)) return part;
  const { positions, normals, indices } = decodePrimitive(draco, document, bin, part);
  const uvKeys = Object.keys(part.attributes).filter((key) => key.startsWith('TEXCOORD_'));
  const uvSets = uvKeys.map((key) => decodePrimitive(draco, document, bin, part, key).uvs);
  const position = new Vector3();
  const data = Array.from({ length: positions.length / 3 }, (_, i) => {
    const p = Array.from(positions.subarray(3*i, 3*i+3));
    position.fromArray(p).applyMatrix4(matrix);
    const dx = position.x+330, dz = position.z-151;
    return { p, local:[.999390304*dx-.034913704*dz, position.y, .034913704*dx+.999390304*dz],
      n: normals && Array.from(normals.subarray(3*i, 3*i+3)),
      uv: uvSets.map((set) => Array.from(set.subarray(2*i, 2*i+2))) };
  });
  const areas = [];
  const before = edits;
  for (let i = 0; i < indices.length; i += 3) {
    const triangle = [data[indices[i]],data[indices[i+1]],data[indices[i+2]]];
    const q = triangle.map(({ local }) => local[0]);
    const y = triangle.map(({ local }) => local[1]);
    const r = triangle.map(({ local }) => local[2]);
    const level = levels.find((floor) => Math.max(...y) > floor+.02 && Math.min(...y) < floor+1.14);
    if (level === undefined || Math.min(...q) < 22.80 || Math.max(...q) > 23.20) {
      areas.push(triangle);
      continue;
    }
    // A single long stone cap triangle may cross both rooms.
    let remaining = [triangle];
    for (const centre of centres) {
      if (Math.min(...r) < centre+2.36 && Math.max(...r) > centre-2.36) {
        remaining = remaining.flatMap((poly) => outside(poly, level, centre));
      }
    }
    areas.push(...remaining);
  }
  if (before === edits) return part;
  assert(Object.keys(part.attributes).every((key) => ['POSITION','NORMAL',...uvKeys].includes(key)),
    'Unsupported attributes on the front-gallery rail ' + Object.keys(part.attributes));
  const p = [], n = [], uv = uvKeys.map(() => []), ids = [];
  const mapped = new Map();
  nodeMin.set(Infinity, Infinity, Infinity);
  nodeMax.set(-Infinity, -Infinity, -Infinity);
  function add(vertex) {
    if (mapped.has(vertex)) return mapped.get(vertex);
    const id = p.length / 3;
    p.push(...vertex.p);
    if (normals) n.push(...vertex.n);
    vertex.uv.forEach((set, i) => uv[i].push(...set));
    position.fromArray(vertex.p);
    nodeMin.min(position);
    nodeMax.max(position);
    mapped.set(vertex, id);
    return id;
  }
  for (const polygon of areas) {
    for (let i = 2; i < polygon.length; i += 1) {
      const a = polygon[0], b = polygon[i-1], c = polygon[i];
      const u = new Vector3(...b.p).sub(new Vector3(...a.p));
      const v = new Vector3(...c.p).sub(new Vector3(...a.p));
      if (u.cross(v).lengthSq() > 1e-12) ids.push(add(a),add(b),add(c));
    }
  }
  const attributes = { POSITION: accessor(Float32Array.from(p), 3, {min:nodeMin.toArray(),max:nodeMax.toArray()}) };
  if (normals) attributes.NORMAL = accessor(Float32Array.from(n), 3);
  uvKeys.forEach((key, i) => { attributes[key] = accessor(Float32Array.from(uv[i]), 2); });
  return { attributes, indices:accessor(Uint32Array.from(ids), 1), material:part.material };
}

function visit(index, parent) {
  const node = document.nodes[index];
  const matrix = node.matrix ? new Matrix4().fromArray(node.matrix) : new Matrix4().compose(
    new Vector3(...(node.translation ?? [0, 0, 0])),
    new Quaternion(...(node.rotation ?? [0, 0, 0, 1])),
    new Vector3(...(node.scale ?? [1, 1, 1])),
  );
  matrix.premultiply(parent);
  if ((node.extras?.source_object ?? node.name) === label) {
    const mesh = document.meshes[node.mesh];
    mesh.primitives = mesh.primitives.map((part) => rewrite(part, matrix));
  }
  for (const child of node.children ?? []) visit(child, matrix);
}
for (const root of document.scenes[document.scene ?? 0].nodes) visit(root, new Matrix4());
assert(edits > 400 && edits < 1500, `Unexpected number of front-gallery rail fragments: ${edits}`);
document.buffers[0].byteLength = written;
const graph = Buffer.from(JSON.stringify(document));
const json = Buffer.concat([graph, Buffer.alloc((4-graph.length%4)%4, 0x20)]);
const header = Buffer.alloc(28);
header.write('glTF', 0);
header.writeUInt32LE(2, 4);
header.writeUInt32LE(28 + json.length + written, 8);
header.writeUInt32LE(json.length, 12);
header.write('JSON', 16);
header.writeUInt32LE(written, 20);
header.write('BIN\0', 24);
writeFileSync(output, Buffer.concat([header.subarray(0,20), json, header.subarray(20), ...chunks]));
console.log(`${layer} 前廊楼梯开口移除或保边 ${edits} 处三角形。`);
