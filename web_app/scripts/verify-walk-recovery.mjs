import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import * as THREE from 'three';

const require = createRequire(import.meta.url);
const { build } = createRequire(require.resolve('vite'))('esbuild');
const { outputFiles: [bundle] } = await build({
  stdin: {
    contents: "export { PlayerController } from './PlayerController'; export { PhysicsWorld } from './PhysicsWorld';",
    resolveDir: fileURLToPath(new URL('../src/engine/', import.meta.url)),
  },
  format: 'cjs', bundle: true, platform: 'node', packages: 'external', write: false,
});
const runtime = { exports: {} };
new Function('module', 'exports', 'require', bundle.text)(runtime, runtime.exports, require);
const { PlayerController, PhysicsWorld } = runtime.exports;

globalThis.window = new EventTarget();
globalThis.window.innerWidth = 1440;
globalThis.window.innerHeight = 900;
globalThis.window.performance = performance;
globalThis.document = Object.assign(new EventTarget(), {
  hidden: false,
  pointerLockElement: null,
  exitPointerLock() {
    this.pointerLockElement = null;
    this.dispatchEvent(new Event('pointerlockchange'));
  },
});

const isStanding = (player) => player.getMode() === 'walk' && player.grounded;

const fixture = {
  world_bounds: { min: [-40, -12, -40], max: [40, 25, 40] },
  spawn_point: { position: [0, 1.65, 4.5], height_above_ground_m: 1.65, forward: [0, 0, -1] },
  tour_keyframes: [
    { position: [0, 2, 4], target: [0, 2, 0], time: 0 },
    { position: [0, 2, 3], target: [0, 2, 0], time: 1 },
  ],
};

function slab(x, y, z, width, length) {
  const mesh = new THREE.Mesh(new THREE.BoxGeometry(width, 0.2, length));
  mesh.position.set(x, y - 0.1, z);
  return mesh;
}

async function walkOn(meshes, run) {
  const physics = await PhysicsWorld.create();
  const group = new THREE.Group();
  for (const mesh of meshes) group.add(mesh);
  physics.addStaticTrimeshes(group);
  const camera = new THREE.PerspectiveCamera(60, 16 / 9, 0.3, 200);
  camera.position.set(0, 1.65, 4.5);
  const pointerCaptures = new Set();
  const canvas = Object.assign(new EventTarget(), {
    style: {},
    getRootNode: () => document,
    setPointerCapture: (id) => pointerCaptures.add(id),
    hasPointerCapture: (id) => pointerCaptures.has(id),
    releasePointerCapture: (id) => pointerCaptures.delete(id),
    requestPointerLock() {
      document.pointerLockElement = this;
      document.dispatchEvent(new Event('pointerlockchange'));
    },
  });
  const recovered = [];
  const player = new PlayerController(camera, canvas, physics, fixture, {
    onWalkRecovery: (local) => recovered.push(local),
  });
  const frame = () => {
    player.update(1 / 60);
    physics.step(1 / 60);
    player.syncCamera();
  };
  try {
    player.setMode('walk');
    for (let i = 0; i < 30; i += 1) frame();
    await run({ camera, player, recovered, frame, canvas });
  } finally {
    player.dispose();
    physics.dispose();
    for (const mesh of meshes) mesh.geometry.dispose();
  }
}

function eventually(frame, assertion, frames = 240) {
  for (let i = 0; i < frames; i += 1) {
    frame();
    if (assertion()) return;
  }
  assert.fail('角色没有在测试时间内达到目标状态');
}

await walkOn([slab(0, 0, 4, 5, 6), slab(0, 0, -9, 5, 6)], ({ player, recovered, frame }) => {
  assert(isStanding(player));
  player.setVirtualInput('forward', true);
  let bottom = 0;
  eventually(frame, () => {
    bottom = Math.min(bottom, player.getPose().y);
    return recovered.length > 0;
  });
  assert.deepEqual(recovered, [true]);
  assert(bottom > -1.9 && bottom < -1, '落空在安全点下方约 1.4 米触发');
  const { x, y, z } = player.getPose();
  assert(Math.abs(x) < 0.02 && Math.abs(y) < 0.06 && z >= 1 && z < 2, '恢复到缺口旁，而非出生点');
  for (let i = 0; i < 50; i += 1) frame();
  assert.deepEqual(recovered, [true], '复位后旧输入不再触发循环坠落');
  assert(isStanding(player));
});

await walkOn([slab(0, 0, 4, 5, 6), slab(0, -5, -4, 5, 12)], ({ player, recovered, frame }) => {
  player.setVirtualInput('forward', true);
  eventually(frame, () => isStanding(player) && player.getPose().y < -4.9);
  assert.deepEqual(recovered, [], '保留正常下降至较低平台');
  assert(Math.abs(player.getPose().y + 5) < 0.06);
});

