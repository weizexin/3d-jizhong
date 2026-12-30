import assert from 'node:assert/strict';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [web, source, output] = process.argv.slice(2);
assert(web && source && output, 'Usage: node refit-rear-stair-toilet.mjs WEB_APP INPUT.glb OUTPUT.glb');
assert(resolve(source) !== resolve(output), 'Use a separate candidate output');
const { decodePrimitive, loadDracoDecoder, readGlb } = await import(
  pathToFileURL(resolve(web, 'scripts/optimize-web-assets.mjs'))
);
const { Matrix4, Quaternion, Vector3 } = await import(
  pathToFileURL(resolve(web, 'node_modules/three/build/three.module.js'))
);
const { gltf, bin } = readGlb(source);
const draco = await loadDracoDecoder();
const added = [];
let byteLength = bin.length;
const axis = -2 * Math.PI / 180;
const c = Math.cos(axis), s = Math.sin(axis);
const local = ([x, y, z]) => [c*x + s*z, y, -s*x + c*z];
const world = ([u, y, v]) => [c*u - s*v, y, s*u + c*v];
const wallU = -353.30;
const wings = [[116.895, 126.871], [151.905, 161.423]];
const storeys = [.73, 4.28, 7.83];
const namedNode = '高一学堂 · 两处后侧梯厕实拍外观';
assert(!gltf.nodes.some(n => n.name === namedNode), 'This candidate has already been applied');

function scan(index, parent) {
  const node = gltf.nodes[index];
  const transform = node.matrix ? new Matrix4().fromArray(node.matrix) : new Matrix4().compose(
    new Vector3(...(node.translation ?? [0, 0, 0])),
    new Quaternion(...(node.rotation ?? [0, 0, 0, 1])),
    new Vector3(...(node.scale ?? [1, 1, 1])),
  );
  transform.premultiply(parent);
  if ((node.extras?.source_object ?? node.name) === '19 高一学堂 · v50') return { node, transform };
  for (const child of node.children ?? []) {
    const result = scan(child, transform);
    if (result) return result;
  }
}
const roots = gltf.scenes[gltf.scene ?? 0].nodes;
const target = roots.map(index => scan(index, new Matrix4())).find(Boolean);
assert(target, 'The merged Grade One school shell is missing');
const { node, transform } = target;
const shell = gltf.meshes[node.mesh];
assert.equal(gltf.nodes.filter(n => n.mesh === node.mesh).length, 1, 'Expected a single building shell');

function accessor(array, componentType, count, type, target, bounds = {}) {
  const payload = Buffer.from(array.buffer, array.byteOffset, array.byteLength);
  assert.equal(byteLength % 4, 0);
  const view = gltf.bufferViews.push({ buffer: 0, byteOffset: byteLength, byteLength: payload.length, target }) - 1;
  added.push(payload);
  byteLength += payload.length;
  return gltf.accessors.push({ bufferView: view, componentType, count, type, ...bounds }) - 1;
}

function primitive(triangles, material) {
  const vertices = triangles.flat();
  assert(vertices.length >= 3 && vertices.length % 3 === 0);
  const count = vertices.length;
  const positions = Float32Array.from(vertices.flatMap(v => v.point));
  const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
  for (let i = 0; i < positions.length; i++) {
    low[i % 3] = Math.min(low[i % 3], positions[i]);
    high[i % 3] = Math.max(high[i % 3], positions[i]);
  }
  const attributes = { POSITION: accessor(positions, 5126, count, 'VEC3', 34962, { min: low, max: high }) };
  if (vertices[0].normal) attributes.NORMAL = accessor(
    Float32Array.from(vertices.flatMap(v => v.normal)), 5126, count, 'VEC3', 34962,
  );
  if (vertices[0].uv) attributes.TEXCOORD_0 = accessor(
    Float32Array.from(vertices.flatMap(v => v.uv)), 5126, count, 'VEC2', 34962,
  );
  const indices = accessor(Uint32Array.from({ length: count }, (_, i) => i), 5125, count, 'SCALAR', 34963);
  return { attributes, indices, material };
}

