import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type { CameraViewpoint, Landmark, LandmarksData, PlayerMode, Pose2D, TourKeyframe } from '../types';
import { detectMobile } from '../hooks/useIsMobile';
import type { PhysicsWorld } from './PhysicsWorld';
import { PLAYER_CAPSULE_RADIUS, PLAYER_CENTER_TO_FEET } from './playerCapsule';

export type VirtualAction = 'forward' | 'back' | 'left' | 'right' | 'run' | 'jump';

export interface PlayerControllerCallbacks {
  onModeChange?: (mode: PlayerMode) => void;
  onTourStep?: (index: number, name: string) => void;
  onFootstep?: (sprint: boolean) => void;
  onWalkRecovery?: (local: boolean) => void;
}

const EYE_HEIGHT = 1.65;
const WALK_SPEED = 4.4;
const RUN_SPEED = 9.2;
const GROUND_ACCELERATION = 36;
const GROUND_BRAKING = 72;
const AIR_ACCELERATION = 18;
const WALK_STEP_RATE = 1.85;
const RUN_STEP_RATE = 2.45;
const MIN_STEP_SPEED = 0.12;
const JUMP_SPEED = 5.4;
const JUMP_BUFFER_SECONDS = 0.12;
const GRAVITY = 18;
const STEP_EYE_DAMPING = 17;
const MIN_STEP_VERTICAL_SPEED = 1.0;
const MAX_STEP_EYE_LAG = 0.14;
// 胶囊比视线高 5 厘米，向下台阶时给低矮门洞预留余量。
const MAX_STEP_EYE_LIFT = 0.025;
const SUPPORT_TOLERANCE = 0.24;
const VOID_DROP_METERS = 1.4;
const VOID_PROBE_INTERVAL_METERS = 0.5;
const LANDING_PROBE_OFFSET = PLAYER_CAPSULE_RADIUS * 0.7;
const LANDING_PROBE_OFFSETS = [
  [0, 0], [LANDING_PROBE_OFFSET, 0], [-LANDING_PROBE_OFFSET, 0],
  [0, LANDING_PROBE_OFFSET], [0, -LANDING_PROBE_OFFSET],
] as const;
const TOUR_BLEND_SECONDS = 1.8;
const TOUR_HOLD_SECONDS = 3.5;
const LOOK_SENSITIVITY = 0.0032;
const TOUCH_LOOK_SENSITIVITY = 0.0042;
const LOOK_DRAG_DISTANCE = 4;
const ORBIT_MAX_POLAR_ANGLE = THREE.MathUtils.degToRad(86);

const MOVEMENT_CODES = new Set([
  'KeyW',
  'KeyA',
  'KeyS',
  'KeyD',
  'ArrowUp',
  'ArrowDown',
  'ArrowLeft',
  'ArrowRight',
  'Space',
]);

function easeInOutCubic(t: number): number {
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}

interface OrbitTween {
  fromPos: THREE.Vector3;
  fromTarget: THREE.Vector3;
  toPos: THREE.Vector3;
  toTarget: THREE.Vector3;
  t: number;
  duration: number;
}

interface TourState {
  phase: 'blend' | 'run' | 'hold';
  t: number;
  index: number;
  fromPos: THREE.Vector3;
  fromTarget: THREE.Vector3;
}

interface WalkPose {
  x: number;
  y: number;
  z: number;
  yaw: number;
  pitch: number;
}

/**
 * 玩家控制器：orbit（鸟瞰沙盘）/ walk（1.65m 第一人称真物理步行）/ tour（关键帧巡游）三模式无缝切换。
 */
export class PlayerController {
  private readonly camera: THREE.PerspectiveCamera;
  private readonly domElement: HTMLElement;
  private physics: PhysicsWorld | null = null;
  private readonly data: LandmarksData;
  private readonly callbacks: PlayerControllerCallbacks;

  private readonly controls: OrbitControls;
  private walking: (ReturnType<PhysicsWorld['createPlayerBody']> & {
    controller: ReturnType<PhysicsWorld['createCharacterController']>;
  }) | null = null;

  private mode: PlayerMode = 'orbit';
  private walkSpeedMultiplier = 1;
  private yaw = 0;
  private pitch = 0;
  private velY = 0;
  private grounded = false;
  private readonly playerPos = new THREE.Vector3();
  private lastWalk: WalkPose | null = null;
  private lastFallProbeY = Infinity;
  private stepPhase = 0;
  private bobOffset = 0;
  private stepEyeOffset = 0;
  private readonly reducedMotion = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches ?? false;

  private readonly keys = new Set<string>();
  private readonly virtualInput: Record<VirtualAction, boolean> = {
    forward: false,
    back: false,
    left: false,
    right: false,
    run: false,
    jump: false,
  };

  /** 摄像机的水平坐标系内，x 指向右方，y 指向前方。 */
  private virtualMove = { x: 0, y: 0, sprint: false };
  private readonly walkVelocity = new THREE.Vector2();
  private readonly walkTargetVelocity = new THREE.Vector2();
  private jumpBuffer = 0;

  private dragging = false;
  private lookPointerId: number | null = null;
  private lookTravel = 0;
  private lastPointerX = 0;
  private lastPointerY = 0;
  private inputSuspended = false;
  private freeLookEnabled = false;
  private pointerLocked = false;
  private pointerLockPending = false;

