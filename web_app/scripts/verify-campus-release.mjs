import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { basename, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { gunzipSync } from 'node:zlib';
import { decodePrimitive, loadDracoDecoder, readGlb, tryPackAcademyStartup } from './optimize-web-assets.mjs';
import { verifyRearAnnexWallAlignment } from './verify-grade-one-rear-axis.mjs';

const require = createRequire(import.meta.url);
const RAPIER = require('@dimforge/rapier3d-compat');
const { Box3, BufferAttribute, BufferGeometry, Group, Matrix4, Mesh, MeshBasicMaterial, Quaternion, Vector3 } = require('three');
const { build } = createRequire(import.meta.resolve('vite'))('esbuild');
const physicsModule = { exports: {} };
// 复用上线的胶囊和落点参数，兼容不内置 TypeScript 支持的 Node 22。
const { outputFiles: [physicsCode] } = await build({
  stdin: {
    contents: "export { PhysicsWorld } from './PhysicsWorld'; export { PLAYER_CENTER_TO_FEET } from './playerCapsule';",
    resolveDir: fileURLToPath(new URL('../src/engine/', import.meta.url)),
  },
  bundle: true,
  format: 'cjs',
  packages: 'external',
  platform: 'node',
  write: false,
});
new Function('require', 'module', 'exports', physicsCode.text)(require, physicsModule, physicsModule.exports);
const { PhysicsWorld, PLAYER_CENTER_TO_FEET } = physicsModule.exports;
assert(Number.isFinite(PLAYER_CENTER_TO_FEET), '缺少漫游角色胶囊标高');

const args = process.argv.slice(2);
const useLegacyMinimap = args[0] === '--legacy-minimap';
if (useLegacyMinimap) args.shift();
assert(args.length <= 1, '用法: npm run verify:release -- [--legacy-minimap] [发布根目录]');
const release = resolve(args[0] ?? fileURLToPath(new URL('../dist', import.meta.url)));
const assets = resolve(release, 'assets');
const readAsset = (name) => readFileSync(resolve(assets, name));
const readJson = (name) => JSON.parse(readAsset(name));
const manifest = readJson('assets-manifest.json');
const original = readJson('landmarks.json');
const artsFixture = JSON.parse(readFileSync(new URL('./data/release-arts-galleries.json', import.meta.url)));
const finiteTriplet = (values) => Array.isArray(values) && values.length === 3 && values.every(Number.isFinite);

// 与运行时 replaceLegacyAcademies 一致，碰撞检查只启用实际场景中的几何。
const replacedCampusNodes = /^O6 · (?:初中学堂|高一学堂|高二学堂（新综合楼）|新综合楼 · (?:西翼\d+|入口转盘)|兰溪湖|兰溪石岸|状元桥|状元桥北岸广场|桥头圆形树坛广场|滨水大道与桥头广场)(?:$| · )/u;

function verifyMinimap() {
  const png = readAsset('minimap_bg.png');
  assert.equal(png.subarray(0, 8).toString('hex'), '89504e470d0a1a0a', 'PNG 小地图格式不符');
  if (useLegacyMinimap) return;
  const webp = readAsset('minimap_bg.webp');
  assert.equal(webp.toString('ascii', 0, 4), 'RIFF');
  assert.equal(webp.toString('ascii', 8, 12), 'WEBP');
  assert.equal(webp.readUInt32LE(4) + 8, webp.length, 'WebP 文件长度不符');
  const width = png.readUInt32BE(16);
  const height = png.readUInt32BE(20);
  const mainChunk = webp.toString('ascii', 12, 16);
  let actualSize;
  if (mainChunk === 'VP8X') {
    actualSize = [1 + webp.readUIntLE(24, 3), 1 + webp.readUIntLE(27, 3)];
  } else if (mainChunk === 'VP8L') {
    const pixelSize = webp.readUInt32LE(21);
    actualSize = [1 + (pixelSize & 0x3fff), 1 + ((pixelSize >>> 14) & 0x3fff)];
  } else {
    assert.equal(mainChunk, 'VP8 ');
    actualSize = [webp.readUInt16LE(26) & 0x3fff, webp.readUInt16LE(28) & 0x3fff];
  }
  assert.deepEqual(actualSize, [width, height], '小地图 PNG / WebP 分辨率不一致');
  assert(webp.length < png.length, 'WebP 小地图应比回退 PNG 小');
  console.log(`小地图 ${width} × ${height}，WebP ${webp.length} B，PNG ${png.length} B`);
}

function verifyAssets() {
  assert.equal(manifest.version, 1);
  assert.equal(manifest.compression, 'gzip');
  assert(manifest.tiles.length > 0, '缺少详细分块');
  assert.equal(new Set(manifest.tiles.map(({ id }) => id)).size, manifest.tiles.length, '分块 ID 重复');
  assert.deepEqual(Object.keys(manifest.startup.colliders).sort(), ['academies', 'campus']);
  const entries = [
    manifest.palette, manifest.macroShell, manifest.startup.landmarks,
    ...Object.values(manifest.startup.colliders), ...manifest.tiles,
  ];
  assert.equal(new Set(entries.map(({ url }) => url)).size, entries.length, '清单路径重复');
  for (const { url, bytes } of entries) {
    assert(/^optimized\/(?:tiles\/)?[\w.-]+$/u.test(url), `无效资产路径 ${url}`);
    const contents = readAsset(url);
    assert.ok(contents.length > 0, `资产为空 ${url}`);
    assert.equal(contents.length, bytes, `文件长度 ${url}`);
    const hash = /\.([0-9a-f]{8})\.(?:glb\.gz|json)$/u.exec(url)?.[1];
    assert(hash, `资产文件名缺少哈希 ${url}`);
    assert.equal(createHash('sha256').update(contents).digest('hex').slice(0, 8), hash, url);
  }

  const palette = readJson(manifest.palette.url);
  assert.equal(palette.entries.length, manifest.palette.count, '材质调色板数量不符');
  const { gltf } = readGlb(resolve(assets, manifest.macroShell.url));
  const shellNames = new Set(gltf.nodes.map(({ name }) => name));
  for (const tile of manifest.tiles) {
    assert.ok(shellNames.has(`shell_${tile.id}`), `全景壳缺少分块 ${tile.id}`);
    assert(Number.isFinite(tile.priority), `分块优先级 ${tile.id}`);
    const { min, max, center, radius } = tile.bounds;
    assert(finiteTriplet(min) && finiteTriplet(max) && finiteTriplet(center), `分块包围盒 ${tile.id}`);
    assert(Number.isFinite(radius) && radius >= 0, `分块包围球 ${tile.id}`);
  }
  const triangles = gltf.meshes.reduce((sum, mesh) => sum + mesh.primitives.reduce((count, primitive) =>
    count + gltf.accessors[primitive.indices].count / 3, 0), 0);
  assert.equal(triangles, manifest.macroShell.triangles, '全景壳三角面数不符');

  for (const [kind, fallback] of Object.entries({
    campus: 'campus_collider.glb',
    academies: 'academies_v50_collider.glb',
  })) {
    const packed = manifest.startup.colliders[kind].url;
    const colliderPath = `colliders/${fallback}`;
    const contents = gunzipSync(readAsset(packed));
    if (contents.equals(readAsset(colliderPath))) continue;
    const lossless = kind === 'academies' ? tryPackAcademyStartup(resolve(assets, colliderPath)) : null;
    assert(lossless?.equals(contents), `压缩碰撞与回退 GLB 不一致 ${packed}`);
    console.log('学堂首屏碰撞经无损重打包验证，保留原始 GLB 回退');
  }

  verifyMinimap();
  const document = readFileSync(resolve(release, 'index.html'), 'utf8');
  const bundles = [...document.matchAll(/(?:src|href)="\.\/assets\/([^"]+\.(?:js|css))"/gu)];
  assert(bundles.length >= 2, '页面缺少构建后 JS / CSS');
  for (const [, name] of bundles) assert(readAsset(name).length > 0, name);
  const cover = /property="og:image"\s+content="([^"]+)"/u.exec(document)?.[1];
  assert(cover && readAsset(basename(new URL(cover).pathname)).length > 0, '分享封面缺失');
  console.log(`发布文件、哈希、全景壳与 JS / CSS / 封面通过，${entries.length} 份清单文件，${manifest.tiles.length} 个分块`);
}

