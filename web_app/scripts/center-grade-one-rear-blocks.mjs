/** Center the two rear annexes on the measured Grade One corridor axis. */
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Matrix3, Matrix4, Quaternion, Vector3 } from 'three';
import { decodePrimitive, loadDracoDecoder, readGlb } from './optimize-web-assets.mjs';

const [source, destination] = process.argv.slice(2).map(value => resolve(value));
assert(source && destination && source !== destination,
  'Usage: node center-grade-one-rear-blocks.mjs INPUT_ASSETS NEW_OUTPUT_ASSETS');

const CORE = '19 高一学堂 · v50';
const ROOF = '高一学堂 · 两处后侧梯厕实拍外观';
const ANNEX = '高一学堂 · 后侧梯厕和跨廊屋顶';
const SLABS = '高一学堂 · 后廊厕所楼板';
const WINDOWS = '高一学堂 · 后侧楼梯间窄窗';
const corridorAxis = -17.774;
const eaves = [-25.068, -10.480];
const wingCenters = [-17.51, 17.27];
const walls = [-24.571, -10.977];
const corridor = [-19.930, -15.618];
const cos = .999390304;
const sin = .034913704;
const axis = new Vector3(cos, 0, -sin);
const transverse = new Vector3(sin, 0, cos);
const origin = new Vector3(-330, 0, 151);
const draco = await loadDracoDecoder();
const encoderPath = fileURLToPath(new URL('../node_modules/three/examples/jsm/libs/draco/gltf/draco_encoder.js', import.meta.url));
const encoderModule = { exports: {} };
new Function('module', 'exports', 'require', '__filename', '__dirname', readFileSync(encoderPath, 'utf8'))(
  encoderModule, encoderModule.exports, createRequire(import.meta.url), encoderPath, dirname(encoderPath),
);
const { api: encoderAPI } = await new Promise(done => encoderModule.exports({ onModuleLoaded: api => done({ api }) }));

function stationTransform(stations, q) {
  for (let i = 1; i < stations.length; i += 1) {
    const [start, targetStart] = stations[i - 1];
    const [end, targetEnd] = stations[i];
    if (q >= start && q <= end) {
      return targetStart + (q - start) * (targetEnd - targetStart) / (end - start);
    }
  }
  return q;
}

const roofStations = [[corridorAxis, corridorAxis], [-11.709, -11.964],
  [-11.596, -11.865], [-9.775, eaves[1]], [-9.76, -10.465]];
const toiletStations = [[-15.283, corridor[1] - .001], [-10.493, walls[1]], [-10.49, walls[1] + .003]];
const annexWallStations = [[-17.292, -17.292], [-15.283, corridor[1] - .001],
  [-10.669, -11.12], [-10.184, -10.965], [-8, -8]];
const rimStations = [[-25.2, -25.099], [-25.168, eaves[0]], [-24.571, -24.571]];
const halfBand = (value, min, max, fade) => Math.max(0, Math.min(1,
  (value - min + fade) / fade, (max + fade - value) / fade));

function mapQ(name, q, r, y) {
  if (name === ROOF && y >= 11.29) return stationTransform(roofStations, q);
  if (name === ANNEX) return stationTransform(toiletStations, q);
  if (name !== CORE) return q;
  // The imported shell also carries old toilet-side trim below the new cap.
  // Constrain the correction to the measured annexes and preserve the rear
  // corridor deck and its junctions with the classroom wings.
  const weight = Math.max(halfBand(r, -23.25, -11.75, .22), halfBand(r, 11.48, 23.03, .22));
  if (!weight) return q;
  const mapped = q < -24.571 && y >= 11.29 ? stationTransform(rimStations, q)
    : stationTransform(annexWallStations, q);
  return q + weight * (mapped - q);
}

function meshTransform(node) {
  return node.matrix ? new Matrix4().fromArray(node.matrix) : new Matrix4().compose(
    new Vector3(...(node.translation ?? [0, 0, 0])),
    new Quaternion(...(node.rotation ?? [0, 0, 0, 1])),
    new Vector3(...(node.scale ?? [1, 1, 1])),
  );
}

