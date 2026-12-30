// Replace exactly the student-furniture components in the current classroom GLBs.
// Usage: node replace-classroom-desks.mjs INPUT_ASSETS OUTPUT_ASSETS /path/to/blender
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { decodePrimitive, loadDracoDecoder, readGlb } from './optimize-web-assets.mjs';

const compactorUrl = new URL('./compact-campus-glb.py', import.meta.url);
const [inputArgument, outputArgument, blender] = process.argv.slice(2);
assert(inputArgument && outputArgument && blender, 'Use INPUT_ASSETS OUTPUT_ASSETS BLENDER.');
const input = resolve(inputArgument);
const output = resolve(outputArgument);
assert(input !== output, 'Use a separate staging directory.');
const sources = new Map([
  ['zones/academies_v50.glb', new Map([
    ['高一学堂 · 教室家具与灯具', { rooms: 26, classic: true }],
    ['高二学堂 · 教室家具与灯具', { rooms: 24, classic: false }],
    ['12 高三理科楼 · 教室桌椅与讲台', { rooms: 20, classic: true }],
  ])],
  ['zones/zone_02_campus_modern.glb', new Map([
    ['旧科学馆 · 天文台小教室课桌椅与讲台', { rooms: 1, classic: false }],
  ])],
]);
const prefix = '学堂教室 · ';
const legacy = {
  warmTop: prefix + '暖棕课桌木面',
  lightTop: prefix + '浅木课桌面',
  warmEdge: prefix + '深棕椅面及桌沿',
  colorEdge: prefix + '蓝绿色桌椅包边',
  greyTube: prefix + '桌椅灰色支架',
  darkTube: prefix + '桌椅深色支架',
};
const draco = await loadDracoDecoder();

function components(positions, indices) {
  // Draco splits vertices at crease normals. Recover geometric connectivity within one material.
  const keyedPositions = new Map();
  const parents = Int32Array.from({ length: positions.length / 3 }, (_, index) => index);
  function root(index) {
    while (parents[index] !== index) {
      parents[index] = parents[parents[index]];
      index = parents[index];
    }
    return index;
  }
  function connect(a, b) {
    parents[root(b)] = root(a);
  }
  for (let index = 0; index < parents.length; index += 1) {
    const pos = index * 3;
    const key = positions[pos] + ',' + positions[pos + 1] + ',' + positions[pos + 2];
    if (keyedPositions.has(key)) connect(keyedPositions.get(key), index);
    else keyedPositions.set(key, index);
  }
  for (let offset = 0; offset < indices.length; offset += 3) {
    connect(indices[offset], indices[offset + 1]);
    connect(indices[offset], indices[offset + 2]);
  }
  const groups = new Map();
  for (let offset = 0; offset < indices.length; offset += 3) {
    const id = root(indices[offset]);
    const group = groups.get(id) ?? { triangles: [], vertices: new Map() };
    group.triangles.push(offset);
    for (let corner = 0; corner < 3; corner += 1) {
      const vertex = indices[offset + corner] * 3;
      const point = Array.from(positions.subarray(vertex, vertex + 3));
      group.vertices.set(point.join(','), point);
    }
    groups.set(id, group);
  }
  return [...groups.values()].map(({ triangles, vertices: distinct }) => {
    const vertices = [...distinct.values()];
    const low = [0, 1, 2].map((axis) => Math.min(...vertices.map((point) => point[axis])));
    const high = [0, 1, 2].map((axis) => Math.max(...vertices.map((point) => point[axis])));
    return {
      triangles, vertices, low, high, height: high[1] - low[1],
      center: low.map((value, axis) => (value + high[axis]) / 2),
      isBox: vertices.length === 8 && triangles.length === 12,
    };
  });
}