function verifyLandmarkData() {
  const { landmarks, spawn_point: spawn } = readJson(manifest.startup.landmarks.url);
  const expectedById = new Map(original.landmarks.map((item) => [item.id, item]));
  const checkedZones = new Set();
  assert.equal(expectedById.size, original.landmarks.length, '原始地标 ID 重复');
  assert.equal(landmarks.length, expectedById.size, '首屏地标缺失');
  assert.equal(new Set(landmarks.map(({ id }) => id)).size, landmarks.length, '首屏地标 ID 重复');
  assert(finiteTriplet(spawn.position) && Number.isFinite(spawn.height_above_ground_m), '出生点坐标不符');
  for (const item of landmarks) {
    const source = expectedById.get(item.id);
    assert(source, `未知地标 ${item.id}`);
    for (const key of ['position', 'camera_pos', 'camera_target', 'walk_pos']) {
      if (key !== 'walk_pos' || item[key] !== undefined) assert(finiteTriplet(item[key]), `${item.id} ${key}`);
      assert.deepEqual(item[key], source[key], `${item.id} ${key}`);
    }
    assert.equal(item.zone_asset, source.zone_asset, item.id);
    assert(/^assets\/zones\/[\w.-]+\.glb$/u.test(item.zone_asset), `无效分区路径 ${item.zone_asset}`);
    if (!checkedZones.has(item.zone_asset)) {
      assert(readAsset(item.zone_asset.slice('assets/'.length)).length > 0, item.zone_asset);
      checkedZones.add(item.zone_asset);
    }
  }
  return { landmarks, spawn };
}

function visitSceneNodes(gltf, visitor) {
  function visit(index, parent) {
    const node = gltf.nodes[index];
    const transform = node.matrix
      ? new Matrix4().fromArray(node.matrix)
      : new Matrix4().compose(
          new Vector3(...(node.translation ?? [0, 0, 0])),
          new Quaternion(...(node.rotation ?? [0, 0, 0, 1])),
          new Vector3(...(node.scale ?? [1, 1, 1])),
        );
    transform.premultiply(parent);
    if (visitor(node, transform) === false) return;
    for (const child of node.children ?? []) visit(child, transform);
  }
  for (const index of gltf.scenes[gltf.scene ?? 0].nodes) visit(index, new Matrix4());
}

function extractColliders(kind, draco, material) {
  const relative = manifest.startup.colliders[kind].url;
  const { gltf, bin } = readGlb(resolve(assets, relative));
  const root = new Group();
  visitSceneNodes(gltf, (node, transform) => {
    if (kind === 'campus' && replacedCampusNodes.test(node.extras?.source_object ?? '')) return false;
    for (const primitive of gltf.meshes?.[node.mesh]?.primitives ?? []) {
      assert.equal(primitive.mode ?? 4, 4, node.name);
      const { positions, indices } = decodePrimitive(draco, gltf, bin, primitive);
      const geometry = new BufferGeometry();
      geometry.setAttribute('position', new BufferAttribute(positions, 3));
      geometry.setIndex(new BufferAttribute(indices, 1));
      geometry.applyMatrix4(transform);
      const mesh = new Mesh(geometry, material);
      mesh.name = node.extras?.source_object ?? node.name ?? '';
      root.add(mesh);
    }
  });
  return root;
}

function verifyGradeOneRearRoof(draco, axis) {
  assert(Number.isFinite(axis), '高一后廊缺少中心线');
  const { gltf, bin } = readGlb(resolve(assets, 'zones/academies_v50.glb'));
  const bounds = [[Infinity, -Infinity], [Infinity, -Infinity]];
  const point = new Vector3();
  visitSceneNodes(gltf, (node, transform) => {
    if ((node.extras?.source_object ?? node.name) !== '高一学堂 · 两处后侧梯厕实拍外观') return;
    for (const primitive of gltf.meshes[node.mesh].primitives) {
      if (gltf.materials[primitive.material]?.name !== '高一后侧梯厕 · 青绿瓦陇与脊饰') continue;
      const { positions } = decodePrimitive(draco, gltf, bin, primitive);
      for (let i = 0; i < positions.length; i += 3) {
        point.fromArray(positions, i).applyMatrix4(transform);
        const x = point.x + 330;
        const z = point.z - 151;
        const q = 0.999390304 * x - 0.034913704 * z;
        const r = 0.034913704 * x + 0.999390304 * z;
        const range = bounds[Number(r > 0)];
        range[0] = Math.min(range[0], q);
        range[1] = Math.max(range[1], q);
      }
    }
  });
  for (const [index, [min, max]] of bounds.entries()) {
    assert(max - min > 10 && Math.abs((min + max) / 2 - axis) < 0.02,
      `高一后廊跨廊屋顶 ${index + 1} 未对中，屋檐 ${min} 至 ${max}，轴线 ${axis}`);
  }
  console.log('高一两组后侧屋檐沿走廊轴线对中');
}

function verifyLandmarkGround(physics, { landmarks, spawn }) {
  const [x, eyeY, z] = spawn.position;
  const start = physics.findSafeGround(x, z, eyeY + 0.25);
  assert(start && Math.hypot(start.x - x, start.z - z) < 0.02, '出生点缺少平整落脚面');
  assert(Math.abs(start.y - (eyeY - spawn.height_above_ground_m)) < 0.25, '出生点标高异常');

  // 少数旧地标在 v15 中依赖现有环形净空搜索。逐点校验这一行为，避免把旧偏差扩大到其他地标。
  const expectedFallback = new Map([
    ...(!original.local_revision?.art_waterfront_v24 ? [['xiaoyoumei_art_museum', [1.55, 0.42]]] : []),
    ['xiangshan_reading', [0.02, 0.70]],
    ['girls_three', [1.55, 0.35]],
    ['staff_residence', [0.02, 0.47]],
    ['girls_dorm_one', [0.02, 0.41]],
    ...(!original.local_revision?.entry_walks_v23 ? [['motto_ascent', [0.02, 4.54]]] : []),
  ]);
  const shifted = [];
  const inheritedOffsets = [];
  let walkCount = 0;
  for (const { id, walk_pos: walk, camera_pos: camera } of landmarks) {
    const [wx, y, wz] = walk ?? camera;
    const ground = physics.findSafeGround(wx, wz, y + 0.5);
    if (!walk) {
      if (!ground) shifted.push({ id, camera, ground });
      continue;
    }
    walkCount += 1;
    const allowed = expectedFallback.get(id) ?? [0.02, 0.35];
    const dxz = ground ? Math.hypot(ground.x - wx, ground.z - wz) : Infinity;
    const dy = ground ? Math.abs(ground.y - y) : Infinity;
    if (dxz > allowed[0] || dy > allowed[1]) shifted.push({ id, dxz, dy, walk, ground });
    else if (dxz > 0.02 || dy > 0.35) inheritedOffsets.push(id);
  }
  console.log(`地标 ${landmarks.length} 个，带步行落点 ${walkCount} 个，按相机坐标求地面的 ${landmarks.length - walkCount} 个`);
  if (inheritedOffsets.length) console.log(`沿用 v15 落点偏差基线: ${inheritedOffsets.join(', ')}`);
  assert.deepEqual(shifted, [], '步行地标落点异常');
}

