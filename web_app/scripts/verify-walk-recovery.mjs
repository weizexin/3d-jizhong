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
globalThis.HTMLElement = class HTMLElement extends EventTarget {};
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

async function walkOn(meshes, run, { reducedMotion = false, dt = 1 / 60 } = {}) {
  window.matchMedia = () => ({ matches: reducedMotion });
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
    player.update(dt);
    physics.step(dt);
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

function key(code, pressed) {
  dispatch(window, pressed ? 'keydown' : 'keyup', { code });
}

function advance(frame, count) {
  for (let i = 0; i < count; i += 1) frame();
}

const horizontalDistance = (a, b) => Math.hypot(a.x - b.x, a.z - b.z);

await walkOn([slab(0, 0, 0, 50, 50)], ({ player, frame }) => {
  const move = () => {
    const start = player.getPose();
    frame();
    const end = player.getPose();
    return { x: end.x - start.x, z: end.z - start.z, distance: horizontalDistance(start, end) };
  };
  key('KeyW', true);
  const firstStep = move();
  advance(frame, 20);
  const regular = move();
  assert(firstStep.distance > 0.005 && firstStep.distance < regular.distance / 3, '按下前进平顺起步');
  assert(Math.abs(regular.distance * 60 - 4.4) < 0.05 && regular.z < 0, '稳定前进速度和方向');

  key('KeyD', true);
  advance(frame, 15);
  const diagonal = move();
  assert(Math.abs(diagonal.distance - regular.distance) < 0.003, '斜走不额外提速');
  assert(diagonal.x > 0 && diagonal.z < 0, 'W+D 同步移动两轴');

  key('KeyW', false);
  advance(frame, 12);
  const strafe = move();
  assert(strafe.x > 0.07 && Math.abs(strafe.z) < 0.003, 'D 单独按下时独立右移');
  key('KeyD', false);
  key('KeyA', true);
  advance(frame, 5);
  assert(move().x < -0.02, '横移方向迅速反转');

  advance(frame, 10);
  key('ShiftLeft', true);
  const runningStart = move();
  assert(runningStart.distance > regular.distance && runningStart.distance < 0.11, 'Shift 平滑提速');
  advance(frame, 15);
  const running = move();
  assert(Math.abs(running.distance * 60 - 9.2) < 0.05, '达到原有疾跑速度');
  key('ShiftLeft', false);
  key('KeyA', false);
  const brake = player.getPose();
  advance(frame, 9);
  const stopped = player.getPose();
  const stoppingDistance = horizontalDistance(brake, stopped);
  assert(stoppingDistance > 0.3 && stoppingDistance < 0.65, '疾跑松键后短距离停止');
  advance(frame, 12);
  assert(horizontalDistance(stopped, player.getPose()) < 0.006, '停止后没有漂移');

  key('KeyW', true);
  advance(frame, 12);
  player.setInputSuspended(true);
  assert(move().distance < 0.006, '打开模态立即清除行走速度');
  player.setInputSuspended(false);
  assert(move().distance < 0.006, '关闭模态不沿用旧按键');
  console.log(JSON.stringify({
    walkSpeed: Number((regular.distance * 60).toFixed(2)),
    sprintSpeed: Number((running.distance * 60).toFixed(2)),
    sprintStoppingDistance: Number(stoppingDistance.toFixed(3)),
  }));
});

const distancesByFrameRate = [];
for (const fps of [30, 120]) {
  await walkOn([slab(0, 0, 0, 50, 50)], ({ player, frame }) => {
    const start = player.getPose();
    player.setVirtualMove(0, 0.5, false);
    advance(frame, fps);
    distancesByFrameRate.push(horizontalDistance(start, player.getPose()));
    player.setVirtualMove(0, 0, false);
    advance(frame, fps / 2);
    const stopped = player.getPose();
    advance(frame, fps / 2);
    assert(horizontalDistance(stopped, player.getPose()) < 0.006, '摇杆归中后停止');
  }, { dt: 1 / fps });
}
assert(distancesByFrameRate.every((distance) => distance > 2.05 && distance < 2.25), '半程摇杆保留模拟速度');
assert(Math.abs(distancesByFrameRate[0] - distancesByFrameRate[1]) < 0.04, '低帧与高帧的摇杆行进距离接近');

await walkOn([slab(0, 0, 4, 5, 8)], ({ camera, player, canvas, frame }) => {
  const touch = { pointerType: 'touch', pointerId: 15, clientX: 410, clientY: 160 };
  const yaw = player.getPose().yaw;
  dispatch(canvas, 'pointerdown', touch);
  dispatch(canvas, 'pointermove', { ...touch, clientX: 475 });
  assert.equal(player.getPose().yaw, yaw, '左半屏滑动留给移动摇杆');
  const rightTouch = { ...touch, pointerId: 16, clientX: 900 };
  dispatch(canvas, 'pointerdown', rightTouch);
  dispatch(canvas, 'pointermove', { ...rightTouch, clientX: 955, clientY: 125 });
  frame();
  assert(player.getPose().yaw < yaw && camera.rotation.x > 0, '右半屏触屏横滑转头、上滑抬头');
  dispatch(canvas, 'pointerup', rightTouch);

  key('Space', true);
  eventually(frame, () => player.getPose().y > 0.45);
  dispatch(window, 'keydown', { code: 'Space', repeat: true });
  eventually(frame, () => isStanding(player));
  advance(frame, 40);
  assert(isStanding(player), '长按空格不连跳');

  key('Space', false);
  key('Space', true);
  eventually(frame, () => player.getPose().y > .45);
  key('Space', false);
  eventually(frame, () => player.getPose().y < .27);
  player.triggerJump();
  eventually(frame, () => isStanding(player));
  eventually(frame, () => player.getPose().y > .45);
  player.triggerJump();
  eventually(frame, () => isStanding(player));
  advance(frame, 40);
  assert(isStanding(player), '腾空时太早按下的跳跃在落地前过期');
});

const stairRise = [];
for (const reducedMotion of [false, true]) {
  await walkOn([slab(0, 0, 4, 8, 12), slab(0, .27, 0.5, 8, 3)], ({ camera, player, frame, recovered }) => {
    key('KeyW', true);
    let peakEyeStep = 0;
    let peakPhysicalStep = 0;
    eventually(() => {
      const before = player.getPose();
      const eyeY = camera.position.y;
      frame();
      const after = player.getPose();
      peakEyeStep = Math.max(peakEyeStep, camera.position.y - eyeY);
      peakPhysicalStep = Math.max(peakPhysicalStep, after.y - before.y);
    }, () => player.getPose().y > 0.25);
    assert(peakPhysicalStep > 0.055, JSON.stringify({ peakPhysicalStep, peakEyeStep }));
    stairRise.push(peakEyeStep);
    key('KeyW', false);
    advance(frame, 35);
    assert(Math.abs(camera.position.y - player.getPose().y - 1.65) < 0.005, '停下后恢复自然眼高');
    assert.deepEqual(recovered, [], '上台阶不触发安全复位');
  }, { reducedMotion });
}
assert(stairRise[0] < stairRise[1] / 2, JSON.stringify(stairRise));
console.log(JSON.stringify({ stairEyeStep: stairRise, touchLook: true, diagonalSpeed: true, bufferedJump: true }));