function classify(node, gltf, bin, profile) {
  const mesh = gltf.meshes[node.mesh];
  const groups = profile.rooms * 28;
  const results = new Map();
  const desktopName = profile.classic ? legacy.warmTop : legacy.lightTop;
  const edgeName = profile.classic ? legacy.warmEdge : legacy.colorEdge;
  const frameName = profile.classic ? legacy.darkTube : legacy.greyTube;
  const selected = new Set([desktopName, edgeName, frameName, legacy.darkTube]);
  const anchors = { tops: [], seats: [] };
  for (const primitive of mesh.primitives) {
    const material = gltf.materials[primitive.material].name;
    if (!selected.has(material)) continue;
    const decoded = decodePrimitive(draco, gltf, bin, primitive);
    const parts = components(decoded.positions, decoded.indices);
    function remove(shape) {
      if (material === desktopName) {
        if (shape.isBox && shape.height < 0.020) {
          anchors.tops.push(shape);
          return true;
        }
        return false;
      }
      if (material === edgeName) {
        if (shape.isBox && shape.height > 0.030 && shape.height < 0.044) anchors.seats.push(shape);
        return true;
      }
      if (material === frameName) {
        return shape.isBox && !(shape.height > 0.135 && shape.height < 0.165);
      }
      return shape.isBox && shape.height > 0.020 && shape.height < 0.030;
    }
    const kept = [];
    let removed = 0;
    for (const shape of parts) {
      if (remove(shape)) removed += 1;
      else kept.push(...shape.triangles);
    }
    const expected = material === edgeName ? 6 : material === frameName ? (profile.classic ? 19 : 18) : 1;
    assert.equal(removed, groups * expected, node.name + ' 旧家具数量 ' + material);
    results.set(primitive, { decoded, kept });
  }

  assert.equal(anchors.tops.length, groups);
  // Seat boards are about 0.037m thick; the old desktop apron also appears in this list.
  const seats = anchors.seats.filter(({ high, low }) => Math.hypot(high[0] - low[0], high[2] - low[2]) < 0.55);
  assert.equal(seats.length, groups * 2, node.name + ' 独立座位候选');
  const placements = anchors.tops.map((shape) => {
    const center = shape.center;
    const top = shape.vertices.filter((point) => point[1] > center[1]);
    assert.equal(top.length, 4);
    const from = top[0];
    const narrow = top.slice(1).map((point) => [point[0] - from[0], point[2] - from[2]])
      .find(([x, z]) => Math.abs(Math.hypot(x, z) - 0.41) < 0.015);
    assert(narrow, node.name + ' 桌板纵向');
    const length = Math.hypot(...narrow);
    let [dx, dz] = narrow.map((coordinate) => coordinate / length);
    function adjacentSeats(direction) {
      return seats.filter(({ center: seat }) => {
        if (Math.abs(center[1] - seat[1] - 0.328) > 0.009) return false;
        const [x, z] = [seat[0] - center[0], seat[2] - center[2]];
        return Math.abs(Math.abs(x * dz - z * dx) - 0.30) < 0.018 &&
          Math.abs((x * dx + z * dz) * direction - 0.43) < 0.018;
      }).length;
    }
    const direct = adjacentSeats(1);
    const reverse = adjacentSeats(-1);
    assert(direct === 2 && reverse === 0 || reverse === 2 && direct === 0,
      node.name + ' 无法确认原桌后方向 ' + JSON.stringify({ center, direct, reverse }));
    if (reverse === 2) {
      dx = -dx;
      dz = -dz;
    }
    return [center[0], center[1] - 0.764, center[2], dx, dz];
  });
  return { mesh, results, placements, rooms: profile.rooms };
}

