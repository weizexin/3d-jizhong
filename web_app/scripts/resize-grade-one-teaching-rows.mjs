/** Reshape the teaching rows and detach the classroom meshes before regenerating them. */
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Matrix3, Matrix4, Quaternion, Vector3 } from 'three';
import { decodePrimitive, loadDracoDecoder, readGlb } from './optimize-web-assets.mjs';

const [sourceDir, layoutPath, outputDir] = process.argv.slice(2).map((path) => resolve(path));
assert(sourceDir && layoutPath && outputDir && sourceDir !== outputDir,
  'Usage: node resize-grade-one-teaching-rows.mjs INPUT_ASSETS ROOM_LAYOUT.json INTERMEDIATE_ASSETS');
const { front_extension: extension } = JSON.parse(readFileSync(layoutPath, 'utf8'));
const {
  meters, axis_origin_xz: [originX, originZ], axis_xz: [axisX, axisZ],
  rear_m: rear, teaching_end_m: bayEnd, front_wall_m: front, front_link_m: link,
} = extension;
assert(meters >= 0 && meters < link - front && rear < bayEnd && bayEnd < front && front < link);

const classroomNames = new Set([
  '高一学堂 · 四间教室楼体', '高一学堂 · 四间教室楼体碰撞',
  '高一学堂 · 教室家具与灯具', '高一学堂 · 独立教室家具碰撞',
]);
const rowNames = new Set([
  '19 高一学堂 · v50', '19 高一学堂 · v50 · 场坪',
  '19 高一学堂 · 补齐临空栏杆', '高一学堂 · 中庭临空栏杆收口',
  '高一学堂 · 两处后侧梯厕实拍外观', '高一学堂 · 后侧梯厕和跨廊屋顶',
]);
const files = ['zones/academies_v50.glb', 'colliders/academies_v50_collider.glb'];
const sections = [
  { from: -Infinity, to: rear, slope: 1, base: 0 },
  { from: rear, to: bayEnd, slope: 1 + meters / (bayEnd - rear), base: 0 },
  { from: bayEnd, to: front, slope: 1, base: meters },
  { from: front, to: link, slope: 1 - meters / (link - front), base: meters },
  { from: link, to: Infinity, slope: 1, base: 0 },
];
const axis = new Vector3(axisX, 0, axisZ);
const p = new Vector3();
const draco = await loadDracoDecoder();
const encoderPath = fileURLToPath(new URL('../node_modules/three/examples/jsm/libs/draco/gltf/draco_encoder.js', import.meta.url));
const encoderModule = { exports: {} };
new Function('module', 'exports', 'require', '__filename', '__dirname', readFileSync(encoderPath, 'utf8'))(
  encoderModule, encoderModule.exports, createRequire(import.meta.url), encoderPath, dirname(encoderPath),
);
const { api: dracoEncoder } = await new Promise((resolveAPI) =>
  encoderModule.exports({ onModuleLoaded: (api) => resolveAPI({ api }) }),
);

function project(vertex, transform) {
  p.fromArray(vertex).applyMatrix4(transform);
  return axisX * (p.x - originX) + axisZ * (p.z - originZ);
}

function offset(q, { from, slope, base }) {
  return slope === 1 ? base : base + (q - from) * (slope - 1);
}

function interpolate(a, b, cut) {
  const k = (cut - a.q) / (b.q - a.q);
  return {
    q: cut,
    attributes: a.attributes.map((attribute, i) =>
      attribute.map((value, index) => value + (b.attributes[i][index] - value) * k)),
  };
}

// Subdivide faces at deformation boundaries so large corridor/roof triangles
// stay attached to the smaller window, stair and trim triangles beside them.
function clip(polygon, limit, sign) {
  if (!Number.isFinite(limit)) return polygon;
  const result = [];
  for (const [i, b] of polygon.entries()) {
    const a = polygon[(i + polygon.length - 1) % polygon.length];
    const oldSide = sign * (a.q - limit) >= 0;
    const newSide = sign * (b.q - limit) >= 0;
    if (oldSide !== newSide) result.push(interpolate(a, b, limit));
    if (newSide) result.push(b);
  }
  return result;
}

