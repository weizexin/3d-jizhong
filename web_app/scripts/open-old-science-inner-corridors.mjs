/** Open the Old Science Hall galleries along the recessed courtyard edge. */
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { Vector2, Vector3 } from 'three';
import { decodePrimitive, loadDracoDecoder, readGlb } from './optimize-web-assets.mjs';

const [input, output] = process.argv.slice(2);
assert(input && output && resolve(input) !== resolve(output),
  'Usage: node open-old-science-inner-corridors.mjs INPUT_ASSETS NEW_OUTPUT_ASSETS');

const data = JSON.parse(readFileSync(resolve(input, 'landmarks.json'), 'utf8'));
const hall = data.local_revision.old_science_hall;
const levels = data.local_revision.qingling_square.old_science_floor_elevations_m;
const outline = hall.survey_outline_blender.map(([x, planY]) => new Vector2(x, -planY));
assert.equal(outline.length, 12);
assert.equal(levels.length, 5);
assert(!hall.inner_corridors, 'The source already has open galleries');

const OUTSIDE = '旧科学馆 · 五层 · 红砖外壳、楼板和屋顶';
const TRIM = '旧科学馆 · 五层 · 门廊、窗框与楼梯栏杆';
const LAB = '旧科学馆 · 五层 · 机房和内隔墙';
const GALLERY = '旧科学馆 · 内廊半高红砖栏墙';
const BRICK = '旧科学馆 · 五层 · 红砖';
const TEXTURED_BRICK = BRICK + ' · 立面材质';
const RECESSED = [5, 6, 7, 8, 9];
const parapetHeight = 1.08;
const beamHeight = .24;
const pierWidth = .40;
const deskMoves = [[34.52, .66], [32.43, .18]];
const roof = hall.roof_access_m;
const slabs = [...levels, roof];
const draco = await loadDracoDecoder();

function corridorEdges(translation) {
  return RECESSED.map(index => {
    const start = outline[index].clone().sub(translation);
    const end = outline[(index + 1) % outline.length].clone().sub(translation);
    const delta = end.clone().sub(start);
    const length = delta.length();
    const tangent = delta.divideScalar(length);
    return { index, start, length, tangent, outward:new Vector2(-tangent.y, tangent.x) };
  });
}

function clippedFace(points, removeDetail, galleryEdges) {
  const heights = points.map(p => p.y);
  if (Math.min(...heights) < levels[0] - .016 || Math.max(...heights) > roof + .016) return false;
  // Structural geometry in the collider also contains the full floor plates.
  if (!removeDetail && slabs.some(level => heights.every(y => y >= level - .225 && y <= level + .016))) {
    return false;
  }
  return galleryEdges.some(({ start, length, tangent, outward }) => points.every(({ x, z }) => {
    const delta = new Vector2(x - start.x, z - start.y);
    const station = delta.dot(tangent);
    const setback = delta.dot(outward);
    return station >= -.014 && station <= length + .014 &&
      setback >= -.278 && setback <= (removeDetail ? .098 : .028);
  }));
}

function brickGeometry(galleryEdges) {
  const positions = [];
  const normals = [];
  const uvs = [];
  const sideIndices = [];
  const capIndices = [];

  function horizontalPoint(edge, station, setback) {
    const point = edge.start.clone().addScaledVector(edge.tangent, station);
    const adjacent = station === 0 ? galleryEdges.find(item => item.index === edge.index - 1)
      : station === edge.length ? galleryEdges.find(item => item.index === edge.index + 1) : undefined;
    if (!adjacent) return point.addScaledVector(edge.outward, setback);
    const bisector = edge.outward.clone().add(adjacent.outward);
    return point.addScaledVector(bisector, setback / (1 + edge.outward.dot(adjacent.outward)));
  }

  function box(edge, start, end, bottom, top) {
    const inner = -.250;
    const outer = .010;
    const base = [horizontalPoint(edge, start, inner), horizontalPoint(edge, end, inner),
      horizontalPoint(edge, end, outer), horizontalPoint(edge, start, outer)];
    const points = [bottom, top].flatMap(y => base.map(point => new Vector3(point.x, y, point.y)));
    const faces = [[0,1,2,3], [4,7,6,5], [0,4,5,1], [1,5,6,2], [2,6,7,3], [3,7,4,0]];
    for (const [face, ids] of faces.entries()) {
      const corners = ids.map(id => points[id]);
      const normal = corners[1].clone().sub(corners[0]).cross(corners[2].clone().sub(corners[0])).normalize();
      const offset = positions.length / 3;
      const texAxis = new Vector3(-normal.z, 0, normal.x);
      for (const p of corners) {
        positions.push(p.x, p.y, p.z);
        normals.push(normal.x, normal.y, normal.z);
        uvs.push(p.dot(texAxis) / .96, -p.y / .84);
      }
      const indices = face < 2 ? capIndices : sideIndices;
      indices.push(offset, offset+1, offset+2, offset, offset+2, offset+3);
    }
  }

  for (const edge of galleryEdges) {
    for (const [index, floor] of levels.entries()) {
      const beam = slabs[index + 1] - beamHeight;
      box(edge, 0, edge.length, floor, floor + parapetHeight);
      box(edge, 0, edge.length, beam, slabs[index + 1]);
      const bays = Math.max(1, Math.round(edge.length / 3.34));
      for (let i = 0; i <= bays; i += 1) {
        const q = edge.length * i / bays;
        box(edge, Math.max(0, q - pierWidth / 2), Math.min(edge.length, q + pierWidth / 2),
          floor + parapetHeight, beam);
      }
    }
  }
  return { positions: Float32Array.from(positions), normals: Float32Array.from(normals),
    uvs: Float32Array.from(uvs), sideIndices, capIndices };
}

