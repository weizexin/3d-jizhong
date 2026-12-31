#!/usr/bin/env node
/**
 * 从当前四份校园 GLB 导出全校低模预览与 120 米高精分块，使用 gzip 传输。
 * 基于上游 1c35815 的 Meshopt 导出管线。
 * 源资产固定只读。CAMPUS_TILE_OUTPUT 可将 manifest 和 optimized/ 写到隔离目录。
 */

import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { gzipSync, gunzipSync } from 'node:zlib';
import { MeshoptDecoder, MeshoptEncoder, MeshoptSimplifier } from 'meshoptimizer';
import { packAcademyStartup } from './pack-academy-startup.mjs';

await Promise.all([MeshoptDecoder.ready, MeshoptEncoder.ready]);

const require = createRequire(import.meta.url);
const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const WEB_APP_DIR = path.resolve(__dirname, '..');
const ASSETS_DIR = path.join(WEB_APP_DIR, 'public', 'assets');
const OUTPUT_DIR = process.env.CAMPUS_TILE_OUTPUT ? path.resolve(process.env.CAMPUS_TILE_OUTPUT) : ASSETS_DIR;
const OPT_DIR = path.join(OUTPUT_DIR, 'optimized');
const TILES_DIR = path.join(OPT_DIR, 'tiles');
const MANIFEST_PATH = path.join(OUTPUT_DIR, 'assets-manifest.json');

const TILE_SIZE = 120;
const SPLIT_SPAN_THRESHOLD = 180;
const BG_SPAN_THRESHOLD = 1500;
const TINY_TILE_TRIS = 600;
const TINY_TILE_MERGE_DIST = 180;

// 与 WorldEngine.replaceLegacyAcademies 的旧学堂过滤口径保持一致。
const LEGACY_ACADEMIES_RE =
  /^O6 · (?:初中学堂|高一学堂|高二学堂（新综合楼）|新综合楼 · (?:西翼\d+|入口转盘)|兰溪湖|兰溪石岸|状元桥|状元桥北岸广场|桥头圆形树坛广场|滨水大道与桥头广场)(?:$| · )/;

// 实际水面与 WaterSurface 中具名的材质对应。
const WATER_MATERIAL_NAMES = new Set([
  '46 · 逸仙湖水面',
  '心境湖水面',
  'v31 · 兰溪湖水',
  '书香园 · 书香园池水',
  '泳池 · 日光水纹',
]);

const COMPONENT_SIZES = {
  5120: 1, // BYTE
  5121: 1, // UNSIGNED_BYTE
  5122: 2, // SHORT
  5123: 2, // UNSIGNED_SHORT
  5125: 4, // UNSIGNED_INT
  5126: 4, // FLOAT
};

const TYPE_COUNTS = {
  SCALAR: 1,
  VEC2: 2,
  VEC3: 3,
  VEC4: 4,
  MAT2: 4,
  MAT3: 9,
  MAT4: 16,
};

// ---------------------------------------------------------------------------
// 通用工具
// ---------------------------------------------------------------------------
function sha256Short(buf, len = 8) {
  return crypto.createHash('sha256').update(buf).digest('hex').slice(0, len);
}

function roundN(v, digits = 4) {
  const f = 10 ** digits;
  const r = Math.round(v * f) / f;
  return Object.is(r, -0) ? 0 : r;
}