const horizontalDistance = (a, b) => Math.hypot(a[0] - b[0], a[2] - b[2]);
const interpolate = (a, b, t) => a.map((coordinate, index) => coordinate + (b[index] - coordinate) * t);

class RouteChecks {
  completed = 0;
  problems = [];

  constructor(physics) {
    this.physics = physics;
  }

  walk(name, points, { tolerance = 0.39, stride = 0.058 } = {}) {
    const [x, y, z] = points[0];
    const ground = this.physics.raycastGroundY(x, z, y + 0.42);
    const startError = ground === null ? Infinity : Math.abs(ground - y);
    if (startError > tolerance) {
      this.problems.push({ name, point: points[0], ground });
      return;
    }
    const { body, collider } = this.physics.createPlayerBody(x, ground + PLAYER_CENTER_TO_FEET + 0.025, z);
    const controller = this.physics.createCharacterController();
    const pointError = (actual, plannedY) => Math.abs(actual.y - PLAYER_CENTER_TO_FEET - plannedY);
    try {
      for (let index = 1; index < points.length; index += 1) {
        const point = points[index];
        const [tx, ty, tz] = point;
        let reached = false;
        const frameLimit = Math.ceil(horizontalDistance(points[index - 1], point) / stride) * 2 + 80;
        for (let frame = 0; frame < frameLimit; frame += 1) {
          const pos = body.translation();
          const dx = tx - pos.x;
          const dz = tz - pos.z;
          const distance = Math.hypot(dx, dz);
          if (distance <= 0.065) {
            if (pointError(pos, ty) > tolerance) throw new Error(JSON.stringify({ point, pos }));
            reached = true;
            break;
          }
          const scale = Math.min(stride, distance) / distance;
          controller.computeColliderMovement(collider, { x: dx * scale, y: -0.028, z: dz * scale },
            undefined, undefined, (other) => other.handle !== collider.handle);
          const m = controller.computedMovement();
          body.setNextKinematicTranslation({ x: pos.x + m.x, y: pos.y + m.y, z: pos.z + m.z });
          this.physics.step(1 / 60);
        }
        if (!reached) throw new Error(JSON.stringify({ point, pos: body.translation() }));
      }
      this.completed += 1;
    } catch (error) {
      this.problems.push({ name, detail: error.message });
    } finally {
      this.physics.world.removeRigidBody(body);
      this.physics.world.removeCharacterController(controller);
      this.physics.step(1 / 60);
    }
  }

  both(name, points, options) {
    this.walk(`${name} 去程`, points, options);
    this.walk(`${name} 回程`, [...points].reverse(), options);
  }
}

function verifyNamedWalks(routes, area, walks) {
  const checkedNames = new Set();
  for (const { name, points_xyz_m: points, tolerance = 0.2 } of walks) {
    assert(typeof name === 'string' && name.length && !checkedNames.has(name), `${area} 走线名称无效`);
    assert(Array.isArray(points) && points.length >= 2 && points.every(finiteTriplet), `${area} ${name} 走线坐标无效`);
    assert(Number.isFinite(tolerance) && tolerance > 0, `${area} ${name} 高差容许值无效`);
    checkedNames.add(name);
    routes.both(`${area} ${name}`, points, { tolerance });
  }
}

function verifyGroundSurfaces(physics, draco, groups) {
  const locations = groups.flatMap(({ points }) => points);
  assert(locations.every(finiteTriplet), '地表验收坐标无效');
  const visible = new RAPIER.World({ x: 0, y: 0, z: 0 });
  const names = new Map();
  try {
    for (const name of ['zone_01_heritage_core', 'zone_02_campus_modern', 'academies_v50']) {
      const { gltf, bin } = readGlb(resolve(assets, 'zones', name + '.glb'));
      visitSceneNodes(gltf, (node, transform) => {
        const label = node.extras?.source_object ?? node.name ?? '';
        if (name !== 'academies_v50' && replacedCampusNodes.test(label)) return false;
        for (const primitive of gltf.meshes?.[node.mesh]?.primitives ?? []) {
          const accessor = gltf.accessors[primitive.attributes.POSITION];
          if (accessor.min && accessor.max) {
            const bounds = new Box3(new Vector3(...accessor.min), new Vector3(...accessor.max)).applyMatrix4(transform);
            if (!locations.some(([x, , z]) => x >= bounds.min.x - .001 && x <= bounds.max.x + .001 &&
                z >= bounds.min.z - .001 && z <= bounds.max.z + .001)) continue;
          }
          const { positions, indices } = decodePrimitive(draco, gltf, bin, primitive);
          const point = new Vector3();
          for (let i = 0; i < positions.length; i += 3) {
            point.fromArray(positions, i).applyMatrix4(transform).toArray(positions, i);
          }
          const surface = visible.createCollider(RAPIER.ColliderDesc.trimesh(positions, indices));
          names.set(surface.handle, label);
        }
      });
    }
    visible.step();
    for (const { name, points, tolerance, headroom = 10, expected_sources: sources } of groups) {
      assert(points.length > 0, name + '缺少取样');
      for (const [x, y, z] of points) {
        const start = y + headroom;
        const hit = visible.castRay(new RAPIER.Ray({ x, y: start, z }, { x: 0, y: -1, z: 0 }), headroom + 2, true);
        const visual = hit && start - hit.timeOfImpact;
        const source = hit && names.get(hit.collider.handle);
        const ground = physics.raycastGroundY(x, z, start, headroom + 2);
        assert(visual !== null && Math.abs(visual - y) <= tolerance &&
          ground !== null && Math.abs(ground - y) <= tolerance &&
          Math.abs(visual - ground) <= tolerance,
        `${name} 表面高差 X${x} Z${z} 目标${y} 可见${visual} 碰撞${ground} ${source}`);
        if (sources) assert(sources.includes(source), `${name} 表面来源 X${x} Z${z} 实测 ${source}`);
      }
      console.log(`${name}可见面与碰撞面 ${points.length} 点通过`);
    }
  } finally {
    visible.free();
  }
}

function hillsideSurfaceGroups(physics, hillside) {
  const { section_profiles: sections, protected_points: protectedPoints } = hillside;
  assert(sections.length >= 4 && protectedPoints.length >= 4, '宽梯整坡缺少两侧断面或周边保护点');
  for (const { name, position: [x, y, z] } of protectedPoints) {
    const ground = physics.raycastGroundY(x, z, y + 0.3, 0.6);
    assert(ground !== null && Math.abs(ground - y) < 0.06, `宽梯周边 ${name} 地面标高变化`);
  }
  return sections.map(({ offset_m: offset, course, grade_range_percent: [min, max] }) => {
    assert(course.length >= 8 && min >= 0 && max > min, '宽梯断面缺少顺坡取样或坡度范围');
    let previous;
    for (const [x, y, z] of course) {
      const current = [x, physics.raycastGroundY(x, z, y + 10, 12), z];
      assert(current[1] !== null, `宽梯坡面 ${offset} 缺少碰撞地面`);
      if (previous) {
        const grade = (previous[1] - current[1]) / horizontalDistance(previous, current) * 100;
        assert(grade >= min - 1 && grade <= max + 1, `宽梯坡面 ${offset} 坡度 ${grade}% 超出验收范围`);
      }
      previous = current;
    }
    return { name: `宽梯坡面偏移 ${offset} 米`, points: course, tolerance: 0.08, headroom: 22 };
  });
}