function board(x, y, z) {
  return origin.clone().addScaledVector(axis, x).addScaledVector(transverse, z).add(new Vector3(0, y, 0));
}

function boxes(details) {
  const positions = [];
  const normals = [];
  const indices = [];
  for (const [low, high, y0, y1, r0, r1] of details) {
    const a = board(low, y0, r0);
    const b = board(high, y0, r0);
    const c = board(high, y0, r1);
    const d = board(low, y0, r1);
    const e = board(low, y1, r0);
    const f = board(high, y1, r0);
    const g = board(high, y1, r1);
    const h = board(low, y1, r1);
    for (const [p0, p1, p2, p3] of [[a,b,c,d],[e,h,g,f],[a,e,f,b],[b,f,g,c],[c,g,h,d],[d,h,e,a]]) {
      const normal = p1.clone().sub(p0).cross(p2.clone().sub(p0)).normalize();
      const offset = positions.length / 3;
      for (const point of [p0, p1, p2, p3]) {
        positions.push(...point);
        normals.push(...normal);
      }
      indices.push(offset, offset + 1, offset + 2, offset, offset + 2, offset + 3);
    }
  }
  return { positions: Float32Array.from(positions), normals: Float32Array.from(normals), indices: Uint32Array.from(indices) };
}

function windowBoxes(levels) {
  const surround = [];
  const glazing = [];
  const face = walls[0];
  for (const center of wingCenters) for (const y of levels) {
    const y0 = y + 2.42, y1 = y + 2.88;
    const r0 = center - .63, r1 = center + .63;
    surround.push(
      [face - .105, face + .046, y0 - .045, y0 + .015, r0 - .04, r1 + .04],
      [face - .085, face + .046, y1 - .025, y1 + .025, r0 - .04, r1 + .04],
      [face - .085, face + .046, y0 + .015, y1 - .025, r0 - .04, r0 + .03],
      [face - .085, face + .046, y0 + .015, y1 - .025, r1 - .03, r1 + .04],
      [face - .073, face + .046, y0 + .015, y1 - .025, center - .014, center + .014],
    );
    glazing.push([face - .062, face + .021, y0 + .014, y1 - .024, r0 + .029, r1 - .029]);
  }
  return [surround, glazing];
}