function formatMB(bytes) {
  return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`;
}

function writeCompressedGlb(directory, stem, glb, alternate = null) {
  let compressed = gzipSync(glb, { level: 6 });
  if (alternate) {
    const packed = gzipSync(alternate, { level: 6 });
    if (packed.length < compressed.length) compressed = packed;
  }
  const filename = `${stem}.${sha256Short(compressed)}.glb.gz`;
  fs.writeFileSync(path.join(directory, filename), compressed);
  return { filename, bytes: compressed.byteLength };
}

function tryPackAcademyStartup(filePath) {
  try {
    return packAcademyStartup(readGlb(filePath), decodePrimitive);
  } catch (error) {
    console.warn(`[startup] 学堂碰撞沿用原始 GLB 压缩：${error.message}`);
    return null;
  }
}

// The runtime contract is LandmarksData in src/types.ts. Keep survey records
// and construction metadata in the original file for modelling and inspection.
function writeStartupAssets(rawLandmarks) {
  const fields = (value, keys) => Object.fromEntries(
    keys.filter((key) => Object.hasOwn(value, key)).map((key) => [key, value[key]]),
  );
  const landmarks = Buffer.from(JSON.stringify({
    ...fields(rawLandmarks, ['schema_version', 'horizontal_scale']),
    world_bounds: fields(rawLandmarks.world_bounds, ['min', 'max', 'center', 'size', 'campus_outline', 'north_direction']),
    spawn_point: fields(rawLandmarks.spawn_point, ['position', 'target', 'forward', 'height_above_ground_m']),
    landmarks: rawLandmarks.landmarks.map((landmark) => fields(landmark, [
      'id', 'name', 'category', 'zone', 'zone_asset', 'position', 'camera_pos', 'camera_target', 'walk_pos', 'description', 'search_aliases',
    ])),
    tour_keyframes: rawLandmarks.tour_keyframes.map((keyframe) => fields(keyframe, [
      'id', 'name', 'time', 'duration_hint_s', 'position', 'target', 'camera_pos', 'camera_target', 'description',
    ])),
  }));
  const filename = `landmarks.${sha256Short(landmarks)}.json`;
  fs.writeFileSync(path.join(OPT_DIR, filename), landmarks);

  const collider = (stem, optimize = false) => {
    const file = path.join(ASSETS_DIR, 'colliders', `${stem}.glb`);
    const source = fs.readFileSync(file);
    const packed = writeCompressedGlb(OPT_DIR, stem, source, optimize ? tryPackAcademyStartup(file) : null);
    return { url: `optimized/${packed.filename}`, bytes: packed.bytes };
  };
  return {
    landmarks: { url: `optimized/${filename}`, bytes: landmarks.byteLength },
    colliders: { campus: collider('campus_collider'), academies: collider('academies_v50_collider', true) },
  };
}

function formatCellCoord(n) {
  return n < 0 ? `m${Math.abs(n)}` : `${n}`;
}

// ---------------------------------------------------------------------------
// 4x4 列主序矩阵与法线逆转置工具
// ---------------------------------------------------------------------------
function mat4Identity() {
  return [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
}

function mat4Multiply(a, b) {
  const out = new Array(16);
  for (let c = 0; c < 4; c += 1) {
    const b0 = b[c * 4];
    const b1 = b[c * 4 + 1];
    const b2 = b[c * 4 + 2];
    const b3 = b[c * 4 + 3];
    out[c * 4] = a[0] * b0 + a[4] * b1 + a[8] * b2 + a[12] * b3;
    out[c * 4 + 1] = a[1] * b0 + a[5] * b1 + a[9] * b2 + a[13] * b3;
    out[c * 4 + 2] = a[2] * b0 + a[6] * b1 + a[10] * b2 + a[14] * b3;
    out[c * 4 + 3] = a[3] * b0 + a[7] * b1 + a[11] * b2 + a[15] * b3;
  }
  return out;
}

function mat4FromNode(node) {
  if (node.matrix && node.matrix.length === 16) {
    return node.matrix.slice();
  }
  const t = node.translation ?? [0, 0, 0];
  const r = node.rotation ?? [0, 0, 0, 1];
  const s = node.scale ?? [1, 1, 1];
  let [x, y, z, w] = r;
  const len = Math.hypot(x, y, z, w) || 1;
  x /= len;
  y /= len;
  z /= len;
  w /= len;

  const xx = x * x;
  const yy = y * y;
  const zz = z * z;
  const xy = x * y;
  const xz = x * z;
  const yz = y * z;
  const wx = w * x;
  const wy = w * y;
  const wz = w * z;

  return [
    (1 - 2 * (yy + zz)) * s[0],
    2 * (xy + wz) * s[0],
    2 * (xz - wy) * s[0],
    0,
    2 * (xy - wz) * s[1],
    (1 - 2 * (xx + zz)) * s[1],
    2 * (yz + wx) * s[1],
    0,
    2 * (xz + wy) * s[2],
    2 * (yz - wx) * s[2],
    (1 - 2 * (xx + yy)) * s[2],
    0,
    t[0],
    t[1],
    t[2],
    1,
  ];
}

function mat4Det3(m) {
  const a00 = m[0], a10 = m[1], a20 = m[2];
  const a01 = m[4], a11 = m[5], a21 = m[6];
  const a02 = m[8], a12 = m[9], a22 = m[10];
  return (
    a00 * (a11 * a22 - a12 * a21) -
    a01 * (a10 * a22 - a12 * a20) +
    a02 * (a10 * a21 - a11 * a20)
  );
}

/** 列主序 3x3 法线变换矩阵 = (M3)^(-T) */
function normalMat3FromMat4(m) {
  const a00 = m[0], a10 = m[1], a20 = m[2];
  const a01 = m[4], a11 = m[5], a21 = m[6];
  const a02 = m[8], a12 = m[9], a22 = m[10];

  const c00 = a11 * a22 - a12 * a21;
  const c10 = -(a01 * a22 - a02 * a21);
  const c20 = a01 * a12 - a02 * a11;

  const c01 = -(a10 * a22 - a12 * a20);
  const c11 = a00 * a22 - a02 * a20;
  const c21 = -(a00 * a12 - a02 * a10);

  const c02 = a10 * a21 - a11 * a20;
  const c12 = -(a00 * a21 - a01 * a20);
  const c22 = a00 * a11 - a01 * a10;

  const det = a00 * c00 + a01 * c01 + a02 * c02;
  if (Math.abs(det) < 1e-12) {
    return [1, 0, 0, 0, 1, 0, 0, 0, 1];
  }
  const inv = 1 / det;
  // Cofactor matrix divided by det is ALREADY (M3)^(-T) when stored column-major:
  return [
    c00 * inv, c10 * inv, c20 * inv,
    c01 * inv, c11 * inv, c21 * inv,
    c02 * inv, c12 * inv, c22 * inv,
  ];
}

// ---------------------------------------------------------------------------
// GLB 读取与 Draco / 原始 Accessor 解码
// ---------------------------------------------------------------------------
function readGlb(filePath) {
  const file = fs.readFileSync(filePath);
  const buf = filePath.endsWith('.glb.gz') ? gunzipSync(file) : file;
  const dv = new DataView(buf.buffer, buf.byteOffset, buf.byteLength);
  const magic = dv.getUint32(0, true);
  const version = dv.getUint32(4, true);
  const totalLength = dv.getUint32(8, true);
  if (magic !== 0x46546c67 || version !== 2) {
    throw new Error(`Invalid GLB header in ${filePath}`);
  }
  const jsonLen = dv.getUint32(12, true);
  const jsonType = dv.getUint32(16, true);
  if (jsonType !== 0x4e4f534a) {
    throw new Error(`Expected JSON chunk first in ${filePath}`);
  }
  const jsonText = buf.subarray(20, 20 + jsonLen).toString('utf8');
  const gltf = JSON.parse(jsonText);

  const binStart = 20 + jsonLen;
  let bin = new Uint8Array(0);
  if (binStart + 8 <= totalLength) {
    const binLen = dv.getUint32(binStart, true);
    const binType = dv.getUint32(binStart + 4, true);
    if (binType !== 0x004e4942) {
      throw new Error(`Expected BIN chunk in ${filePath}`);
    }
    bin = new Uint8Array(buf.buffer, buf.byteOffset + binStart + 8, binLen);
  }
  return { gltf, bin, fileBytes: file.byteLength };
}

function readRawAccessor(gltf, bin, accessorIndex, asUint32 = false) {
  const acc = gltf.accessors[accessorIndex];
  const bv = gltf.bufferViews[acc.bufferView];
  const compCount = TYPE_COUNTS[acc.type];
  const compSize = COMPONENT_SIZES[acc.componentType];
  const elemBytes = compCount * compSize;
  const stride = bv.byteStride || elemBytes;
  const compressed = bv.extensions?.EXT_meshopt_compression;
  let data = bin;
  let viewOffset = bv.byteOffset || 0;
  if (compressed) {
    const { buffer, byteOffset = 0, byteLength, byteStride, count, mode, filter } = compressed;
    if (buffer !== 0 || byteOffset + byteLength > bin.byteLength || count * byteStride !== bv.byteLength) {
      throw new Error('Invalid embedded Meshopt buffer view');
    }
    data = new Uint8Array(bv.byteLength);
    MeshoptDecoder.decodeGltfBuffer(data, count, byteStride, bin.subarray(byteOffset, byteOffset + byteLength), mode, filter);
    viewOffset = 0;
  }
  const baseOffset = viewOffset + (acc.byteOffset || 0);
  const dv = new DataView(data.buffer, data.byteOffset, data.byteLength);
  const count = acc.count;
  const out = asUint32 ? new Uint32Array(count * compCount) : new Float32Array(count * compCount);
  const normalized = acc.normalized === true;

  for (let i = 0; i < count; i += 1) {
    const rowOff = baseOffset + i * stride;
    for (let c = 0; c < compCount; c += 1) {
      const off = rowOff + c * compSize;
      let val = 0;
      switch (acc.componentType) {
        case 5120:
          val = dv.getInt8(off);
          if (normalized) val = Math.max(val / 127, -1);
          break;
        case 5121:
          val = dv.getUint8(off);
          if (normalized) val = val / 255;
          break;
        case 5122:
          val = dv.getInt16(off, true);
          if (normalized) val = Math.max(val / 32767, -1);
          break;
        case 5123:
          val = dv.getUint16(off, true);
          if (normalized) val = val / 65535;
          break;
        case 5125:
          val = dv.getUint32(off, true);
          break;
        case 5126:
          val = dv.getFloat32(off, true);
          break;
        default:
          throw new Error(`Unsupported componentType ${acc.componentType}`);
      }
      out[i * compCount + c] = val;
    }
  }
  return out;
}

function decodeDracoAttributeFloat32(draco, decoder, dracoMesh, uniqueId) {
  const attr = decoder.GetAttributeByUniqueId(dracoMesh, uniqueId);
  if (!attr || attr.ptr === 0) return null;
  const numComp = attr.num_components();
  const numPts = dracoMesh.num_points();
  const numVals = numPts * numComp;
  const byteLen = numVals * 4;
  const ptr = draco._malloc(byteLen);
  try {
    decoder.GetAttributeDataArrayForAllPoints(dracoMesh, attr, draco.DT_FLOAT32, byteLen, ptr);
    return new Float32Array(draco.HEAPF32.buffer, ptr, numVals).slice();
  } finally {
    draco._free(ptr);
  }
}

function decodePrimitive(draco, gltf, bin, prim, wantedUvKey = null) {
  const dracoExt = prim.extensions?.KHR_draco_mesh_compression;
  let positions = null;
  let normals = null;
  let uvs = null;
  let indices = null;

  if (dracoExt) {
    const bv = gltf.bufferViews[dracoExt.bufferView];
    const start = bv.byteOffset || 0;
    const compressed = new Int8Array(bin.buffer, bin.byteOffset + start, bv.byteLength);
    const decoder = new draco.Decoder();
    const dracoMesh = new draco.Mesh();
    let status = null;
    try {
      status = decoder.DecodeArrayToMesh(compressed, compressed.byteLength, dracoMesh);
      if (!status.ok() || dracoMesh.ptr === 0) {
        throw new Error(`Draco decode failed: ${status.error_msg()}`);
      }
      const attrs = dracoExt.attributes || {};
      if (attrs.POSITION !== undefined) {
        positions = decodeDracoAttributeFloat32(draco, decoder, dracoMesh, attrs.POSITION);
      }
      if (attrs.NORMAL !== undefined) {
        normals = decodeDracoAttributeFloat32(draco, decoder, dracoMesh, attrs.NORMAL);
      }
      if (wantedUvKey && attrs[wantedUvKey] !== undefined) {
        uvs = decodeDracoAttributeFloat32(draco, decoder, dracoMesh, attrs[wantedUvKey]);
      }
      const numFaces = dracoMesh.num_faces();
      const numIndices = numFaces * 3;
      const idxByteLen = numIndices * 4;
      const idxPtr = draco._malloc(idxByteLen);
      try {
        decoder.GetTrianglesUInt32Array(dracoMesh, idxByteLen, idxPtr);
        indices = new Uint32Array(draco.HEAPU32.buffer, idxPtr, numIndices).slice();
      } finally {
        draco._free(idxPtr);
      }
    } finally {
      if (status) draco.destroy(status);
      draco.destroy(dracoMesh);
      draco.destroy(decoder);
    }
  } else {
    const attrs = prim.attributes || {};
    if (attrs.POSITION !== undefined) {
      positions = readRawAccessor(gltf, bin, attrs.POSITION, false);
    }
    if (attrs.NORMAL !== undefined) {
      normals = readRawAccessor(gltf, bin, attrs.NORMAL, false);
    }
    if (wantedUvKey && attrs[wantedUvKey] !== undefined) {
      uvs = readRawAccessor(gltf, bin, attrs[wantedUvKey], false);
    }
    if (prim.indices !== undefined) {
      indices = readRawAccessor(gltf, bin, prim.indices, true);
    } else if (positions) {
      const vCount = positions.length / 3;
      indices = new Uint32Array(vCount);
      for (let i = 0; i < vCount; i += 1) indices[i] = i;
    }
  }

  if (wantedUvKey && !uvs && prim.attributes?.[wantedUvKey] !== undefined) {
    uvs = readRawAccessor(gltf, bin, prim.attributes[wantedUvKey], false);
  }
  return { positions, normals, uvs, indices };
}

function computeSmoothNormals(positions, indices) {
  const vCount = positions.length / 3;
  const normals = new Float32Array(vCount * 3);
  for (let i = 0; i < indices.length; i += 3) {
    const i0 = indices[i] * 3;
    const i1 = indices[i + 1] * 3;
    const i2 = indices[i + 2] * 3;
    const ax = positions[i1] - positions[i0];
    const ay = positions[i1 + 1] - positions[i0 + 1];
    const az = positions[i1 + 2] - positions[i0 + 2];
    const bx = positions[i2] - positions[i0];
    const by = positions[i2 + 1] - positions[i0 + 1];
    const bz = positions[i2 + 2] - positions[i0 + 2];
    const nx = ay * bz - az * by;
    const ny = az * bx - ax * bz;
    const nz = ax * by - ay * bx;
    normals[i0] += nx; normals[i0 + 1] += ny; normals[i0 + 2] += nz;
    normals[i1] += nx; normals[i1 + 1] += ny; normals[i1 + 2] += nz;
    normals[i2] += nx; normals[i2 + 1] += ny; normals[i2 + 2] += nz;
  }
  for (let i = 0; i < vCount; i += 1) {
    const o = i * 3;
    const len = Math.hypot(normals[o], normals[o + 1], normals[o + 2]);
    if (len > 1e-8) {
      normals[o] /= len;
      normals[o + 1] /= len;
      normals[o + 2] /= len;
    } else {
      normals[o] = 0;
      normals[o + 1] = 1;
      normals[o + 2] = 0;
    }
  }
  return normals;
}

function transformPrimitiveToWorld(positions, normals, indices, worldMat, needNormals) {
  const vCount = positions.length / 3;
  const m = worldMat;
  const det = mat4Det3(m);
  const flip = det < 0;

  for (let i = 0; i < vCount; i += 1) {
    const o = i * 3;
    const x = positions[o];
    const y = positions[o + 1];
    const z = positions[o + 2];
    positions[o] = m[0] * x + m[4] * y + m[8] * z + m[12];
    positions[o + 1] = m[1] * x + m[5] * y + m[9] * z + m[13];
    positions[o + 2] = m[2] * x + m[6] * y + m[10] * z + m[14];
  }

  if (flip) {
    for (let i = 0; i < indices.length; i += 3) {
      const tmp = indices[i + 1];
      indices[i + 1] = indices[i + 2];
      indices[i + 2] = tmp;
    }
  }

  let outNormals = normals;
  if (needNormals) {
    if (outNormals && outNormals.length === positions.length) {
      const nm = normalMat3FromMat4(m);
      for (let i = 0; i < vCount; i += 1) {
        const o = i * 3;
        const x = outNormals[o];
        const y = outNormals[o + 1];
        const z = outNormals[o + 2];
        let nx = nm[0] * x + nm[3] * y + nm[6] * z;
        let ny = nm[1] * x + nm[4] * y + nm[7] * z;
        let nz = nm[2] * x + nm[5] * y + nm[8] * z;
        const len = Math.hypot(nx, ny, nz);
        if (len > 1e-8) {
          nx /= len; ny /= len; nz /= len;
        } else {
          nx = 0; ny = 1; nz = 0;
        }
        outNormals[o] = nx;
        outNormals[o + 1] = ny;
        outNormals[o + 2] = nz;
      }
    } else {
      outNormals = computeSmoothNormals(positions, indices);
    }
  }

  return { positions, normals: outNormals, indices };
}

function computeBounds(positions) {
  let minX = Infinity, minY = Infinity, minZ = Infinity;
  let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
  for (let i = 0; i < positions.length; i += 3) {
    const x = positions[i];
    const y = positions[i + 1];
    const z = positions[i + 2];
    if (x < minX) minX = x;
    if (y < minY) minY = y;
    if (z < minZ) minZ = z;
    if (x > maxX) maxX = x;
    if (y > maxY) maxY = y;
    if (z > maxZ) maxZ = z;
  }
  return {
    min: [minX, minY, minZ],
    max: [maxX, maxY, maxZ],
    spanX: maxX - minX,
    spanY: maxY - minY,
    spanZ: maxZ - minZ,
    center: [(minX + maxX) * 0.5, (minY + maxY) * 0.5, (minZ + maxZ) * 0.5],
  };
}

// ---------------------------------------------------------------------------
// 几何焊接、合并与 Meshopt 减面
// ---------------------------------------------------------------------------
function mergeMeshParts(parts, { includeNormals, includeMatId, includeUvs }) {
  let totalVerts = 0;
  let totalIndices = 0;
  for (const p of parts) {
    totalVerts += p.positions.length / 3;
    totalIndices += p.indices.length;
  }
  const positions = new Float32Array(totalVerts * 3);
  const normals = includeNormals ? new Float32Array(totalVerts * 3) : null;
  const matIds = includeMatId ? new Float32Array(totalVerts) : null;
  const uvs = includeUvs ? new Float32Array(totalVerts * 2) : null;
  const indices = new Uint32Array(totalIndices);

  let vOff = 0;
  let iOff = 0;
  for (const p of parts) {
    const vc = p.positions.length / 3;
    positions.set(p.positions, vOff * 3);
    if (normals) {
      if (p.normals && p.normals.length === p.positions.length) {
        normals.set(p.normals, vOff * 3);
      } else {
        const computed = computeSmoothNormals(p.positions, p.indices);
        normals.set(computed, vOff * 3);
      }
    }
    if (matIds) {
      if (p.matIds) {
        matIds.set(p.matIds, vOff);
      } else {
        matIds.fill(p.matId ?? 0, vOff, vOff + vc);
      }
    }
    if (uvs) {
      if (p.uvs && p.uvs.length === vc * 2) {
        uvs.set(p.uvs, vOff * 2);
      }
    }
    for (let i = 0; i < p.indices.length; i += 1) {
      indices[iOff + i] = p.indices[i] + vOff;
    }
    vOff += vc;
    iOff += p.indices.length;
  }

  return { positions, normals, matIds, uvs, indices };
}

/** 焊接相近顶点以便 MeshoptSimplifier 有效塌缩（单材质内调用，零跨材质渗色） */
function weldPositionsForSimplify(positions, indices, snapMeters = 0.01) {
  const inv = 1 / snapMeters;
  const map = new Map();
  const vCount = positions.length / 3;
  const remap = new Uint32Array(vCount);
  const newPos = [];

  for (let i = 0; i < vCount; i += 1) {
    const x = positions[i * 3];
    const y = positions[i * 3 + 1];
    const z = positions[i * 3 + 2];
    const key = `${Math.round(x * inv)},${Math.round(y * inv)},${Math.round(z * inv)}`;
    let idx = map.get(key);
    if (idx === undefined) {
      idx = newPos.length / 3;
      map.set(key, idx);
      newPos.push(x, y, z);
    }
    remap[i] = idx;
  }

  const cleanIndices = [];
  for (let i = 0; i < indices.length; i += 3) {
    const a = remap[indices[i]];
    const b = remap[indices[i + 1]];
    const c = remap[indices[i + 2]];
    if (a !== b && b !== c && a !== c) {
      cleanIndices.push(a, b, c);
    }
  }
  return {
    positions: new Float32Array(newPos),
    indices: new Uint32Array(cleanIndices),
  };
}

function compactGeometry(MeshoptSimplifier, positions, indices, extras = {}) {
  if (indices.length === 0) {
    return {
      positions: new Float32Array(0),
      indices: new Uint32Array(0),
      normals: extras.normals ? new Float32Array(0) : null,
      matIds: extras.matIds ? new Float32Array(0) : null,
    };
  }
  const idxCopy = new Uint32Array(indices);
  const [remap, unique] = MeshoptSimplifier.compactMesh(idxCopy);
  const newPos = new Float32Array(unique * 3);
  const newNorm = extras.normals ? new Float32Array(unique * 3) : null;
  const newMat = extras.matIds ? new Float32Array(unique) : null;

  for (let oldIdx = 0; oldIdx < remap.length; oldIdx += 1) {
    const newIdx = remap[oldIdx];
    if (newIdx === 0xffffffff) continue;
    newPos[newIdx * 3] = positions[oldIdx * 3];
    newPos[newIdx * 3 + 1] = positions[oldIdx * 3 + 1];
    newPos[newIdx * 3 + 2] = positions[oldIdx * 3 + 2];
    if (newNorm) {
      newNorm[newIdx * 3] = extras.normals[oldIdx * 3];
      newNorm[newIdx * 3 + 1] = extras.normals[oldIdx * 3 + 1];
      newNorm[newIdx * 3 + 2] = extras.normals[oldIdx * 3 + 2];
    }
    if (newMat) {
      newMat[newIdx] = extras.matIds[oldIdx];
    }
  }
  return { positions: newPos, indices: idxCopy, normals: newNorm, matIds: newMat };
}

/**
 * 按折痕角（cos(45°) = 0.707）计算法线：
 * - 曲面/山体/树冠保持平滑共享顶点；
 * - 墙体/台阶/广场 90° 锐边自动拆点保持锐利法线，消除黑三角与斜向暗纹。
 */
function computeCreaseNormals(positions, indices, cosThreshold = 0.707) {
  const vCount = positions.length / 3;
  const triCount = Math.floor(indices.length / 3);
  const faceNormals = new Float32Array(triCount * 3);
  const adj = Array.from({ length: vCount }, () => []);

  for (let t = 0; t < triCount; t += 1) {
    const a = indices[t * 3];
    const b = indices[t * 3 + 1];
    const c = indices[t * 3 + 2];
    const ax = positions[a * 3], ay = positions[a * 3 + 1], az = positions[a * 3 + 2];
    const e1x = positions[b * 3] - ax, e1y = positions[b * 3 + 1] - ay, e1z = positions[b * 3 + 2] - az;
    const e2x = positions[c * 3] - ax, e2y = positions[c * 3 + 1] - ay, e2z = positions[c * 3 + 2] - az;
    let nx = e1y * e2z - e1z * e2y;
    let ny = e1z * e2x - e1x * e2z;
    let nz = e1x * e2y - e1y * e2x;
    const len = Math.hypot(nx, ny, nz);
    if (len > 1e-8) {
      nx /= len; ny /= len; nz /= len;
    } else {
      nx = 0; ny = 1; nz = 0;
    }
    faceNormals[t * 3] = nx;
    faceNormals[t * 3 + 1] = ny;
    faceNormals[t * 3 + 2] = nz;
    adj[a].push(t);
    adj[b].push(t);
    adj[c].push(t);
  }

  const outPos = [];
  const outNorm = [];
  const outIdx = new Uint32Array(triCount * 3);
  const vertCache = new Map();

  for (let t = 0; t < triCount; t += 1) {
    const fnx = faceNormals[t * 3];
    const fny = faceNormals[t * 3 + 1];
    const fnz = faceNormals[t * 3 + 2];
    for (let k = 0; k < 3; k += 1) {
      const v = indices[t * 3 + k];
      let sx = 0, sy = 0, sz = 0;
      const list = adj[v];
      for (let j = 0; j < list.length; j += 1) {
        const nt = list[j];
        const nnx = faceNormals[nt * 3];
        const nny = faceNormals[nt * 3 + 1];
        const nnz = faceNormals[nt * 3 + 2];
        if (fnx * nnx + fny * nny + fnz * nnz >= cosThreshold) {
          sx += nnx; sy += nny; sz += nnz;
        }
      }
      const slen = Math.hypot(sx, sy, sz);
      if (slen > 1e-8) {
        sx /= slen; sy /= slen; sz /= slen;
      } else {
        sx = fnx; sy = fny; sz = fnz;
      }
      const key = `${v}:${Math.round(sx * 16)},${Math.round(sy * 16)},${Math.round(sz * 16)}`;
      let nv = vertCache.get(key);
      if (nv === undefined) {
        nv = outPos.length / 3;
        vertCache.set(key, nv);
        outPos.push(positions[v * 3], positions[v * 3 + 1], positions[v * 3 + 2]);
        outNorm.push(sx, sy, sz);
      }
      outIdx[t * 3 + k] = nv;
    }
  }

  return {
    positions: new Float32Array(outPos),
    normals: new Float32Array(outNorm),
    indices: outIdx,
  };
}

function computeHorizontalFraction(positions, indices) {
  const triCount = Math.floor(indices.length / 3);
  if (triCount === 0) return 0;
  let horiz = 0;
  for (let i = 0; i < indices.length; i += 3) {
    const i0 = indices[i] * 3;
    const i1 = indices[i + 1] * 3;
    const i2 = indices[i + 2] * 3;
    const e1x = positions[i1] - positions[i0];
    const e1y = positions[i1 + 1] - positions[i0 + 1];
    const e1z = positions[i1 + 2] - positions[i0 + 2];
    const e2x = positions[i2] - positions[i0];
    const e2y = positions[i2 + 1] - positions[i0 + 1];
    const e2z = positions[i2 + 2] - positions[i0 + 2];
    const nx = e1y * e2z - e1z * e2y;
    const ny = e1z * e2x - e1x * e2z;
    const nz = e1x * e2y - e1y * e2x;
    const len = Math.hypot(nx, ny, nz);
    if (len > 1e-8 && Math.abs(ny) / len > 0.85) horiz += 1;
  }
  return horiz / triCount;
}

function simplifySingleMaterialGeometry(
  MeshoptSimplifier,
  positions,
  indices,
  targetTris,
  targetError,
  snapMeters = 0.015,
  flags = [],
  { minKeepTris = 20, allowCoarseFallback = false, creaseCos = 0.35 } = {},
) {
  const srcTris = Math.floor(indices.length / 3);
  if (srcTris <= targetTris || srcTris < minKeepTris) {
    const compacted = compactGeometry(MeshoptSimplifier, positions, indices);
    return computeCreaseNormals(compacted.positions, compacted.indices, creaseCos);
  }
  const welded = weldPositionsForSimplify(positions, indices, snapMeters);
  if (welded.indices.length < 3) {
    const compacted = compactGeometry(MeshoptSimplifier, positions, indices);
    return computeCreaseNormals(compacted.positions, compacted.indices, creaseCos);
  }
  const targetIndexCount = Math.max(12, Math.floor(targetTris) * 3);
  let simplified = welded.indices;
  if (welded.indices.length > targetIndexCount) {
    [simplified] = MeshoptSimplifier.simplify(
      welded.indices,
      welded.positions,
      3,
      targetIndexCount,
      targetError,
      flags,
    );
  }
  let useIdx = simplified.length >= 3 ? simplified : welded.indices;
  let usePos = welded.positions;

  // 对非水平离散碎片（树叶/题字/雕花栏板等）若常规 simplify 压不动，先用更大顶点聚类焊接 + 二次宽松简化（单 matId 内绝无串色）
  if (allowCoarseFallback && srcTris > 300 && useIdx.length > targetIndexCount * 2.5) {
    const coarseSnap = Math.max(snapMeters * 6, 0.08);
    const coarseWelded = weldPositionsForSimplify(usePos, useIdx, coarseSnap);
    if (coarseWelded.indices.length >= 3) {
      let coarseSimp = coarseWelded.indices;
      if (coarseWelded.indices.length > targetIndexCount) {
        [coarseSimp] = MeshoptSimplifier.simplify(
          coarseWelded.indices,
          coarseWelded.positions,
          3,
          targetIndexCount,
          Math.min(0.5, targetError * 3),
          [],
        );
      }
      if (coarseSimp.length >= 3 && coarseSimp.length < useIdx.length) {
        usePos = coarseWelded.positions;
        useIdx = coarseSimp;
      } else if (coarseWelded.indices.length < useIdx.length) {
        usePos = coarseWelded.positions;
        useIdx = coarseWelded.indices;
      }
    }
  }

  const compacted = compactGeometry(MeshoptSimplifier, usePos, useIdx);
  return computeCreaseNormals(compacted.positions, compacted.indices, creaseCos);
}

/** 按三角形质心把超大网格切分到 120m 空间格网，避免单个巨型网格污染视锥剔除 */
function splitPrimitiveByGrid(prim, cellSize) {
  const { positions, normals, uvs, indices } = prim;
  const buckets = new Map();
  for (let i = 0; i < indices.length; i += 3) {
    const a = indices[i];
    const b = indices[i + 1];
    const c = indices[i + 2];
    const cx = (positions[a * 3] + positions[b * 3] + positions[c * 3]) / 3;
    const cz = (positions[a * 3 + 2] + positions[b * 3 + 2] + positions[c * 3 + 2]) / 3;
    const gx = Math.floor(cx / cellSize);
    const gz = Math.floor(cz / cellSize);
    const key = `${gx},${gz}`;
    let bucket = buckets.get(key);
    if (!bucket) {
      bucket = { gx, gz, remap: new Map(), pos: [], norm: [], uv: [], idx: [] };
      buckets.set(key, bucket);
    }
    for (const vi of [a, b, c]) {
      let localIdx = bucket.remap.get(vi);
      if (localIdx === undefined) {
        localIdx = bucket.pos.length / 3;
        bucket.remap.set(vi, localIdx);
        bucket.pos.push(positions[vi * 3], positions[vi * 3 + 1], positions[vi * 3 + 2]);
        if (normals) {
          bucket.norm.push(normals[vi * 3], normals[vi * 3 + 1], normals[vi * 3 + 2]);
        }
        if (uvs) {
          bucket.uv.push(uvs[vi * 2], uvs[vi * 2 + 1]);
        }
      }
      bucket.idx.push(localIdx);
    }
  }

  const out = [];
  for (const b of buckets.values()) {
    out.push({
      gx: b.gx,
      gz: b.gz,
      positions: new Float32Array(b.pos),
      normals: normals ? new Float32Array(b.norm) : null,
      uvs: uvs ? new Float32Array(b.uv) : null,
      indices: new Uint32Array(b.idx),
    });
  }
  return out;
}

// ---------------------------------------------------------------------------
// GLB 2.0 + EXT_meshopt_compression (+ KHR_mesh_quantization) 写出器
// ---------------------------------------------------------------------------
function quantizeNormalsToSnorm8Padded(normals) {
  const vCount = normals.length / 3;
  const out = new Int8Array(vCount * 4);
  for (let i = 0; i < vCount; i += 1) {
    const o3 = i * 3;
    const o4 = i * 4;
    let nx = normals[o3];
    let ny = normals[o3 + 1];
    let nz = normals[o3 + 2];
    const len = Math.hypot(nx, ny, nz);
    if (len > 1e-8) {
      nx /= len; ny /= len; nz /= len;
    } else {
      nx = 0; ny = 1; nz = 0;
    }
    out[o4] = Math.max(-127, Math.min(127, Math.round(nx * 127)));
    out[o4 + 1] = Math.max(-127, Math.min(127, Math.round(ny * 127)));
    out[o4 + 2] = Math.max(-127, Math.min(127, Math.round(nz * 127)));
    out[o4 + 3] = 0;
  }
  return out;
}

class MeshoptGlbBuilder {
  constructor(MeshoptEncoder, { useQuantizedNormals = true, useQuantizedPositions = true } = {}) {
    this.encoder = MeshoptEncoder;
    this.useQuantizedNormals = useQuantizedNormals;
    this.useQuantizedPositions = useQuantizedPositions;
    this.binChunks = [];
    this.binLength = 0;
    this.bufferViews = [];
    this.accessors = [];
    this.materials = [];
    this.materialMap = new Map();
    this.textures = [];
    this.images = [];
    this.imageMap = new Map();
    this.samplers = [];
    this.meshes = [];
    this.nodes = [];
    this.rootNodes = [];
    this.usedQuantization = false;
    this.usedEmissiveStrength = false;
  }

  _appendBin(uint8) {
    const pad = (4 - (this.binLength % 4)) % 4;
    if (pad > 0) {
      this.binChunks.push(new Uint8Array(pad));
      this.binLength += pad;
    }
    const offset = this.binLength;
    this.binChunks.push(uint8);
    this.binLength += uint8.byteLength;
    return offset;
  }

  _addMeshoptBufferView(rawUint8, count, byteStride, mode, target) {
    const encoded = this.encoder.encodeGltfBuffer(rawUint8, count, byteStride, mode);
    const encodedCopy = new Uint8Array(encoded);
    const offset = this._appendBin(encodedCopy);
    const bv = {
      buffer: 0,
      byteOffset: 0,
      byteLength: count * byteStride,
      extensions: {
        EXT_meshopt_compression: {
          buffer: 0,
          byteOffset: offset,
          byteLength: encodedCopy.byteLength,
          byteStride,
          count,
          mode,
        },
      },
    };
    if (target) bv.target = target;
    if (mode === 'ATTRIBUTES') bv.byteStride = byteStride;
    const idx = this.bufferViews.length;
    this.bufferViews.push(bv);
    return idx;
  }

  addPaletteMaterial() {
    const key = '__PALETTE_PBR__';
    if (this.materialMap.has(key)) return this.materialMap.get(key);
    const idx = this.materials.length;
    this.materials.push({
      name: '__PALETTE_PBR__',
      doubleSided: true,
      pbrMetallicRoughness: {
        baseColorFactor: [1, 1, 1, 1],
        roughnessFactor: 0.85,
        metallicFactor: 0.0,
      },
    });
    this.materialMap.set(key, idx);
    return idx;
  }

  addSpecialMaterial(spec) {
    if (this.materialMap.has(spec.key)) return this.materialMap.get(spec.key);
    const mat = {
      name: spec.name,
      doubleSided: spec.doubleSided ?? true,
      pbrMetallicRoughness: {
        baseColorFactor: spec.baseColorFactor,
        roughnessFactor: spec.roughnessFactor,
        metallicFactor: spec.metallicFactor,
      },
    };
    if (spec.alphaMode && spec.alphaMode !== 'OPAQUE') {
      mat.alphaMode = spec.alphaMode;
      if (spec.alphaCutoff !== undefined) mat.alphaCutoff = spec.alphaCutoff;
    }
    if (spec.emissiveFactor && (spec.emissiveFactor[0] > 0 || spec.emissiveFactor[1] > 0 || spec.emissiveFactor[2] > 0)) {
      mat.emissiveFactor = spec.emissiveFactor;
      if (spec.emissiveStrength && Math.abs(spec.emissiveStrength - 1) > 1e-3) {
        mat.extensions = {
          KHR_materials_emissive_strength: { emissiveStrength: spec.emissiveStrength },
        };
        this.usedEmissiveStrength = true;
      }
    }
    if (spec.image) {
      let imgIdx = this.imageMap.get(spec.image.hash);
      if (imgIdx === undefined) {
        const imgOffset = this._appendBin(spec.image.bytes);
        const bvIdx = this.bufferViews.length;
        this.bufferViews.push({
          buffer: 0,
          byteOffset: imgOffset,
          byteLength: spec.image.bytes.byteLength,
        });
        imgIdx = this.images.length;
        this.images.push({
          name: spec.image.name,
          mimeType: spec.image.mimeType,
          bufferView: bvIdx,
        });
        this.imageMap.set(spec.image.hash, imgIdx);
      }
      if (this.samplers.length === 0) {
        this.samplers.push({
          magFilter: 9729,
          minFilter: 9987,
          wrapS: 10497,
          wrapT: 10497,
        });
      }
      const texIdx = this.textures.length;
      this.textures.push({ sampler: 0, source: imgIdx });
      mat.pbrMetallicRoughness.baseColorTexture = { index: texIdx, texCoord: 0 };
    }
    const idx = this.materials.length;
    this.materials.push(mat);
    this.materialMap.set(spec.key, idx);
    return idx;
  }

  addMeshNode({ name, translation, positions, normals, matIds, uvs, indices, materialIndex = null, exactPositions = false }) {
    if (!positions || positions.length === 0 || !indices || indices.length === 0) return -1;

    // 1. 顶点缓存与压缩重排（Meshopt reorderMesh）
    const idxU32 = new Uint32Array(indices);
    const [remap, uniqueVerts] = this.encoder.reorderMesh(idxU32, true, true);
    if (uniqueVerts === 0) return -1;

    const tx = translation ? roundN(translation[0], 5) : 0;
    const ty = translation ? roundN(translation[1], 5) : 0;
    const tz = translation ? roundN(translation[2], 5) : 0;

    const reorderedPos = new Float32Array(uniqueVerts * 3);
    const reorderedNorm = normals ? new Float32Array(uniqueVerts * 3) : null;
    const reorderedMat = matIds ? new Float32Array(uniqueVerts) : null;
    const reorderedUv = uvs ? new Float32Array(uniqueVerts * 2) : null;

    let minX = Infinity, minY = Infinity, minZ = Infinity;
    let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;

    for (let oldIdx = 0; oldIdx < remap.length; oldIdx += 1) {
      const newIdx = remap[oldIdx];
      if (newIdx === 0xffffffff) continue;
      const x = positions[oldIdx * 3] - tx;
      const y = positions[oldIdx * 3 + 1] - ty;
      const z = positions[oldIdx * 3 + 2] - tz;
      reorderedPos[newIdx * 3] = x;
      reorderedPos[newIdx * 3 + 1] = y;
      reorderedPos[newIdx * 3 + 2] = z;
      if (x < minX) minX = x;
      if (y < minY) minY = y;
      if (z < minZ) minZ = z;
      if (x > maxX) maxX = x;
      if (y > maxY) maxY = y;
      if (z > maxZ) maxZ = z;
      if (reorderedNorm) {
        reorderedNorm[newIdx * 3] = normals[oldIdx * 3];
        reorderedNorm[newIdx * 3 + 1] = normals[oldIdx * 3 + 1];
        reorderedNorm[newIdx * 3 + 2] = normals[oldIdx * 3 + 2];
      }
      if (reorderedMat) {
        reorderedMat[newIdx] = matIds[oldIdx];
      }
      if (reorderedUv) {
        reorderedUv[newIdx * 2] = uvs[oldIdx * 2];
        reorderedUv[newIdx * 2 + 1] = uvs[oldIdx * 2 + 1];
      }
    }

    const attributes = {};

    // POSITION: KHR_mesh_quantization 各向同性 INT16 局部量化（half <= 500 时启用，120m 分块精度 <1.8mm；超大跨度背景板保留 Float32）
    const half = Math.max(
      Math.abs(minX),
      Math.abs(maxX),
      Math.abs(minY),
      Math.abs(maxY),
      Math.abs(minZ),
      Math.abs(maxZ),
      1e-3,
    );
    let nodeScale = null;
    if (this.useQuantizedPositions && !exactPositions && half <= 500) {
      const posScale = half / 32767;
      const invPosScale = 32767 / half;
      const qPos = new Int16Array(uniqueVerts * 4);
      let qMinX = 32767, qMinY = 32767, qMinZ = 32767;
      let qMaxX = -32767, qMaxY = -32767, qMaxZ = -32767;
      for (let i = 0; i < uniqueVerts; i += 1) {
        const qx = Math.max(-32767, Math.min(32767, Math.round(reorderedPos[i * 3] * invPosScale)));
        const qy = Math.max(-32767, Math.min(32767, Math.round(reorderedPos[i * 3 + 1] * invPosScale)));
        const qz = Math.max(-32767, Math.min(32767, Math.round(reorderedPos[i * 3 + 2] * invPosScale)));
        qPos[i * 4] = qx;
        qPos[i * 4 + 1] = qy;
        qPos[i * 4 + 2] = qz;
        qPos[i * 4 + 3] = 0;
        if (qx < qMinX) qMinX = qx;
        if (qy < qMinY) qMinY = qy;
        if (qz < qMinZ) qMinZ = qz;
        if (qx > qMaxX) qMaxX = qx;
        if (qy > qMaxY) qMaxY = qy;
        if (qz > qMaxZ) qMaxZ = qz;
      }
      const posBv = this._addMeshoptBufferView(
        new Uint8Array(qPos.buffer, qPos.byteOffset, qPos.byteLength),
        uniqueVerts,
        8,
        'ATTRIBUTES',
        34962,
      );
      attributes.POSITION = this.accessors.length;
      this.accessors.push({
        bufferView: posBv,
        componentType: 5122,
        count: uniqueVerts,
        type: 'VEC3',
        min: [qMinX, qMinY, qMinZ],
        max: [qMaxX, qMaxY, qMaxZ],
      });
      nodeScale = posScale;
      this.usedQuantization = true;
    } else {
      const posBv = this._addMeshoptBufferView(
        new Uint8Array(reorderedPos.buffer, reorderedPos.byteOffset, reorderedPos.byteLength),
        uniqueVerts,
        12,
        'ATTRIBUTES',
        34962,
      );
      attributes.POSITION = this.accessors.length;
      this.accessors.push({
        bufferView: posBv,
        componentType: 5126,
        count: uniqueVerts,
        type: 'VEC3',
        min: [minX, minY, minZ],
        max: [maxX, maxY, maxZ],
      });
    }

    // NORMAL: SNORM8 4-byte padded (KHR_mesh_quantization) 或 Float32
    if (reorderedNorm) {
      if (this.useQuantizedNormals) {
        const qNorm = quantizeNormalsToSnorm8Padded(reorderedNorm);
        const normBv = this._addMeshoptBufferView(
          new Uint8Array(qNorm.buffer, qNorm.byteOffset, qNorm.byteLength),
          uniqueVerts,
          4,
          'ATTRIBUTES',
          34962,
        );
        attributes.NORMAL = this.accessors.length;
        this.accessors.push({
          bufferView: normBv,
          componentType: 5120,
          normalized: true,
          count: uniqueVerts,
          type: 'VEC3',
        });
        this.usedQuantization = true;
      } else {
        const normBv = this._addMeshoptBufferView(
          new Uint8Array(reorderedNorm.buffer, reorderedNorm.byteOffset, reorderedNorm.byteLength),
          uniqueVerts,
          12,
          'ATTRIBUTES',
          34962,
        );
        attributes.NORMAL = this.accessors.length;
        this.accessors.push({
          bufferView: normBv,
          componentType: 5126,
          count: uniqueVerts,
          type: 'VEC3',
        });
      }
    }

    // _MAT_ID: UNSIGNED_SHORT (5123) 4-byte padded (u16 + 2B 0-padding, GLTFLoader 转 _mat_id)
    if (reorderedMat) {
      const qMat = new Uint16Array(uniqueVerts * 2);
      for (let i = 0; i < uniqueVerts; i += 1) {
        qMat[i * 2] = Math.max(0, Math.min(65535, Math.round(reorderedMat[i])));
        qMat[i * 2 + 1] = 0;
      }
      const matBv = this._addMeshoptBufferView(
        new Uint8Array(qMat.buffer, qMat.byteOffset, qMat.byteLength),
        uniqueVerts,
        4,
        'ATTRIBUTES',
        34962,
      );
      attributes._MAT_ID = this.accessors.length;
      this.accessors.push({
        bufferView: matBv,
        componentType: 5123,
        count: uniqueVerts,
        type: 'SCALAR',
      });
    }

    // TEXCOORD_0: Float32 VEC2 (8-byte stride)
    if (reorderedUv) {
      const uvBv = this._addMeshoptBufferView(
        new Uint8Array(reorderedUv.buffer, reorderedUv.byteOffset, reorderedUv.byteLength),
        uniqueVerts,
        8,
        'ATTRIBUTES',
        34962,
      );
      attributes.TEXCOORD_0 = this.accessors.length;
      this.accessors.push({
        bufferView: uvBv,
        componentType: 5126,
        count: uniqueVerts,
        type: 'VEC2',
      });
    }

    // indices: Uint16 (<=65535) or Uint32
    let idxTyped;
    let idxCompType;
    let idxStride;
    if (uniqueVerts <= 65535) {
      idxTyped = new Uint16Array(idxU32.length);
      for (let i = 0; i < idxU32.length; i += 1) idxTyped[i] = idxU32[i];
      idxCompType = 5123;
      idxStride = 2;
    } else {
      idxTyped = idxU32;
      idxCompType = 5125;
      idxStride = 4;
    }
    const idxBv = this._addMeshoptBufferView(
      new Uint8Array(idxTyped.buffer, idxTyped.byteOffset, idxTyped.byteLength),
      idxTyped.length,
      idxStride,
      'TRIANGLES',
      34963,
    );
    const idxAccessor = this.accessors.length;
    this.accessors.push({
      bufferView: idxBv,
      componentType: idxCompType,
      count: idxTyped.length,
      type: 'SCALAR',
    });

    const primDef = {
      mode: 4,
      attributes,
      indices: idxAccessor,
    };
    if (materialIndex !== null && materialIndex !== undefined) {
      primDef.material = materialIndex;
    }

    const meshIdx = this.meshes.length;
    this.meshes.push({ name, primitives: [primDef] });

    const nodeDef = { name, mesh: meshIdx };
    if (translation && (tx !== 0 || ty !== 0 || tz !== 0)) {
      nodeDef.translation = [tx, ty, tz];
    }
    if (nodeScale !== null) {
      nodeDef.scale = [nodeScale, nodeScale, nodeScale];
    }
    const nodeIdx = this.nodes.length;
    this.nodes.push(nodeDef);
    this.rootNodes.push(nodeIdx);
    return nodeIdx;
  }

  toGlbBuffer() {
    const binPad = (4 - (this.binLength % 4)) % 4;
    const paddedBinLen = this.binLength + binPad;
    const binAll = new Uint8Array(paddedBinLen);
    let cursor = 0;
    for (const chunk of this.binChunks) {
      binAll.set(chunk, cursor);
      cursor += chunk.byteLength;
    }

    const extensionsUsed = ['EXT_meshopt_compression'];
    const extensionsRequired = ['EXT_meshopt_compression'];
    if (this.usedQuantization) {
      extensionsUsed.push('KHR_mesh_quantization');
      extensionsRequired.push('KHR_mesh_quantization');
    }
    if (this.usedEmissiveStrength) {
      extensionsUsed.push('KHR_materials_emissive_strength');
    }

    const gltf = {
      asset: { version: '2.0', generator: '3d-jizhong/optimize-web-assets.mjs' },
      extensionsUsed,
      extensionsRequired,
      scene: 0,
      scenes: [{ nodes: this.rootNodes }],
      nodes: this.nodes,
      meshes: this.meshes,
      accessors: this.accessors,
      bufferViews: this.bufferViews,
      buffers: [{ byteLength: paddedBinLen }],
    };
    if (this.materials.length > 0) gltf.materials = this.materials;
    if (this.textures.length > 0) gltf.textures = this.textures;
    if (this.images.length > 0) gltf.images = this.images;
    if (this.samplers.length > 0) gltf.samplers = this.samplers;

    const jsonBytes = Buffer.from(JSON.stringify(gltf), 'utf8');
    const jsonPad = (4 - (jsonBytes.byteLength % 4)) % 4;
    const paddedJsonLen = jsonBytes.byteLength + jsonPad;
    const totalLength = 12 + 8 + paddedJsonLen + 8 + paddedBinLen;

    const out = Buffer.allocUnsafe(totalLength);
    // GLB Header
    out.writeUInt32LE(0x46546c67, 0);
    out.writeUInt32LE(2, 4);
    out.writeUInt32LE(totalLength, 8);
    // JSON Chunk
    out.writeUInt32LE(paddedJsonLen, 12);
    out.writeUInt32LE(0x4e4f534a, 16);
    jsonBytes.copy(out, 20);
    for (let i = 0; i < jsonPad; i += 1) out[20 + jsonBytes.byteLength + i] = 0x20;
    // BIN Chunk
    const binHeaderOff = 20 + paddedJsonLen;
    out.writeUInt32LE(paddedBinLen, binHeaderOff);
    out.writeUInt32LE(0x004e4942, binHeaderOff + 4);
    Buffer.from(binAll.buffer, binAll.byteOffset, binAll.byteLength).copy(out, binHeaderOff + 8);
    return out;
  }
}

async function loadDracoDecoder() {
  // web_app/package.json 声明了 "type": "module"，直接 require public/draco/*.js 会被 Node v24 当作 ESM 返回空对象 {}；
  // 通过 CommonJS 包装函数执行源码，稳定取出 DracoDecoderModule。
  const dracoWrapperPath = path.join(WEB_APP_DIR, 'public/draco/draco_wasm_wrapper.js');
  const dracoWrapperCode = fs.readFileSync(dracoWrapperPath, 'utf8');
  const dracoMod = { exports: {} };
  const loadDracoCjs = new Function('module', 'exports', 'require', '__filename', '__dirname', dracoWrapperCode);
  loadDracoCjs(dracoMod, dracoMod.exports, require, dracoWrapperPath, path.dirname(dracoWrapperPath));
  const DracoDecoderModule = dracoMod.exports?.DracoDecoderModule ?? dracoMod.exports;
  if (typeof DracoDecoderModule !== 'function') {
    throw new Error(`DracoDecoderModule 加载失败，实际类型: ${typeof DracoDecoderModule}`);
  }

  const dracoWasm = fs.readFileSync(path.join(WEB_APP_DIR, 'public/draco/draco_decoder.wasm'));
  return new Promise((resolve, reject) => {
    let settled = false;
    const done = (mod) => {
      if (!settled && mod) {
        settled = true;
        resolve(mod);
      }
    };
    try {
      const maybePromise = DracoDecoderModule({
        wasmBinary: dracoWasm,
        onModuleLoaded: done,
      });
      if (maybePromise && typeof maybePromise.then === 'function') {
        maybePromise.then(done, (err) => {
          if (!settled) {
            settled = true;
            reject(err);
          }
        });
      }
    } catch (err) {
      if (!settled) {
        settled = true;
        reject(err);
      }
    }
  });
}

async function main() {
  const t0 = Date.now();
  console.log('=== [optimize-web-assets] 导出全校预览和高精分块 ===');

  fs.mkdirSync(OPT_DIR, { recursive: true });
  fs.mkdirSync(TILES_DIR, { recursive: true });

  // 1. 初始化离线 Draco 解码和 Meshopt 编解码工具
  const [draco] = await Promise.all([
    loadDracoDecoder(),
    MeshoptEncoder.ready,
    MeshoptSimplifier.ready,
  ]);
  console.log(`[init] Draco WASM 与 Meshopt 就绪 (${Date.now() - t0} ms)`);

  // 读取原始 landmarks.json（只读）
  const rawLandmarks = JSON.parse(fs.readFileSync(path.join(ASSETS_DIR, 'landmarks.json'), 'utf8'));
  const spawnPos = rawLandmarks.spawn_point.position;

  // -------------------------------------------------------------------------
  // 2. 解码 4 份可视 GLB（清孤儿 + 剔旧学堂 + 材质分类 + 调色板去重）
  // -------------------------------------------------------------------------
  const paletteEntries = [];
  const paletteKeyToId = new Map();

  function getOrAddPaletteEntry(mat) {
    const name = mat?.name || '';
    const pbr = mat?.pbrMetallicRoughness || {};
    const bc = pbr.baseColorFactor || [1, 1, 1, 1];
    const roughness = roundN(pbr.roughnessFactor ?? 1.0, 4);
    const metalness = roundN(pbr.metallicFactor ?? 1.0, 4);
    const ef = mat?.emissiveFactor || [0, 0, 0];
    const es = mat?.extensions?.KHR_materials_emissive_strength?.emissiveStrength ?? 1.0;
    const emissive = [roundN(ef[0] * es, 4), roundN(ef[1] * es, 4), roundN(ef[2] * es, 4)];
    const hasEmissive = emissive[0] + emissive[1] + emissive[2] > 0.002;
    const isTail = name.includes('尾灯');
    const isLamp = name.includes('灯');
    const isGlass = name.includes('玻璃');
    const emissiveKind = isTail ? 2 : isLamp ? 1 : isGlass ? 3 : hasEmissive ? 1 : 0;

    const baseColor = [roundN(bc[0], 4), roundN(bc[1], 4), roundN(bc[2], 4)];
    const key = `${baseColor.join(',')}|${roughness}|${metalness}|${emissive.join(',')}|${emissiveKind}`;
    let id = paletteKeyToId.get(key);
    if (id === undefined) {
      id = paletteEntries.length;
      paletteKeyToId.set(key, id);
      paletteEntries.push({
        baseColor,
        roughness,
        metalness,
        emissive,
        emissiveKind,
      });
    }
    return id;
  }

  const visualSources = [
    { rel: 'zones/zone_01_heritage_core.glb', zone: 'zone_01_heritage_core', filterLegacy: false },
    { rel: 'zones/zone_02_campus_modern.glb', zone: 'zone_02_campus_modern', filterLegacy: true },
    { rel: 'zones/academies_v50.glb', zone: 'zone_02_campus_modern', filterLegacy: false },
    { rel: 'zones/zone_03_foliage.glb', zone: 'zone_03_foliage', filterLegacy: false },
  ];

  // tileBuckets: key -> { id, zone, gx, gz, isBg, paletteParts: [], specialParts: Map<key, {spec, parts}> }
  const tileBuckets = new Map();
  // 活跃水体独立收集（永久挂载在 Tier-0，首屏即见即点且零 Z-fighting）
  const waterSpecialMap = new Map();

  let srcVisualBytes = 0;
  let srcVisualReachPrims = 0;
  let srcVisualDroppedLegacy = 0;
  let srcVisualOrphanMeshes = 0;

  function ensureTileBucket(key, id, zone, gx, gz, isBg = false) {
    let bucket = tileBuckets.get(key);
    if (!bucket) {
      bucket = {
        key,
        id,
        zone,
        gx,
        gz,
        isBg,
        paletteParts: [],
        specialMap: new Map(),
      };
      tileBuckets.set(key, bucket);
    }
    return bucket;
  }

  const zonePrefix = {
    zone_01_heritage_core: 'z1',
    zone_02_campus_modern: 'z2',
    zone_03_foliage: 'z3',
  };

  for (const src of visualSources) {
    const filePath = path.join(ASSETS_DIR, src.rel);
    const { gltf, bin, fileBytes } = readGlb(filePath);
    srcVisualBytes += fileBytes;

    const nodes = gltf.nodes || [];
    const meshes = gltf.meshes || [];
    const materials = gltf.materials || [];
    const textures = gltf.textures || [];
    const images = gltf.images || [];
    const bufferViews = gltf.bufferViews || [];
    const roots = gltf.scenes?.[gltf.scene ?? 0]?.nodes || [];

    const reachableMeshSet = new Set();
    const visitedNodes = new Set();

    function extractImageSpec(texInfo) {
      const tex = textures[texInfo.index];
      const img = images[tex.source];
      const bv = bufferViews[img.bufferView];
      const bytes = new Uint8Array(
        bin.buffer,
        bin.byteOffset + (bv.byteOffset || 0),
        bv.byteLength,
      ).slice();
      return {
        name: img.name || `img_${tex.source}`,
        mimeType: img.mimeType || 'image/png',
        bytes,
        hash: sha256Short(bytes, 12),
      };
    }

    function walk(nodeIdx, parentMat) {
      if (visitedNodes.has(nodeIdx)) return;
      visitedNodes.add(nodeIdx);
      const node = nodes[nodeIdx];
      const worldMat = mat4Multiply(parentMat, mat4FromNode(node));
      const srcName = node.extras?.source_object ?? '';
      const preserveInMacro = srcName === '中山广场 · 分缝石铺与甬道'
        || srcName === '男三区球场 · 场缘缝隙修补'
        || srcName === '高一学堂 · 状元桥至西门红砖路';

      if (src.filterLegacy && LEGACY_ACADEMIES_RE.test(srcName)) {
        srcVisualDroppedLegacy += 1;
        return;
      }

      if (node.mesh !== undefined) {
        reachableMeshSet.add(node.mesh);
        const mesh = meshes[node.mesh];
        for (const prim of mesh.primitives || []) {
          if ((prim.mode ?? 4) !== 4) continue;
          srcVisualReachPrims += 1;

          const mat = prim.material !== undefined ? materials[prim.material] : null;
          const matName = mat?.name || '';
          const pbr = mat?.pbrMetallicRoughness || {};
          const isWater = WATER_MATERIAL_NAMES.has(matName);
          const hasTex = Boolean(
            pbr.baseColorTexture ||
              pbr.metallicRoughnessTexture ||
              mat?.normalTexture ||
              mat?.occlusionTexture ||
              mat?.emissiveTexture,
          );
          const alphaMode = mat?.alphaMode ?? 'OPAQUE';
          const isBlend = alphaMode === 'BLEND';

          let wantedUvKey = null;
          let specialSpec = null;
          let paletteMatId = -1;

          if (isWater || hasTex || alphaMode !== 'OPAQUE') {
            const texInfo = pbr.baseColorTexture || null;
            if (texInfo) {
              wantedUvKey = `TEXCOORD_${texInfo.texCoord ?? 0}`;
            }
            const imgSpec = texInfo ? extractImageSpec(texInfo) : null;
            const bc = pbr.baseColorFactor || [1, 1, 1, 1];
            const ef = mat?.emissiveFactor || [0, 0, 0];
            const es = mat?.extensions?.KHR_materials_emissive_strength?.emissiveStrength ?? 1.0;
            const kind = isWater ? 'water' : hasTex ? 'textured' : 'alpha';
            const roughnessFactor = pbr.roughnessFactor ?? 1;
            const metallicFactor = pbr.metallicFactor ?? 1;
            const doubleSided = mat?.doubleSided ?? true;
            const materialKey = JSON.stringify([
              kind, matName, bc, roughnessFactor, metallicFactor, alphaMode,
              mat?.alphaCutoff, doubleSided, ef, es, imgSpec?.hash,
            ]);
            // 透明部件保持独立的绘制排序。
            const key = isBlend && !isWater ? `${materialKey}|${srcVisualReachPrims}` : materialKey;
            specialSpec = {
              key,
              kind,
              name: matName || `${kind}_mat`,
              baseColorFactor: bc,
              roughnessFactor,
              metallicFactor,
              alphaMode,
              alphaCutoff: mat?.alphaCutoff,
              doubleSided,
              emissiveFactor: ef,
              emissiveStrength: es,
              image: imgSpec,
              // 为 Tier-0 壳提供匹配的纯色兜底，避免 Tier-0 嵌入 PNG 贴图
              fallbackPaletteId: getOrAddPaletteEntry(mat),
            };
          } else {
            paletteMatId = getOrAddPaletteEntry(mat);
          }

          const decoded = decodePrimitive(draco, gltf, bin, prim, wantedUvKey);
          if (!decoded.positions || !decoded.indices || decoded.indices.length === 0) continue;

          const world = transformPrimitiveToWorld(
            decoded.positions,
            decoded.normals,
            decoded.indices,
            worldMat,
            true,
          );

          // 活跃湖面全部进入 Tier-0 独立水体节点（首屏即可见/可点击，无 Z-fighting）
          if (isWater && specialSpec) {
            let entry = waterSpecialMap.get(specialSpec.key);
            if (!entry) {
              entry = { spec: specialSpec, parts: [] };
              waterSpecialMap.set(specialSpec.key, entry);
            }
            entry.parts.push({
              positions: world.positions,
              normals: world.normals,
              uvs: null,
              indices: world.indices,
            });
            continue;
          }

          const bounds = computeBounds(world.positions);
          const isBg = bounds.spanX > BG_SPAN_THRESHOLD || bounds.spanZ > BG_SPAN_THRESHOLD;
          const fullPart = { ...world, uvs: decoded.uvs };

          function addTilePart(tile, part) {
            if (specialSpec) {
              let entry = tile.specialMap.get(specialSpec.key);
              if (!entry) {
                entry = { spec: specialSpec, parts: [] };
                tile.specialMap.set(specialSpec.key, entry);
              }
              entry.parts.push({ ...part, preserveInMacro });
            } else {
              tile.paletteParts.push({
                positions: part.positions,
                normals: part.normals,
                indices: part.indices,
                matId: paletteMatId,
                preserveInMacro,
              });
            }
          }

          if (isBg) {
            const tile = ensureTileBucket('bg_panorama', 'bg_panorama', 'zone_01_heritage_core', 0, 0, true);
            addTilePart(tile, fullPart);
            continue;
          }

          // 超大跨块网格（如地形/校道）按三角形质心切入精确 120m 格网
          if (bounds.spanX > SPLIT_SPAN_THRESHOLD || bounds.spanZ > SPLIT_SPAN_THRESHOLD) {
            const slices = splitPrimitiveByGrid(fullPart, TILE_SIZE);
            for (const sl of slices) {
              const id = `${zonePrefix[src.zone]}_${formatCellCoord(sl.gx)}_${formatCellCoord(sl.gz)}`;
              const tile = ensureTileBucket(id, id, src.zone, sl.gx, sl.gz, false);
              addTilePart(tile, sl);
            }
          } else {
            const gx = Math.floor(bounds.center[0] / TILE_SIZE);
            const gz = Math.floor(bounds.center[2] / TILE_SIZE);
            const id = `${zonePrefix[src.zone]}_${formatCellCoord(gx)}_${formatCellCoord(gz)}`;
            const tile = ensureTileBucket(id, id, src.zone, gx, gz, false);
            addTilePart(tile, fullPart);
          }
        }
      }

      for (const childIdx of node.children || []) {
        walk(childIdx, worldMat);
      }
    }

    const ident = mat4Identity();
    for (const r of roots) walk(r, ident);
    const orphans = meshes.length - reachableMeshSet.size;
    srcVisualOrphanMeshes += orphans;
    console.log(
      `[visual] 解码 ${src.rel}: ${formatMB(fileBytes)}, 可达网格=${reachableMeshSet.size}/${meshes.length} (清除孤儿=${orphans})`,
    );
  }

  // 合并极碎边缘分块（< TINY_TILE_TRIS 面）到最近同区邻块，减少无谓 HTTP 请求数
  function tileTriCount(tile) {
    let t = 0;
    for (const p of tile.paletteParts) t += p.indices.length / 3;
    for (const e of tile.specialMap.values()) {
      for (const p of e.parts) t += p.indices.length / 3;
    }
    return Math.floor(t);
  }

  function tileApproxCenter(tile) {
    return [(tile.gx + 0.5) * TILE_SIZE, (tile.gz + 0.5) * TILE_SIZE];
  }

  const allTilesInitial = Array.from(tileBuckets.values());
  for (const tile of allTilesInitial) {
    if (tile.isBg) continue;
    if (tileTriCount(tile) >= TINY_TILE_TRIS) continue;
    const [tx, tz] = tileApproxCenter(tile);
    let best = null;
    let bestDist = TINY_TILE_MERGE_DIST;
    for (const cand of tileBuckets.values()) {
      if (cand === tile || cand.isBg || cand.zone !== tile.zone) continue;
      if (tileTriCount(cand) < TINY_TILE_TRIS) continue;
      const [cx, cz] = tileApproxCenter(cand);
      const d = Math.hypot(cx - tx, cz - tz);
      if (d < bestDist) {
        bestDist = d;
        best = cand;
      }
    }
    if (best) {
      best.paletteParts.push(...tile.paletteParts);
      for (const [k, entry] of tile.specialMap.entries()) {
        let target = best.specialMap.get(k);
        if (!target) {
          target = { spec: entry.spec, parts: [] };
          best.specialMap.set(k, target);
        }
        target.parts.push(...entry.parts);
      }
      tileBuckets.delete(tile.key);
    }
  }

  // 计算每个分块的精确包围盒、球体与到出生点距离，并排优先级
  const tiles = [];
  for (const tile of tileBuckets.values()) {
    let minX = Infinity, minY = Infinity, minZ = Infinity;
    let maxX = -Infinity, maxY = -Infinity, maxZ = -Infinity;
    let tris = 0;
    const scanPos = (pos) => {
      for (let i = 0; i < pos.length; i += 3) {
        const x = pos[i], y = pos[i + 1], z = pos[i + 2];
        if (x < minX) minX = x;
        if (y < minY) minY = y;
        if (z < minZ) minZ = z;
        if (x > maxX) maxX = x;
        if (y > maxY) maxY = y;
        if (z > maxZ) maxZ = z;
      }
    };
    for (const p of tile.paletteParts) {
      scanPos(p.positions);
      tris += p.indices.length / 3;
    }
    for (const e of tile.specialMap.values()) {
      for (const p of e.parts) {
        scanPos(p.positions);
        tris += p.indices.length / 3;
      }
    }
    if (tris === 0) continue;
    const cx = (minX + maxX) * 0.5;
    const cy = (minY + maxY) * 0.5;
    const cz = (minZ + maxZ) * 0.5;
    const radius = Math.hypot(maxX - cx, maxY - cy, maxZ - cz);
    // 按分块 AABB 到出生点 (0, 1.71, 23) 的 XZ 最近点距离排序，确保围绕牌坊的 4 个核心象限分块全进最前排
    const nearX = Math.max(minX, Math.min(spawnPos[0], maxX));
    const nearZ = Math.max(minZ, Math.min(spawnPos[2], maxZ));
    const aabbDistToSpawn = tile.isBg ? 0 : Math.hypot(nearX - spawnPos[0], nearZ - spawnPos[2]);
    // 优先级排序权重：背景超轻块第 1，核心中轴优先，植被略晚于同距建筑
    const zoneBias =
      tile.isBg ? -500 : tile.zone === 'zone_01_heritage_core' ? -80 : tile.zone === 'zone_02_campus_modern' ? 0 : 120;
    const isCoreTile = !tile.isBg && tile.zone === 'zone_01_heritage_core' && aabbDistToSpawn < 100;
    tiles.push({
      ...tile,
      tris: Math.floor(tris),
      isCoreTile,
      aabbDistToSpawn,
      bounds: {
        min: [roundN(minX, 3), roundN(minY, 3), roundN(minZ, 3)],
        max: [roundN(maxX, 3), roundN(maxY, 3), roundN(maxZ, 3)],
        center: [roundN(cx, 3), roundN(cy, 3), roundN(cz, 3)],
        radius: roundN(radius, 3),
      },
      sortScore: aabbDistToSpawn + zoneBias,
    });
  }

  tiles.sort((a, b) => a.sortScore - b.sortScore);
  tiles.forEach((t, idx) => {
    t.priority = idx + 1;
  });

  // -------------------------------------------------------------------------
  // 3. 写出 palette.<hash>.json
  // -------------------------------------------------------------------------
  const palettePayload = {
    version: 1,
    count: paletteEntries.length,
    entries: paletteEntries,
  };
  const paletteBuf = Buffer.from(JSON.stringify(palettePayload), 'utf8');
  const paletteHash = sha256Short(paletteBuf);
  const paletteFile = `palette.${paletteHash}.json`;
  fs.writeFileSync(path.join(OPT_DIR, paletteFile), paletteBuf);
  console.log(`[palette] 导出 ${paletteFile}: ${paletteEntries.length} 条去重材质 (${paletteBuf.byteLength} B)`);

  // -------------------------------------------------------------------------
  // 4. 逐分块合批 + EXT_meshopt_compression 写出 tiles/*.glb.gz
  // -------------------------------------------------------------------------
  const manifestTiles = [];
  let totalTilesBytes = 0;
  let totalTilePrimitives = 0;

  for (const tile of tiles) {
    const builder = new MeshoptGlbBuilder(MeshoptEncoder, { useQuantizedNormals: true });
    const center = tile.bounds.center;

    if (tile.paletteParts.length > 0) {
      const merged = mergeMeshParts(tile.paletteParts, {
        includeNormals: true,
        includeMatId: true,
        includeUvs: false,
      });
      const palMatIdx = builder.addPaletteMaterial();
      builder.addMeshNode({
        name: `palette_opaque_${tile.id}`,
        translation: center,
        positions: merged.positions,
        normals: merged.normals,
        matIds: merged.matIds,
        uvs: null,
        indices: merged.indices,
        materialIndex: palMatIdx,
      });
      totalTilePrimitives += 1;
    }

    let specIdx = 0;
    for (const entry of tile.specialMap.values()) {
      const hasUv = Boolean(entry.spec.image);
      const merged = mergeMeshParts(entry.parts, {
        includeNormals: true,
        includeMatId: false,
        includeUvs: hasUv,
      });
      const matIdx = builder.addSpecialMaterial(entry.spec);
      builder.addMeshNode({
        name: `${entry.spec.kind}_${tile.id}_${specIdx++}`,
        translation: center,
        positions: merged.positions,
        normals: merged.normals,
        matIds: null,
        uvs: hasUv ? merged.uvs : null,
        indices: merged.indices,
        materialIndex: matIdx,
      });
      totalTilePrimitives += 1;
    }

    const { filename, bytes } = writeCompressedGlb(TILES_DIR, `tile_${tile.id}`, builder.toGlbBuffer());
    totalTilesBytes += bytes;

    manifestTiles.push({
      id: tile.id,
      zone: tile.zone,
      url: `optimized/tiles/${filename}`,
      bytes,
      priority: tile.priority,
      bounds: tile.bounds,
    });
  }
  console.log(
    `[tiles] 生成 ${manifestTiles.length} 个空间分块, 合计图元=${totalTilePrimitives} (源可达=${srcVisualReachPrims}), gzip 总量=${formatMB(totalTilesBytes)}`,
  );

  // -------------------------------------------------------------------------
  // 5. 生成 Tier-0 全校宏观壳 campus_macro_shell.<hash>.glb.gz
  // -------------------------------------------------------------------------
  const macroBuilder = new MeshoptGlbBuilder(MeshoptEncoder, { useQuantizedNormals: true });
  const macroPalMatIdx = macroBuilder.addPaletteMaterial();
  // 核心块（zone_01 且 AABB 到出生点 <100m）高保形且禁用 8cm 粗聚类，远景块按预算高压缩
  const CORE_MACRO_RATIO = 0.15;
  const MACRO_TOTAL_BUDGET = 185_000;
  let coreSrcTris = 0;
  let farSrcTris = 0;
  for (const tile of tiles) {
    if (tile.isBg) continue;
    if (tile.isCoreTile) coreSrcTris += tile.tris;
    else farSrcTris += tile.tris;
  }
  const farBudgetTris = Math.max(50_000, MACRO_TOTAL_BUDGET - Math.round(coreSrcTris * CORE_MACRO_RATIO));
  const farMacroRatio = Math.min(0.15, farBudgetTris / Math.max(farSrcTris, 1));
  let macroTrisTotal = 0;

  for (const [tileIndex, tile] of tiles.entries()) {
    // 严格按 matId 分组，保证合并后每个三角形 3 顶点 _MAT_ID 100% 相同，杜绝跨材质红白斜纹
    const byMatId = new Map();
    const shellParts = [];
    let hasExactParts = false;
    const pushMatPart = (matId, part) => {
      if (part.preserveInMacro) {
        // 石铺的上下表面只有约一公分间距，首屏也保留其原始面片、法线和坐标。
        shellParts.push({ ...part, matId });
        hasExactParts = true;
        return;
      }
      let arr = byMatId.get(matId);
      if (!arr) {
        arr = [];
        byMatId.set(matId, arr);
      }
      arr.push(part);
    };
    for (const p of tile.paletteParts) {
      pushMatPart(p.matId, p);
    }
    for (const entry of tile.specialMap.values()) {
      const fbId = entry.spec.fallbackPaletteId;
      for (const p of entry.parts) {
        pushMatPart(fbId, p);
      }
    }

    const isCoreTile = tile.isCoreTile;
    const tileRatio = isCoreTile ? CORE_MACRO_RATIO : farMacroRatio;

    // 前景花丛和树冠保留独立叶片，焊接薄片会在首屏生成跨叶面的尖长三角形。
    const nearFoliage = tile.zone === 'zone_03_foliage' && tile.aabbDistToSpawn < 100;
    for (const [matId, parts] of byMatId.entries()) {
      const merged = mergeMeshParts(parts, {
        includeNormals: true,
        includeMatId: false,
        includeUvs: false,
      });
      const srcTris = Math.floor(merged.indices.length / 3);
      if (srcTris === 0) continue;

      let simp;
      // 背景板、极小碎片（<20 面），以及核心块中 <=2000 面的墙体/构件原样保留，防止单面砖墙塌缩
      if (tile.isBg || nearFoliage || srcTris < 20 || (isCoreTile && srcTris <= 2000)) {
        const comp = compactGeometry(MeshoptSimplifier, merged.positions, merged.indices, {
          normals: merged.normals,
        });
        simp = {
          positions: comp.positions,
          normals: comp.normals,
          indices: comp.indices,
        };
      } else {
        const horizRatio = computeHorizontalFraction(merged.positions, merged.indices);
        const isHorizontalGround = horizRatio > 0.6;
        const targetTris = Math.max(12, Math.round(srcTris * tileRatio));
        const subFlags = isHorizontalGround ? ['LockBorder'] : [];
        const subError = isHorizontalGround
          ? (isCoreTile ? 0.004 : 0.05)
          : (isCoreTile ? 0.04 : 0.12);
        const subSnap = isHorizontalGround
          ? (isCoreTile ? 0.001 : 0.005)
          : (isCoreTile ? 0.004 : 0.015);
        simp = simplifySingleMaterialGeometry(
          MeshoptSimplifier,
          merged.positions,
          merged.indices,
          targetTris,
          subError,
          subSnap,
          subFlags,
          {
            minKeepTris: 20,
            allowCoarseFallback: !isCoreTile && !isHorizontalGround,
            creaseCos: 0.35,
          },
        );
      }
      if (simp.indices.length >= 3) {
        shellParts.push({
          positions: simp.positions,
          normals: simp.normals,
          indices: simp.indices,
          matId,
        });
      }
    }

    if (shellParts.length > 0) {
      const tileShell = mergeMeshParts(shellParts, {
        includeNormals: true,
        includeMatId: true,
        includeUvs: false,
      });
      macroTrisTotal += Math.floor(tileShell.indices.length / 3);
      // 节点名称严格为 shell_<tileId>，与 manifest.tiles[i].id 精确一一对应
      const shellNode = macroBuilder.addMeshNode({
        name: `shell_${tile.id}`,
        translation: tile.bounds.center,
        positions: tileShell.positions,
        normals: tileShell.normals,
        matIds: tileShell.matIds,
        uvs: null,
        indices: tileShell.indices,
        materialIndex: macroPalMatIdx,
        exactPositions: hasExactParts,
      });
      if (shellNode >= 0 && nearFoliage && tile.specialMap.size === 0 && tileShell.indices.length === tile.tris * 3) {
        manifestTiles[tileIndex].completeInShell = true;
      }
    }
  }

  // 将活跃水体作为独立节点写入低模预览，保留原始材质名供水面着色和点击拾取使用。
  let waterIdx = 0;
  for (const entry of waterSpecialMap.values()) {
    const merged = mergeMeshParts(entry.parts, {
      includeNormals: true,
      includeMatId: false,
      includeUvs: false,
    });
    const wb = computeBounds(merged.positions);
    const matIdx = macroBuilder.addSpecialMaterial(entry.spec);
    macroTrisTotal += Math.floor(merged.indices.length / 3);
    macroBuilder.addMeshNode({
      name: `water_${waterIdx++}_${entry.spec.name}`,
      translation: wb.center,
      positions: merged.positions,
      normals: merged.normals,
      matIds: null,
      uvs: null,
      indices: merged.indices,
      materialIndex: matIdx,
    });
  }

  const { filename: macroFile, bytes: macroBytes } = writeCompressedGlb(OPT_DIR, 'campus_macro_shell', macroBuilder.toGlbBuffer());
  console.log(
    `[macroShell] 生成 ${macroFile}: ${formatMB(macroBytes)}, 三角面=${macroTrisTotal.toLocaleString()}, 独立水体=${waterSpecialMap.size}`,
  );

  const manifest = {
    version: 1,
    compression: 'gzip',
    palette: {
      url: `optimized/${paletteFile}`,
      count: paletteEntries.length,
      bytes: paletteBuf.byteLength,
    },
    macroShell: {
      url: `optimized/${macroFile}`,
      bytes: macroBytes,
      triangles: macroTrisTotal,
    },
    startup: writeStartupAssets(rawLandmarks),
    tiles: manifestTiles,
  };

  // 内置完整性自校验
  const checkPaths = [
    manifest.palette.url,
    manifest.macroShell.url,
    manifest.startup.landmarks.url,
    ...Object.values(manifest.startup.colliders).map(({ url }) => url),
    ...manifest.tiles.map((t) => t.url),
  ];
  for (const rel of checkPaths) {
    const full = path.join(OUTPUT_DIR, rel);
    if (!fs.existsSync(full) || fs.statSync(full).size === 0) {
      throw new Error(`[self-check] 产物缺失或为空: ${full}`);
    }
  }

  const manifestTempPath = `${MANIFEST_PATH}.${process.pid}.tmp`;
  fs.writeFileSync(manifestTempPath, JSON.stringify(manifest, null, 2) + '\n', 'utf8');
  fs.renameSync(manifestTempPath, MANIFEST_PATH);

  console.log('\n=== [optimize-web-assets] 产物校验通过 ===');
  console.log(`  总耗时: ${((Date.now() - t0) / 1000).toFixed(2)} s`);
  console.log(`  首屏全校全景包 (macroShell.gz + palette): ${formatMB(macroBytes + paletteBuf.byteLength)}`);
  const { landmarks, colliders } = manifest.startup;
  console.log(`  首屏地标和碰撞包: ${formatMB(landmarks.bytes + colliders.campus.bytes + colliders.academies.bytes)}`);
  const streamedTiles = manifestTiles.filter((tile) => !tile.completeInShell);
  const streamedBytes = streamedTiles.reduce((sum, tile) => sum + tile.bytes, 0);
  console.log(`  高精需另取 ${streamedTiles.length}/${manifestTiles.length} 块: ${formatMB(streamedBytes)} (所有高精文件 ${formatMB(totalTilesBytes)}，源 4 份可视 GLB ${formatMB(srcVisualBytes)})`);
  console.log(`  Manifest: ${MANIFEST_PATH}`);
}

export { decodePrimitive, loadDracoDecoder, readGlb, tryPackAcademyStartup };

if (process.argv[1] && path.resolve(process.argv[1]) === __filename) {
  main().catch((err) => {
    console.error('[optimize-web-assets]', err);
    process.exit(1);
  });
}
