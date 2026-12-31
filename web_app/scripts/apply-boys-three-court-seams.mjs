import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const [source, destination, spec = join(dirname(fileURLToPath(import.meta.url)), 'data/boys-three-court-seams.json')] = process.argv.slice(2);
assert(source && destination && resolve(source) !== resolve(destination),
  '用法: node apply-boys-three-court-seams.mjs 输入资产目录 输出资产目录 [补片数据]');
const patches = JSON.parse(readFileSync(spec, 'utf8'));
const name = '男三区球场 · 场缘缝隙修补';
const geometry = new Map([
  ['zones/academies_v50.glb', 'visible'],
  ['colliders/academies_v50_collider.glb', 'physics'],
]);

function readGlb(path) {
  const file = readFileSync(path);
  assert.equal(file.toString('ascii', 0, 4), 'glTF', path);
  const chunkEnd = 20 + file.readUInt32LE(12);
  assert.equal(file.toString('ascii', chunkEnd + 4, chunkEnd + 8), 'BIN\0', path);
  return {
    json: JSON.parse(file.toString('utf8', 20, chunkEnd)),
    binary: file.subarray(chunkEnd + 8),
  };
}

function triangleNormal([a,b,c]) {
  const [ux,uy,uz] = b.map((v,i) => v-a[i]);
  const [vx,vy,vz] = c.map((v,i) => v-a[i]);
  const cross = [uy*vz-uz*vy, uz*vx-ux*vz, ux*vy-uy*vx];
  const len = Math.hypot(...cross);
  if (len < 1e-10) return null;
  return cross.map((v) => v / len);
}

function addPrimitive(key, data, visual, doc, append) {
  const position = [];
  const normal = [];
  const min = [Infinity,Infinity,Infinity];
  const max = [-Infinity,-Infinity,-Infinity];
  for (const face of data) {
    const direction = triangleNormal(face);
    if (!direction) continue;
    const reverse = direction[1] < 0;
    const points = reverse ? [face[0],face[2],face[1]] : face;
    for (const point of points) {
      for (let axis = 0; axis < 3; axis++) {
        const coordinate = point[axis];
        position.push(coordinate);
        min[axis] = Math.min(min[axis], coordinate);
        max[axis] = Math.max(max[axis], coordinate);
        if (visual) normal.push(reverse ? -direction[axis] : direction[axis]);
      }
    }
  }
  assert(position.length, '补片无有效三角面');
  const attributes = { POSITION: append(new Float32Array(position),'VEC3',5126,34962,{min,max}) };
  const indices = append(Uint16Array.from({length:position.length/3},(_,i) => i),'SCALAR',5123,34963);
  const primitive = { attributes, indices };
  if (visual) {
    attributes.NORMAL = append(new Float32Array(normal),'VEC3',5126,34962);
    const material = doc.materials.findIndex((choice) => choice.name === key);
    assert.notEqual(material, -1, `补片材质不存在 ${key}`);
    primitive.material = material;
  }
  return primitive;
}

function patchGlb(input, output, type) {
  const {json: doc, binary} = readGlb(input);
  assert(doc.nodes.some((node) => (node.extras?.source_object ?? node.name) === '男三区球场 · 连续边坡'),
    '当前 GLB 未包含实测球场边坡');
  assert(!doc.nodes.some((node) => (node.extras?.source_object ?? node.name) === name),
    '当前 GLB 已包含球场补片');
  assert.equal(doc.buffers.length, 1);
  const visuals = type === 'visible';
  const chunks = [binary];
  let offset = binary.length;
  function append(array, accessorType, componentType, target, limitations) {
    const extra = (4 - offset % 4) % 4;
    if (extra) chunks.push(Buffer.alloc(extra));
    offset += extra;
    const bufferView = doc.bufferViews.push({buffer:0, byteOffset:offset, byteLength:array.byteLength, target})-1;
    chunks.push(Buffer.from(array.buffer,array.byteOffset,array.byteLength));
    offset += array.byteLength;
    const count = array.length / (accessorType === 'VEC3' ? 3 : 1);
    return doc.accessors.push({bufferView, componentType, type:accessorType, count, ...limitations})-1;
  }
  const groups = new Map();
  for (const [material, points] of patches[type]) {
    const key = visuals ? material : '碰撞';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(points);
  }
  const primitives = [...groups].map(([key, faces]) => addPrimitive(key, faces, visuals, doc, append));
  const mesh = doc.meshes.push({name,primitives})-1;
  const node = doc.nodes.push({name,mesh,extras: {source_object: name, ...(visuals ? {} : {collider_kind:'terrain'})}})-1;
  doc.scenes[doc.scene ?? 0].nodes.push(node);
  const newBin = Buffer.concat([...chunks, Buffer.alloc((4 - offset % 4) % 4)]);
  doc.buffers[0].byteLength = newBin.length;
  const encoded = Buffer.from(JSON.stringify(doc));
  const json = Buffer.concat([encoded, Buffer.alloc((4 - encoded.length % 4) % 4,0x20)]);
  const header = Buffer.alloc(12);
  header.writeUInt32LE(0x46546c67);
  header.writeUInt32LE(2,4);
  header.writeUInt32LE(28+json.length+newBin.length,8);
  const chunk = (data,tag) => {
    const prefix = Buffer.alloc(8);
    prefix.writeUInt32LE(data.length);
    prefix.write(tag,4);
    return [prefix,data];
  };
  mkdirSync(dirname(output),{recursive:true});
  writeFileSync(output,Buffer.concat([header,...chunk(json,'JSON'),...chunk(newBin,'BIN\0')]));
  console.log(`${type} ${patches[type].length} 个三角面，${primitives.length} 组`);
}
for (const [path,type] of geometry) patchGlb(join(source,path), join(destination,path), type);