await walkOn([slab(0, 0, 4, 5, 8)], ({ player, recovered, frame }) => {
  assert(isStanding(player));
  player.triggerJump();
  eventually(frame, () => player.getPose().y > 0.45);
  assert.equal(isStanding(player), false, '腾空不能当作已落地');
  player.setMode('orbit');
  assert.equal(isStanding(player), false, '鸟瞰不能当作已落地');
  player.setMode('walk');
  eventually(frame, () => isStanding(player));
  assert(Math.abs(player.getPose().y) < 0.06, '切回步行应从最近落脚点继续');
  player.triggerJump();
  eventually(frame, () => player.getPose().y > 0.45);
  eventually(frame, () => isStanding(player));
  assert.deepEqual(recovered, [], '普通跳跃应完整落回原场地');
});

await walkOn([slab(0, 0, 4, 5, 6), slab(10, 0, 4, 5, 6)], ({ player, recovered, frame }) => {
  assert(player.walkToLandmark({ walk_pos: [10, 0, 4.5], position: [10, 0, 0], camera_target: [10, 0, 0] }));
  eventually(frame, () => isStanding(player));
  player.setVirtualInput('forward', true);
  eventually(frame, () => recovered.length > 0);
  assert.deepEqual(recovered, [true]);
  assert(Math.abs(player.getPose().x - 10) < 0.02, '合法重定位后使用当前区域的恢复点');
});

await walkOn([], ({ player, recovered, frame }) => {
  eventually(frame, () => player.getMode() === 'orbit');
  assert.deepEqual(recovered, [false], '无有效落脚点时应安全退出到鸟瞰');
});

console.log('防掉落回归通过：校内缺碰撞返回本地支撑点，下层台地可落地，跳跃与模式切换正常，合法重定位更新恢复点，缺少出生落点时回到鸟瞰。');

function dispatch(target, type, props = {}) {
  target.dispatchEvent(Object.assign(new Event(type, { cancelable: true }), props));
}

await walkOn([slab(0, 0, 4, 5, 8)], async ({ player, canvas }) => {
  const down = { pointerType: 'mouse', pointerId: 11, clientX: 180, clientY: 160, button: 0 };
  const move = { ...down, clientX: 226 };
  const before = player.getPose().yaw;
  dispatch(document, 'mousemove', { movementX: 25, movementY: 0 });
  assert.equal(player.getPose().yaw, before, '默认环顾不能在未拖动时接管鼠标');
  dispatch(canvas, 'pointerdown', down);
  dispatch(canvas, 'pointermove', move);
  assert(player.getPose().yaw < before);
  dispatch(canvas, 'pointerup', move);

  player.setFreeLook(true);
  assert.equal(document.pointerLockElement, null, '启用设置后还要由用户点击画面');
  assert(player.activateFreeLook());
  assert.equal(document.pointerLockElement, canvas);
  assert(player.isFreeLookActive());
  const captured = player.getPose().yaw;
  dispatch(document, 'mousemove', { movementX: 36, movementY: -18 });
  assert(player.getPose().yaw < captured, '鼠标锁定后无须按住即可转头');
  dispatch(window, 'keydown', { code: 'Escape' });
  assert.equal(document.pointerLockElement, null);
  const released = player.getPose().yaw;
  dispatch(document, 'mousemove', { movementX: 36, movementY: -18 });
  assert.equal(player.getPose().yaw, released);

  dispatch(canvas, 'pointerdown', down);
  assert.equal(document.pointerLockElement, canvas);
  player.setInputSuspended(true);
  assert.equal(document.pointerLockElement, null, '弹窗暂停输入应释放鼠标');
  player.setInputSuspended(false);
  dispatch(canvas, 'pointerdown', down);
  player.setMode('orbit');
  assert.equal(document.pointerLockElement, null, '离开步行应释放鼠标');
  player.setMode('walk');

  const requestLock = canvas.requestPointerLock;
  canvas.requestPointerLock = () => Promise.reject(new Error('模拟浏览器拒绝鼠标锁定'));
  dispatch(canvas, 'pointerdown', down);
  await Promise.resolve();
  assert.equal(document.pointerLockElement, null);
  const beforeFallback = player.getPose().yaw;
  dispatch(canvas, 'pointermove', move);
  assert(player.getPose().yaw < beforeFallback, '鼠标锁定失败时可继续按住拖动');
  dispatch(canvas, 'pointerup', move);
  canvas.requestPointerLock = requestLock;
  dispatch(canvas, 'pointerdown', down);
  assert.equal(document.pointerLockElement, canvas);
  player.setFreeLook(false);
  assert.equal(document.pointerLockElement, null, '关闭自由环顾应立即释放鼠标');
  assert.equal(player.activateFreeLook(), false);
});

console.log('自由环顾回归通过：默认拖动、主动锁定、模态释放、模式释放、Esc 退出及浏览器拒绝后的拖动回退。');