function scienceRoofRidge(draco) {
  const { gltf, bin } = readGlb(resolve(assets, 'zones/academies_v50.glb'));
  const roofMaterials = new Set(['理科楼青绿屋顶', '理科楼青绿瓦陇']);
  const found = new Set();
  const point = new Vector3();
  let ridge = -Infinity;
  visitSceneNodes(gltf, (node, transform) => {
    if ((node.extras?.source_object ?? node.name) !== '12 高三理科楼 · 建筑') return;
    for (const primitive of gltf.meshes[node.mesh]?.primitives ?? []) {
      const material = gltf.materials?.[primitive.material]?.name;
      if (!roofMaterials.has(material)) continue;
      found.add(material);
      const { positions } = decodePrimitive(draco, gltf, bin, primitive);
      for (let offset = 0; offset < positions.length; offset += 3) {
        point.fromArray(positions, offset).applyMatrix4(transform);
        ridge = Math.max(ridge, point.y);
      }
    }
  });
  assert.equal(found.size, roofMaterials.size, '理科楼屋面或瓦陇缺少可见几何');
  return ridge;
}

function verifyWideStair(routes, landmarks, draco) {
  const north = original.road_rework_stage.north_terrace_and_stairs.stairs;
  if (north.landings) {
    assert(north.landings.length >= 4 && north.landings.length <= 5 &&
      north.landings.length === north.intermediate_landings, '三饭堂宽梯应设置约四至五处休息平台');
    assert(north.side_clear_width_m >= 4 && north.side_clear_width_m <= 5.1, '三饭堂宽梯每侧净宽异常');
    assert(north.wide_access_routes.length >= 2, '三饭堂宽梯缺少两侧走测');
  } else {
    assert(north.clear_width_m >= 10, '理科楼宽梯净宽不足');
    assert.equal(north.wide_access_routes.length, 5, '理科楼宽梯缺少横向采样');
  }
  for (const [index, line] of north.wide_access_routes.entries()) {
    routes.both(`理科楼宽梯通道 ${index + 1}`, line, { tolerance: 0.44 });
  }
  if (north.landings) {
    for (const { number, depth_m, cross_route } of north.landings) {
      assert(depth_m >= 4 && depth_m <= 5, `休息平台 ${number} 进深应为约四至五米`);
      assert(cross_route.length >= 2 && cross_route.every(finiteTriplet), `休息平台 ${number} 走测点无效`);
      for (const [x, y, z] of cross_route) {
        const ground = routes.physics.raycastGroundY(x, z, y + 2.4, 4);
        assert(ground !== null && Math.abs(ground - y) < 0.06, `休息平台 ${number} 接缝高度异常`);
      }
      routes.both(`三饭堂宽梯平台 ${number}`, cross_route, { tolerance: 0.3 });
    }
  } else {
    for (let flight = 0; flight < north.intermediate_landings; flight += 1) {
      const between = 1 + flight * 2;
      const landing = north.wide_access_routes.map((line) => interpolate(line[between], line[between + 1], 0.5));
      routes.both(`理科楼宽梯平台 ${flight + 1}`, landing, { tolerance: 0.44 });
    }
  }
  const plaza = landmarks.get('upper_plaza').walk_pos;
  const stair = landmarks.get('terrace_stairs').walk_pos;
  const ridge = scienceRoofRidge(draco);
  const offsets = [-0.6, 0, 0.6];
  const heights = offsets.flatMap((dx) => offsets.map((dz) =>
    routes.physics.raycastGroundY(plaza[0] + dx, plaza[2] + dz, plaza[1] + 0.4)));
  assert(heights.every((height) => height !== null && height - ridge >= 8),
    `北区上层广场应比理科楼屋顶高至少 8 米。屋脊 ${ridge}，平台 ${heights.join(', ')}`);
  console.log(`北区上层广场九处踏面高出理科楼实模屋脊至少 ${(Math.min(...heights) - ridge).toFixed(3)} 米`);
  const connecting = north.walk_connections?.full_route ?? [
    ...[...north.route].reverse(),
    [-387.8, stair[1], stair[2]], [-391.1, stair[1], stair[2]],
    [-394.5, plaza[1], stair[2]], [-398, plaza[1], stair[2]], plaza,
  ];
  routes.both('理科楼侧梯脚到男三上层广场', connecting, { tolerance: 0.44 });
}

function verifyBSeat(routes, landmarks) {
  const y = landmarks.get('boys_three_b').walk_pos[1];
  for (const z of [-446.05, -445.3, -444.55]) {
    const range = [[-386.25, y, z], [-392.5, y, z], [-398.9, y, z]];
    // 入口齐路，既检查连续支承，也检查两端能通过角色胶囊。
    for (const [x, grade, sampleZ] of range) {
      const ground = routes.physics.raycastGroundY(x, sampleZ, grade + 0.3);
      assert(ground !== null && Math.abs(ground - grade) < 0.08, `男三 B 座路面高差 ${x}, ${sampleZ}: ${ground}`);
    }
    routes.both(`男三 B 座齐路入口 z=${z}`, range, { tolerance: 0.08, stride: 0.075 });
  }
}

function verifyArtsGalleries(routes) {
  assert.equal(artsFixture.routes.length, 10);
  for (const { name, points } of artsFixture.routes) routes.both(name, points, { tolerance: 0.44, stride: 0.07 });
  for (const { name, points, blocked } of artsFixture.rays) {
    const [origin, target] = points.map((point) => new Vector3(...point));
    const delta = target.clone().sub(origin);
    const hit = routes.physics.world.castRay(new RAPIER.Ray(origin, delta.clone().normalize()), delta.length(), true);
    const label = hit && routes.physics.getColliderName(hit.collider.handle);
    if (blocked ? !label?.includes('高三文科楼') : hit) {
      routes.problems.push({ name, expected: blocked ? '红砖栏板' : '敞开', points, label });
    }
  }
  console.log(`文科楼洞口与栏板探测 ${artsFixture.rays.length} 点`);
}

function verifyOldScienceCorridors(routes, corridor) {
  const { walks, rays } = JSON.parse(readFileSync(new URL('./data/old-science-inner-corridors.json', import.meta.url), 'utf8'));
  assert.equal(corridor.floor_elevations_m.length, 5);
  assert(walks.length >= 5 && rays.filter(({ blocked }) => blocked).length >= 5
    && rays.filter(({ blocked }) => !blocked).length >= 5, '旧科学馆内廊缺少逐层验收');
  verifyNamedWalks(routes, '旧科学馆', walks);
  for (const { name, points, blocked } of rays) {
    assert(points.length === 2 && points.every(finiteTriplet) && typeof blocked === 'boolean', name);
    const [origin, target] = points.map((point) => new Vector3(...point));
    const delta = target.clone().sub(origin);
    const hit = routes.physics.world.castRay(new RAPIER.Ray(origin, delta.clone().normalize()), delta.length(), true);
    const label = hit ? routes.physics.getColliderName(hit.collider.handle) : null;
    if (blocked ? !label?.includes('旧科学馆') : hit) {
      routes.problems.push({ name, expected: blocked ? '半高红砖栏墙' : '栏墙上方敞开', points, label });
    }
  }
  console.log(`旧科学馆内廊栏墙和开口探测 ${rays.length} 点`);
}