const intervals = wings.map(([lo, hi]) => {
  const center = (lo + hi) / 2;
  return { lo, hi, center, windows: storeys.map(y => [y + 2.42, y + 2.88, center - .67, center + .67]) };
});
function bounds(tri) {
  const points = tri.map(v => v.local);
  return [0, 1, 2].map(k => [Math.min(...points.map(p => p[k])), Math.max(...points.map(p => p[k]))]);
}
function lerp(a, b, t) {
  const interpolate = (from, to) => from?.map((x, i) => x + (to[i] - x) * t);
  const normal = interpolate(a.normal, b.normal);
  return { point: interpolate(a.point, b.point), local: interpolate(a.local, b.local),
    normal: normal && new Vector3(...normal).normalize().toArray(), uv: interpolate(a.uv, b.uv) };
}
function clip(poly, axis, edge, sign) {
  const inside = [], remaining = [];
  for (const [i, b] of poly.entries()) {
    const a = poly[(i + poly.length - 1) % poly.length];
    const p = (a.local[axis] - edge) * sign, q = (b.local[axis] - edge) * sign;
    if ((p >= 0) !== (q >= 0)) {
      const hit = lerp(a, b, p / (p - q));
      inside.push(hit);
      remaining.push(hit);
    }
    (q >= 0 ? inside : remaining).push(b);
  }
  return [inside, remaining];
}
function removeRectangle(tri, [y0, y1, z0, z1]) {
  let inside = tri;
  const outside = [];
  for (const [axis, edge, sign] of [[1, y0, 1], [1, y1, -1], [2, z0, 1], [2, z1, -1]]) {
    const [keep, rest] = clip(inside, axis, edge, sign);
    if (keep.length < 3) return [tri];
    if (rest.length >= 3) outside.push(rest);
    inside = keep;
  }
  return outside;
}
function trianglesOf(poly) {
  const triangles = [];
  for (let i = 2; i < poly.length; i++) {
    const [a, b, c] = [poly[0], poly[i - 1], poly[i]];
    const p = new Vector3(...a.point), q = new Vector3(...b.point), r = new Vector3(...c.point);
    if (q.sub(p).cross(r.sub(p)).lengthSq() > 1e-12) triangles.push([a, b, c]);
  }
  return triangles;
}

const stats = intervals.map(() => ({ oldRoof: 0, oldGable: 0, cut: [0, 0, 0] }));
const materials = gltf.materials;
const oldRoofName = '高二前翼 · 绿瓦 · 网页';
const sameBrick = /^高二前翼 · 红砖 · 网页$/u;
let roofMaterial;
const point = new Vector3();
shell.primitives = shell.primitives.flatMap(part => {
  const name = materials[part.material]?.name ?? '';
  if (!sameBrick.test(name) && name !== oldRoofName) return [part];
  if (name === oldRoofName) roofMaterial = part.material;
  const { positions, normals, uvs, indices } = decodePrimitive(draco, gltf, bin, part, 'TEXCOORD_0');
  const vertices = Array.from({ length: positions.length / 3 }, (_, i) => {
    const p = Array.from(positions.subarray(i * 3, i * 3 + 3));
    return { point: p, local: local(point.fromArray(p).applyMatrix4(transform).toArray()),
      normal: normals && Array.from(normals.subarray(i * 3, i * 3 + 3)),
      uv: uvs && Array.from(uvs.subarray(i * 2, i * 2 + 2)) };
  });
  const keep = [];
  let changed = false;
  for (let j = 0; j < indices.length; j += 3) {
    const tri = [vertices[indices[j]], vertices[indices[j + 1]], vertices[indices[j + 2]]];
    const [[u0, u1], [y0, y1], [v0, v1]] = bounds(tri);
    const k = intervals.findIndex(({ lo, hi }) =>
      u0 >= -360.25 && u1 <= -352.75 && v0 >= lo - .075 && v1 <= hi + .075);
    const oldCap = name === oldRoofName ? y0 >= 11.18 : y0 >= 11.12 && y1 >= 12.0;
    if (k >= 0 && oldCap && y1 < 12.24) {
      stats[k][name === oldRoofName ? 'oldRoof' : 'oldGable']++;
      changed = true;
      continue;
    }
    if (k >= 0 && sameBrick.test(name) && Math.abs(u0 - wallU) < .033 && Math.abs(u1 - wallU) < .033) {
      const windows = intervals[k].windows;
      const w = windows.findIndex(window => y1 > window[0] && y0 < window[1] && v1 > window[2] && v0 < window[3]);
      if (w >= 0) {
        const polygons = removeRectangle(tri, windows[w]);
        if (polygons.length !== 1 || polygons[0] !== tri) {
          stats[k].cut[w]++;
          keep.push(...polygons.flatMap(trianglesOf));
          changed = true;
          continue;
        }
      }
    }
    keep.push(tri);
  }
  return !changed ? [part] : keep.length ? [primitive(keep, part.material)] : [];
});
assert(Number.isInteger(roofMaterial), 'The original roof material was not found');
for (const k of stats) {
  assert(k.oldRoof === 20 && k.oldGable === 12 && k.cut.every(n => n >= 2),
    'The measured three-storey baseline has changed: ' + JSON.stringify(stats));
}

