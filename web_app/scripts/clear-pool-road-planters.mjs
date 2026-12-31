/** Remove two obsolete tree planters stranded on the road behind Qingling Gym. */
import assert from 'node:assert/strict';
import { mkdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const [sourceArg, outputArg, webAppArg] = process.argv.slice(2);
assert(outputArg, '用法：node clear-pool-road-planters.mjs 输入.glb 输出.glb [web_app目录]');
const source = resolve(sourceArg);
const output = resolve(outputArg);
assert.notEqual(output, source, '输出需使用独立路径');
const webApp = webAppArg ? resolve(webAppArg) : dirname(fileURLToPath(new URL('../package.json', import.meta.url)));
const { readGlb, decodePrimitive, loadDracoDecoder } = await import(pathToFileURL(join(webApp, 'scripts/optimize-web-assets.mjs')));

const target = 'O6 · 两馆林荫步道 · 细部';
// The garden's middle row overlaps the equipped two-way campus road. Keep the
// adjacent two rows, three other trees, and side-walk edging in the same node.
const materialNames = new Set(['O6 · 草坪', 'O6 · 檐底', 'O6 · 树影', 'O6 · 新叶']);
const footprint = { minX: -331.2, maxX: -324.25, minZ: -15.5, maxZ: 3.2 };
const { gltf, bin } = readGlb(source);
assert(gltf.buffers?.length === 1 && !gltf.buffers[0].uri, '预期单内嵌缓冲区');
const roots = gltf.scenes[gltf.scene ?? 0].nodes.map((index) => gltf.nodes[index]);
const matches = roots.filter((node) => node.extras?.source_object === target);
assert.equal(matches.length, 1, '应只有一个现行林荫步道细部节点');
const [node] = matches;
assert(!['matrix', 'rotation', 'translation', 'scale'].some((key) => key in node), '树池节点坐标应已在世界空间');
assert.equal(gltf.nodes.filter(({ mesh }) => mesh === node.mesh).length, 1, '树池网格不得与其他节点共用');

const draco = await loadDracoDecoder();
const originalBinary = Buffer.from(bin);
const binaryParts = [originalBinary];
let binaryLength = originalBinary.length;

function appendAttribute(array, type, componentType, target, bounds) {
  const padding = (4 - binaryLength % 4) % 4;
  if (padding) {
    binaryParts.push(Buffer.alloc(padding));
    binaryLength += padding;
  }
  const bytes = Buffer.from(array.buffer, array.byteOffset, array.byteLength);
  const bufferView = gltf.bufferViews.push({ buffer: 0, byteOffset: binaryLength, byteLength: bytes.length, target }) - 1;
  binaryParts.push(bytes);
  binaryLength += bytes.length;
  return gltf.accessors.push({ bufferView, componentType, count: array.length / (type === 'VEC3' ? 3 : 1), type, ...bounds }) - 1;
}

const seen = new Set();
const touched = [];
const mesh = gltf.meshes[node.mesh];
for (const primitive of mesh.primitives) {
  const material = gltf.materials[primitive.material].name;
  if (!materialNames.has(material)) continue;
  assert(!seen.has(material), `树池节点内材质图元重复 ${material}`);
  seen.add(material);
  assert.deepEqual(Object.keys(primitive.attributes).sort(), ['NORMAL', 'POSITION']);
  assert.equal(primitive.mode ?? 4, 4);
  assert.deepEqual(Object.keys(primitive.extensions ?? {}).filter((name) => name !== 'KHR_draco_mesh_compression'), []);
  const { positions, normals, indices } = decodePrimitive(draco, gltf, bin, primitive);
  assert(positions?.length === normals?.length && indices.length % 3 === 0);

  const inside = new Uint8Array(positions.length / 3);
  for (let vertex = 0; vertex < inside.length; vertex += 1) {
    const x = positions[3 * vertex];
    const z = positions[3 * vertex + 2];
    inside[vertex] = Number(x >= footprint.minX && x <= footprint.maxX && z >= footprint.minZ && z <= footprint.maxZ);
  }

  const remap = new Map();
  const keptPositions = [];
  const keptNormals = [];
  const keptIndices = [];
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  let removed = 0;
  for (let offset = 0; offset < indices.length; offset += 3) {
    const face = indices.slice(offset, offset + 3);
    const insideCount = face.reduce((count, vertex) => count + inside[vertex], 0);
    assert([0, 3].includes(insideCount), `裁切边界穿过树池图元的三角面 ${material}`);
    if (insideCount === 3) {
      removed += 1;
      continue;
    }
    for (const vertex of face) {
      if (!remap.has(vertex)) {
        remap.set(vertex, remap.size);
        for (let axis = 0; axis < 3; axis += 1) {
          const value = positions[3 * vertex + axis];
          keptPositions.push(value);
          keptNormals.push(normals[3 * vertex + axis]);
          min[axis] = Math.min(min[axis], value);
          max[axis] = Math.max(max[axis], value);
        }
      }
      keptIndices.push(remap.get(vertex));
    }
  }
  assert(removed > 0 && removed < indices.length / 2 / 3, `预期这里只去除少数图元面 ${material}`);
  assert(remap.size <= 65536, material);
  primitive.attributes.POSITION = appendAttribute(new Float32Array(keptPositions), 'VEC3', 5126, 34962, { min, max });
  primitive.attributes.NORMAL = appendAttribute(new Float32Array(keptNormals), 'VEC3', 5126, 34962);
  primitive.indices = appendAttribute(new Uint16Array(keptIndices), 'SCALAR', 5123, 34963);
  delete primitive.extensions;
  touched.push({ material, removed_triangles: removed, remaining_triangles: keptIndices.length / 3 });
}
assert.deepEqual(seen, materialNames, '树池细部材质与取证模型吻合');

const binary = Buffer.concat(binaryParts);
gltf.buffers[0].byteLength = binary.length;
const json = Buffer.from(JSON.stringify(gltf));
const jsonPadding = (4 - json.length % 4) % 4;
const binaryPadding = (4 - binary.length % 4) % 4;
const header = Buffer.alloc(20);
const binHeader = Buffer.alloc(8);
header.write('glTF');
header.writeUInt32LE(2, 4);
header.writeUInt32LE(header.length + json.length + jsonPadding + binHeader.length + binary.length + binaryPadding, 8);
header.writeUInt32LE(json.length + jsonPadding, 12);
header.write('JSON', 16);
binHeader.writeUInt32LE(binary.length + binaryPadding);
binHeader.write('BIN\0', 4);
mkdirSync(dirname(output), { recursive: true });
writeFileSync(output, Buffer.concat([header, json, Buffer.alloc(jsonPadding, 0x20), binHeader, binary, Buffer.alloc(binaryPadding)]), { flag: 'wx' });

console.log(JSON.stringify({ source_object: target, bounds_xz_m: footprint, primitives: touched }));