function writeCompact(destination, gltf, data, temporary) {
  const jsonPayload = Buffer.from(JSON.stringify(gltf));
  const padding = (length) => (4 - length % 4) % 4;
  const json = Buffer.concat([jsonPayload, Buffer.alloc(padding(jsonPayload.length), 0x20)]);
  const bin = Buffer.concat([data, Buffer.alloc(padding(data.length))]);
  const header = Buffer.alloc(20);
  header.write('glTF');
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(28 + json.length + bin.length, 8);
  header.writeUInt32LE(json.length, 12);
  header.write('JSON', 16);
  const binHeader = Buffer.alloc(8);
  binHeader.writeUInt32LE(bin.length);
  binHeader.write('BIN\0', 4);
  const temp = join(temporary, 'pre-compact.glb');
  writeFileSync(temp, Buffer.concat([header, json, binHeader, bin]));
  const compact = fileURLToPath(compactorUrl);
  execFileSync('python3', ['-c', [
    'import importlib.util, sys',
    'from pathlib import Path',
    "spec = importlib.util.spec_from_file_location('campus_compact', sys.argv[1])",
    'codec = importlib.util.module_from_spec(spec)',
    'spec.loader.exec_module(codec)',
    'original, payload = codec.read_glb(Path(sys.argv[2]))',
    'graph, compact = codec.compact(original, payload)',
    'assert codec.fingerprint(original, payload) == codec.fingerprint(graph, compact)',
    "with Path(sys.argv[3]).open('xb') as out: out.write(codec.write_glb(graph, compact))",
  ].join('\n'), compact, temp, destination], { stdio: 'inherit' });
}

function patch(base, changedMeshes, supplement, destination, temporary) {
  const { gltf, bin } = base;
  const shared = supplement.gltf;
  const chunks = [bin];
  let length = bin.length;
  const pad = () => {
    const padding = (4 - length % 4) % 4;
    chunks.push(Buffer.alloc(padding));
    length += padding;
  };
  function addData(array, width, componentType, kind, bounds = {}) {
    pad();
    const bytes = Buffer.from(array.buffer);
    const bufferView = gltf.bufferViews.length;
    gltf.bufferViews.push({ buffer: 0, byteOffset: length, byteLength: bytes.length });
    chunks.push(bytes);
    length += bytes.length;
    const number = gltf.accessors.length;
    gltf.accessors.push({ bufferView, componentType, count: array.length / width, type: kind, ...bounds });
    return number;
  }
  function retainedPrimitive({ decoded, kept }, primitive) {
    const { positions, normals, indices } = decoded;
    const map = new Map();
    const coords = [], directions = [], triangles = [];
    const min = [Infinity, Infinity, Infinity];
    const max = [-Infinity, -Infinity, -Infinity];
    for (const start of kept) {
      for (let corner = 0; corner < 3; corner += 1) {
        const index = indices[start + corner];
        if (!map.has(index)) {
          map.set(index, map.size);
          for (let axis = 0; axis < 3; axis += 1) {
            const point = positions[index * 3 + axis];
            min[axis] = Math.min(min[axis], point);
            max[axis] = Math.max(max[axis], point);
            coords.push(point);
            if (normals) directions.push(normals[index * 3 + axis]);
          }
        }
        triangles.push(map.get(index));
      }
    }
    const attr = { POSITION: addData(Float32Array.from(coords), 3, 5126, 'VEC3', { min, max }) };
    if (directions.length) attr.NORMAL = addData(Float32Array.from(directions), 3, 5126, 'VEC3');
    const newIndices = addData(Uint32Array.from(triangles), 1, 5125, 'SCALAR', { min: [0], max: [map.size - 1] });
    return { attributes: attr, indices: newIndices, material: primitive.material, mode: 4 };
  }

  const tables = ['bufferViews', 'accessors', 'materials', 'images', 'textures', 'samplers'];
  const offsets = Object.fromEntries(tables.map((key) => [key, gltf[key]?.length ?? 0]));
  pad();
  for (const view of shared.bufferViews) {
    assert.equal(view.buffer, 0);
    view.byteOffset = (view.byteOffset ?? 0) + length;
  }
  chunks.push(supplement.bin);
  length += supplement.bin.length;
  for (const accessor of shared.accessors) {
    if (accessor.bufferView !== undefined) accessor.bufferView += offsets.bufferViews;
  }
  for (const image of shared.images ?? []) image.bufferView += offsets.bufferViews;
  for (const tex of shared.textures ?? []) {
    tex.source += offsets.images;
    if (tex.sampler !== undefined) tex.sampler += offsets.samplers;
  }
  for (const material of shared.materials) {
    const binding = material.pbrMetallicRoughness?.baseColorTexture;
    if (binding) binding.index += offsets.textures;
  }
  assert.equal(shared.images?.length, 1, 'Expected the embedded maple grain.');
  assert.equal(shared.materials.filter((material) => !!material.pbrMetallicRoughness?.baseColorTexture).length, 1);

  for (const key of tables) {
    if (shared[key]) gltf[key] = [...gltf[key] ?? [], ...shared[key]];
  }
  const addNodes = new Map(shared.nodes.map((node) => [node.name, shared.meshes[node.mesh]]));
  for (const [name, info] of changedMeshes) {
    const addon = addNodes.get(name);
    assert(addon, name);
    const unchanged = [];
    for (const primitive of info.mesh.primitives) {
      const result = info.results.get(primitive);
      if (!result) unchanged.push(primitive);
      else if (result.kept.length) unchanged.push(retainedPrimitive(result, primitive));
    }
    for (const primitive of addon.primitives) {
      const ext = primitive.extensions?.KHR_draco_mesh_compression;
      if (ext) ext.bufferView += offsets.bufferViews;
      const attributes = Object.fromEntries(Object.entries(primitive.attributes)
        .map(([name, index]) => [name, index + offsets.accessors]));
      unchanged.push({ ...primitive, attributes, indices: primitive.indices + offsets.accessors,
        material: primitive.material + offsets.materials });
    }
    info.mesh.primitives = unchanged;
  }
  const added = shared.extensionsUsed ?? [];
  gltf.extensionsUsed = [...new Set([...(gltf.extensionsUsed ?? []), ...added])];
  gltf.buffers[0].byteLength = length;
  writeCompact(destination, gltf, Buffer.concat(chunks), temporary);
}