function tone(name, color, roughnessFactor) {
  const baseColorFactor = color.match(/[0-9a-f]{2}/gu).map(v => {
    const x = Number.parseInt(v, 16) / 255;
    return x < .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4;
  });
  return materials.push({ name, doubleSided: true,
    pbrMetallicRoughness: { baseColorFactor: [...baseColorFactor, 1], roughnessFactor, metallicFactor: 0 } }) - 1;
}
const trim = tone('高一后侧梯厕 · 暖白山花与窗沿', 'd6cabb', .83);
const dark = tone('高一后侧梯厕 · 深灰凹窗', '424c4a', .42);
const tile = tone('高一后侧梯厕 · 青绿瓦陇与脊饰', '427567', .76);
const bands = tone('高一后侧梯厕 · 暗赤砖腰带', '995946', .88);
const parts = new Map();
function face(material, points, outside) {
  if (!parts.has(material)) parts.set(material, []);
  const corners = points.map(p => new Vector3(...world(p)));
  const p = corners[0], q = corners[1], r = corners[2];
  let normal = q.clone().sub(p).cross(r.clone().sub(p)).normalize();
  const reversed = normal.dot(new Vector3(...world(outside))) < 0;
  if (reversed) normal = normal.negate();
  for (let i = 2; i < corners.length; i++) {
    const order = reversed ? [0, i, i - 1] : [0, i - 1, i];
    parts.get(material).push(order.map(index => ({
      point: corners[index].toArray(), normal: normal.toArray(),
      ...(material === roofMaterial ? { uv: [points[index][0] / 2, points[index][2] / 2] } : {}),
    })));
  }
}
function box(material, a, b, d, e, f, g) {
  face(material, [[b,d,f],[b,e,f],[b,e,g],[b,d,g]], [1,0,0]);
  face(material, [[a,d,f],[a,d,g],[a,e,g],[a,e,f]], [-1,0,0]);
  face(material, [[a,e,f],[a,e,g],[b,e,g],[b,e,f]], [0,1,0]);
  face(material, [[a,d,f],[b,d,f],[b,d,g],[a,d,g]], [0,-1,0]);
  face(material, [[a,d,f],[a,e,f],[b,e,f],[b,d,f]], [0,0,-1]);
  face(material, [[a,d,g],[b,d,g],[b,e,g],[a,e,g]], [0,0,1]);
}
function ridge(material, a, b, width) {
  const dx = b[0] - a[0], dz = b[2] - a[2], len = Math.hypot(dx, dz);
  const edge = (p, m) => [p[0] + dz/len*width*m, p[1], p[2] - dx/len*width*m];
  face(material, [edge(a, -1), edge(b, -1), edge(b, 1), edge(a, 1)], [0,1,0]);
}
for (const { lo, hi, center, windows } of intervals) {
  const eave0 = -360.122, eave1 = -352.802, gable0 = -359.30, gable1 = -353.64;
  const bottom = 11.31, shoulder = 11.99, peak = 12.84;
  const inset = (hi - lo) * .265;
  for (const [edge, sign] of [[lo, -1], [hi, 1]]) {
    const joint = center + sign * inset;
    face(roofMaterial, [[eave0,bottom,edge],[eave1,bottom,edge],[gable1,shoulder,joint],[gable0,shoulder,joint]], [0,1,0]);
    face(roofMaterial, [[gable0,shoulder,joint],[gable1,shoulder,joint],[gable1,peak,center],[gable0,peak,center]], [0,1,0]);
    for (let x = gable0 + .09; x < gable1 - .04; x += .136) {
      ridge(tile, [x,bottom+.026,edge], [x,shoulder+.026,joint], .017);
      ridge(tile, [x,shoulder+.026,joint], [x,peak+.026,center], .017);
    }
  }
  for (const [end, gable, side] of [[eave0, gable0, -1], [eave1, gable1, 1]]) {
    face(roofMaterial, [[end,bottom,lo],[end,bottom,hi],[gable,shoulder,center+inset],[gable,shoulder,center-inset]], [0,1,0]);
    for (let k = 1; k < 62; k++) {
      const t = k / 62;
      ridge(tile, [end,bottom+.024,lo+t*(hi-lo)], [gable,shoulder+.024,center+(2*t-1)*inset], .015);
    }
    const x = gable + side * .012;
    face(trim, [[x,shoulder,center-inset],[x,shoulder,center+inset],[x,peak,center]], [side,0,0]);
    const innerX = x + side * .008;
    face(dark, [[innerX,shoulder+.064,center-inset*.43],[innerX,shoulder+.064,center+inset*.43],
      [innerX,shoulder+.31,center]], [side,0,0]);
  }
  box(tile, gable0-.05, gable1+.05, peak-.037, peak+.079, center-.075, center+.075);
  face(trim, [[eave0,bottom-.09,lo],[eave1,bottom-.09,lo],[eave1,bottom-.09,hi],[eave0,bottom-.09,hi]], [0,-1,0]);
  for (const y of [4.15, 7.70]) {
    box(bands, wallU-.014, wallU+.027, y-.049, y+.049, lo+.73, hi-.73);
  }
  for (const [y0, y1, z0, z1] of windows) {
    const a = wallU - .145, b = wallU + .025;
    box(trim, a,b,y0-.045,y0+.044,z0-.047,z1+.047);
    box(trim, a,b,y1-.044,y1+.045,z0-.047,z1+.047);
    box(trim, a,b,y0+.043,y1-.043,z0-.047,z0+.047);
    box(trim, a,b,y0+.043,y1-.043,z1-.047,z1+.047);
    box(dark, a-.013,a+.015,y0+.035,y1-.035,z0+.035,z1-.035);
    const z = (z0+z1)/2;
    box(trim, a,a+.06,y0+.036,y1-.036,z-.013,z+.013);
  }
}