  private orbitTween: OrbitTween | null = null;
  private tour: TourState = {
    phase: 'blend',
    t: 0,
    index: -1,
    fromPos: new THREE.Vector3(),
    fromTarget: new THREE.Vector3(),
  };

  private readonly keyframes: TourKeyframe[];
  private readonly tourDuration: number;
  private readonly positionCurve: THREE.CatmullRomCurve3;
  private readonly targetCurve: THREE.CatmullRomCurve3;
  private readonly tmpTarget = new THREE.Vector3();
  private readonly tmpDir = new THREE.Vector3();

  constructor(
    camera: THREE.PerspectiveCamera,
    domElement: HTMLElement,
    physics: PhysicsWorld | null,
    data: LandmarksData,
    callbacks: PlayerControllerCallbacks = {},
  ) {
    this.camera = camera;
    this.domElement = domElement;
    this.data = data;
    this.callbacks = callbacks;

    this.camera.rotation.order = 'YXZ';

    this.controls = new OrbitControls(camera, domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.screenSpacePanning = false;
    this.controls.minDistance = 4;
    this.controls.maxDistance = 1300;
    this.controls.minPolarAngle = 0.05;
    // 限制俯仰角，防止相机钻到地面以下
    this.controls.maxPolarAngle = ORBIT_MAX_POLAR_ANGLE;
    // 鸟瞰移动端手势：单指旋转、双指捏合缩放 + 平移，并加大阻尼防误触
    this.controls.touches = {
      ONE: THREE.TOUCH.ROTATE,
      TWO: THREE.TOUCH.DOLLY_PAN,
    };
    if (detectMobile()) {
      this.controls.dampingFactor = 0.12;
      this.controls.rotateSpeed = 0.75;
      this.controls.zoomSpeed = 0.85;
      this.controls.panSpeed = 0.85;
    } else {
      this.controls.rotateSpeed = 0.55;
      this.controls.zoomSpeed = 0.9;
      this.controls.panSpeed = 0.9;
    }

    this.keyframes = [...data.tour_keyframes].sort((a, b) => a.time - b.time);
    this.tourDuration = this.keyframes.length > 0 ? this.keyframes[this.keyframes.length - 1].time : 0;
    this.positionCurve = new THREE.CatmullRomCurve3(
      this.keyframes.map((k) => new THREE.Vector3(...k.position)),
      false,
      'centripetal',
    );
    this.targetCurve = new THREE.CatmullRomCurve3(
      this.keyframes.map((k) => new THREE.Vector3(...k.target)),
      false,
      'centripetal',
    );

    if (physics) this.attachPhysics(physics);
    this.bindEvents();
  }

  attachPhysics(physics: PhysicsWorld): void {
    if (this.physics) return;
    const [x, y, z] = this.data.spawn_point.position;
    const controller = physics.createCharacterController();
    this.walking = { ...physics.createPlayerBody(x, y, z), controller };
    this.physics = physics;
    this.respawn(false);
  }

  // ---------------------------------------------------------------- 公共 API

  getMode(): PlayerMode {
    return this.mode;
  }

  isLookingWithPointer(pointerId: number): boolean {
    return this.lookPointerId === pointerId && this.lookTravel >= LOOK_DRAG_DISTANCE;
  }

  canUseFreeLook(): boolean {
    return this.mode === 'walk' && this.freeLookEnabled && document.pointerLockElement !== undefined &&
      typeof this.domElement.requestPointerLock === 'function';
  }

  setFreeLook(enabled: boolean): void {
    this.freeLookEnabled = enabled;
    if (!enabled) this.releasePointerLock();
  }

  activateFreeLook(): boolean {
    if (!this.canUseFreeLook() || this.inputSuspended || document.hidden) return false;
    this.requestFreeLook();
    return true;
  }

  isFreeLookActive(): boolean {
    return document.pointerLockElement === this.domElement;
  }

  setInputSuspended(suspended: boolean): void {
    this.inputSuspended = suspended;
    this.controls.enabled = !suspended && this.mode === 'orbit';
    if (suspended) this.onWindowBlur();
  }

  setWalkSpeedMultiplier(multiplier: number): void {
    this.walkSpeedMultiplier = multiplier;
  }

  setMode(mode: PlayerMode): void {
    if (mode === this.mode || (mode === 'walk' && !this.walking)) return;
    const previous = this.mode;
    if (previous === 'walk') {
      this.camera.position.y -= this.bobOffset + this.stepEyeOffset;
      this.bobOffset = 0;
      this.stepEyeOffset = 0;
      this.stepPhase = 0;
    }
    this.mode = mode;
    if (mode !== 'walk') this.releasePointerLock();
    this.orbitTween = null;
    this.onBlur();

    if (mode === 'orbit') {
      this.enterOrbit(previous);
    } else if (mode === 'walk') {
      this.enterWalk();
    } else {
      this.enterTour();
    }

    this.callbacks.onModeChange?.(mode);
  }

  /** 切换到鸟瞰模式并平滑飞抵地标机位 */
  flyToLandmark(landmark: Landmark): void {
    if (this.mode !== 'orbit') {
      this.setMode('orbit');
    }

    this.restoreOrbitLimits();
    this.setCameraNear(1);
    const toPos = new THREE.Vector3(...landmark.camera_pos);
    const toTarget = new THREE.Vector3(...landmark.camera_target);
    const distance = this.camera.position.distanceTo(toPos);
    this.orbitTween = {
      fromPos: this.camera.position.clone(),
      fromTarget: this.controls.target.clone(),
      toPos,
      toTarget,
      t: 0,
      duration: clamp(distance / 150, 1.0, 2.8),
    };
  }

  /** 从地标指定的步行落点开始漫游 */
  walkToLandmark(landmark: Landmark): boolean {
    const walk = landmark.walk_pos;
    if (!this.walking || !walk) return false;
    const [x, y, z] = walk;
    const ground = this.physics?.findSafeGround(x, z, y + 0.5);
    // 允许现有坡道和门槛的小幅偏差，防止向下射线落到另一层。
    if (!ground || Math.abs(ground.y - y) > 0.75 || Math.hypot(ground.x - x, ground.z - z) > 1.55) return false;
    if (this.mode !== 'walk') {
      this.setMode('walk');
    }
    this.placePlayer(ground.x, ground.y, ground.z);
    for (const [targetX, , targetZ] of [landmark.position, landmark.camera_target]) {
      const dx = targetX - ground.x;
      const dz = targetZ - ground.z;
      if (Math.hypot(dx, dz) <= 0.5) continue;
      this.yaw = Math.atan2(-dx, -dz);
      break;
    }
    this.pitch = 0.06;
    this.lastWalk = {
      x: ground.x,
      y: ground.y,
      z: ground.z,
      yaw: this.yaw,
      pitch: this.pitch,
    };
    this.syncCamera();
    return true;
  }

  /** 重置回牌坊：Orbit 飞抵牌坊机位，其余模式回到出生点步行视角 */
  resetToGate(): void {
    if (this.mode === 'orbit') {
      const gate = this.data.landmarks.find((item) => item.id === 'gate_paifang') ?? this.data.landmarks[0];
      if (gate) this.flyToLandmark(gate);
      return;
    }
    if (this.mode !== 'walk') {
      this.setMode('walk');
    }
    this.respawn(true);
  }

  /** 直接设定鸟瞰机位（初始化 / 重置视角用） */
  setOrbitView(position: THREE.Vector3, target: THREE.Vector3): void {
    this.camera.position.copy(position);
    this.controls.target.copy(target);
    this.camera.lookAt(target);
    this.controls.update();
  }

  getCameraViewpoint(): CameraViewpoint {
    const position = this.camera.position.toArray();
    if (this.mode === 'orbit') {
      return { position, target: this.controls.target.toArray(), mode: this.mode };
    }
    this.camera.getWorldDirection(this.tmpDir);
    const target = this.tmpTarget.copy(this.camera.position).addScaledVector(this.tmpDir, 12);
    return { position, target: target.toArray(), mode: this.mode };
  }

  showCameraViewpoint({ position, target, mode }: CameraViewpoint): void {
    this.setMode('orbit');
    this.orbitTween = null;
    const cameraPosition = new THREE.Vector3(...position);
    const cameraTarget = new THREE.Vector3(...target);
    const distance = cameraPosition.distanceTo(cameraTarget);
    const polar = Math.acos(clamp((position[1] - target[1]) / distance, -1, 1));
    this.controls.minDistance = Math.min(4, distance);
    this.controls.maxDistance = Math.max(1300, distance);
    this.controls.minPolarAngle = Math.min(0.05, polar);
    this.controls.maxPolarAngle = Math.max(ORBIT_MAX_POLAR_ANGLE, polar);
    this.setCameraNear(mode === 'orbit' ? 1 : 0.3);
    this.setOrbitView(cameraPosition, cameraTarget);
  }

  walkFromViewpoint({ position, target }: CameraViewpoint): boolean {
    const [x, eyeY, z] = position;
    const feetY = eyeY - EYE_HEIGHT;
    const ground = this.physics?.findSafeGround(x, z, feetY + 0.5);
    if (!ground || Math.abs(ground.y - feetY) > 0.75 || Math.hypot(ground.x - x, ground.z - z) > 1.55) return false;
    this.setMode('walk');
    this.placePlayer(ground.x, ground.y, ground.z);
    this.tmpDir.fromArray(target).sub(this.tmpTarget.fromArray(position)).normalize();
    this.yaw = Math.atan2(-this.tmpDir.x, -this.tmpDir.z);
    this.pitch = Math.asin(clamp(this.tmpDir.y, -1, 1));
    this.lastWalk = { x: ground.x, y: ground.y, z: ground.z, yaw: this.yaw, pitch: this.pitch };
    this.syncCamera();
    return true;
  }

  getDetailAnchor(target: THREE.Vector3): THREE.Vector3 {
    if (this.mode === 'orbit') return target.copy(this.orbitTween?.toTarget ?? this.controls.target);
    if (this.mode === 'walk') return target.copy(this.playerPos);
    return target.copy(this.camera.position);
  }

  /** 触控屏虚拟按键（旧版方向键兼容） */
  setVirtualInput(action: VirtualAction, active: boolean): void {
    const pressed = active && !this.inputSuspended && !document.hidden;
    if (action === 'jump' && pressed && !this.virtualInput.jump) this.triggerJump();
    this.virtualInput[action] = pressed;
  }

  /**
   * 虚拟摇杆模拟量（左下角 360° 摇杆调用）
   * @param x 横向偏移，右为正 [-1, 1]
   * @param y 纵向偏移，前为正 [-1, 1]
   * @param sprint 推到外圈（magnitude > 0.82）自动疾跑
   */
  setVirtualMove(x: number, y: number, sprint: boolean): void {
    if ((x !== 0 || y !== 0) && (this.inputSuspended || document.hidden)) return;
    this.virtualMove.x = clamp(x, -1, 1);
    this.virtualMove.y = clamp(y, -1, 1);
    this.virtualMove.sprint = sprint;
  }

  /** 短暂保留落地前的跳跃输入。 */
  triggerJump(): void {
    if (!this.inputSuspended && !document.hidden) this.jumpBuffer = JUMP_BUFFER_SECONDS;
  }

  /** 视角回正：恢复面向中轴牌坊的初始朝向（不改变站立位置） */
  resetView(): void {
    const spawn = this.data.spawn_point;
    this.yaw = Math.atan2(-spawn.forward[0], -spawn.forward[2]);
    this.pitch = Math.asin(clamp(spawn.forward[1], -1, 1));
    if (this.mode === 'walk') {
      this.syncCamera();
    }
  }

  getPose(): Pose2D {
    if (this.mode === 'walk') {
      return { x: this.playerPos.x, y: this.playerPos.y, z: this.playerPos.z, yaw: this.yaw };
    }
    this.camera.getWorldDirection(this.tmpDir);
    return {
      x: this.camera.position.x,
      y: this.camera.position.y,
      z: this.camera.position.z,
      yaw: Math.atan2(-this.tmpDir.x, -this.tmpDir.z),
    };
  }

  update(dt: number): void {
    if (this.mode === 'orbit') {
      this.updateOrbit(dt);
    } else if (this.mode === 'walk') {
      this.updateWalk(dt);
    } else {
      this.updateTour(dt);
    }
  }

  /** 物理步进之后同步相机（步行模式相机跟随胶囊体） */
  syncCamera(): void {
    if (this.mode !== 'walk' || !this.walking) return;
    const { x, y, z } = this.walking.body.translation();
    this.playerPos.set(x, y - PLAYER_CENTER_TO_FEET, z);
    if (this.grounded) this.rememberSupportedPose();
    if (this.needsWalkRecovery() && !this.recoverWalk()) return;
    this.camera.position.copy(this.playerPos);
    this.camera.position.y += EYE_HEIGHT + this.bobOffset + this.stepEyeOffset;
    this.camera.rotation.set(this.pitch, this.yaw, 0, 'YXZ');
  }

  private supportHeight(): number | null {
    const { x, y, z } = this.playerPos;
    return this.physics?.raycastGroundY(x, z, y + SUPPORT_TOLERANCE, 2 * SUPPORT_TOLERANCE) ?? null;
  }

  private rememberSupportedPose(): void {
    const { x, y, z } = this.playerPos;
    const last = this.lastWalk;
    if (last && Math.hypot(x - last.x, y - last.y, z - last.z) < 0.16) {
      last.yaw = this.yaw;
      last.pitch = this.pitch;
      return;
    }
    const support = this.supportHeight();
    if (support === null) return;
    this.lastWalk = { x, y: support, z, yaw: this.yaw, pitch: this.pitch };
    this.lastFallProbeY = Infinity;
  }

  private needsWalkRecovery(): boolean {
    const physics = this.physics;
    if (!physics) return false;
    const { x, y, z } = this.playerPos;
    const bottom = this.data.world_bounds.min[1] - 1;
    if (y < bottom) return true;
    if (this.grounded || this.velY >= 0 || !this.lastWalk || this.lastWalk.y - y < VOID_DROP_METERS ||
        this.lastFallProbeY - y < VOID_PROBE_INTERVAL_METERS) return false;

    this.lastFallProbeY = y;
    // Do not catch ordinary jumps or a drop onto a lower floor or terrace.
    // Probe the capsule footprint in case a step or ledge only supports one side.
    const startY = y + 0.06;
    return LANDING_PROBE_OFFSETS.every(([dx, dz]) =>
      physics.raycastGroundY(x + dx, z + dz, startY, startY - bottom) === null);
  }

  private recoverWalk(): boolean {
    this.onBlur();
    const last = this.lastWalk;
    if (last) {
      this.placePlayer(last.x, last.y, last.z);
    } else {
      this.respawn(false);
      if (!this.lastWalk) this.setMode('orbit');
    }
    this.callbacks.onWalkRecovery?.(last !== null);
    return this.lastWalk !== null;
  }

  dispose(): void {
    this.freeLookEnabled = false;
    this.onWindowBlur();
    this.unbindEvents();
    this.controls.dispose();
  }

  // ---------------------------------------------------------------- 模式进入

  private setCameraNear(near: number): void {
    if (this.camera.near === near) return;
    this.camera.near = near;
    this.camera.updateProjectionMatrix();
  }

  private enterOrbit(previous: PlayerMode): void {
    this.controls.enabled = true;
    this.restoreOrbitLimits();
    this.setCameraNear(1);

    if (previous === 'walk' || previous === 'tour') {
      // 从当前视线无缝接管：把 Orbit 目标点放在视线前方
      this.camera.getWorldDirection(this.tmpDir);
      this.tmpTarget.copy(this.camera.position).addScaledVector(this.tmpDir, 60);
      const bounds = this.data.world_bounds;
      this.tmpTarget.x = clamp(this.tmpTarget.x, bounds.min[0], bounds.max[0]);
      this.tmpTarget.z = clamp(this.tmpTarget.z, bounds.min[2], bounds.max[2]);
      this.tmpTarget.y = clamp(this.tmpTarget.y, bounds.min[1], bounds.max[1] + 80);
      this.controls.target.copy(this.tmpTarget);
    }
    this.controls.update();
  }

  private restoreOrbitLimits(): void {
    this.controls.minDistance = 4;
    this.controls.maxDistance = 1300;
    this.controls.minPolarAngle = 0.05;
    this.controls.maxPolarAngle = ORBIT_MAX_POLAR_ANGLE;
  }

  private enterWalk(): void {
    this.controls.enabled = false;
    this.setCameraNear(0.3);
    const pose = this.lastWalk;
    if (pose) {
      this.placePlayer(pose.x, pose.y, pose.z);
      this.yaw = pose.yaw;
      this.pitch = pose.pitch;
    } else {
      this.respawn(false);
    }
  }

  private enterTour(): void {
    this.controls.enabled = false;
    this.setCameraNear(0.5);
    this.camera.getWorldDirection(this.tmpDir);
    this.tour = {
      phase: 'blend',
      t: 0,
      index: -1,
      fromPos: this.camera.position.clone(),
      fromTarget: this.camera.position.clone().addScaledVector(this.tmpDir, 60),
    };
  }

  // ---------------------------------------------------------------- 每帧更新

  private updateOrbit(dt: number): void {
    const tween = this.orbitTween;
    if (tween) {
      tween.t += dt;
      const k = Math.min(1, tween.t / tween.duration);
      const e = easeInOutCubic(k);
      this.camera.position.lerpVectors(tween.fromPos, tween.toPos, e);
      this.controls.target.lerpVectors(tween.fromTarget, tween.toTarget, e);
      this.camera.lookAt(this.controls.target);
      if (k >= 1) {
        this.orbitTween = null;
        this.controls.update();
      }
    } else {
      this.controls.update();
    }

    const bounds = this.data.world_bounds;
    this.controls.target.x = clamp(this.controls.target.x, bounds.min[0], bounds.max[0]);
    this.controls.target.z = clamp(this.controls.target.z, bounds.min[2], bounds.max[2]);
    this.controls.target.y = clamp(this.controls.target.y, bounds.min[1], bounds.max[1] + 120);

    // 防止相机钻入地形
    const ground = this.physics?.raycastGroundY(
      this.camera.position.x,
      this.camera.position.z,
      this.camera.position.y,
    );
    if (ground != null && this.camera.position.y < ground + 0.8) {
      this.camera.position.y = ground + 0.8;
    }
  }

  private updateWalk(dt: number): void {
    if (!this.walking) return;
    const { body, collider, controller } = this.walking;
    const wasGrounded = this.grounded;

    const forward =
      (this.isActive('KeyW', 'ArrowUp', 'forward') ? 1 : 0) -
      (this.isActive('KeyS', 'ArrowDown', 'back') ? 1 : 0) +
      this.virtualMove.y;
    const strafe =
      (this.isActive('KeyD', 'ArrowRight', 'right') ? 1 : 0) -
      (this.isActive('KeyA', 'ArrowLeft', 'left') ? 1 : 0) +
      this.virtualMove.x;
    const running =
      this.keys.has('ShiftLeft') ||
      this.keys.has('ShiftRight') ||
      this.virtualInput.run ||
      this.virtualMove.sprint;
    const speed = (running ? RUN_SPEED : WALK_SPEED) * this.walkSpeedMultiplier;

    const scale = speed / Math.max(1, Math.hypot(forward, strafe));
    const target = this.walkTargetVelocity.set(strafe * scale, forward * scale);
    const velocity = this.walkVelocity;
    const braking = target.lengthSq() < velocity.lengthSq() || target.dot(velocity) < 0;
    const acceleration = wasGrounded ? (braking ? GROUND_BRAKING : GROUND_ACCELERATION) : AIR_ACCELERATION;
    const change = velocity.distanceTo(target);
    if (change > 0) {
      velocity.lerp(target, Math.min(1, acceleration * this.walkSpeedMultiplier * dt / change));
    }
    // 速度换算到当前朝向，鼠标转头时移动方向即时对齐。
    const sin = Math.sin(this.yaw);
    const cos = Math.cos(this.yaw);
    const vx = cos * velocity.x - sin * velocity.y;
    const vz = -sin * velocity.x - cos * velocity.y;

    if (wasGrounded) {
      if (this.jumpBuffer > 0) {
        this.velY = JUMP_SPEED;
        this.grounded = false;
        this.jumpBuffer = 0;
      } else {
        this.velY = -2;
      }
    } else {
      this.velY = Math.max(this.velY - GRAVITY * dt, -40);
    }
    this.jumpBuffer = Math.max(0, this.jumpBuffer - dt);

    const desired = { x: vx * dt, y: this.velY * dt, z: vz * dt };
    const playerHandle = collider.handle;
    controller.computeColliderMovement(
      collider,
      desired,
      undefined,
      undefined,
      (collider) => collider.handle !== playerHandle,
    );

    const movement = controller.computedMovement();
    const translation = body.translation();
    const next = {
      x: translation.x + movement.x,
      y: translation.y + movement.y,
      z: translation.z + movement.z,
    };
    body.setNextKinematicTranslation(next);
    this.grounded = controller.computedGrounded();
    const movingSpeed = velocity.length();
    const moved = this.grounded && this.velY <= 0 && movingSpeed > 0.001
      ? (movement.x * vx + movement.z * vz) / movingSpeed
      : 0;
    if (!this.reducedMotion) {
      // 台阶只缓动镜头高度，角色胶囊立即跟随碰撞台阶。
      const stepping = wasGrounded && this.grounded && this.velY <= 0 && movingSpeed > MIN_STEP_SPEED;
      const rise = stepping && Math.abs(movement.y) > MIN_STEP_VERTICAL_SPEED * dt ? movement.y : 0;
      this.stepEyeOffset = clamp(
        THREE.MathUtils.damp(this.stepEyeOffset, 0, STEP_EYE_DAMPING, dt) - rise,
        -MAX_STEP_EYE_LAG,
        MAX_STEP_EYE_LIFT,
      );
      if (Math.abs(this.stepEyeOffset) < 0.0001) this.stepEyeOffset = 0;
    }
    this.updateStride(dt, moved, speed, running);
  }

  private updateStride(dt: number, moved: number, speed: number, sprint: boolean): void {
    let target = 0;
    if (dt > 0 && moved > MIN_STEP_SPEED * dt) {
      // 按移动方向统计实际位移，过滤墙面回推和横向的解穿透位移。
      const pace = Math.min(1, moved / (speed * dt));
      this.stepPhase += (sprint ? RUN_STEP_RATE : WALK_STEP_RATE) * this.walkSpeedMultiplier * pace * dt;
      if (this.stepPhase >= 1) {
        this.stepPhase -= 1;
        this.callbacks.onFootstep?.(sprint);
      }
      if (!this.reducedMotion) {
        const amplitude = (sprint ? 0.022 : 0.016) * pace;
        target = -Math.cos(this.stepPhase * Math.PI * 2) * amplitude;
      }
    } else {
      this.stepPhase = 0;
    }

    this.bobOffset = THREE.MathUtils.damp(this.bobOffset, target, 18, dt);
    if (target === 0 && Math.abs(this.bobOffset) < 0.0001) this.bobOffset = 0;
  }

  private updateTour(dt: number): void {
    if (this.keyframes.length < 2) return;
    const tour = this.tour;
    tour.t += dt;

    if (tour.phase === 'blend') {
      const k = Math.min(1, tour.t / TOUR_BLEND_SECONDS);
      const e = easeInOutCubic(k);
      const first = this.keyframes[0];
      this.camera.position.lerpVectors(tour.fromPos, new THREE.Vector3(...first.position), e);
      this.tmpTarget.lerpVectors(tour.fromTarget, new THREE.Vector3(...first.target), e);
      this.camera.lookAt(this.tmpTarget);
      if (k >= 1) {
        tour.phase = 'run';
        tour.t = 0;
        tour.index = -1;
      }
      return;
    }

    if (tour.phase === 'hold') {
      if (tour.t >= TOUR_HOLD_SECONDS) {
        this.camera.getWorldDirection(this.tmpDir);
        tour.phase = 'blend';
        tour.t = 0;
        tour.index = -1;
        tour.fromPos.copy(this.camera.position);
        tour.fromTarget.copy(this.camera.position).addScaledVector(this.tmpDir, 60);
      }
      return;
    }

    const count = this.keyframes.length;
    const time = Math.min(tour.t, this.tourDuration);
    let index = 0;
    while (index < count - 2 && time >= this.keyframes[index + 1].time) {
      index += 1;
    }
    const start = this.keyframes[index].time;
    const end = this.keyframes[index + 1].time;
    const weight = end > start ? (time - start) / (end - start) : 1;
    const u = clamp((index + weight) / (count - 1), 0, 1);

    this.positionCurve.getPoint(u, this.camera.position);
    this.targetCurve.getPoint(u, this.tmpTarget);
    this.camera.lookAt(this.tmpTarget);

    if (tour.index !== index) {
      tour.index = index;
      this.callbacks.onTourStep?.(index, this.keyframes[index].name);
    }

    if (tour.t >= this.tourDuration) {
      tour.phase = 'hold';
      tour.t = 0;
    }
  }

  // ---------------------------------------------------------------- 传送 / 出生

  private placePlayer(x: number, feetY: number, z: number): void {
    if (!this.walking) return;
    const centerY = feetY + PLAYER_CENTER_TO_FEET + 0.03;
    const translation = { x, y: centerY, z };
    this.walking.body.setTranslation(translation, true);
    this.walking.body.setNextKinematicTranslation(translation);
    this.walkVelocity.set(0, 0);
    this.jumpBuffer = 0;
    this.velY = 0;
    this.grounded = false;
    this.lastFallProbeY = Infinity;
    this.stepPhase = 0;
    this.bobOffset = 0;
    this.stepEyeOffset = 0;
    this.playerPos.set(x, feetY, z);
  }

  private respawn(notify: boolean): void {
    const spawn = this.data.spawn_point;
    const ground = this.physics?.findSafeGround(
      spawn.position[0],
      spawn.position[2],
      spawn.position[1] + 2,
    );
    const feetY = ground ? ground.y : spawn.position[1] - spawn.height_above_ground_m;
    const x = ground ? ground.x : spawn.position[0];
    const z = ground ? ground.z : spawn.position[2];
    this.placePlayer(x, feetY, z);
    this.yaw = Math.atan2(-spawn.forward[0], -spawn.forward[2]);
    this.pitch = Math.asin(clamp(spawn.forward[1], -1, 1));
    this.lastWalk = ground ? { x, y: feetY, z, yaw: this.yaw, pitch: this.pitch } : null;
    if (notify) {
      this.syncCamera();
    }
  }

  private interruptTour(): void {
    if (this.mode !== 'tour') return;
    const physics = this.physics;
    if (!physics) {
      this.setMode('orbit');
      return;
    }

    const camera = this.camera.position;
    const ground = physics.raycastGroundY(camera.x, camera.z, camera.y);
    const heightAboveGround = ground === null ? Number.POSITIVE_INFINITY : camera.y - ground;

    this.camera.getWorldDirection(this.tmpDir);
    const yaw = Math.atan2(-this.tmpDir.x, -this.tmpDir.z);
    const pitch = Math.asin(clamp(this.tmpDir.y, -1, 1));

    if (ground !== null && heightAboveGround < 3.2) {
      // 贴近地面：直接接管为步行
      this.setMode('walk');
      const safe = physics.findSafeGround(camera.x, camera.z, camera.y + 0.5);
      if (safe) {
        this.placePlayer(safe.x, safe.y, safe.z);
        this.yaw = yaw;
        this.pitch = pitch;
        this.lastWalk = { x: safe.x, y: safe.y, z: safe.z, yaw, pitch };
        this.syncCamera();
      }
      return;
    }

    this.setMode('orbit');
  }

  // ---------------------------------------------------------------- 输入事件

  private isActive(codeA: string, codeB: string, virtualAction: VirtualAction): boolean {
    return this.keys.has(codeA) || this.keys.has(codeB) || this.virtualInput[virtualAction];
  }

  private readonly onKeyDown = (event: KeyboardEvent): void => {
    if (event.code === 'Escape' && this.pointerLocked) {
      event.preventDefault();
      this.releasePointerLock();
      return;
    }
    if (this.inputSuspended || document.hidden || event.isComposing || event.defaultPrevented ||
        event.ctrlKey || event.altKey || event.metaKey) return;
    if (event.repeat && !this.keys.has(event.code)) return;
    const target = event.target;
    if (target instanceof HTMLElement &&
        (target.isContentEditable || target.closest('input, textarea, select, [role="textbox"]'))) return;

    if (MOVEMENT_CODES.has(event.code)) {
      if (this.mode === 'tour') {
        this.interruptTour();
      }
      if (this.mode === 'walk') {
        event.preventDefault();
        if (event.code === 'Space' && !this.keys.has('Space')) this.triggerJump();
      }
    }
    this.keys.add(event.code);
  };

  private readonly onKeyUp = (event: KeyboardEvent): void => {
    if (event.code === 'MetaLeft' || event.code === 'MetaRight') this.keys.clear();
    this.keys.delete(event.code);
  };

  private readonly onBlur = (): void => {
    this.keys.clear();
    const pointerId = this.lookPointerId;
    if (pointerId !== null) this.releaseLookPointer(pointerId);
    for (const action of Object.keys(this.virtualInput) as VirtualAction[]) {
      this.virtualInput[action] = false;
    }
    this.jumpBuffer = 0;
    this.walkVelocity.set(0, 0);
    this.setVirtualMove(0, 0, false);
  };

  private readonly onVisibilityChange = (): void => {
    if (document.hidden) this.onWindowBlur();
  };

  private readonly onWindowBlur = (): void => {
    this.onBlur();
    this.releasePointerLock();
  };

  private readonly onPointerDown = (event: PointerEvent): void => {
    if (this.inputSuspended || document.hidden) return;
    if (this.mode === 'tour') {
      this.interruptTour();
      return;
    }
    if (this.mode === 'orbit') {
      this.orbitTween = null;
      return;
    }
    if (this.mode !== 'walk') return;
    if (event.pointerType === 'mouse' && this.pointerLocked) return;
    if (this.lookPointerId !== null) return;

    // 触屏只接管右半屏滑动环顾：与左下角摇杆按 pointerId (touch.identifier) 完全隔离
    if (event.pointerType === 'touch' && event.clientX < window.innerWidth * 0.5) return;

    this.dragging = true;
    this.lookPointerId = event.pointerId;
    this.lookTravel = 0;
    this.lastPointerX = event.clientX;
    this.lastPointerY = event.clientY;
    try {
      this.domElement.setPointerCapture(event.pointerId);
    } catch {
      // 某些环境下指针捕获可能失败，忽略即可
    }
    if (event.pointerType === 'mouse' && event.button === 0 && this.canUseFreeLook()) {
      this.requestFreeLook();
    }
  };

  private readonly onPointerMove = (event: PointerEvent): void => {
    if (!this.dragging || this.mode !== 'walk' || (event.pointerType === 'mouse' && this.pointerLocked)) return;
    if (event.pointerId !== this.lookPointerId) return;
    const dx = event.clientX - this.lastPointerX;
    const dy = event.clientY - this.lastPointerY;
    this.lastPointerX = event.clientX;
    this.lastPointerY = event.clientY;
    this.lookTravel += Math.hypot(dx, dy);
    if (this.lookTravel < LOOK_DRAG_DISTANCE) return;

    // 第一人称 FPS / 手游视角手感：向右滑 → 向右转，向上滑 → 向上看
    const sensitivity = event.pointerType === 'touch' ? TOUCH_LOOK_SENSITIVITY : LOOK_SENSITIVITY;
    this.yaw -= dx * sensitivity;
    this.pitch = clamp(this.pitch - dy * sensitivity, -1.45, 1.45);
  };

  private readonly onPointerUp = (event: PointerEvent): void => {
    if (event.pointerId !== this.lookPointerId) return;
    this.releaseLookPointer(event.pointerId);
  };

  private readonly onPointerLockChange = (): void => {
    this.pointerLockPending = false;
    const wasLocked = this.pointerLocked;
    this.pointerLocked = document.pointerLockElement === this.domElement;
    if (this.pointerLocked) {
      if (!this.canUseFreeLook() || this.inputSuspended || document.hidden) {
        this.releasePointerLock();
      }
      if (this.lookPointerId !== null) this.releaseLookPointer(this.lookPointerId);
    } else if (wasLocked) {
      this.onBlur();
    }
  };

  private readonly onPointerLockError = (): void => {
    this.pointerLockPending = false;
  };

  private readonly onLockedMouseMove = (event: MouseEvent): void => {
    if (!this.pointerLocked || document.pointerLockElement !== this.domElement ||
        this.inputSuspended || document.hidden || !this.canUseFreeLook()) return;
    this.yaw -= event.movementX * LOOK_SENSITIVITY;
    this.pitch = clamp(this.pitch - event.movementY * LOOK_SENSITIVITY, -1.45, 1.45);
  };

  private requestFreeLook(): void {
    if (this.pointerLockPending || document.pointerLockElement) return;
    this.pointerLockPending = true;
    try {
      // Newer browsers return a promise. Older ones report the result by event only.
      Promise.resolve(this.domElement.requestPointerLock()).then(() => {
        if (!this.canUseFreeLook() || this.inputSuspended || document.hidden) this.releasePointerLock();
      }, this.onPointerLockError);
    } catch {
      this.onPointerLockError();
    }
  }

  private releasePointerLock(): void {
    if (document.pointerLockElement === this.domElement) document.exitPointerLock?.();
  }

  private releaseLookPointer(pointerId: number): void {
    this.dragging = false;
    this.lookPointerId = null;
    this.lookTravel = 0;
    try {
      if (this.domElement.hasPointerCapture(pointerId)) {
        this.domElement.releasePointerCapture(pointerId);
      }
    } catch {
      // ignore
    }
  };

  private readonly onWheel = (): void => {
    if (this.inputSuspended || document.hidden) return;
    if (this.mode === 'tour') {
      this.interruptTour();
      return;
    }
    if (this.mode === 'orbit') {
      this.orbitTween = null;
    }
  };

  private bindEvents(): void {
    window.addEventListener('keydown', this.onKeyDown);
    window.addEventListener('keyup', this.onKeyUp);
    window.addEventListener('blur', this.onWindowBlur);
    document.addEventListener('visibilitychange', this.onVisibilityChange);
    document.addEventListener('pointerlockchange', this.onPointerLockChange);
    document.addEventListener('pointerlockerror', this.onPointerLockError);
    document.addEventListener('mousemove', this.onLockedMouseMove);
    this.domElement.addEventListener('pointerdown', this.onPointerDown);
    this.domElement.addEventListener('pointermove', this.onPointerMove);
    this.domElement.addEventListener('pointerup', this.onPointerUp);
    this.domElement.addEventListener('pointercancel', this.onPointerUp);
    this.domElement.addEventListener('lostpointercapture', this.onPointerUp);
    this.domElement.addEventListener('wheel', this.onWheel, { passive: true });
  }

  private unbindEvents(): void {
    window.removeEventListener('keydown', this.onKeyDown);
    window.removeEventListener('keyup', this.onKeyUp);
    window.removeEventListener('blur', this.onWindowBlur);
    document.removeEventListener('visibilitychange', this.onVisibilityChange);
    document.removeEventListener('pointerlockchange', this.onPointerLockChange);
    document.removeEventListener('pointerlockerror', this.onPointerLockError);
    document.removeEventListener('mousemove', this.onLockedMouseMove);
    this.domElement.removeEventListener('pointerdown', this.onPointerDown);
    this.domElement.removeEventListener('pointermove', this.onPointerMove);
    this.domElement.removeEventListener('pointerup', this.onPointerUp);
    this.domElement.removeEventListener('pointercancel', this.onPointerUp);
    this.domElement.removeEventListener('lostpointercapture', this.onPointerUp);
    this.domElement.removeEventListener('wheel', this.onWheel);
  }
}
