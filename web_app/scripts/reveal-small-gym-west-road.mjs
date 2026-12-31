import assert from 'node:assert/strict';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const [mode, app, source, exchange, destination] = process.argv.slice(2);
assert(['decode', 'encode'].includes(mode) && app && source && exchange);
const { readGlb, decodePrimitive, loadDracoDecoder } = await import(pathToFileURL(join(app, 'scripts/optimize-web-assets.mjs')));
const { Matrix4, Quaternion, Vector3 } = await import(pathToFileURL(join(app, 'node_modules/three/build/three.module.js')));
const draco = await loadDracoDecoder();

const terrain = 'zones/zone_01_heritage_core.glb';
const modern = 'zones/zone_02_campus_modern.glb';
const foliage = 'zones/zone_03_foliage.glb';
const files = [terrain, modern, foliage];
const materials = {
  '校园轮廓 · 近似边界': [/^校园 · 草木$/u],
};
const gradeOneParking = /^林荫车位 · (?:透水铺地与限位挡$|(?:轿车|旅行车)\.\d+$)/u;
const westGateTreeBatch = 'Foliage_黄槐_-3_-1_0';

function walk(gltf, visit) {
  function node(index, parent) {
    const item = gltf.nodes[index];
    const transform = item.matrix ? new Matrix4().fromArray(item.matrix) : new Matrix4().compose(
      new Vector3(...(item.translation ?? [0, 0, 0])),
      new Quaternion(...(item.rotation ?? [0, 0, 0, 1])),
      new Vector3(...(item.scale ?? [1, 1, 1])),
    );
    transform.premultiply(parent);
    visit(item, index, transform);
    for (const child of item.children ?? []) node(child, transform);
  }
  for (const root of gltf.scenes[gltf.scene ?? 0].nodes) node(root, new Matrix4());
}

function roles(name, mat) {
  if (name === '复核路网 · 沥青路面') return 'asphalt';
  if (name === westGateTreeBatch) return 'tree';
  if (materials[name]?.some(regex => regex.test(mat))) return 'terrain';
  return null;
}

if (mode === 'decode') {
  const asphalt = [];
  const covers = [];
  const parking = [];
  for (const rel of files) {
    const { gltf, bin } = readGlb(join(source, rel));
    walk(gltf, (node, index, transform) => {
      const name = node.extras?.source_object ?? node.name ?? '';
      const mesh = gltf.meshes[node.mesh];
      if (!mesh) return;
      if (gradeOneParking.test(name)) {
        assert.equal(rel, modern);
        parking.push({ rel, index, name });
        return;
      }
      for (const [position, primitive] of mesh.primitives.entries()) {
        const material = gltf.materials[primitive.material]?.name ?? '';
        const role = roles(name, material);
        if (!role) continue;
        const { positions, normals, indices } = decodePrimitive(draco, gltf, bin, primitive);
        assert(transform.equals(new Matrix4()), name + ' 的几何不在世界坐标');
        assert.deepEqual(Object.keys(primitive.attributes).sort(), ['NORMAL', 'POSITION']);
        const data = { positions: Array.from(positions), indices: Array.from(indices) };
        if (role === 'asphalt') asphalt.push(data);
        else covers.push({ rel, index, mesh: node.mesh, name, position, material, role, normals: Array.from(normals), ...data });
      }
    });
  }
  assert.equal(parking.length, 15, '检查高一旁停车铺地与装饰车辆');
  writeFileSync(exchange, JSON.stringify({ asphalt, covers, parking }));
} else {
  assert(destination && destination !== source);
  const { covers, parking } = JSON.parse(readFileSync(exchange));
  for (const rel of files) {
    const { gltf, bin } = readGlb(join(source, rel));
    const output = [];
    let offset = bin.length;
    function addAccessor(type, values, target, bounds = {}) {
      const scalar = type === 'SCALAR';
      const array = scalar ? Uint32Array.from(values) : Float32Array.from(values);
      const bytes = Buffer.from(array.buffer, array.byteOffset, array.byteLength);
      const bufferView = gltf.bufferViews.push({ buffer: 0, byteOffset: offset, byteLength: bytes.length, target }) - 1;
      offset += bytes.length;
      output.push(bytes);
      return gltf.accessors.push({ bufferView, componentType: scalar ? 5125 : 5126, count: scalar ? array.length : array.length / 3, type, ...bounds }) - 1;
    }
    for (const patch of covers.filter(item => item.rel === rel)) {
      const { mesh, position, positions, normals, indices } = patch;
      assert.equal(gltf.nodes[patch.index].mesh, mesh);
      const primitives = gltf.meshes[mesh].primitives;
      const original = primitives[position];
      assert.equal(gltf.materials[original.material].name, patch.material);
      const min = [Infinity, Infinity, Infinity];
      const max = [-Infinity, -Infinity, -Infinity];
      positions.forEach((value, index) => {
        min[index % 3] = Math.min(value, min[index % 3]);
        max[index % 3] = Math.max(value, max[index % 3]);
      });
      primitives[position] = {
        material: original.material,
        mode: 4,
        attributes: {
          POSITION: addAccessor('VEC3', positions, 34962, { min, max }),
          NORMAL: addAccessor('VEC3', normals, 34962),
        },
        indices: addAccessor('SCALAR', indices, 34963),
      };
    }
    const removed = new Set();
    for (const item of parking.filter(object => object.rel === rel)) {
      assert.equal(gltf.nodes[item.index].extras?.source_object ?? gltf.nodes[item.index].name, item.name);
      assert(!gltf.nodes[item.index].children?.length, item.name);
      removed.add(item.index);
    }
    for (const scene of gltf.scenes) scene.nodes = scene.nodes.filter(index => !removed.has(index));
    for (const node of gltf.nodes) {
      if (node.children) node.children = node.children.filter(index => !removed.has(index));
    }
    gltf.buffers[0].byteLength = offset;
    const graph = Buffer.from(JSON.stringify(gltf));
    const json = Buffer.concat([graph, Buffer.alloc((4 - graph.length % 4) % 4, 0x20)]);
    const header = Buffer.alloc(12);
    header.writeUInt32LE(0x46546c67, 0);
    header.writeUInt32LE(2, 4);
    header.writeUInt32LE(12 + 8 + json.length + 8 + offset, 8);
    const chunk = (length, tag) => {
      const data = Buffer.alloc(8);
      data.writeUInt32LE(length, 0);
      data.writeUInt32LE(tag, 4);
      return data;
    };
    mkdirSync(join(destination, 'zones'), { recursive: true });
    writeFileSync(join(destination, rel), Buffer.concat([header, chunk(json.length, 0x4e4f534a), json, chunk(offset, 0x004e4942), bin, ...output]), { flag: 'wx' });
  }
}