function verifyOldScienceStairAlignment(physics, alignment) {
  const { toe_x_m: toe, wide_stair_toe_x_m: plazaToe, entry_wall_x_m: entry,
    flight_top_x_m: flightTop, flight_top_elevation_m: flightElevation } = alignment;
  assert([toe, plazaToe, entry, flightTop, flightElevation].every(Number.isFinite), '庆龄广场和旧科学馆梯口坐标缺失');
  assert(Math.abs(toe - plazaToe) < 0.02, '旧科学馆和庆龄广场的下梯口未齐平');
  assert(Math.abs(flightTop - toe - 3) < .05 && Math.abs(flightElevation - 2.04) < .05,
    '旧科学馆短梯进深或高差偏离确认尺寸');
  for (const [name, x, z] of [['旧科学馆', toe, -52.524], ['庆龄广场宽梯', plazaToe, -66]]) {
    const approach = physics.raycastGroundY(x - .15, z, .5);
    const firstStep = physics.raycastGroundY(x + .15, z, .5);
    assert(approach !== null && Math.abs(approach - .04) < .06, `${name} 梯脚低坪标高 ${approach}`);
    assert(firstStep !== null && Math.abs(firstStep - .22) < .05, `${name} 首级标高 ${firstStep}`);
  }
  const shortLanding = physics.raycastGroundY(flightTop + .12, -52.524, 2.4);
  assert(shortLanding !== null && Math.abs(shortLanding - flightElevation) < .04, '旧科学馆短梯上缘缺少落脚面');
  const top = physics.raycastGroundY(entry + .35, -52.524, 3);
  assert(top !== null && Math.abs(top - 2.73) < .03, `旧科学馆一楼梯顶标高 ${top}`);
}

function verifyGradeOneRearStairs(routes, layout) {
  const heights = layout.floor_levels_m;
  assert.equal(heights.length, 3);
  assert.equal(layout.entrances.length, 2);
  const toWorld = ([q, y, r]) => [-330 + 0.999390304 * q + 0.034913704 * r, y, 151 - 0.034913704 * q + 0.999390304 * r];

  for (const [index, center] of [-17.51, 17.27].entries()) {
    for (const [floor, low] of heights.slice(0, -1).entries()) {
      const high = heights[floor + 1];
      const landing = (low + high) / 2;
      const path = [
        [-17.25, low, center], [-19.1, low, center], [-19.2, low, center - 0.74],
        [-19.92, low, center - 0.74], [-22.72, landing, center - 0.74],
        [-23.4, landing, center - 0.74], [-23.4, landing, center + 0.74],
        [-22.72, landing, center + 0.74], [-19.92, high, center + 0.74],
        [-19.14, high, center + 0.74], [-19.07, high, center], [-17.25, high, center],
      ];
      routes.both(`高一后侧梯 ${index + 1} 从 ${floor + 1} 楼到 ${floor + 2} 楼`,
        path.map(toWorld), { tolerance: 0.3 });
    }
    for (const [floor, height] of heights.entries()) {
      routes.both(`高一后廊到厕所 ${index + 1} 组 ${floor + 1} 楼`, [
        [-17.2, height, center], [-15.6, height, center], [-13.3, height, center],
      ].map(toWorld), { tolerance: 0.15 });
      routes.both(`高一连续后廊 ${index + 1} 组 ${floor + 1} 楼`, [
        [-16.45, height, center - 4.4], [-16.45, height, center], [-16.45, height, center + 4.4],
      ].map(toWorld), { tolerance: 0.15 });
    }
    for (const q of [-6.1, 5.1]) {
      const [x, y, z] = toWorld([q, 5, center]);
      assert.equal(routes.physics.raycastGroundY(x, z, y, 3.5), null, '高一中庭的旧楼梯或桥板未清除');
    }
  }
}

function verifyWoodenWalk(routes, boardwalk) {
  const sections = boardwalk.centerline_xyz;
  assert(sections.length >= 40 && boardwalk.clear_width_m >= 4, '临湖木廊缺少连续路径或净宽不足');
  function extendedPoint(end, inside, outward) {
    const length = horizontalDistance(end, inside);
    const x = end[0] + (end[0] - inside[0]) * outward / length;
    const z = end[2] + (end[2] - inside[2]) * outward / length;
    const height = routes.physics.raycastGroundY(x, z, end[1] + 0.42);
    assert(height !== null && Math.abs(height - end[1]) <= 0.21, `木廊端头未与地面连接，${x}, ${z}: ${height}`);
    return [x, height, z];
  }
  for (const offset of [0, -1.55, 1.55]) {
    const line = sections.map((center, index) => {
      const inner = boardwalk.inner_edge_xyz[index];
      const outer = boardwalk.outer_edge_xyz[index];
      const width = horizontalDistance(inner, outer);
      return center.map((value, axis) => value + (outer[axis] - inner[axis]) * offset / width);
    });
    const path = [
      ...[1.35, 0.85, 0.4].map((farther) => extendedPoint(line[0], line[1], farther)),
      ...line.filter((_, index) => index % 3 === 0 || index === line.length - 1),
      ...[0.4, 0.85, 1.35].map((farther) => extendedPoint(line.at(-1), line.at(-2), farther)),
    ];
    routes.both(`兰溪湖木栈道含两端接地，偏移 ${offset} 米`, path, { tolerance: 0.19, stride: 0.052 });
  }
}

function verifyBridgehead(routes, link) {
  const [start, end] = link.points_xyz_m;
  const length = horizontalDistance(start, end);
  const dx = (end[0] - start[0]) / length;
  const dz = (end[2] - start[2]) / length;
  for (const offset of [-0.76, 0, 0.76]) {
    let latestHeight;
    const points = [];
    const labels = new Set();
    for (let along = -0.24; along <= length + 0.36; along += 0.06) {
      const x = start[0] + along * dx - offset * dz;
      const z = start[2] + along * dz + offset * dx;
      const rayY = 1.3;
      const hit = routes.physics.world.castRay(new RAPIER.Ray({ x, y: rayY, z }, { x: 0, y: -1, z: 0 }), 2, true);
      assert(hit, `状元桥桥头路面断开 ${x}, ${z}`);
      const y = rayY - hit.timeOfImpact;
      assert(y >= 0.015 && y <= 0.35, `状元桥桥头标高异常 ${x}, ${y}, ${z}`);
      if (latestHeight !== undefined) assert(Math.abs(y - latestHeight) <= 0.035, `状元桥桥头接缝过高 ${x}, ${z}`);
      points.push([x, y, z]);
      latestHeight = y;
      labels.add(routes.physics.getColliderName(hit.collider.handle));
    }
    for (const reference of ['复核路网 · 沥青路面', '状元桥 · 栏杆前桥头人行缓坡', '状元桥桥面']) {
      assert([...labels].some((name) => name?.includes(reference)), `状元桥偏移 ${offset} 米缺少 ${reference}`);
    }
    if (offset === 0) routes.both('状元桥北端车道经缓坡到桥面', [points[0], points.at(-1)], { tolerance: 0.16 });
  }
}

