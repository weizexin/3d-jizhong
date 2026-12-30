import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Matrix4, Quaternion, Vector3 } from 'three';
import { decodePrimitive, loadDracoDecoder, readGlb } from './optimize-web-assets.mjs';

const [source, output, planPath, swatches] = process.argv.slice(2);
assert(source && output && planPath && swatches,
  'Usage: apply-facade-surfaces.mjs INPUT_ASSETS OUTPUT_ASSETS SURFACE_PLAN.json IMAGE_DIR');
assert.notEqual(resolve(source), resolve(output), 'Use a separate output directory');
const plan = JSON.parse(readFileSync(planPath, 'utf8'));
const draco = await loadDracoDecoder();
const compactor = fileURLToPath(new URL('./compact-campus-glb.py', import.meta.url));
mkdirSync(output, { recursive: true });

const cross = (a, b) => [
  a[1] * b[2] - a[2] * b[1],
  a[2] * b[0] - a[0] * b[2],
  a[0] * b[1] - a[1] * b[0],
];

function transform(node) {
  if (node.matrix) return new Matrix4().fromArray(node.matrix);
  return new Matrix4().compose(new Vector3(...(node.translation ?? [0, 0, 0])),
    new Quaternion(...(node.rotation ?? [0, 0, 0, 1])), new Vector3(...(node.scale ?? [1, 1, 1])));
}

function activeMeshes(gltf) {
  const nodes = new Map();
  function walk(index, parent) {
    const node = gltf.nodes[index];
    const world = transform(node).premultiply(parent);
    if (node.mesh !== undefined) {
      const name = node.extras?.source_object ?? node.name;
      const entries = nodes.get(name) ?? [];
      entries.push({ node, world });
      nodes.set(name, entries);
    }
    for (const label of node.children ?? []) walk(label, world);
  }
  for (const node of gltf.scenes[gltf.scene ?? 0].nodes) walk(node, new Matrix4());
  return nodes;
}

function worldTextureAxes(positions, vertices) {
  const [a, b, c] = vertices.map(index => positions[index]);
  const relative = point => point.map((v, i) => v - a[i]);
  const normal = cross(relative(b), relative(c));
  const [x, y, z] = normal.map(Math.abs);
  const face = y > Math.hypot(x, z) * .52 ? 'cap' : 'wall';
  const horizontal = x > z ? 2 : 0;
  return face === 'cap' ? [face, 0, 2] : [face, horizontal, 1];
}