function transformPrimitive(doc, bin, part, matrix, allocate) {
  const channels = Object.keys(part.attributes).sort((a, b) => (a === 'POSITION' ? -1 : b === 'POSITION' ? 1 : a.localeCompare(b)));
  assert(channels.every((name) => name === 'POSITION' || name === 'NORMAL' || /^TEXCOORD_\d+$/.test(name)),
    'Unexpected vertex attributes ' + channels.join(','));
  const decoded = decodePrimitive(draco, doc, bin, part, 'TEXCOORD_0');
  const sizes = channels.map((channel) => channel.startsWith('TEXCOORD') ? 2 : 3);
  const sources = channels.map((channel) => {
    if (channel === 'POSITION') return decoded.positions;
    if (channel === 'NORMAL') return decoded.normals;
    if (channel === 'TEXCOORD_0') return decoded.uvs;
    return decodePrimitive(draco, doc, bin, part, channel).uvs;
  });
  const vertices = Array.from({ length: decoded.positions.length / 3 }, (_, index) => {
    const attributes = sources.map((source, channel) => Array.from(
      source.subarray(index * sizes[channel], (index + 1) * sizes[channel]),
    ));
    return { q: project(attributes[0], matrix), attributes };
  });
  if (!vertices.some(({ q }) => q > rear) || !vertices.some(({ q }) => q < link)) return part;
  const inverse = matrix.clone().invert();
  const localAxis = axis.clone().applyMatrix3(new Matrix3().setFromMatrix4(inverse));
  const normalToWorld = new Matrix3().getNormalMatrix(matrix);
  const normalToLocal = new Matrix3().getNormalMatrix(inverse);
  const boundaryNormal = new Vector3();
  const unique = new Map();
  const values = channels.map(() => []);
  const faces = [];
  const verticesByID = [];
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  function vertexID(vertex, section) {
    const attributes = vertex.attributes.map((attribute, i) => {
      if (i === 0) return attribute.map((value, axisIndex) => value + localAxis.getComponent(axisIndex) * offset(vertex.q, section));
      if (channels[i] !== 'NORMAL') return attribute;
      boundaryNormal.fromArray(attribute).applyMatrix3(normalToWorld);
      boundaryNormal.addScaledVector(axis, boundaryNormal.dot(axis) * (1 / section.slope - 1));
      return boundaryNormal.applyMatrix3(normalToLocal).normalize().toArray();
    }).map((attribute) => attribute.map(Math.fround));
    const key = attributes.flat().join(',');
    const found = unique.get(key);
    if (found !== undefined) return found;
    const id = unique.size;
    unique.set(key, id);
    verticesByID.push(attributes[0]);
    for (const [i, attribute] of attributes.entries()) values[i].push(...attribute);
    for (const [i, value] of attributes[0].entries()) {
      min[i] = Math.min(min[i], value);
      max[i] = Math.max(max[i], value);
    }
    return id;
  }
  const u = new Vector3(), v = new Vector3(), a = new Vector3();
  function append(polygon, section) {
    const ids = polygon.map((vertex) => vertexID(vertex, section));
    a.fromArray(verticesByID[ids[0]]);
    for (let i = 2; i < ids.length; i += 1) {
      u.fromArray(verticesByID[ids[i - 1]]).sub(a);
      v.fromArray(verticesByID[ids[i]]).sub(a);
      if (u.cross(v).lengthSq() > 1e-14) faces.push(ids[0], ids[i - 1], ids[i]);
    }
  }
  for (let i = 0; i < decoded.indices.length; i += 3) {
    const triangle = [vertices[decoded.indices[i]], vertices[decoded.indices[i + 1]], vertices[decoded.indices[i + 2]]];
    const stations = triangle.map(({ q }) => q);
    const low = Math.min(...stations), high = Math.max(...stations);
    for (const section of sections) {
      if (high < section.from || low >= section.to) continue;
      const polygon = clip(clip(triangle, section.from, 1), section.to, -1);
      if (polygon.length >= 3) append(polygon, section);
    }
  }
  assert(faces.length >= 3, 'Empty resized primitive');
  const {
    DracoInt8Array, Mesh, MeshBuilder, Encoder, POSITION, NORMAL, TEX_COORD, destroy,
  } = dracoEncoder;
  const bytes = new DracoInt8Array(), mesh = new Mesh(), builder = new MeshBuilder(), encoder = new Encoder();
  try {
    builder.AddFacesToMesh(mesh, faces.length / 3, Uint32Array.from(faces));
    const attributes = {}, compressed = {};
    for (const [i, channel] of channels.entries()) {
      const id = channel === 'POSITION' ? POSITION : channel === 'NORMAL' ? NORMAL : TEX_COORD;
      compressed[channel] = builder.AddFloatAttributeToMesh(mesh, id, unique.size, sizes[i], Float32Array.from(values[i]));
      attributes[channel] = doc.accessors.push({
        componentType: 5126, count: unique.size, type: `VEC${sizes[i]}`, ...(i === 0 ? { min, max } : {}),
      }) - 1;
    }
    encoder.SetSpeedOptions(7, 5);
    encoder.SetAttributeQuantization(POSITION, 22);
    encoder.SetAttributeQuantization(NORMAL, 14);
    encoder.SetAttributeQuantization(TEX_COORD, 16);
    const size = encoder.EncodeMeshToDracoBuffer(mesh, bytes);
    assert(size > 0, 'Draco encoder failed');
    const encoded = Buffer.alloc(size);
    for (let i = 0; i < size; i += 1) encoded[i] = bytes.GetValue(i);
    const indices = doc.accessors.push({ componentType: 5125, count: faces.length, type: 'SCALAR' }) - 1;
    return {
      attributes, indices, ...(Number.isInteger(part.material) ? { material: part.material } : {}),
      extensions: { KHR_draco_mesh_compression: { bufferView: allocate(encoded), attributes: compressed } },
    };
  } finally {
    for (const object of [encoder, builder, mesh, bytes]) destroy(object);
  }
}