function convert(relativePath, levels, isCollider) {
  const { gltf, bin } = readGlb(resolve(source, relativePath));
  const chunks = [bin];
  let bytes = bin.length;
  const seen = new Set();
  const moved = {};
  function append(chunk, target) {
    assert.equal(bytes % 4, 0);
    const bufferView = gltf.bufferViews.push({ buffer:0, byteOffset:bytes, byteLength:chunk.length,
      ...(target ? { target } : {}) }) - 1;
    chunks.push(chunk);
    const padding = (4 - chunk.length % 4) % 4;
    if (padding) chunks.push(Buffer.alloc(padding));
    bytes += chunk.length + padding;
    return bufferView;
  }

  function accessor(values, size, bufferView, withBounds) {
    const info = { bufferView, componentType: values instanceof Uint32Array ? 5125 : 5126,
      count: values.length / size, type: size === 1 ? 'SCALAR' : 'VEC' + size };
    if (withBounds) {
      info.min = Array(size).fill(Infinity);
      info.max = Array(size).fill(-Infinity);
      for (let i = 0; i < values.length; i += 1) {
        const axisIndex = i % size;
        info.min[axisIndex] = Math.min(info.min[axisIndex], values[i]);
        info.max[axisIndex] = Math.max(info.max[axisIndex], values[i]);
      }
    }
    return gltf.accessors.push(info) - 1;
  }

  function rawAccessor(values, size, target, withBounds) {
    const chunk = Buffer.from(values.buffer, values.byteOffset, values.byteLength);
    return accessor(values, size, append(chunk, target), withBounds);
  }

  function collisionPrimitive(positions, indices) {
    const array = new encoderAPI.DracoInt8Array();
    const mesh = new encoderAPI.Mesh();
    const builder = new encoderAPI.MeshBuilder();
    const encoder = new encoderAPI.Encoder();
    try {
      builder.AddFacesToMesh(mesh, indices.length / 3, indices);
      const position = builder.AddFloatAttributeToMesh(mesh, encoderAPI.POSITION, positions.length / 3, 3, positions);
      encoder.SetSpeedOptions(7, 5);
      encoder.SetAttributeQuantization(encoderAPI.POSITION, 22);
      const size = encoder.EncodeMeshToDracoBuffer(mesh, array);
      assert(size > 0, 'Collision compression failed');
      const compressed = Buffer.alloc(size);
      for (let i = 0; i < size; i += 1) compressed[i] = array.GetValue(i);
      return {
        attributes: { POSITION: accessor(positions, 3, undefined, true) },
        indices: accessor(indices, 1, undefined, false),
        extensions: { KHR_draco_mesh_compression: { bufferView: append(compressed), attributes: { POSITION: position } } },
      };
    } finally {
      for (const object of [encoder, builder, mesh, array]) encoderAPI.destroy(object);
    }
  }

  function primitive(positions, normals, indices, uvSets, original = {}) {
    if (isCollider) return collisionPrimitive(positions, indices);
    const attributes = { POSITION: rawAccessor(positions, 3, 34962, true) };
    if (normals) attributes.NORMAL = rawAccessor(normals, 3, 34962, false);
    for (const [name, uvs] of uvSets) attributes[name] = rawAccessor(uvs, 2, 34962, false);
    const result = { ...original, attributes, indices: rawAccessor(indices, 1, 34963, false) };
    delete result.extensions;
    return result;
  }

  function reshape(part, matrix, nodeName) {
    const { positions, normals, indices } = decodePrimitive(draco, gltf, bin, part);
    const inverse = matrix.clone().invert();
    const normalToWorld = new Matrix3().getNormalMatrix(matrix);
    const normalToLocal = new Matrix3().getNormalMatrix(inverse);
    const point = new Vector3(), normal = new Vector3();
    let updated = 0;
    for (let i = 0; i < positions.length; i += 3) {
      point.fromArray(positions, i).applyMatrix4(matrix).sub(origin);
      const q = point.dot(axis), r = point.dot(transverse), y = point.y;
      const next = mapQ(nodeName, q, r, y);
      if (Math.abs(next - q) < 1e-6) continue;
      point.add(origin).addScaledVector(axis, next - q).applyMatrix4(inverse).toArray(positions, i);
      updated += 1;
      if (!normals) continue;
      const dq = .003;
      const slope = (mapQ(nodeName, q + dq, r, y) - mapQ(nodeName, q - dq, r, y)) / (2 * dq);
      const crossSlope = (mapQ(nodeName, q, r + dq, y) - mapQ(nodeName, q, r - dq, y)) / (2 * dq);
      normal.fromArray(normals, i).applyMatrix3(normalToWorld);
      const nextNormalQ = normal.dot(axis) / slope;
      normal.addScaledVector(axis, nextNormalQ - normal.dot(axis))
        .addScaledVector(transverse, -nextNormalQ * crossSlope);
      normal.applyMatrix3(normalToLocal).normalize().toArray(normals, i);
    }
    if (!updated) return part;
    const supported = key => key === 'POSITION' || key === 'NORMAL' || /^TEXCOORD_\d+$/u.test(key);
    assert(Object.keys(part.attributes).every(supported), `Unsupported vertex attributes at ${nodeName}`);
    const uvSets = isCollider ? [] : Object.keys(part.attributes).filter(key => key.startsWith('TEXCOORD_'))
      .map(key => [key, decodePrimitive(draco, gltf, bin, part, key).uvs]);
    moved[nodeName] = (moved[nodeName] ?? 0) + updated;
    return primitive(positions, normals, indices, uvSets, part);
  }

  const roots = gltf.scenes[gltf.scene ?? 0].nodes;
  function visit(index, parent) {
    const node = gltf.nodes[index];
    const matrix = meshTransform(node).premultiply(parent);
    const name = node.extras?.source_object ?? node.name;
    if (name === CORE || name === ANNEX || name === ROOF) {
      assert(!seen.has(name), `Duplicate ${name}`);
      seen.add(name);
      const mesh = gltf.meshes[node.mesh];
      mesh.primitives = mesh.primitives.map(part => reshape(part, matrix, name));
    }
    for (const child of node.children ?? []) visit(child, matrix);
  }
  for (const index of roots) visit(index, new Matrix4());
  assert(moved[CORE] >= 100 && moved[ANNEX] >= 100 && (isCollider || moved[ROOF] >= 100),
    'The measured Grade One rear annex geometry has changed: ' + JSON.stringify(moved));

  function attach(name, batches) {
    const primitives = batches.map(({ details, materialName }) => {
      const material = gltf.materials?.findIndex(item => item.name === materialName);
      assert(isCollider || material >= 0, 'Missing finish: ' + materialName);
      const { positions, normals, indices } = boxes(details);
      return primitive(positions, normals, indices, [], isCollider ? {} : { material });
    });
    const mesh = gltf.meshes.push({ name, primitives }) - 1;
    roots.push(gltf.nodes.push({ name, mesh,
      extras:{ source_object:name, source_collection:'12  湖畔 · 教学区与场馆' } }) - 1);
  }

  const slabs = wingCenters.flatMap(center => levels.map(y =>
    [corridor[1], walls[1], y - .19, y, center - 2.48, center + 2.48]));
  attach(SLABS, [{ details:slabs, materialName:'高二前翼 · 浅色混凝土' }]);
  if (!isCollider) {
    const [surround, glazing] = windowBoxes(levels);
    attach(WINDOWS, [
      { details:surround, materialName:'高一后侧梯厕 · 暖白山花与窗沿' },
      { details:glazing, materialName:'高一后侧梯厕 · 深灰凹窗' },
    ]);
  }

  gltf.buffers[0].byteLength = bytes;
  const json = Buffer.from(JSON.stringify(gltf));
  const padding = Buffer.alloc((4 - json.length % 4) % 4, 32);
  const header = Buffer.alloc(20), binHeader = Buffer.alloc(8);
  header.write('glTF');
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(28 + json.length + padding.length + bytes, 8);
  header.writeUInt32LE(json.length + padding.length, 12);
  header.write('JSON', 16);
  binHeader.writeUInt32LE(bytes, 0);
  binHeader.write('BIN\0', 4);
  const output = resolve(destination, relativePath);
  mkdirSync(dirname(output), { recursive:true });
  writeFileSync(output, Buffer.concat([header, json, padding, binHeader, ...chunks]), { flag:'wx' });
  console.log(relativePath, moved);
}