function editAsset(relative, targets) {
  const { gltf, bin } = readGlb(join(source, relative));
  const chunks = [bin.subarray(0, gltf.buffers[0].byteLength)];
  const materials = new Map();
  const textures = new Map();
  let length = chunks[0].length;
  const audits = [];

  function bytesToView(data) {
    const padding = (4 - length % 4) % 4;
    if (padding) chunks.push(Buffer.alloc(padding));
    length += padding;
    const index = gltf.bufferViews.push({ buffer: 0, byteOffset: length, byteLength: data.length }) - 1;
    chunks.push(data);
    length += data.length;
    return index;
  }

  function writeAccessor(array, componentType, type, count, bounds = {}) {
    const payload = Buffer.from(array.buffer, array.byteOffset, array.byteLength);
    const bufferView = bytesToView(payload);
    return gltf.accessors.push({ bufferView, componentType, type, count, ...bounds }) - 1;
  }

  function surfaceMaterial(index, pattern) {
    const materialKey = index + ':' + pattern;
    if (materials.has(materialKey)) return materials.get(materialKey);
    if (!textures.has(pattern)) {
      gltf.images ??= [];
      gltf.textures ??= [];
      gltf.samplers ??= [];
      const image = gltf.images.push({
        name: pattern, mimeType: 'image/jpeg', bufferView: bytesToView(readFileSync(join(swatches, pattern + '.jpg'))),
      }) - 1;
      const sampler = gltf.samplers.findIndex(x => x.wrapS === 10497 && x.wrapT === 10497 && x.minFilter === 9987);
      const repeat = sampler < 0
        ? gltf.samplers.push({ magFilter: 9729, minFilter: 9987, wrapS: 10497, wrapT: 10497 }) - 1 : sampler;
      textures.set(pattern, gltf.textures.push({ sampler: repeat, source: image }) - 1);
    }
    const original = gltf.materials[index];
    const pbr = original.pbrMetallicRoughness ?? {};
    assert(!pbr.baseColorTexture, 'Existing facade texture already provides the material detail: ' + original.name);
    const [r, g, b, alpha] = pbr.baseColorFactor ?? [1, 1, 1, 1];
    const tone = plan.patterns[pattern].tone_compensation;
    const replacement = {
      ...original,
      name: original.name + ' · 立面材质',
      pbrMetallicRoughness: {
        ...pbr,
        baseColorFactor: [r, g, b].map(value => Math.min(value * tone, 1)).concat(alpha),
        baseColorTexture: { index: textures.get(pattern), texCoord: 0 },
      },
    };
    const result = gltf.materials.push(replacement) - 1;
    materials.set(materialKey, result);
    return result;
  }

  function patchPrimitive(part, world, pattern) {
    const spec = plan.patterns[pattern];
    assert(spec, 'Unknown pattern ' + pattern);
    const { positions, normals, uvs, indices } = decodePrimitive(draco, gltf, bin, part, 'TEXCOORD_0');
    assert(positions && indices.length % 3 === 0, 'Expected triangle geometry');
    const pivot = new Vector3();
    const vertices = Array.from({ length: positions.length / 3 }, (_, i) =>
      pivot.fromArray(positions, 3*i).applyMatrix4(world).toArray());
    const plain = [];
    const detail = [];
    for (let i = 0; i < indices.length; i += 3) {
      const trio = [...indices.slice(i, i+3)];
      const [face, a, b] = worldTextureAxes(vertices, trio);
      if (spec.faces === 'wall' && face !== 'wall') plain.push({ trio, coordinates: null });
      else detail.push({ trio, coordinates: [a, b] });
    }
    if (!detail.length) return { parts: [part], triangles: 0 };

    function emit(faces, textured) {
      const used = new Map();
      const positionsOut = [], normalsOut = [], uvsOut = [], indicesOut = [];
      const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
      for (const { trio, coordinates } of faces) {
        for (const index of trio) {
          const key = coordinates ? index + ':' + coordinates.join(',') : index;
          if (!used.has(key)) {
            used.set(key, used.size);
            for (let i = 0; i < 3; i++) {
              const pos = positions[3*index+i];
              positionsOut.push(pos);
              if (normals) normalsOut.push(normals[3*index+i]);
              low[i] = Math.min(low[i], pos);
              high[i] = Math.max(high[i], pos);
            }
            if (textured) {
              for (const [j, axis] of coordinates.entries()) uvsOut.push(vertices[index][axis] / spec.period_m[j]);
            } else if (uvs) {
              uvsOut.push(uvs[2*index], uvs[2*index+1]);
            }
          }
          indicesOut.push(used.get(key));
        }
      }
      const attributes = {
        POSITION: writeAccessor(Float32Array.from(positionsOut), 5126, 'VEC3', used.size, { min: low, max: high }),
      };
      if (normals) attributes.NORMAL = writeAccessor(Float32Array.from(normalsOut), 5126, 'VEC3', used.size);
      if (uvsOut.length) attributes.TEXCOORD_0 = writeAccessor(Float32Array.from(uvsOut), 5126, 'VEC2', used.size);
      const triangles = writeAccessor(Uint32Array.from(indicesOut), 5125, 'SCALAR', indicesOut.length);
      return { mode: 4, attributes, indices: triangles,
        material: textured ? surfaceMaterial(part.material, pattern) : part.material };
    }

    return {
      triangles: detail.length,
      parts: [...plain.length ? [emit(plain, false)] : [], emit(detail, true)],
    };
  }

  const nodes = activeMeshes(gltf);
  for (const target of targets) {
    const found = nodes.get(target.node) ?? [];
    assert.equal(found.length, 1, 'Expected one reachable source mesh for ' + target.node);
    const [{ node, world }] = found;
    const mesh = gltf.meshes[node.mesh];
    assert.equal(gltf.nodes.filter(other => other.mesh === node.mesh).length, 1,
      'Changing this shared mesh would texture an unrelated object: ' + target.node);
    const changed = new Map(Object.keys(target.materials).map(mat => [mat, { textured: 0, kept: 0 }]));
    const original = mesh.primitives;
    mesh.primitives = original.flatMap(primitive => {
      const name = gltf.materials[primitive.material]?.name;
      const pattern = target.materials[name];
      if (!pattern) return [primitive];
      const count = changed.get(name);
      if (gltf.materials[primitive.material].pbrMetallicRoughness?.baseColorTexture) {
        count.kept += gltf.accessors[primitive.indices].count / 3;
        return [primitive];
      }
      const { parts, triangles } = patchPrimitive(primitive, world, pattern);
      count.textured += triangles;
      return parts;
    });
    for (const [material, count] of changed) assert(count.textured + count.kept > 0, 'No matching facade faces: ' + target.node + ' / ' + material);
    audits.push({ node: target.node, materials: Object.fromEntries(changed) });
  }

  if (length % 4) chunks.push(Buffer.alloc(4 - length % 4));
  gltf.buffers[0].byteLength = length;
  const data = Buffer.concat(chunks);
  let json = Buffer.from(JSON.stringify(gltf));
  if (json.length % 4) json = Buffer.concat([json, Buffer.alloc(4 - json.length % 4, 32)]);
  const prefix = Buffer.alloc(20);
  prefix.write('glTF');
  prefix.writeUInt32LE(2, 4);
  prefix.writeUInt32LE(28 + json.length + data.length, 8);
  prefix.writeUInt32LE(json.length, 12);
  prefix.write('JSON', 16);
  const header = Buffer.alloc(8);
  header.writeUInt32LE(data.length);
  header.write('BIN\0', 4);
  const scratch = mkdtempSync(join(output, '.surface-'));
  try {
    const unpacked = join(scratch, 'surfaces.glb');
    const destination = join(output, relative);
    writeFileSync(unpacked, Buffer.concat([prefix, json, header, data]));
    mkdirSync(dirname(destination), { recursive: true });
    execFileSync('python3', ['-c', [
      'import importlib.util, sys',
      'from pathlib import Path',
      "spec = importlib.util.spec_from_file_location('campus_compact', sys.argv[1])",
      'codec = importlib.util.module_from_spec(spec)',
      'spec.loader.exec_module(codec)',
      'source, binary = codec.read_glb(Path(sys.argv[2]))',
      'document, payload = codec.compact(source, binary)',
      'assert codec.fingerprint(source, binary) == codec.fingerprint(document, payload)',
      'output = codec.write_glb(document, payload)',
      "with Path(sys.argv[3]).open('xb') as f: f.write(output)",
    ].join('\n'), compactor, unpacked, destination], { stdio: 'inherit' });
    console.log(JSON.stringify({ relative, audits }));
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
}

for (const [relative, targets] of Object.entries(plan.assets)) editAsset(relative, targets);