function verifyPavedRoads(routes, sections) {
  for (const { name, stations_xz_m, min_y, max_y, max_grade, surface } of sections) {
    const points = stations_xz_m.map(([x, z]) => {
      const top = max_y + 6;
      const ray = new RAPIER.Ray({ x, y: top, z }, { x: 0, y: -1, z: 0 });
      const hit = routes.physics.world.castRay(ray, top - min_y, true);
      assert(hit && routes.physics.getColliderName(hit.collider.handle)?.includes(surface),
        `${name} 主路缺少裸露碰撞 ${x}, ${z}`);
      const y = top - hit.timeOfImpact;
      assert(y <= max_y, `${name} 路面标高异常 ${x}, ${y}, ${z}`);
      return [x, y, z];
    });
    if (max_grade !== undefined) {
      for (let i = 1; i < points.length; i += 1) {
        const before = points[i - 1];
        const after = points[i];
        assert(Math.abs(after[1] - before[1]) <= max_grade * horizontalDistance(before, after) + 0.015,
          `${name} 相邻路段标高突变 ${before} → ${after}`);
      }
    }
    routes.both(name, points, { tolerance: 0.19 });
  }
}

function verifyRepairedRoadTerrain(routes, repair) {
  verifyPavedRoads(routes, repair.road_sections);
  for (const { name, xz_m: [x, z], min_y, max_y } of repair.surface_probes) {
    const y = routes.physics.raycastGroundY(x, z, max_y + 1);
    assert(y !== null && min_y <= y && y <= max_y, `${name} 地表标高异常 ${x}, ${y}, ${z}`);
  }
  const { gltf } = readGlb(resolve(assets, 'zones/zone_02_campus_modern.glb'));
  visitSceneNodes(gltf, (node) => {
    const name = node.extras?.source_object ?? node.name ?? '';
    assert(!repair.removed_parking_nodes.includes(name), `高一学堂旁残留停车资产 ${name}`);
  });
  console.log(`校道路面和地表修补探测 ${repair.road_sections.length} 条道路、${repair.surface_probes.length} 个地表点`);
}