function editAsset(relativePath, physical) {
  const { gltf, bin } = readGlb(resolve(input, relativePath));
  const roots = gltf.scenes[gltf.scene ?? 0].nodes;
  const fromSource = node => node.extras?.source_object ?? node.name;
  const selected = roots.map(i => gltf.nodes[i]).filter(node => [OUTSIDE, TRIM, LAB].includes(fromSource(node)));
  assert.equal(selected.length, physical ? 2 : 3, 'Expected the original science hall shell, window trim and lab');
  const shell = selected.find(node => fromSource(node) === OUTSIDE);
  assert(shell.matrix?.length === 16 && shell.matrix[0] === 1 && shell.matrix[5] === 1 && shell.matrix[10] === 1,
    'Old Science Hall must retain its model orientation');
  // The survey outline already includes the node's site relocation.
  const galleryEdges = corridorEdges(new Vector2(shell.matrix[12], shell.matrix[14]));
  const chunks = [bin];
  let length = bin.length;

  function rawAccessor(values, components, target, includeBounds = false) {
    const bytes = Buffer.from(values.buffer, values.byteOffset, values.byteLength);
    assert.equal(length % 4, 0);
    const bufferView = gltf.bufferViews.push({ buffer:0, byteOffset:length, byteLength:bytes.length, target }) - 1;
    chunks.push(bytes);
    length += bytes.length;
    const componentType = values instanceof Uint32Array ? 5125 : 5126;
    const metadata = { bufferView, componentType, count:values.length / components,
      type:components === 1 ? 'SCALAR' : 'VEC' + components };
    if (includeBounds) {
      metadata.min = Array(components).fill(Infinity);
      metadata.max = Array(components).fill(-Infinity);
      values.forEach((value, i) => {
        const component = i % components;
        metadata.min[component] = Math.min(metadata.min[component], value);
        metadata.max[component] = Math.max(metadata.max[component], value);
      });
    }
    return gltf.accessors.push(metadata) - 1;
  }

  function attributes(geometry) {
    const result = { POSITION:rawAccessor(geometry.positions, 3, 34962, true) };
    if (!physical && geometry.normals) result.NORMAL = rawAccessor(geometry.normals, 3, 34962);
    if (!physical && geometry.uvs) result.TEXCOORD_0 = rawAccessor(geometry.uvs, 2, 34962);
    return result;
  }

  const removals = new Map();
  let movedDeskVertices = 0;
  for (const node of selected) {
    const source = fromSource(node);
    const detail = source === TRIM;
    assert.deepEqual(node.matrix, shell.matrix);
    const mesh = gltf.meshes[node.mesh];
    mesh.primitives = mesh.primitives.flatMap(part => {
      if (source === LAB) {
        const geometry = decodePrimitive(draco, gltf, bin, part, 'TEXCOORD_0');
        let moved = 0;
        for (let i = 0; i < geometry.positions.length; i += 3) {
          const [x, height, z] = geometry.positions.subarray(i, i + 3);
          if (x < -144.50 || x > -143.42 || !levels.some(level => height >= level - .005 && height <= level + 1.21)) continue;
          const station = deskMoves.find(([y]) => Math.abs(z + y) < .67);
          if (!station) continue;
          geometry.positions[i + 2] += station[1];
          moved += 1;
        }
        if (!moved) return [part];
        movedDeskVertices += moved;
        const result = { ...part, attributes:attributes(geometry),
          indices:rawAccessor(geometry.indices, 1, 34963) };
        delete result.extensions;
        return [result];
      }
      const materialName = gltf.materials?.[part.material]?.name;
      if (!physical && ![BRICK, TEXTURED_BRICK, ...['门窗金属','玻璃','浅色混凝土'].map(v => '旧科学馆 · 五层 · ' + v)]
        .includes(materialName)) return [part];
      const geometry = decodePrimitive(draco, gltf, bin, part, 'TEXCOORD_0');
      const { positions, indices } = geometry;
      const kept = [];
      for (let i = 0; i < indices.length; i += 3) {
        const triangle = Array.from(indices.subarray(i, i + 3));
        const points = triangle.map(vertex => new Vector3().fromArray(positions, 3 * vertex));
        if (!clippedFace(points, detail, galleryEdges)) kept.push(...triangle);
      }
      if (kept.length === indices.length) return [part];
      const key = materialName ?? '结构碰撞';
      removals.set(key, (removals.get(key) ?? 0) + (indices.length - kept.length)/3);
      if (!kept.length) return [];
      const result = { ...part, indices:rawAccessor(Uint32Array.from(kept), 1, 34963) };
      if (part.extensions?.KHR_draco_mesh_compression) {
        result.attributes = attributes(geometry);
        delete result.extensions;
      }
      return [result];
    });
  }
  assert(physical ? removals.get('结构碰撞') > 100 : removals.get(BRICK) > 100 &&
    removals.get('旧科学馆 · 五层 · 玻璃') > 100 && removals.get('旧科学馆 · 五层 · 门窗金属') > 100,
  'Failed to identify the original glazed facade triangles: ' + JSON.stringify(Object.fromEntries(removals)));
  assert(movedDeskVertices >= (physical ? 80 : 300), 'Failed to identify the desk groups behind the west lab door');

  const brick = brickGeometry(galleryEdges);
  const galleryAttributes = attributes(brick);
  const parts = physical ? [[brick.sideIndices.concat(brick.capIndices), null]] :
    [[brick.sideIndices, TEXTURED_BRICK], [brick.capIndices, BRICK]];
  const primitives = parts.map(([indices, finish]) => {
    const primitive = { attributes:galleryAttributes, indices:rawAccessor(Uint32Array.from(indices), 1, 34963) };
    if (finish) {
      primitive.material = gltf.materials.findIndex(material => material.name === finish);
      assert(primitive.material >= 0);
    }
    return primitive;
  });
  const mesh = gltf.meshes.push({ name:GALLERY, primitives }) - 1;
  const extras = { ...shell.extras, source_object:GALLERY };
  roots.push(gltf.nodes.push({ name:GALLERY, matrix:shell.matrix, mesh, extras }) - 1);
  gltf.buffers[0].byteLength = length;
  const json = Buffer.from(JSON.stringify(gltf));
  const padding = Buffer.alloc((4 - json.length % 4) % 4, 32);
  const header = Buffer.alloc(20), binHeader = Buffer.alloc(8);
  header.write('glTF');
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(28 + json.length + padding.length + length, 8);
  header.writeUInt32LE(json.length + padding.length, 12);
  header.write('JSON', 16);
  binHeader.writeUInt32LE(length, 0);
  binHeader.write('BIN\0', 4);
  const file = resolve(output, relativePath);
  mkdirSync(dirname(file), { recursive:true });
  writeFileSync(file, Buffer.concat([header, json, padding, binHeader, ...chunks]), { flag:'wx' });
  console.log(relativePath, Object.fromEntries(removals), { movedDeskVertices });
  return shell.matrix.slice(12, 15);
}

const visualShift = editAsset('zones/zone_02_campus_modern.glb', false);
const colliderShift = editAsset('colliders/campus_collider.glb', true);
assert.deepEqual(visualShift, colliderShift);
hall.inner_corridors = {
  parapet_height_m: parapetHeight,
  floor_elevations_m: levels,
  model_translation_xyz_m: visualShift,
  courtyard_edges: RECESSED,
  edge_coordinates_xz_m: RECESSED.map(i => [outline[i].toArray(), outline[(i + 1) % outline.length].toArray()]),
  beam_height_m: beamHeight,
  pier_width_m: pierWidth,
  parapet_node: GALLERY,
  west_lab_door_desk_offsets_m: deskMoves.map(([y, offset]) =>
    ({ source_y_m:y, translation_z_m:offset })),
};
writeFileSync(resolve(output, 'landmarks.json'), JSON.stringify(data, null, 2) + '\n', { flag:'wx' });