mkdirSync(output, { recursive: true });
const summary = {};
for (const [relative, expected] of sources) {
  const destination = join(output, relative);
  const sourceFile = join(input, relative);
  assert(!existsSync(destination), 'Use a new output directory: ' + destination);
  mkdirSync(dirname(destination), { recursive: true });
  const base = readGlb(sourceFile);
  const changed = new Map();
  for (const node of base.gltf.nodes) {
    const name = node.extras?.source_object;
    if (expected.has(name)) changed.set(name, classify(node, base.gltf, base.bin, expected.get(name)));
  }
  assert.equal(changed.size, expected.size, 'Missing named furniture nodes in ' + sourceFile);
  const temporary = mkdtempSync(join(output, '.desk-replacement-'));
  try {
    const placementFile = join(temporary, 'placements.json');
    const addition = join(temporary, 'furniture.glb');
    writeFileSync(placementFile, JSON.stringify(Object.fromEntries([...changed].map(([name, value]) => [name, value.placements]))));
    const exporter = fileURLToPath(new URL('./export-single-classroom-desks.py', import.meta.url));
    execFileSync(blender, ['--background', '--factory-startup', '--disable-autoexec',
      '--python-exit-code', '1', '--python', exporter, '--', placementFile, addition], { stdio: 'inherit' });
    patch(base, changed, readGlb(addition), destination, temporary);
    summary[basename(relative)] = [...changed].map(([node, value]) =>
      ({ node, rooms: value.rooms, pairs: value.placements.length, desks: value.placements.length * 2 }));
  } finally {
    rmSync(temporary, { recursive: true });
  }
}
writeFileSync(join(output, 'classroom-desk-summary.json'), JSON.stringify(summary, null, 2) + '\n', { flag: 'wx' });
console.log(JSON.stringify(summary));