console.log(`验收目录 ${release}`);
verifyAssets();
const data = verifyLandmarkData();
const physics = await PhysicsWorld.create();
const material = new MeshBasicMaterial();
try {
  const draco = await loadDracoDecoder();
  const gradeOneLayout = original.local_revision?.grade_one_rear_stair_toilet;
  if (gradeOneLayout?.alignment) {
    const { alignment, floor_levels_m: levels } = gradeOneLayout;
    verifyGradeOneRearRoof(draco, alignment.corridor_axis_q_m);
    if (alignment.end_walls_q_m && alignment.section_centres_r_m && levels) {
      for (const [label, file] of [
        ['可见', 'zones/academies_v50.glb'],
        ['碰撞', 'colliders/academies_v50_collider.glb'],
      ]) {
        const source = readGlb(resolve(assets, file));
        const checked = verifyRearAnnexWallAlignment(source, ({ gltf, bin }, primitive) =>
          decodePrimitive(draco, gltf, bin, primitive), alignment, levels, label);
        assert.equal(checked.length, 2 * levels.length, `${label}高一梯厕层数不符`);
      }
      console.log('高一后廊两组各三层的梯厕端墙和入口可见、碰撞均沿走廊对中');
    }
  }
  for (const kind of ['campus', 'academies']) {
    const root = extractColliders(kind, draco, material);
    if (original.local_revision?.grade_one_rear_stair_toilet) {
      assert(!root.children.some(({ name }) => name.includes('两院四处楼梯和接桥')), '发布碰撞包含已拆除的高一中庭梯');
    }
    const count = physics.addStaticTrimeshes(root);
    root.traverse((node) => node.geometry?.dispose());
    assert(count.colliders && count.triangles, `缺少碰撞几何 ${kind}`);
    console.log(`碰撞 ${kind}: ${count.colliders} 个网格，${count.triangles} 个三角面`);
  }
  verifyLandmarkGround(physics, data);

  const routes = new RouteChecks(physics);
  const landmarks = new Map(data.landmarks.map((item) => [item.id, item]));
  const links = original.road_rework_stage.local_pedestrian_links;
  verifyWideStair(routes, landmarks, draco);
  console.log(`理科楼宽梯检查结束，累计通过 ${routes.completed} 条`);
  verifyBSeat(routes, landmarks);
  console.log(`男三 B 座路边入口检查结束，累计通过 ${routes.completed} 条`);
  verifyArtsGalleries(routes);
  const oldScience = original.local_revision?.old_science_hall;
  if (oldScience?.inner_corridors) verifyOldScienceCorridors(routes, oldScience.inner_corridors);
  if (oldScience?.west_stair_alignment) verifyOldScienceStairAlignment(physics, oldScience.west_stair_alignment);
  if (gradeOneLayout) verifyGradeOneRearStairs(routes, gradeOneLayout);
  const classrooms = original.local_revision?.academy_classrooms?.grade_one;
  if (classrooms?.middle_ground_open_walks_xyz) {
    assert.equal(classrooms.classroom_count, 34);
    assert.deepEqual(classrooms.middle_ground_floor_open_bays, ['middle-102', 'middle-103']);
    assert.equal(classrooms.middle_ground_open_walks_xyz.length, 3);
    for (const [index, path] of classrooms.middle_ground_open_walks_xyz.entries()) {
      routes.both(`高一中排首层空厅通行 ${index + 1}`, path, { tolerance: 0.15 });
    }
  }
  const doors = classrooms?.door_leaves;
  if (doors) {
    assert.equal(doors.count, 2 * classrooms.corridor_frontage_count, '高一教室门扇数量与走廊门洞不一致');
    assert(doors.walks.length >= 8, '高一教室缺少各排走廊和前后门走测');
    verifyNamedWalks(routes, '高一教室', doors.walks);
  }
  const gradeOneFront = original.local_revision?.grade_one_front_move;
  if (gradeOneFront) {
    assert(Number.isFinite(gradeOneFront.meters) && gradeOneFront.meters > 0, '高一前楼前移量无效');
    assert(gradeOneFront.walks.length >= 6, '高一前楼缺少入口和接廊走测');
    verifyNamedWalks(routes, '高一前楼', gradeOneFront.walks);
  }
  verifyWoodenWalk(routes, links.lanxi_art_boardwalk);
  const artWaterfront = original.local_revision?.art_waterfront_v24;
  if (artWaterfront) verifyNamedWalks(routes, '艺术厅临湖侧门与木栈道', artWaterfront.walks);
  console.log(`兰溪湖木栈道检查结束，累计通过 ${routes.completed} 条`);
  verifyBridgehead(routes, links.zhuangyuan_bridgehead);
  if (original.local_revision?.road_terrain_connections_v21) {
    verifyRepairedRoadTerrain(routes, original.local_revision.road_terrain_connections_v21);
    const brickPathWalks = JSON.parse(readFileSync(new URL('./data/grade-one-brick-path-walks.json', import.meta.url)));
    verifyNamedWalks(routes, '高一红砖路', brickPathWalks);
  }
  const photoStage = original.local_revision?.zheshen_photo_stage;
  if (photoStage) {
    assert.equal(photoStage.risers, 4, '哲生广场舞台两侧各需四级台阶');
    assert.equal(photoStage.walks.length, 2, '哲生广场舞台缺少两侧通行检查');
    verifyNamedWalks(routes, '哲生广场舞台', photoStage.walks);
  }
  if (original.local_revision?.academy_photo_entry_courts) {
    const frontPaths = JSON.parse(readFileSync(new URL('./data/academy-photo-gate-walks.json', import.meta.url)));
    verifyNamedWalks(routes, '学堂门前石板与三级石阶', frontPaths);
  }
  const courtRoads = original.local_revision?.central_photo_roads_v22;
  if (courtRoads && !original.local_revision?.central_junctions_v23) {
    verifyNamedWalks(routes, '旧科学馆篮球场', [
      { name: '场边顺坡', points_xyz_m: courtRoads.east_court_walk_xyz },
      { name: '缓坡至球场', points_xyz_m: courtRoads.court_entrance_xyz },
    ]);
  }
  const revisedJunctions = original.local_revision?.central_junctions_v23;
  if (revisedJunctions) verifyNamedWalks(routes, '中央三岔与球场', revisedJunctions.walks);
  const entryWalks = original.local_revision?.entry_walks_v23;
  if (entryWalks) verifyNamedWalks(routes, 'v23 地标接路', entryWalks);
  const canteenNoticeBoard = original.local_revision?.second_canteen_notice_board;
  if (canteenNoticeBoard) {
    verifyPavedRoads(routes, [canteenNoticeBoard.road]);
  }
  const canteenEntry = original.local_revision?.photo_second_canteen;
  if (canteenEntry) {
    assert.equal(canteenEntry.steps, 3, '第二饭堂入口阶数不符');
    verifyNamedWalks(routes, '第二饭堂门前', canteenEntry.walks);
  }
  const flagCourts = original.local_revision?.flag_sports_terrace_v26;
  if (flagCourts) {
    assert.equal(flagCourts.court_centers_xyz.length, 6, '升旗台应为六片篮球场');
    assert.equal(flagCourts.badminton_courts, 3, '升旗台应为三片羽毛球场');
    assert(Math.abs(flagCourts.football_gap_m - 5) < 0.05, '足球和篮球场交界净距异常');
    assert(Math.abs(flagCourts.asphalt_gap_m - 5) < 0.5, '球场与道路净距异常');
    verifyNamedWalks(routes, '升旗台体育区', flagCourts.walks);
  }
  const flagFrontage = original.local_revision?.flag_dorm_frontage_v26;
  if (flagFrontage) {
    verifyNamedWalks(routes, '升旗台对面低排宿舍', flagFrontage.walks);
    assert(flagFrontage.road_surface_checks_xyz.length >= 50, '低排宿舍校道路面缺少断面');
    for (const [x, y, z] of flagFrontage.road_surface_checks_xyz) {
      const top = routes.physics.raycastGroundY(x, z, y + 12, 14);
      assert(top !== null && Math.abs(top - y) < 0.04, `校道上方有旧地形遮挡，X${x} Z${z} Y${top}`);
    }
  }
  const jianjunCourts = original.local_revision?.jianjun_outdoor_courts_v26;
  if (jianjunCourts?.level_y_m != null) {
    const { courts, level_y_m: level, gym_entry_xz_m: [x, z] } = jianjunCourts;
    assert.equal(courts.length, 5, '建军篮球馆外场应为五片篮球场');
    for (const point of courts.map(({ center_xyz_m }) => center_xyz_m).concat([[x, level, z]])) {
      const [siteX, y, siteZ] = point;
      const top = routes.physics.raycastGroundY(siteX, siteZ, level + 9, 11);
      assert(Math.abs(y - level) < 0.01 && top !== null && Math.abs(top - level) < 0.05,
        `建军篮球馆与外场未同标高，X${siteX} Z${siteZ} Y${top}`);
    }
  }
  if (original.local_revision?.grade_one_front_stairs) {
    const frontStairWalks = JSON.parse(readFileSync(new URL('./data/grade-one-front-stair-walks.json', import.meta.url)));
    assert.equal(frontStairWalks.length, 6, '高一前梯缺少两侧各层及贯通走测');
    verifyNamedWalks(routes, '高一前侧楼梯', frontStairWalks);
  }
  const hillside = original.road_rework_stage.north_terrace_and_stairs.hillside;
  const surfaceGroups = hillside ? hillsideSurfaceGroups(physics, hillside) : [];
  if (original.local_revision?.pool_west_road_v27) {
    const poolRoad = JSON.parse(readFileSync(new URL('./data/pool-west-road-walks.json', import.meta.url)));
    verifyNamedWalks(routes, '泳池西侧校道', poolRoad.walks);
    surfaceGroups.push({ name: '庆龄堂后校道', points: poolRoad.paved_checks_xyz_m, tolerance: 0.065, headroom: 2 });
  }
  const scienceCourtApron = original.local_revision?.old_science_shared_court_apron_v27;
  if (scienceCourtApron) {
    assert.equal(scienceCourtApron.basketball_courts, 3);
    assert.equal(scienceCourtApron.basketball_hoops, 6);
    assert.equal(scienceCourtApron.volleyball_lanes_on_shared_apron, 2);
    verifyNamedWalks(routes, '旧科学馆共用球场', scienceCourtApron.walks);
    surfaceGroups.push({ name: '旧科学馆共用球场', points: scienceCourtApron.paving_probes, tolerance: 0.015, headroom: 1 });
  }
  const park = original.local_revision?.shouping_park_access_v28;
  if (park) {
    const entrance = landmarks.get('shouping_park_entrance');
    assert.deepEqual(entrance.walk_pos, park.route_xyz_m[park.entry_stop_index], '公园入口需与实际导览停车点对齐');
    assert(park.park_outline_xz_m.length >= 4 && park.approach_width_m >= 2, '公园范围或侧边接道缺失');
    if (park.approach_side === 'left_from_gate') {
      assert.equal(park.flights_each, 2, '公园入口左右梯各为两跑');
      assert(park.width_each_m >= 2.5 && park.walks.length === 3, '公园入口左右梯应分别走测');
      const leftX = park.walks[0].points_xyz_m[5][0];
      const rightX = park.walks[1].points_xyz_m[5][0];
      assert(leftX < entrance.walk_pos[0] && entrance.walk_pos[0] < rightX,
        '入口题字石和两条梯线应保持左右分立');
      assert.deepEqual(park.walks[0].points_xyz_m.at(-1), park.walks[1].points_xyz_m.at(-1),
        '入口左右梯须接同一个上平台');
      assert.deepEqual(park.walks[2].points_xyz_m[1], park.walks[0].points_xyz_m.at(-1),
        '上平台需能横过两条梯线');
    }
    verifyNamedWalks(routes, '寿屏公园入口', park.walks);
    surfaceGroups.push({ name: '逸仙堂旁寿屏公园接道与石阶', points: park.visual_height_probes, tolerance: 0.075, headroom: 2 });
  }
  const yixian = original.local_revision?.yixian_front_v29;
  if (yixian) {
    assert.equal(yixian.walks.length, 6, '逸仙堂回折阶每侧三条测线');
    verifyNamedWalks(routes, '逸仙堂双折石阶', yixian.walks);
    surfaceGroups.push({ name: '逸仙堂石阶与折返平台', points: yixian.paved_checks_xyz_m,
      tolerance: 0.035, headroom: 0.8 });
  }
  const shoupingRoad = original.local_revision?.shouping_front_road_clearance_v31;
  if (shoupingRoad) {
    verifyNamedWalks(routes, '寿屏堂前东12校道', shoupingRoad.walks);
    surfaceGroups.push({ name: '寿屏堂前东12校道', points: shoupingRoad.paved_checks_xyz_m,
      tolerance: 0.12, headroom: 1.8 });
  }
  for (const road of original.local_revision?.east_road_paving_v31 ?? []) {
    verifyNamedWalks(routes, road.name, road.walks);
    surfaceGroups.push({ name: road.name, points: road.paved_checks_xyz_m, tolerance: 0.04, headroom: 1.2 });
  }
  const blue = original.local_revision?.planetarium_blue_court_groups_v28;
  if (blue) {
    assert.equal(blue.concrete_platforms_xz_m.length, 2);
    assert.equal(blue.court_centers_xz_m.length, 5);
    assert.equal(blue.support_probes.length, 10);
    verifyNamedWalks(routes, '天象馆蓝场和东门', blue.walks);
    surfaceGroups.push(...blue.surface_probes);
    for (const [x, y, z] of blue.support_probes) {
      const support = physics.raycastGroundY(x, z, y + .3, .8);
      assert(support !== null && Math.abs(support - y) <= .008, '天象馆蓝场篮架缺少碰撞：' + [x, y, z]);
    }
  }
  const northSports = original.local_revision?.north_court_finishes_v28;
  if (northSports) {
    assert.equal(northSports.yunding.courts, 6);
    assert.equal(northSports.boys_three.courts, 4);
    verifyNamedWalks(routes, '云顶路和男三区球场', northSports.walks);
    surfaceGroups.push({ name: '云顶路和男三区球场', points: northSports.paving_probes, tolerance: .045, headroom: 1 });
  }
  if (original.local_revision?.north_dorms_v28) {
    const fixture = JSON.parse(readFileSync(new URL('./data/north-dorm-connections-v28.json', import.meta.url)));
    for (const [id, [x, y, z]] of Object.entries(fixture.landmark_checks_xyz_m)) {
      const ground = physics.findSafeGround(x, z, y + .2);
      assert(ground && Math.hypot(ground.x - x, ground.z - z) < .03 && Math.abs(ground.y - y) < .06,
        '宿舍入口落脚点异常：' + id);
    }
    verifyNamedWalks(routes, '宿舍和第一饭堂接坪', fixture.walks);
    for (const [x, y, z] of fixture.paved_checks_xyz_m) {
      const ground = physics.raycastGroundY(x, z, y + .24, .65);
      assert(ground !== null && Math.abs(ground - y) < .06, '宿舍和第一饭堂地面接缝：' + [x, y, z]);
    }
  }
  const turfSeam = original.local_revision?.staff_dorm_turf_seam_v31;
  if (turfSeam) {
    verifyNamedWalks(routes, '教工宿舍草坡缝', turfSeam.walks);
    surfaceGroups.push({ name: '教工宿舍草坡缝', points: turfSeam.surface_checks_xyz_m, tolerance: 0.065, headroom: 1 });
    const waterfront = JSON.parse(readFileSync(new URL('./data/waterfront-crossings-v31.json', import.meta.url)));
    verifyNamedWalks(routes, '湖岸桥面及岸边铺装', waterfront);
    const entrances = JSON.parse(readFileSync(new URL('./data/building-approaches-v31.json', import.meta.url)));
    verifyNamedWalks(routes, '楼前台坪与校道接口', entrances);
  }
  const plinth = original.local_revision?.sun_memorial_plinth_v31;
  if (plinth) verifyNamedWalks(routes, '孙中山浮雕基座', plinth.walks);
  const muzhen = original.local_revision?.muzhen_central_entry_v31;
  if (muzhen) {
    verifyNamedWalks(routes, '慕贞堂前门与石阶', muzhen.walks);
    surfaceGroups.push({ name: '慕贞堂前门与石阶', points: muzhen.surface_checks_xyz_m,
      tolerance: 0.08, headroom: 1 });
  }
  const hallSetback = original.local_revision?.yixian_assembly_setback_v31;
  if (hallSetback) {
    verifyNamedWalks(routes, '逸仙堂前坪与两翼连接', hallSetback.walks);
    surfaceGroups.push({ name: '逸仙堂前坪石铺续接', points: hallSetback.paved_checks_xyz_m,
      tolerance: 0.025, headroom: 0.65 });
  }
  const muzhenPath = original.local_revision?.muzhen_paved_approach_v31;
  if (muzhenPath) {
    verifyNamedWalks(routes, '慕贞堂门前砖铺', muzhenPath.walks);
    surfaceGroups.push({ name: '慕贞堂门前砖铺', points: muzhenPath.paved_checks_xyz_m, tolerance: 0.012, headroom: 0.8 });
  }
  if (original.local_revision?.gate_road_cutoff) {
    const gateRoad = JSON.parse(readFileSync(new URL('./data/gate-road-cutoff-v32.json', import.meta.url)));
    verifyNamedWalks(routes, '牌坊前交叉口及三门', gateRoad.walks);
    surfaceGroups.push(...gateRoad.surface_groups);
  }
  if (original.local_revision?.main_road_grass_clearance_v33) {
    const roads = JSON.parse(readFileSync(new URL('./data/main-road-grass-clearance-v33.json', import.meta.url)));
    verifyNamedWalks(routes, '高三学堂旁、泳池南连与东16校道', roads.walks);
    surfaceGroups.push(...roads.surface_groups);
  }
  if (original.local_revision?.small_ball_gym_rock_mat_v33) {
    const mat = JSON.parse(readFileSync(new URL('./data/small-ball-gym-rock-mat-v33.json', import.meta.url)));
    if (original.local_revision.small_ball_gym_rock_fence_v34) {
      const fence = JSON.parse(readFileSync(new URL('./data/small-ball-gym-rock-fence-v34.json', import.meta.url)));
      const openWalks = mat.walks.filter(({ name }) => !fence.blocked_crossings.includes(name));
      assert.equal(mat.walks.length - openWalks.length, fence.blocked_crossings.length);
      verifyNamedWalks(routes, '小球馆攀岩墙脚', [...openWalks, ...fence.walks]);
    } else {
      verifyNamedWalks(routes, '小球馆攀岩墙脚', mat.walks);
    }
    surfaceGroups.push(...mat.surface_groups);
  }
  if (original.local_revision?.northwest_senior_road_grass_v33) {
    const seniorWestRoad = JSON.parse(readFileSync(new URL('./data/northwest-senior-road-grass-v33.json', import.meta.url)));
    verifyNamedWalks(routes, '高三学堂西侧校道', seniorWestRoad.walks);
    surfaceGroups.push(...seniorWestRoad.surface_groups);
  }
  if (original.local_revision?.east11_road_grass_clearance_v34) {
    const east11 = JSON.parse(readFileSync(new URL('./data/east11-road-grass-clearance-v34.json', import.meta.url)));
    verifyNamedWalks(routes, '东11旧校道', east11.walks);
    surfaceGroups.push(...east11.surface_groups);
  }
  if (original.local_revision?.planetarium_sundial_alignment_v35) {
    const sundial = JSON.parse(readFileSync(new URL('./data/planetarium-sundial-alignment-v35.json', import.meta.url)));
    verifyNamedWalks(routes, '日晷石坪', sundial.walks);
    surfaceGroups.push(...sundial.surface_groups);
  }
  if (original.local_revision?.north_dorm_low_row_detail_alignment_v36) {
    const lowDormRow = JSON.parse(readFileSync(new URL('./data/north-dorm-low-row-v36.json', import.meta.url)));
    verifyNamedWalks(routes, '升旗台对面低排宿舍', lowDormRow);
  }
  if (surfaceGroups.length) verifyGroundSurfaces(physics, draco, surfaceGroups);
  assert.deepEqual(routes.problems, [], '走线或结构探测未通过');
  console.log(`角色胶囊走测通过 ${routes.completed} 条`);
} finally {
  material.dispose();
  physics.dispose();
}
