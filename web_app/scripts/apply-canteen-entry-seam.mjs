import assert from 'node:assert/strict';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';

const [source, destination, geometryFile = new URL('./data/first-canteen-entry-seam.json', import.meta.url)] = process.argv.slice(2);
assert(source && destination && resolve(source) !== resolve(destination),
  '用法：node apply-canteen-entry-seam.mjs 输入资产目录 输出资产目录 [补片几何]');
const { patches } = JSON.parse(readFileSync(geometryFile, 'utf8'));
const files = [...new Set(patches.map(({ path }) => path))];
for (const path of files) {
  assert(['zones/zone_02_campus_modern.glb', 'colliders/campus_collider.glb'].includes(path), path);
  assert(!existsSync(join(destination, path)), `输出已存在 ${path}`);
}

function geometry(faces) {
  const positions = [];
  const normals = [];
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  for (const [a, b, c] of faces) {
    const [ux, uy, uz] = b.map((axis, i) => axis - a[i]);
    const [vx, vy, vz] = c.map((axis, i) => axis - a[i]);
    const n = [uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx];
    const length = Math.hypot(...n);
    assert(length > 1e-10 && n[1] > 0, '接坪补片顶面须朝上');
    for (const vertex of [a, b, c]) {
      vertex.forEach((axis, i) => {
        min[i] = Math.min(min[i], axis);
        max[i] = Math.max(max[i], axis);
      });
      positions.push(...vertex);
      normals.push(...n.map((axis) => axis / length));
    }
  }
  assert(positions.length / 3 < 65536);
  return {
    positions: Float32Array.from(positions), normals: Float32Array.from(normals), min, max,
    indices: Uint16Array.from({ length: positions.length / 3 }, (_, index) => index),
  };
}

function chunk(content, type) {
  const header = Buffer.alloc(8);
  header.writeUInt32LE(content.length);
  header.write(type, 4);
  return [header, content];
}

for (const path of files) {
  const raw = readFileSync(join(source, path));
  assert.equal(raw.toString('ascii', 0, 4), 'glTF');
  assert.equal(raw.readUInt32LE(4), 2);
  const jsonEnd = 20 + raw.readUInt32LE(12);
  assert.equal(raw.toString('ascii', jsonEnd + 4, jsonEnd + 8), 'BIN\0');
  const document = JSON.parse(raw.toString('utf8', 20, jsonEnd));
  assert.equal(document.buffers.length, 1);
  const base = raw.subarray(jsonEnd + 8, jsonEnd + 8 + document.buffers[0].byteLength);
  const binary = [base];
  let offset = base.length;
  function append(array, type, componentType, target, extrema = {}) {
    const padding = (4 - offset % 4) % 4;
    if (padding) binary.push(Buffer.alloc(padding));
    offset += padding;
    const bufferView = document.bufferViews.push({ buffer: 0, byteOffset: offset, byteLength: array.byteLength, target }) - 1;
    binary.push(Buffer.from(array.buffer, array.byteOffset, array.byteLength));
    offset += array.byteLength;
    const count = array.length / (type === 'VEC3' ? 3 : 1);
    return document.accessors.push({ bufferView, componentType, type, count, ...extrema }) - 1;
  }
  for (const patch of patches.filter((item) => item.path === path)) {
    const existingNames = new Set(document.nodes.map((node) => node.extras?.source_object ?? node.name));
    assert(existingNames.has(patch.reference), `缺少参考接坪：${patch.reference}`);
    assert(!existingNames.has(patch.name), `接坪补片已经存在：${patch.name}`);
    const { positions, normals, indices, min, max } = geometry(patch.faces);
    const attributes = { POSITION: append(positions, 'VEC3', 5126, 34962, { min, max }) };
    const primitive = { attributes, indices: append(indices, 'SCALAR', 5123, 34963) };
    if (patch.material) {
      attributes.NORMAL = append(normals, 'VEC3', 5126, 34962);
      primitive.material = document.materials.findIndex(({ name }) => name === patch.material);
      assert(primitive.material >= 0, patch.material);
    }
    const mesh = document.meshes.push({ name: patch.name, primitives: [primitive] }) - 1;
    const extras = { source_object: patch.name, ...(patch.material ? {} : { collider_kind: 'terrain' }) };
    const node = document.nodes.push({ name: patch.name, mesh, extras }) - 1;
    document.scenes[document.scene ?? 0].nodes.push(node);
    console.log(path, patch.name, patch.faces.length, '个三角面');
  }
  binary.push(Buffer.alloc((4 - offset % 4) % 4));
  const bin = Buffer.concat(binary);
  document.buffers[0].byteLength = bin.length;
  const encoded = Buffer.from(JSON.stringify(document));
  const json = Buffer.concat([encoded, Buffer.alloc((4 - encoded.length % 4) % 4, 0x20)]);
  const header = Buffer.alloc(12);
  header.writeUInt32LE(0x46546c67);
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(28 + json.length + bin.length, 8);
  const output = join(destination, path);
  mkdirSync(dirname(output), { recursive: true });
  writeFileSync(output, Buffer.concat([header, ...chunk(json, 'JSON'), ...chunk(bin, 'BIN\0')]), { flag: 'wx' });
}