function convert(relative) {
  const { gltf: doc, bin } = readGlb(resolve(sourceDir, relative));
  const buffers = [bin];
  let offsetBytes = bin.length;
  function allocate(chunk) {
    assert.equal(offsetBytes % 4, 0);
    const index = doc.bufferViews.push({ buffer: 0, byteOffset: offsetBytes, byteLength: chunk.length }) - 1;
    const padding = Buffer.alloc((4 - chunk.length % 4) % 4);
    buffers.push(chunk, padding);
    offsetBytes += chunk.length + padding.length;
    return index;
  }
  assert(doc.extensionsUsed.includes('KHR_draco_mesh_compression'));
  const removed = new Set();
  const resized = new Set();
  function walk(index, parent) {
    const node = doc.nodes[index];
    const name = node.extras?.source_object ?? node.name;
    if (classroomNames.has(name)) {
      removed.add(index);
      return;
    }
    const matrix = node.matrix ? new Matrix4().fromArray(node.matrix) : new Matrix4().compose(
      new Vector3(...(node.translation ?? [0, 0, 0])),
      new Quaternion(...(node.rotation ?? [0, 0, 0, 1])),
      new Vector3(...(node.scale ?? [1, 1, 1])),
    );
    matrix.premultiply(parent);
    if (meters > 0 && rowNames.has(name)) {
      assert.equal(doc.nodes.filter(({ mesh }) => mesh === node.mesh).length, 1, name);
      const model = doc.meshes[node.mesh];
      model.primitives = model.primitives.map((part) => transformPrimitive(doc, bin, part, matrix, allocate));
      resized.add(name);
    }
    for (const child of node.children ?? []) walk(child, matrix);
  }
  for (const root of doc.scenes[doc.scene ?? 0].nodes) walk(root, new Matrix4());
  assert.equal(removed.size, 2, 'Expected the classroom shell and furniture nodes');
  if (meters > 0) assert(resized.has('19 高一学堂 · v50'));
  for (const scene of doc.scenes) scene.nodes = scene.nodes.filter((node) => !removed.has(node));
  for (const node of doc.nodes) if (node.children) node.children = node.children.filter((child) => !removed.has(child));
  doc.buffers[0].byteLength = offsetBytes;
  const json = Buffer.from(JSON.stringify(doc));
  const pad = Buffer.alloc((4 - json.length % 4) % 4, 0x20);
  const header = Buffer.alloc(20);
  header.write('glTF'); header.writeUInt32LE(2, 4);
  header.writeUInt32LE(28 + json.length + pad.length + offsetBytes, 8);
  header.writeUInt32LE(json.length + pad.length, 12);
  header.write('JSON', 16);
  const binHeader = Buffer.alloc(8);
  binHeader.writeUInt32LE(offsetBytes);
  binHeader.write('BIN\0', 4);
  const out = resolve(outputDir, relative);
  mkdirSync(dirname(out), { recursive: true });
  writeFileSync(out, Buffer.concat([header, json, pad, binHeader, ...buffers]), { flag: 'wx' });
  console.log(relative, '修整构件', [...resized], '移除旧教室/家具节点', removed.size);
}

for (const relative of files) convert(relative);