const data = JSON.parse(readFileSync(resolve(source, 'landmarks.json'), 'utf8'));
const rear = data.local_revision.grade_one_rear_stair_toilet;
assert(rear?.floor_levels_m?.length === 3 && !rear.alignment, 'Expected the previous three-level rear annex');
convert('zones/academies_v50.glb', rear.floor_levels_m, false);
convert('colliders/academies_v50_collider.glb', rear.floor_levels_m, true);
rear.alignment = {
  corridor_axis_q_m: corridorAxis,
  axis_origin_xz_m: [origin.x, origin.z],
  q_direction_xz: [axis.x, axis.z],
  roof_eaves_q_m: eaves,
  end_walls_q_m: walls,
  hallway_doors_q_m: corridor,
  cross_corridor_width_m: +(corridor[1] - corridor[0]).toFixed(3),
  room_depth_each_side_m: +(corridor[0] - walls[0]).toFixed(3),
  roof_node: ROOF,
  annex_node: ANNEX,
  slab_node: SLABS,
  section_centres_r_m: wingCenters,
};
rear.layout = '两处梯厕各自以后廊轴线居中等分，绿瓦屋顶横跨后廊。厕所靠院，楼梯靠外。';
writeFileSync(resolve(destination, 'landmarks.json'), JSON.stringify(data, null, 2) + '\n', { flag:'wx' });