const primitives = Array.from(parts, ([id, triangles]) => primitive(triangles, id));
const mesh = gltf.meshes.push({ name: namedNode, primitives }) - 1;
roots.push(gltf.nodes.push({ name: namedNode, mesh }) - 1);
gltf.buffers[0].byteLength = byteLength;
let metadata = Buffer.from(JSON.stringify(gltf));
if (metadata.length % 4) metadata = Buffer.concat([metadata, Buffer.alloc(4 - metadata.length % 4, 32)]);
const header = Buffer.alloc(20), binHeader = Buffer.alloc(8);
header.write('glTF');
header.writeUInt32LE(2, 4);
header.writeUInt32LE(28 + metadata.length + byteLength, 8);
header.writeUInt32LE(metadata.length, 12);
header.write('JSON', 16);
binHeader.writeUInt32LE(byteLength, 0);
binHeader.write('BIN\0', 4);
mkdirSync(dirname(resolve(output)), { recursive: true });
writeFileSync(output, Buffer.concat([header, metadata, binHeader, bin, ...added]), { flag: 'wx' });
console.log(JSON.stringify({ stats, generatedTriangles: Array.from(parts.values()).reduce((a, b) => a + b.length, 0),
  levels: storeys, roofEave: 11.31, roofRidge: 12.919, windowCenters: intervals.map(x => x.windows.map(([y0,y1,z0,z1]) =>
    world([wallU, (y0+y1)/2, (z0+z1)/2]))) }, null, 2));
