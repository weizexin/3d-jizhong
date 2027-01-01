import * as THREE from 'three';
import { DRACOLoader } from 'three/examples/jsm/loaders/DRACOLoader.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/examples/jsm/libs/meshopt_decoder.module.js';
import type {
  CameraViewpoint,
  Landmark,
  LandmarksData,
  PaletteData,
  PlayerMode,
  Pose2D,
  ProjectedLandmark,
  QualityPreset,
  TimeOfDayKey,
  Vec3Tuple,
  WalkStatus,
  ZoneId,
  ZoneStatus,
} from '../types';
import { detectMobile } from '../hooks/useIsMobile';
import { AmbientAudio } from './AmbientAudio';
import { AtmosphereParticles } from './AtmosphereParticles';
import { LandmarkBeacon } from './LandmarkBeacon';
import { NightAccents } from './NightAccents';
import { CampusPaletteMaterial, isPaletteMesh } from './PaletteMaterial';
import type { PhysicsWorld } from './PhysicsWorld';
import { PlayerController, type VirtualAction } from './PlayerController';
import { SkyDome } from './SkyDome';
import { WaterSurface } from './WaterSurface';
import { CAMPUS_ASSET_REVISION, resolveAssetUrl } from './assetUrl';
import { mergeStaticMeshes } from './mergeUtils';
import {
  DEFAULT_TIME_OF_DAY,
  TIME_OF_DAY_PRESETS,
  copyEnvState,
  createEnvState,
  lerpEnvState,
  presetToState,
  type EnvState,
} from './timeOfDay';

export interface WorldEngineCallbacks {
  onProgress?: (progress: number, label: string, loadedBytes?: number, totalBytes?: number) => void;
  onReady?: () => void;
  onError?: (message: string) => void;
  onContextLost?: (lost: boolean) => void;
  onLandmarkSelect?: (landmark: Landmark) => void;
  onZoneStatus?: (zone: ZoneId, status: ZoneStatus) => void;
  onFps?: (fps: number) => void;
  onModeChange?: (mode: PlayerMode) => void;
  onTourStep?: (index: number, name: string) => void;
  onWalkStatus?: (status: WalkStatus) => void;
  onWalkRecovery?: (local: boolean) => void;
}

export const ZONE_ASSETS: Record<ZoneId, string> = {
  zone_01_heritage_core: resolveAssetUrl(`assets/zones/zone_01_heritage_core.glb?rev=${CAMPUS_ASSET_REVISION}`),
  zone_02_campus_modern: resolveAssetUrl(`assets/zones/zone_02_campus_modern.glb?rev=${CAMPUS_ASSET_REVISION}`),
  zone_03_foliage: resolveAssetUrl(`assets/zones/zone_03_foliage.glb?rev=${CAMPUS_ASSET_REVISION}`),
};

const COLLIDER_ASSET = resolveAssetUrl(`assets/colliders/campus_collider.glb?rev=${CAMPUS_ASSET_REVISION}`);
const ACADEMIES_ASSET = resolveAssetUrl(`assets/zones/academies_v50.glb?rev=${CAMPUS_ASSET_REVISION}`);
const ACADEMIES_COLLIDER_ASSET = resolveAssetUrl(`assets/colliders/academies_v50_collider.glb?rev=${CAMPUS_ASSET_REVISION}`);
const LANDMARKS_ASSET = resolveAssetUrl(`assets/landmarks.json?rev=${CAMPUS_ASSET_REVISION}`);
const TILE_MANIFEST_ASSET = resolveAssetUrl('assets/assets-manifest.json');
const DRACO_PATH = resolveAssetUrl('draco/');
const BACKGROUND_ZONES = ['zone_02_campus_modern', 'zone_03_foliage'] as const;
type BackgroundZone = typeof BACKGROUND_ZONES[number];
type ZoneTransfer = Promise<PromiseSettledResult<ArrayBuffer>[]>;
type DownloadProgress = (received: number, total: number) => void;
const LAKE_SURFACES = [
  [/逸仙湖水面/, 'yixian_lake'],
  [/心境湖水面/, 'xinjing_lake'],
] as const;
const LABEL_HEIGHT = 7;
const LABEL_MOVE_THRESHOLD_SQUARED = 0.03 ** 2;
const LABEL_ROTATION_THRESHOLD = Math.cos(THREE.MathUtils.degToRad(0.05) / 2);
const TAP_DISTANCE = 6;
const TAP_DURATION = 350;
const LANDMARK_PICK_RADIUS_SQUARED = 38 ** 2;
const ENV_TRANSITION_SECONDS = 2.4;
const TILE_REDRAW_INTERVAL_MS = 350;
const PIXEL_RATIO_CAPS: Record<QualityPreset, number> = { smooth: 1, balanced: 1.5, ultra: 2 };

interface EmissiveEntry {
  material: THREE.MeshStandardMaterial;
  baseIntensity: number;
  hadEmissive: boolean;
  kind: 'lamp' | 'glass' | 'tail' | 'other';
}

interface CampusTile {
  id: string;
  zone: ZoneId;
  url: string;
  priority: number;
  bounds?: { min: Vec3Tuple; max: Vec3Tuple };
  completeInShell?: boolean;
}

interface CampusTileManifest {
  version: number;
  compression?: 'gzip';
  palette: { url: string };
  macroShell: { url: string };
  startup?: {
    landmarks?: { url: string };
    colliders?: {
      campus?: { url: string };
      academies?: { url: string };
    };
  };
  tiles: CampusTile[];
}

function easeInOutCubic(t: number): number {
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
}

function replaceLegacyAcademies(base: THREE.Object3D, academies: THREE.Object3D): void {
  // These features share the revised academy sites and their lakefront alignment.
  const previousSites = /^O6 · (?:初中学堂|高一学堂|高二学堂（新综合楼）|新综合楼 · (?:西翼\d+|入口转盘)|兰溪湖|兰溪石岸|状元桥|状元桥北岸广场|桥头圆形树坛广场|滨水大道与桥头广场)(?:$| · )/;
  const replaced: THREE.Object3D[] = [];
  base.traverse((object) => {
    if (previousSites.test(object.userData.source_object ?? '')) replaced.push(object);
  });
  for (const object of replaced) object.removeFromParent();
  base.add(academies);
}

/**
 * 3D 世界引擎：渲染、分区流式加载、时空光影、玩家控制与物理步进的总装。
 * 渲染（Three.js）与物理（Rapier）通过 PhysicsWorld 解耦：物理只消费碰撞包 GLB。
 */
export class WorldEngine {
  private readonly container: HTMLElement;
  private readonly callbacks: WorldEngineCallbacks;
  /** 移动端（粗指针 / 触屏 / 窄屏 / 手机横屏）降低像素比与阴影分辨率 */
  readonly isMobile: boolean;

  private renderer!: THREE.WebGLRenderer;
  private readonly scene = new THREE.Scene();
  private camera!: THREE.PerspectiveCamera;
  private sky!: SkyDome;
  private sun!: THREE.DirectionalLight;
  private hemi!: THREE.HemisphereLight;
  private fog!: THREE.FogExp2;
  private particles: AtmosphereParticles | null = null;
  private nightAccents: NightAccents | null = null;
  private ambientAudio: AmbientAudio | null = null;
  private landmarkBeacon: LandmarkBeacon | null = null;

  private gltfLoader!: GLTFLoader;
  private dracoLoader!: DRACOLoader;
  private readonly assetRequests = new AbortController();

  private physics: PhysicsWorld | null = null;
  private physicsAssets: NonNullable<CampusTileManifest['startup']>['colliders'];
  private deferredPhysics = false;
  private physicsTask: Promise<void> | null = null;
  private walkRequest: ((player: PlayerController) => void) | null = null;
  private physicsWarmupTimer: number | null = null;
  private player: PlayerController | null = null;
  private walkSpeedMultiplier = 1;
  private data: LandmarksData | null = null;

  private readonly envCurrent = createEnvState();
  private readonly envFrom = createEnvState();
  private readonly envTo = createEnvState();
  private readonly water = new WaterSurface(this.envCurrent);
  private envT = 1;
  private timeOfDay: TimeOfDayKey = DEFAULT_TIME_OF_DAY;

  private readonly emissiveEntries: EmissiveEntry[] = [];
  private readonly projected: ProjectedLandmark[] = [];
  private readonly lastLabelPosition = new THREE.Vector3();
  private readonly lastLabelRotation = new THREE.Quaternion();
  private readonly lastLabelProjection = new THREE.Matrix4();
  private labelViewport: DOMRectReadOnly | null = null;
  private labelProjectionDirty = true;
  private readonly tmpVector = new THREE.Vector3();
  private readonly detailAnchor = new THREE.Vector3();
  private readonly raycaster = new THREE.Raycaster();
  private readonly pointerNdc = new THREE.Vector2();
  private readonly pickableMeshes = new Set<THREE.Mesh>();
  private readonly shellTiles = new Map<string, THREE.Object3D>();
  private readonly pendingTiles: { tile: CampusTile; group: THREE.Object3D; done: () => void }[] = [];
  private palette: CampusPaletteMaterial | null = null;
  private firstFrame = true;
  private fullDetailFrame = false;
  private tileFramePending = false;
  private lastTileFrame = 0;
  private readonly meshZones = new WeakMap<THREE.Object3D, ZoneId>();
  private tapStart: { id: number; x: number; y: number; time: number } | null = null;

  private rafId = 0;
  private contextLost = false;
  private uiInputBlocked = false;
  private lastTime = 0;
  private elapsed = 0;
  private disposed = false;
  private ready = false;
  private streaming = true;
  private needsDraw = true;
  private readonly lastDrawPosition = new THREE.Vector3(Infinity, Infinity, Infinity);
  private readonly lastDrawRotation = new THREE.Quaternion();

  private fpsFrames = 0;
  private fpsTime = 0;
  private lowFpsStreak = 0;
  private highFpsStreak = 0;
  private pixelRatio = 1;
  private maxPixelRatio = 1;
  private qualityPreset: QualityPreset;

  private shadowDirty = true;
  private shadowForce = true;
  private shadowCooldown = 0;

  private resizeObserver: ResizeObserver | null = null;

  constructor(container: HTMLElement, callbacks: WorldEngineCallbacks = {}) {
    this.container = container;
    this.callbacks = callbacks;
    this.isMobile = detectMobile();
    this.qualityPreset = this.isMobile ? 'balanced' : 'ultra';
  }

  // ---------------------------------------------------------------- 初始化

  async init(): Promise<void> {
    try {
      this.setupRenderer();
      this.setupScene();
      this.setupLights();
      this.setupAtmosphere();
      this.setupLoaders();

      presetToState(TIME_OF_DAY_PRESETS[this.timeOfDay], this.envCurrent);
      copyEnvState(this.envCurrent, this.envFrom);
      copyEnvState(this.envCurrent, this.envTo);
      this.applyEnvironment();
      this.particles?.update(0, this.timeOfDay, this.getAccentTarget());

      this.callbacks.onProgress?.(0.02, '正在读取校园地标清单…');

      const manifest = await this.loadTileManifest();
      this.ensureActive();
      if (manifest && await this.initTiles(manifest)) return;
      await this.initLegacy();
    } catch (error) {
      if (this.disposed) return;
      this.assetRequests.abort();
      const message = error instanceof Error ? error.message : String(error);
      this.callbacks.onError?.(message);
      throw error;
    }
  }

  private async initLegacy(): Promise<void> {
    const core = ZONE_ASSETS.zone_01_heritage_core;
    const downloads = new Map<string, { received: number; total: number }>();
    const track = (url: string): DownloadProgress => (received, total) => {
      downloads.set(url, { received, total });
      const entries = [...downloads.values()];
      const loadedBytes = entries.reduce((sum, entry) => sum + entry.received, 0);
      const totalBytes = entries.reduce((sum, entry) => sum + entry.total, 0);
      const progress = totalBytes ? loadedBytes / totalBytes * 0.82 : 0.02;
      this.callbacks.onProgress?.(Math.min(0.84, Math.max(0.02, progress)),
        '正在下载中轴区与碰撞模型…', loadedBytes, entries.length === 3 ? totalBytes : 0);
    };

    // 先并行启动三份首屏模型。首屏下载后，外围模型传输和首屏解码可以重叠。
    const coreTransfer = this.downloadModel(core, track(core));
    const baseTransfer = this.downloadModel(COLLIDER_ASSET, track(COLLIDER_ASSET));
    const academyCollisionTransfer = this.downloadModel(ACADEMIES_COLLIDER_ASSET, track(ACADEMIES_COLLIDER_ASSET));
    const startupTransfers = Promise.all([coreTransfer, baseTransfer, academyCollisionTransfer]);
    const backgroundTransfers = startupTransfers.then(() => this.startBackgroundTransfers(), () => null);
    const [data, physics, [coreBytes, baseBytes, academyCollisionBytes]] = await Promise.all([
      this.withRetry('读取地标清单', () => this.loadLandmarks()),
      this.createPhysics(),
      startupTransfers,
    ]);
    this.ensureActive();
    this.callbacks.onProgress?.(0.85, '正在解码中轴区与碰撞模型…');
    // 一个移动端 Draco worker 先处理核心，把大型可视网格的解析峰值限制在一个分区内。
    const zone01Task = this.decodeModel(core, coreBytes);
    const decodeColliders = () => this.decodeColliders(baseBytes, academyCollisionBytes);
    const [zone01Root, colliderRoot] = this.isMobile
      ? await zone01Task.then(async (root) => [root, await decodeColliders()] as const)
      : await Promise.all([zone01Task, decodeColliders()]);

    this.ensureActive();

    this.callbacks.onProgress?.(0.9, '正在构建物理碰撞体…');
    physics.addStaticTrimeshes(colliderRoot);

    this.callbacks.onProgress?.(0.93, '正在合并首屏网格…');
    const merged = await mergeStaticMeshes(zone01Root, {
      onProgress: (done, total) => {
        this.callbacks.onProgress?.(
          0.93 + 0.06 * (done / Math.max(1, total)),
          '正在合并首屏网格…',
        );
      },
    });
    this.ensureActive();
    this.adoptZone(merged.group, 'zone_01_heritage_core');

    this.callbacks.onZoneStatus?.('zone_01_heritage_core', 'ready');
    this.startCampus(data, physics, '核心中轴区已就绪');

    const transfers = await backgroundTransfers;
    if (transfers && !this.disposed) {
      void this.loadBackgroundZones(transfers).finally(() => {
        this.streaming = false;
        this.needsDraw = true;
      });
    }
  }

  private async createPhysics(): Promise<PhysicsWorld> {
    const world = await this.withRetry('初始化物理引擎', async () => {
      const { PhysicsWorld } = await import('./PhysicsWorld');
      return PhysicsWorld.create();
    });
    if (this.assetRequests.signal.aborted) {
      world.dispose();
      throw new Error('物理初始化已取消');
    }
    this.physics = world;
    return world;
  }

  private async decodeColliders(baseBytes: ArrayBuffer, academyBytes: ArrayBuffer): Promise<THREE.Object3D> {
    const base = await this.decodeModel(COLLIDER_ASSET, baseBytes);
    try {
      const academy = await this.decodeModel(ACADEMIES_COLLIDER_ASSET, academyBytes);
      replaceLegacyAcademies(base, academy);
      return base;
    } catch (error) {
      this.disposeMeshes(base);
      throw error;
    }
  }

  private startCampus(data: LandmarksData, physics: PhysicsWorld | null, label: string): void {
    this.data = data;
    this.nightAccents?.applyCampusScale(data.horizontal_scale ?? 1, data.landmarks);
    for (const { id } of data.landmarks) {
      this.projected.push({ id, x: 0, y: 0, distance: 0, visible: false });
    }
    this.player = new PlayerController(this.camera, this.renderer.domElement, physics, data, {
      onModeChange: (mode) => this.callbacks.onModeChange?.(mode),
      onTourStep: (index, name) => this.callbacks.onTourStep?.(index, name),
      onFootstep: (sprint) => this.ambientAudio?.playFootstep(sprint),
      onWalkRecovery: (local) => this.callbacks.onWalkRecovery?.(local),
    });
    this.player.setWalkSpeedMultiplier(this.walkSpeedMultiplier);
    this.applyInitialOrbitView();
    this.callbacks.onProgress?.(1, label);
    this.ready = true;
    this.startLoop();
    this.callbacks.onReady?.();
  }

  private async loadTileManifest(): Promise<CampusTileManifest | null> {
    try {
      const response = await fetch(TILE_MANIFEST_ASSET, {
        cache: 'no-cache',
        signal: this.assetRequests.signal,
      });
      if (!response.ok) return null;
      const manifest = await response.json() as Partial<CampusTileManifest>;
      if (manifest?.version !== 1 || !manifest.palette?.url || !manifest.macroShell?.url ||
          (manifest.compression !== undefined && (
            manifest.compression !== 'gzip' || typeof DecompressionStream !== 'function'
          )) ||
          !Array.isArray(manifest.tiles) || !manifest.tiles.length ||
          manifest.tiles.some((tile) => !tile.id || !tile.url ||
            !Object.prototype.hasOwnProperty.call(ZONE_ASSETS, tile.zone) ||
            !Number.isFinite(tile.priority)) ||
          new Set(manifest.tiles.map((tile) => tile.id)).size !== manifest.tiles.length) return null;
      return manifest as CampusTileManifest;
    } catch {
      this.ensureActive();
      return null;
    }
  }

  private async initTiles(manifest: CampusTileManifest): Promise<boolean> {
    const macroUrl = resolveAssetUrl(`assets/${manifest.macroShell.url}`);
    const paletteUrl = resolveAssetUrl(`assets/${manifest.palette.url}`);
    const startup = import.meta.env.PROD ? manifest.startup : undefined;
    this.callbacks.onProgress?.(0.05, '正在下载全校全景…');
    const visual = Promise.all([
      this.downloadModel(paletteUrl).then((bytes) => JSON.parse(new TextDecoder().decode(bytes)) as PaletteData),
      this.downloadModel(macroUrl, (received, total) => {
        this.callbacks.onProgress?.(0.05 + 0.8 * received / total, '正在下载全校全景…', received, total);
      }).then((bytes) => this.decodeModel(macroUrl, bytes)),
    ]).catch((error: unknown) => {
      this.ensureActive();
      console.warn('[WorldEngine] 全景加载失败，切换到原始分区模型', error);
      return null;
    });
    const [assets, data] = await Promise.all([
      visual,
      this.withRetry('读取地标清单', () => this.loadLandmarks(startup?.landmarks?.url)),
    ]);
    this.ensureActive();
    if (!assets) return false;
    const [palette, campus] = assets;
    this.palette = new CampusPaletteMaterial(palette);
    const zones = new Map(manifest.tiles.map(({ id, zone }) => [id, zone]));
    this.adoptZone(campus, undefined, { tiled: true, shellZones: zones });
    this.physicsAssets = startup?.colliders;
    this.deferredPhysics = true;
    this.startCampus(data, null, '校园全景已就绪');
    void this.streamTiles(manifest.tiles);
    return true;
  }

  private beginWalkPreparation(): void {
    if (this.physicsTask || this.physics || this.disposed) return;
    if (this.physicsWarmupTimer !== null) {
      window.clearTimeout(this.physicsWarmupTimer);
      this.physicsWarmupTimer = null;
    }
    this.physicsTask = this.prepareWalkPhysics()
      .then(() => {
        const request = this.walkRequest;
        this.walkRequest = null;
        if (request && this.player && !this.disposed) {
          this.callbacks.onWalkStatus?.(null);
          request(this.player);
        }
      })
      .catch((error: unknown) => {
        if (this.disposed) return;
        const hadRequest = this.walkRequest !== null;
        this.walkRequest = null;
        console.warn('[WorldEngine] 步行碰撞加载失败', error);
        if (hadRequest) this.callbacks.onWalkStatus?.('error');
      })
      .finally(() => {
        this.physicsTask = null;
      });
  }

  private async prepareWalkPhysics(): Promise<void> {
    const [base, academies] = await Promise.all([
      this.downloadStartupCollider(COLLIDER_ASSET, this.physicsAssets?.campus?.url),
      this.downloadStartupCollider(ACADEMIES_COLLIDER_ASSET, this.physicsAssets?.academies?.url),
    ]);
    const root = await this.decodeColliders(base, academies);
    try {
      const physics = await this.createPhysics();
      try {
        physics.addStaticTrimeshes(root);
        this.player?.attachPhysics(physics);
      } catch (error) {
        physics.dispose();
        this.physics = null;
        throw error;
      }
    } finally {
      this.disposeMeshes(root);
    }
  }

  private runWalkAction(action: (player: PlayerController) => void): void {
    if (!this.player || this.disposed) return;
    if (this.physics) {
      this.callbacks.onWalkStatus?.(null);
      action(this.player);
      return;
    }
    this.walkRequest = action;
    this.callbacks.onWalkStatus?.('loading');
    this.beginWalkPreparation();
  }

  private cancelWalkAction(): void {
    this.walkRequest = null;
    this.callbacks.onWalkStatus?.(null);
  }

  private async streamTiles(tiles: CampusTile[]): Promise<void> {
    const pending = tiles.filter((tile) => !tile.completeInShell).sort((a, b) => a.priority - b.priority);
    const zones = new Map<ZoneId, { remaining: number; failed: boolean }>();
    for (const { zone } of pending) {
      const state = zones.get(zone) ?? { remaining: 0, failed: false };
      state.remaining += 1;
      zones.set(zone, state);
    }
    for (const zone of Object.keys(ZONE_ASSETS) as ZoneId[]) {
      this.callbacks.onZoneStatus?.(zone, zones.has(zone) ? 'loading' : 'ready');
    }

    const work = async () => {
      while (!this.disposed && pending.length > 0) {
        const anchor = this.player?.getDetailAnchor(this.detailAnchor);
        let next = 0;
        let bestScore = Infinity;
        if (anchor) {
          for (const [index, tile] of pending.entries()) {
            const bounds = tile.bounds;
            if (!bounds) continue;
            const dx = Math.max(bounds.min[0] - anchor.x, anchor.x - bounds.max[0], 0);
            const dz = Math.max(bounds.min[2] - anchor.z, anchor.z - bounds.max[2], 0);
            const score = Math.hypot(dx, dz) + (tile.zone === 'zone_03_foliage' ? 75 : 0);
            if (score >= bestScore) continue;
            bestScore = score;
            next = index;
          }
        }
        const [tile] = pending.splice(next, 1);
        const state = zones.get(tile.zone)!;
        try {
          const url = resolveAssetUrl(`assets/${tile.url}`);
          const group = await this.decodeModel(url, await this.downloadModel(url));
          await new Promise<void>((done) => this.pendingTiles.push({ tile, group, done }));
        } catch (error) {
          if (this.disposed) return;
          state.failed = true;
          console.warn(`[WorldEngine] 分块 ${tile.id} 加载失败，保留全景网格`, error);
        }
        if (this.disposed) return;
        state.remaining -= 1;
        if (state.remaining === 0) {
          this.callbacks.onZoneStatus?.(tile.zone, state.failed ? 'error' : 'ready');
        }
      }
    };
    await Promise.all(Array.from({ length: this.isMobile ? 2 : 4 }, work));
    if (this.disposed) return;
    this.streaming = false;
    this.fullDetailFrame = ![...zones.values()].some((state) => state.failed);
    this.requestShadowUpdate(true);
  }

  private mountTiles(): void {
    if (this.pendingTiles.length === 0) return;
    const deadline = performance.now() + (this.isMobile ? 3 : 5);
    while (this.pendingTiles.length > 0) {
      const { tile, group, done } = this.pendingTiles.shift()!;
      this.adoptZone(group, tile.zone, { tiled: true });
      const shell = this.shellTiles.get(tile.id);
      if (shell) {
        shell.traverse((object) => {
          const mesh = object as THREE.Mesh;
          if (!mesh.isMesh) return;
          this.pickableMeshes.delete(mesh);
          mesh.geometry.dispose();
        });
        shell.removeFromParent();
        this.shellTiles.delete(tile.id);
      }
      done();
      if (performance.now() >= deadline) break;
    }
    this.tileFramePending = true;
  }

  private setupRenderer(): void {
    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      // 拍照截图需要保留绘图缓冲
      preserveDrawingBuffer: true,
      powerPreference: 'high-performance',
    });
    this.maxPixelRatio = this.getMaxPixelRatio();
    this.pixelRatio = this.maxPixelRatio;
    this.renderer.setPixelRatio(this.pixelRatio);
    this.renderer.setSize(this.container.clientWidth || 1280, this.container.clientHeight || 720, false);
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    // 场景是静态的：阴影贴图只在光照变化 / 新分区合入时重绘
    this.renderer.shadowMap.autoUpdate = false;

    const canvas = this.renderer.domElement;
    canvas.style.width = '100%';
    canvas.style.height = '100%';
    canvas.style.display = 'block';
    this.container.appendChild(canvas);
    canvas.addEventListener('pointerdown', this.handleTapStart, { passive: true });
    canvas.addEventListener('pointermove', this.handleTapMove, { passive: true });
    canvas.addEventListener('pointerup', this.handleTapEnd, { passive: true });
    canvas.addEventListener('pointercancel', this.cancelTap);
    canvas.addEventListener('pointerleave', this.cancelTap);
    canvas.addEventListener('lostpointercapture', this.cancelTap);
    canvas.addEventListener('webglcontextlost', this.handleContextLost);
    canvas.addEventListener('webglcontextrestored', this.handleContextRestored);
    document.addEventListener('visibilitychange', this.handleVisibilityChange);
    window.addEventListener('blur', this.clearTap);
  }

  private setupScene(): void {
    const width = this.container.clientWidth || 1280;
    const height = this.container.clientHeight || 720;
    this.camera = new THREE.PerspectiveCamera(55, width / height, 1, 12000);
    this.camera.position.set(0, 14, 54);

    this.fog = new THREE.FogExp2('#d9966c', 0.0012);
    this.scene.fog = this.fog;

    this.sky = new SkyDome();
    this.scene.add(this.sky.mesh);
    this.scene.add(this.sky.stars);
  }

  private setupLights(): void {
    this.hemi = new THREE.HemisphereLight('#ffffff', '#888888', 0.8);
    this.scene.add(this.hemi);

    this.sun = new THREE.DirectionalLight('#ffffff', 2);
    this.configureShadows();
    const extent = 440;
    const shadowCamera = this.sun.shadow.camera;
    shadowCamera.left = -extent;
    shadowCamera.right = extent;
    shadowCamera.top = extent;
    shadowCamera.bottom = -extent;
    shadowCamera.near = 100;
    shadowCamera.far = 1800;
    shadowCamera.updateProjectionMatrix();
    this.sun.shadow.bias = -0.0005;
    this.sun.shadow.normalBias = 0.3;
    this.scene.add(this.sun);
    this.scene.add(this.sun.target);
  }

  private setupAtmosphere(): void {
    this.nightAccents = new NightAccents();
    this.scene.add(this.nightAccents.group);

    this.ambientAudio = new AmbientAudio();
    this.ambientAudio.setTimeOfDay(this.timeOfDay);

    this.landmarkBeacon = new LandmarkBeacon();
    this.scene.add(this.landmarkBeacon.group);
    this.configureEffects();
  }

  private getMaxPixelRatio(): number {
    return Math.min(window.devicePixelRatio || 1, PIXEL_RATIO_CAPS[this.qualityPreset]);
  }

  private configureShadows(): void {
    const enabled = this.qualityPreset !== 'smooth';
    const size = this.qualityPreset === 'ultra' && !this.isMobile ? 4096 : 2048;
    const shadow = this.sun.shadow;
    this.renderer.shadowMap.enabled = enabled;
    this.sun.castShadow = enabled;
    // Three.js 会继续复用现有 RenderTarget，改尺寸时要让下一次阴影绘制重建它。
    if (shadow.map && (!enabled || shadow.mapSize.x !== size)) {
      shadow.map.dispose();
      shadow.map = null;
    }
    shadow.mapSize.set(size, size);
    if (enabled) this.requestShadowUpdate(true);
  }

  private configureEffects(): void {
    const enabled = this.qualityPreset !== 'smooth';
    this.water.setEnabled(enabled);
    if (enabled && !this.particles) {
      this.particles = new AtmosphereParticles({ isMobile: this.isMobile, pixelRatio: this.pixelRatio });
      this.particles.setCameraPosition(this.camera.position);
      this.scene.add(this.particles.points);
    }
    if (this.particles) this.particles.points.visible = enabled;
    if (this.nightAccents) {
      if (enabled) this.nightAccents.update(0, this.getAccentTarget());
      else this.nightAccents.group.visible = false;
    }
  }

  private getAccentTarget(): number {
    if (this.timeOfDay === 'night') return 1;
    if (this.timeOfDay === 'sunset') return 0.45;
    return 0;
  }

  private setupLoaders(): void {
    this.dracoLoader = new DRACOLoader();
    // 本地 Draco 解码器绝对 URL（兼容 iOS Safari Web Worker 与子路径部署）
    this.dracoLoader.setDecoderPath(DRACO_PATH);
    if (this.isMobile) {
      // 限制移动端 Worker 数量，防止 iOS Safari 内存峰值触发 Load failed
      this.dracoLoader.setWorkerLimit(1);
    }
    this.gltfLoader = new GLTFLoader();
    this.gltfLoader.setDRACOLoader(this.dracoLoader);
    this.gltfLoader.setMeshoptDecoder(MeshoptDecoder);
  }

  private async withRetry<T>(stage: string, task: () => Promise<T>, retries = 2): Promise<T> {
    let lastError: unknown;
    for (let attempt = 0; attempt <= retries; attempt++) {
      this.ensureActive();
      try {
        return await task();
      } catch (error) {
        this.ensureActive();
        lastError = error;
        if (attempt < retries) {
          await new Promise((r) => window.setTimeout(r, 600 * (attempt + 1)));
        }
      }
    }
    const detail = lastError instanceof Error ? lastError.message : String(lastError);
    throw new Error(`[${stage}] ${detail}`);
  }

  private async loadLandmarks(packedPath?: string): Promise<LandmarksData> {
    const read = async (url: string, cache?: RequestCache): Promise<LandmarksData> => {
      const response = await fetch(url, { cache, signal: this.assetRequests.signal });
      if (!response.ok) throw new Error(`地标清单加载失败（HTTP ${response.status}）`);
      return await response.json() as LandmarksData;
    };
    if (packedPath && /^optimized\/landmarks\.[a-f0-9]{8}\.json$/.test(packedPath)) {
      try {
        const data = await read(resolveAssetUrl(`assets/${packedPath}`), 'force-cache');
        if (data?.world_bounds?.min && data.spawn_point?.position &&
            Array.isArray(data.landmarks) && Array.isArray(data.tour_keyframes)) return data;
      } catch {
        this.ensureActive();
      }
    }
    return read(LANDMARKS_ASSET);
  }

  private async downloadStartupCollider(rawUrl: string, packedPath?: string): Promise<ArrayBuffer> {
    if (typeof DecompressionStream === 'function' && packedPath &&
        /^optimized\/(?:campus_collider|academies_v50_collider)\.[a-f0-9]{8}\.glb\.gz$/.test(packedPath)) {
      try {
        const bytes = await this.downloadModel(resolveAssetUrl(`assets/${packedPath}`), undefined, 0);
        const model = await this.unpackModel(bytes);
        if (model.byteLength >= 12) {
          const header = new DataView(model);
          if (header.getUint32(0, true) === 0x46546c67 && header.getUint32(4, true) === 2 &&
              header.getUint32(8, true) === model.byteLength) return model;
        }
      } catch {
        this.ensureActive();
      }
    }
    return this.downloadModel(rawUrl);
  }

  private ensureActive(): void {
    if (this.assetRequests.signal.aborted) throw new Error('模型加载已取消');
  }

  private downloadModel(url: string, onProgress?: DownloadProgress, retries?: number): Promise<ArrayBuffer> {
    let attempt = 0;
    return this.withRetry('下载模型', async () => {
      this.ensureActive();
      // 模型 URL 带有发布版本。复访直接复用该版本，失败重试时重新读取。
      const cache = import.meta.env.PROD ? (attempt++ === 0 ? 'force-cache' : 'reload') : 'no-cache';
      const response = await fetch(url, { cache, signal: this.assetRequests.signal });
      if (!response.ok) throw new Error(`${new URL(url).pathname} 返回 HTTP ${response.status}`);
      const total = Number(response.headers.get('Content-Length')) || 0;
      if (!onProgress || !total || !response.body || response.headers.has('Content-Encoding')) {
        const bytes = await response.arrayBuffer();
        onProgress?.(bytes.byteLength, bytes.byteLength);
        return bytes;
      }

      const bytes = new Uint8Array(total);
      const reader = response.body.getReader();
      let received = 0;
      let lastUpdate = 0;
      try {
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          bytes.set(value, received);
          received += value.byteLength;
          const now = performance.now();
          if (now - lastUpdate >= 65) {
            onProgress(received, total);
            lastUpdate = now;
          }
        }
      } catch (error) {
        await reader.cancel().catch(() => undefined);
        throw error;
      } finally {
        reader.releaseLock();
      }
      if (received !== total) throw new Error(`模型下载不完整（${received} / ${total}）`);
      onProgress(received, total);
      return bytes.buffer;
    }, retries);
  }

  private unpackModel(bytes: ArrayBuffer): Promise<ArrayBuffer> | ArrayBuffer {
    // 如服务器已按 Content-Encoding 解压，响应会直接以 GLB 文件头开头。
    const header = new Uint8Array(bytes, 0, Math.min(2, bytes.byteLength));
    return header[0] === 0x1f && header[1] === 0x8b
      ? new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer()
      : bytes;
  }

  private async decodeModel(url: string, bytes: ArrayBuffer): Promise<THREE.Object3D> {
    this.ensureActive();
    const modelBytes = await this.unpackModel(bytes);
    this.ensureActive();
    const gltf = await this.gltfLoader.parseAsync(modelBytes, new URL('./', url).href);
    if (this.assetRequests.signal.aborted) this.disposeMeshes(gltf.scene);
    this.ensureActive();
    return gltf.scene;
  }

  private startBackgroundTransfers(): Record<BackgroundZone, ZoneTransfer> {
    for (const zone of BACKGROUND_ZONES) this.callbacks.onZoneStatus?.(zone, 'loading');
    return {
      zone_02_campus_modern: Promise.allSettled([
        this.downloadModel(ZONE_ASSETS.zone_02_campus_modern),
        this.downloadModel(ACADEMIES_ASSET),
      ]),
      zone_03_foliage: Promise.allSettled([this.downloadModel(ZONE_ASSETS.zone_03_foliage)]),
    };
  }

  private async loadBackgroundZones(transfers: Record<BackgroundZone, ZoneTransfer>): Promise<void> {
    const adopt = async (zone: BackgroundZone) => {
      try {
        const [primary, supplement] = await transfers[zone];
        if (primary.status === 'rejected') throw primary.reason;
        const root = await this.decodeModel(ZONE_ASSETS[zone], primary.value);
        let status: ZoneStatus = 'ready';
        if (supplement) {
          try {
            if (supplement.status === 'rejected') throw supplement.reason;
            replaceLegacyAcademies(root, await this.decodeModel(ACADEMIES_ASSET, supplement.value));
          } catch (error) {
            this.ensureActive();
            console.warn('[WorldEngine] 教学楼修订包加载失败', error);
            status = 'error';
          }
        }
        const merged = await mergeStaticMeshes(root);
        this.ensureActive();
        this.adoptZone(merged.group, zone, { castShadow: zone !== 'zone_03_foliage' || !this.isMobile });
        this.callbacks.onZoneStatus?.(zone, status);
      } catch (error) {
        if (this.disposed) return;
        console.error(`[WorldEngine] 分区 ${zone} 加载失败`, error);
        this.callbacks.onZoneStatus?.(zone, 'error');
      }
    };
    // 下载一直并行。移动端每次解码一个外围区，避免两套解码结果同时占用内存。
    if (this.isMobile) {
      for (const zone of BACKGROUND_ZONES) {
        if (this.disposed) return;
        await adopt(zone);
      }
    } else {
      await Promise.all(BACKGROUND_ZONES.map(adopt));
    }
  }

  /** 把合并后的分区网格加入场景，并登记自发光材质与阴影更新 */
  private adoptZone(
    group: THREE.Object3D,
    zone: ZoneId | undefined,
    { castShadow = true, tiled = false, shellZones }: {
      castShadow?: boolean;
      tiled?: boolean;
      shellZones?: Map<string, ZoneId>;
    } = {},
  ): void {
    this.scene.add(group);
    group.traverse((object) => {
      if (object.matrixAutoUpdate) object.updateMatrix();
      object.matrixAutoUpdate = false;
    });
    group.updateMatrixWorld(true);

    const worldBox = new THREE.Box3();
    group.traverse((object) => {
      object.matrixWorldAutoUpdate = false;
      const mesh = object as THREE.Mesh;
      if (!mesh.isMesh) return;
      const tileId = shellZones && mesh.name.startsWith('shell_') ? mesh.name.slice(6) : undefined;
      const meshZone = tileId ? shellZones?.get(tileId) : zone;
      if (tileId) this.shellTiles.set(tileId, mesh);
      if (tiled && this.palette && isPaletteMesh(mesh)) this.palette.bindToMesh(mesh);
      const geometry = mesh.geometry;
      if (!geometry.boundingBox) geometry.computeBoundingBox();
      const box = geometry.boundingBox;
      if (box) worldBox.copy(box).applyMatrix4(mesh.matrixWorld);
      // 6.5 km 远景背景平板不参与阴影
      if (box && worldBox.max.x - worldBox.min.x > 1500) {
        mesh.castShadow = false;
        mesh.receiveShadow = false;
      } else {
        mesh.castShadow = castShadow && (meshZone !== 'zone_03_foliage' || !this.isMobile);
        if (tiled) mesh.receiveShadow = true;
        if (meshZone !== 'zone_03_foliage') {
          this.pickableMeshes.add(mesh);
          if (meshZone) this.meshZones.set(mesh, meshZone);
        }
      }
      let isWaterMesh = false;
      if (!tiled || mesh.name.startsWith('water_')) {
        if (Array.isArray(mesh.material)) {
          for (const material of mesh.material) {
            if (this.water.register(material)) isWaterMesh = true;
          }
        } else {
          isWaterMesh = this.water.register(mesh.material);
        }
      }
      if (isWaterMesh) {
        // 水面关闭投射与接收阴影，彻底消除夕阳低角度法线贴图产生的斜条纹 Shadow Acne
        mesh.castShadow = false;
        mesh.receiveShadow = false;
      }
    });

    this.registerEmissiveMaterials(group);
    this.applyEmissiveBoost(this.envCurrent.emissiveBoost);
    if (!tiled || !this.ready) this.requestShadowUpdate(true);
  }

  // ---------------------------------------------------------------- 画布轻点

  private readonly handleTapStart = (event: PointerEvent): void => {
    this.tapStart = null;
    if (event.pointerType === 'mouse' && this.player?.canUseFreeLook()) return;
    if (!this.ready || this.contextLost || document.hidden || !this.callbacks.onLandmarkSelect ||
        !event.isPrimary || event.button !== 0) return;
    this.tapStart = { id: event.pointerId, x: event.clientX, y: event.clientY, time: event.timeStamp };
  };

  private readonly handleTapMove = (event: PointerEvent): void => {
    const start = this.tapStart;
    if (start?.id === event.pointerId &&
        Math.hypot(event.clientX - start.x, event.clientY - start.y) >= TAP_DISTANCE) {
      this.tapStart = null;
    }
  };

  private readonly cancelTap = (event: PointerEvent): void => {
    if (this.tapStart?.id === event.pointerId) this.tapStart = null;
  };

  private readonly clearTap = (): void => {
    this.tapStart = null;
  };

  private readonly handleTapEnd = (event: PointerEvent): void => {
    const start = this.tapStart;
    if (!start || start.id !== event.pointerId) return;
    this.tapStart = null;
    if (event.button !== 0 || event.timeStamp - start.time >= TAP_DURATION ||
        Math.hypot(event.clientX - start.x, event.clientY - start.y) >= TAP_DISTANCE ||
        this.player?.isLookingWithPointer(event.pointerId)) return;

    const landmark = this.pickLandmark(event.clientX, event.clientY);
    if (landmark) this.callbacks.onLandmarkSelect?.(landmark);
  };

  private pickLandmark(clientX: number, clientY: number): Landmark | undefined {
    if (!this.data) return;
    const rect = this.renderer.domElement.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0 ||
        clientX < rect.left || clientX >= rect.right || clientY < rect.top || clientY >= rect.bottom) return;

    this.pointerNdc.set(
      ((clientX - rect.left) / rect.width) * 2 - 1,
      1 - ((clientY - rect.top) / rect.height) * 2,
    );
    this.raycaster.setFromCamera(this.pointerNdc, this.camera);
    const hit = this.raycaster.intersectObjects([...this.pickableMeshes], false)[0];
    if (!hit) return;

    const hitMesh = hit.object as THREE.Mesh;
    const material = Array.isArray(hitMesh.material)
      ? hitMesh.material[hit.face?.materialIndex ?? 0]
      : hitMesh.material;
    const lake = LAKE_SURFACES.find(([name]) => name.test(material?.name ?? ''));
    if (lake) {
      const landmark = this.data.landmarks.find((item) => item.id === lake[1]);
      if (landmark) return landmark;
    }

    const zone = this.meshZones.get(hit.object);
    let nearest: Landmark | undefined;
    let nearestDistance = LANDMARK_PICK_RADIUS_SQUARED;
    for (const landmark of this.data.landmarks) {
      const sameZone = landmark.zone === zone;
      if (!sameZone && nearest && nearest.zone === zone) continue;
      const distance = hit.point.distanceToSquared(this.tmpVector.fromArray(landmark.position));
      if (distance <= LANDMARK_PICK_RADIUS_SQUARED &&
          (!nearest || (sameZone && nearest.zone !== zone) || distance < nearestDistance)) {
        nearest = landmark;
        nearestDistance = distance;
      }
    }
    return nearest;
  }

  // ---------------------------------------------------------------- 光影

  private registerEmissiveMaterials(root: THREE.Object3D): void {
    const seen = new Set<string>();
    root.traverse((object) => {
      const mesh = object as THREE.Mesh;
      if (!mesh.isMesh) return;
      const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      for (const material of materials) {
        const standard = material as THREE.MeshStandardMaterial;
        if (!standard.isMeshStandardMaterial) continue;
        if (seen.has(standard.uuid)) continue;
        seen.add(standard.uuid);

        const name = standard.name || '';
        const hasEmissive =
          standard.emissive.r + standard.emissive.g + standard.emissive.b > 0.002;
        const isLamp = name.includes('灯');
        const isGlass = name.includes('玻璃');
        const isTail = name.includes('尾灯');
        if (!hasEmissive && !isLamp && !isGlass && !isTail) continue;

        this.emissiveEntries.push({
          material: standard,
          baseIntensity: standard.emissiveIntensity,
          hadEmissive: hasEmissive,
          kind: isTail ? 'tail' : isLamp ? 'lamp' : isGlass ? 'glass' : 'other',
        });
      }
    });
  }

  private applyEmissiveBoost(boost: number): void {
    this.palette?.setEmissiveBoost(boost);
    for (const entry of this.emissiveEntries) {
      const { material } = entry;
      if (entry.hadEmissive) {
        material.emissiveIntensity = entry.baseIntensity * (1 + boost * 2.6);
        continue;
      }
      if (entry.kind === 'lamp') {
        material.emissive.setRGB(1.0, 0.74, 0.42);
        material.emissiveIntensity = boost * 2.2;
      } else if (entry.kind === 'tail') {
        material.emissive.setRGB(1.0, 0.12, 0.08);
        material.emissiveIntensity = boost * 1.6;
      } else {
        material.emissive.setRGB(1.0, 0.82, 0.55);
        material.emissiveIntensity = boost * 0.2;
      }
    }
  }

  private applyEnvironment(): void {
    const env = this.envCurrent;

    this.fog.color.copy(env.fogColor);
    this.fog.density = env.fogDensity;

    this.sun.color.copy(env.sunColor);
    this.sun.intensity = env.sunIntensity;

    this.hemi.color.copy(env.hemiSky);
    this.hemi.groundColor.copy(env.hemiGround);
    this.hemi.intensity = env.hemiIntensity;

    this.renderer.toneMappingExposure = env.exposure;
    this.applyEmissiveBoost(env.emissiveBoost);
    this.applySunTransform();
  }

  private applySunTransform(): void {
    const center = this.data ? this.data.world_bounds.center : [0, 0, 0];
    const target = this.sun.target.position;
    target.set(center[0], center[1], center[2]);
    this.sun.position
      .copy(target)
      .addScaledVector(this.envCurrent.sunDir, 900);
    this.sun.target.updateMatrixWorld();
    this.sun.updateMatrixWorld();
  }

  private requestShadowUpdate(force = false): void {
    this.shadowDirty = true;
    this.needsDraw = true;
    if (force) this.shadowForce = true;
  }

  private updateEnvironment(dt: number): void {
    if (this.envT >= 1) return;
    this.envT = Math.min(1, this.envT + dt / ENV_TRANSITION_SECONDS);
    lerpEnvState(this.envFrom, this.envTo, easeInOutCubic(this.envT), this.envCurrent);
    this.applyEnvironment();
    this.requestShadowUpdate(this.envT >= 1);
  }

  setTimeOfDay(key: TimeOfDayKey): void {
    if (key === this.timeOfDay && this.envT >= 1) return;
    this.timeOfDay = key;
    this.ambientAudio?.setTimeOfDay(key);
    copyEnvState(this.envCurrent, this.envFrom);
    presetToState(TIME_OF_DAY_PRESETS[key], this.envTo);
    this.envT = 0;
    this.requestShadowUpdate();
  }

  getTimeOfDay(): TimeOfDayKey {
    return this.timeOfDay;
  }

  // ---------------------------------------------------------------- 主循环

  private applyInitialOrbitView(): void {
    if (!this.player || !this.data) return;
    const spawn = this.data.spawn_point;
    const position = new THREE.Vector3(
      spawn.position[0],
      spawn.position[1] + 12,
      spawn.position[2] + 30,
    );
    const target = new THREE.Vector3(spawn.target[0], spawn.target[1], spawn.target[2] - 12);
    this.player.setOrbitView(position, target);
  }

  private startLoop(): void {
    this.labelViewport = this.renderer.domElement.getBoundingClientRect();
    this.resizeObserver = new ResizeObserver(() => this.handleResize());
    this.resizeObserver.observe(this.container);
    window.addEventListener('resize', this.handleResize);
    this.player?.setInputSuspended(this.contextLost || this.uiInputBlocked);
    this.resumeLoop();
  }

  private resumeLoop(): void {
    if (!this.ready || this.disposed || this.contextLost || document.hidden || this.rafId) return;
    this.lastTime = performance.now();
    this.fpsFrames = 0;
    this.fpsTime = 0;
    this.lowFpsStreak = 0;
    this.highFpsStreak = 0;
    this.needsDraw = true;
    this.rafId = requestAnimationFrame(this.loop);
  }

  private pauseLoop(): void {
    cancelAnimationFrame(this.rafId);
    this.rafId = 0;
    this.clearTap();
  }

  private readonly handleVisibilityChange = (): void => {
    if (document.hidden) this.pauseLoop();
    else this.resumeLoop();
  };

  private readonly handleContextLost = (event: Event): void => {
    event.preventDefault();
    if (this.disposed) return;
    this.contextLost = true;
    this.pauseLoop();
    this.player?.setInputSuspended(true);
    this.callbacks.onContextLost?.(true);
  };

  private readonly handleContextRestored = (): void => {
    if (this.disposed) return;
    this.contextLost = false;
    this.player?.setInputSuspended(this.uiInputBlocked);
    this.handleResize();
    this.requestShadowUpdate(true);
    this.resumeLoop();
    this.callbacks.onContextLost?.(false);
  };

  private readonly handleResize = (): void => {
    if (this.disposed) return;
    const width = this.container.clientWidth;
    const height = this.container.clientHeight;
    if (width <= 0 || height <= 0) return;
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height, false);
    this.labelViewport = this.renderer.domElement.getBoundingClientRect();
    this.labelProjectionDirty = true;
    this.needsDraw = true;
  };

  private readonly loop = (): void => {
    if (this.disposed || this.contextLost || document.hidden) {
      this.rafId = 0;
      return;
    }
    this.rafId = requestAnimationFrame(this.loop);

    if (!this.firstFrame) this.mountTiles();
    const now = performance.now();
    const rawDt = Math.max(0, (now - this.lastTime) / 1000);
    this.lastTime = now;
    const dt = Math.min(rawDt, 0.05);
    this.elapsed += dt;

    const transitioning = this.envT < 1;
    this.updateEnvironment(dt);

    if (this.player) {
      this.player.update(dt);
      if (this.player.getMode() === 'walk') {
        this.physics?.step(dt);
        this.player.syncCamera();
      }
    }

    // 下载、解码和合批期间，静止机位复用上一帧。转动或行走时即时重绘。
    const draw = !this.streaming || this.needsDraw || transitioning ||
      (this.tileFramePending && now - this.lastTileFrame >= TILE_REDRAW_INTERVAL_MS) ||
      this.camera.position.distanceToSquared(this.lastDrawPosition) > 1e-8 ||
      1 - Math.abs(this.camera.quaternion.dot(this.lastDrawRotation)) > 1e-9;
    if (draw) {
      this.renderFrame(dt, rawDt);
      this.lastDrawPosition.copy(this.camera.position);
      this.lastDrawRotation.copy(this.camera.quaternion);
      this.needsDraw = false;
      this.tileFramePending = false;
      this.lastTileFrame = now;
      this.fpsFrames += 1;
    }
    this.fpsTime += rawDt;
    if (this.fpsTime >= 0.5) {
      const fps = this.fpsFrames / this.fpsTime;
      if (!this.streaming) {
        this.callbacks.onFps?.(Math.round(fps));
        this.adaptQuality(fps);
      }
      this.fpsFrames = 0;
      this.fpsTime = 0;
    }
  };

  private renderFrame(dt: number, rawDt: number): void {
    if (this.renderer.shadowMap.enabled && this.shadowDirty) {
      this.shadowCooldown -= rawDt;
      if (this.shadowForce || this.shadowCooldown <= 0) {
        this.applySunTransform();
        this.renderer.shadowMap.needsUpdate = true;
        this.shadowDirty = false;
        this.shadowForce = false;
        this.shadowCooldown = 0.2;
      }
    }

    if (this.qualityPreset !== 'smooth') {
      const accentTarget = this.getAccentTarget();
      if (this.particles) {
        this.particles.setCameraPosition(this.camera.position);
        this.particles.setPixelRatio(this.pixelRatio);
        this.particles.update(dt, this.timeOfDay, accentTarget);
      }
      this.nightAccents?.update(dt, accentTarget);
      this.water.update(dt);
    }
    this.landmarkBeacon?.update(dt);

    this.sky.update(this.envCurrent, this.elapsed, this.camera.position, this.pixelRatio);
    this.renderer.render(this.scene, this.camera);
    if (this.firstFrame) {
      this.firstFrame = false;
      if (this.deferredPhysics && !this.physicsTask && !this.physics) {
        this.physicsWarmupTimer = window.setTimeout(() => {
          this.physicsWarmupTimer = null;
          if (!document.hidden) this.beginWalkPreparation();
        }, 450);
      }
      performance.mark('campus:first-frame');
    }
    if (this.fullDetailFrame) {
      this.fullDetailFrame = false;
      performance.mark('campus:full-detail');
    }
  }

  /** 每半秒采样一次。低帧约 2 秒降一级，高帧约 5 秒升一级。 */
  private adaptQuality(fps: number): void {
    this.lowFpsStreak = fps < 24 ? this.lowFpsStreak + 1 : 0;
    this.highFpsStreak = fps >= 50 ? this.highFpsStreak + 1 : 0;

    const minPixelRatio = Math.min(this.maxPixelRatio, this.isMobile ? 0.85 : 1);
    let next = this.pixelRatio;
    if (this.lowFpsStreak >= 4) {
      next = Math.max(minPixelRatio, next - 0.15);
      this.lowFpsStreak = 0;
    } else if (this.highFpsStreak >= 10) {
      next = Math.min(this.maxPixelRatio, next + 0.15);
      this.highFpsStreak = 0;
    }
    if (next !== this.pixelRatio) {
      this.pixelRatio = next;
      this.renderer.setPixelRatio(next);
    }
  }

  // ---------------------------------------------------------------- 对外接口

  getLandmarks(): Landmark[] {
    return this.data ? this.data.landmarks : [];
  }

  getData(): LandmarksData | null {
    return this.data;
  }

  isReady(): boolean {
    return this.ready;
  }

  setMode(mode: PlayerMode): void {
    if (mode === 'walk') {
      this.runWalkAction((player) => player.setMode(mode));
      return;
    }
    this.cancelWalkAction();
    this.player?.setMode(mode);
  }

  setFreeLook(enabled: boolean): void {
    this.player?.setFreeLook(enabled);
  }

  activateFreeLook(): boolean {
    return this.player?.activateFreeLook() ?? false;
  }

  isFreeLookActive(): boolean {
    return this.player?.isFreeLookActive() ?? false;
  }

  setWalkSpeedMultiplier(multiplier: number): void {
    this.walkSpeedMultiplier = multiplier;
    this.player?.setWalkSpeedMultiplier(multiplier);
  }

  setQualityPreset(preset: QualityPreset): void {
    if (this.qualityPreset === preset || this.disposed) return;
    this.qualityPreset = preset;
    if (!this.sun) return;

    this.maxPixelRatio = this.getMaxPixelRatio();
    this.pixelRatio = this.maxPixelRatio;
    this.lowFpsStreak = this.highFpsStreak = 0;
    this.renderer.setPixelRatio(this.pixelRatio);
    this.configureShadows();
    this.configureEffects();
    this.needsDraw = true;
  }

  setSelectedLandmark(landmark: Landmark | null): void {
    this.needsDraw = true;
    if (!landmark) {
      this.landmarkBeacon?.hide();
      return;
    }
    const [x, y, z] = landmark.position;
    // 短射线从地标基点上方找地面，避开屋顶。水面地标沿用清单标高。
    const ground = landmark.category === 'lake' ? y : this.physics?.raycastGroundY(x, z, y + 0.5, 3);
    this.landmarkBeacon?.show(x, ground ?? y, z, landmark.camera_target[1] - y);
  }

  flyToLandmark(landmark: Landmark): void {
    this.player?.flyToLandmark(landmark);
  }

  walkToLandmark(landmark: Landmark): void {
    this.runWalkAction((player) => {
      if (!player.walkToLandmark(landmark)) this.callbacks.onWalkStatus?.('unavailable');
    });
  }

  getCameraViewpoint(): CameraViewpoint | null {
    return this.player?.getCameraViewpoint() ?? null;
  }

  showCameraViewpoint(viewpoint: CameraViewpoint): boolean {
    if (!this.player || !this.data) return false;
    const { min, max } = this.data.world_bounds;
    const [x, y, z] = viewpoint.position;
    const distance = this.tmpVector.fromArray(viewpoint.position).distanceTo(new THREE.Vector3(...viewpoint.target));
    if (x < min[0] - 1300 || x > max[0] + 1300 || y < min[1] - 5 || y > max[1] + 1300 ||
        z < min[2] - 1300 || z > max[2] + 1300 || !Number.isFinite(distance) || distance < 0.01 || distance > 1400) {
      return false;
    }
    this.cancelWalkAction();
    this.player.showCameraViewpoint(viewpoint);
    this.needsDraw = true;
    return true;
  }

  walkFromViewpoint(viewpoint: CameraViewpoint): void {
    this.runWalkAction((player) => {
      if (!player.walkFromViewpoint(viewpoint)) this.callbacks.onWalkStatus?.('unavailable');
    });
  }

  resetToGate(): void {
    this.cancelWalkAction();
    if (this.player?.getMode() === 'tour') {
      this.runWalkAction((player) => player.resetToGate());
    } else {
      this.player?.resetToGate();
    }
  }

  setUiInputBlocked(blocked: boolean): void {
    this.uiInputBlocked = blocked;
    if (blocked) {
      this.clearTap();
      if (document.pointerLockElement) document.exitPointerLock?.();
    }
    this.player?.setInputSuspended(blocked || this.contextLost);
  }

  setVirtualInput(action: VirtualAction, active: boolean): void {
    this.player?.setVirtualInput(action, active);
  }

  /** 开启 / 关闭程序化环境音（默认关闭，由用户点击按钮触发） */
  setAudioEnabled(enabled: boolean): void {
    this.ambientAudio?.setEnabled(enabled);
  }

  /** 手动敲一声翠亨钟 */
  playChime(): void {
    this.ambientAudio?.playChime();
  }

  /** 虚拟摇杆模拟量：x 右为正，y 前为正，sprint 外圈疾跑 */
  setVirtualMove(x: number, y: number, sprint: boolean): void {
    this.player?.setVirtualMove(x, y, sprint);
  }

  /** 触控跳跃 */
  triggerJump(): void {
    this.player?.triggerJump();
  }

  /** 视角回正（面向牌坊中轴） */
  resetView(): void {
    this.player?.resetView();
  }

  /** 当前玩家 / 相机位姿（小地图用） */
  getPose(): Pose2D | null {
    return this.player ? this.player.getPose() : null;
  }

  /** 高清截图：临时提升到 2x 像素比渲染一帧后导出 PNG DataURL */
  captureScreenshot(): string {
    const previous = this.pixelRatio;
    const target = Math.max(previous, 2);
    this.renderer.setPixelRatio(target);
    this.renderer.render(this.scene, this.camera);
    const dataUrl = this.renderer.domElement.toDataURL('image/png');
    this.renderer.setPixelRatio(previous);
    this.renderer.render(this.scene, this.camera);
    return dataUrl;
  }

  /** 视角和视口未明显变化时返回 null。界面配置变化时可直接读取上次结果。 */
  getProjectedLandmarks(includeCached = false): ProjectedLandmark[] | null {
    if (!this.data || !this.labelViewport) return this.projected;
    const { position, quaternion, projectionMatrix } = this.camera;
    if (!this.labelProjectionDirty &&
        position.distanceToSquared(this.lastLabelPosition) < LABEL_MOVE_THRESHOLD_SQUARED &&
        Math.abs(quaternion.dot(this.lastLabelRotation)) >= LABEL_ROTATION_THRESHOLD &&
        projectionMatrix.equals(this.lastLabelProjection)) {
      return includeCached ? this.projected : null;
    }

    const { left, top, width, height } = this.labelViewport;
    this.labelProjectionDirty = false;
    this.lastLabelPosition.copy(position);
    this.lastLabelRotation.copy(quaternion);
    this.lastLabelProjection.copy(projectionMatrix);
    this.camera.updateMatrixWorld();

    const landmarks = this.data.landmarks;
    for (let i = 0; i < landmarks.length; i += 1) {
      const item = this.projected[i];
      const anchor = landmarks[i].position;
      this.tmpVector.set(
        anchor[0],
        anchor[1] + LABEL_HEIGHT,
        anchor[2],
      );
      item.distance = position.distanceTo(this.tmpVector);
      this.tmpVector.project(this.camera);
      item.x = left + (this.tmpVector.x * 0.5 + 0.5) * width;
      item.y = top + (-this.tmpVector.y * 0.5 + 0.5) * height;
      item.visible = this.tmpVector.z > -1 && this.tmpVector.z < 1;
    }

    return this.projected;
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.assetRequests.abort();
    this.ready = false;
    this.walkRequest = null;
    if (this.physicsWarmupTimer !== null) window.clearTimeout(this.physicsWarmupTimer);
    this.pauseLoop();
    window.removeEventListener('resize', this.handleResize);
    window.removeEventListener('blur', this.clearTap);
    document.removeEventListener('visibilitychange', this.handleVisibilityChange);
    this.resizeObserver?.disconnect();

    const canvas = this.renderer?.domElement;
    canvas?.removeEventListener('pointerdown', this.handleTapStart);
    canvas?.removeEventListener('pointermove', this.handleTapMove);
    canvas?.removeEventListener('pointerup', this.handleTapEnd);
    canvas?.removeEventListener('pointercancel', this.cancelTap);
    canvas?.removeEventListener('pointerleave', this.cancelTap);
    canvas?.removeEventListener('lostpointercapture', this.cancelTap);
    canvas?.removeEventListener('webglcontextlost', this.handleContextLost);
    canvas?.removeEventListener('webglcontextrestored', this.handleContextRestored);
    this.pickableMeshes.clear();
    this.shellTiles.clear();
    for (const { group, done } of this.pendingTiles.splice(0)) {
      this.disposeMeshes(group);
      done();
    }

    this.player?.dispose();
    this.physics?.dispose();
    this.sky?.dispose();
    this.ambientAudio?.dispose();
    this.ambientAudio = null;
    this.particles?.dispose();
    this.particles = null;
    this.nightAccents?.dispose();
    this.nightAccents = null;
    this.landmarkBeacon?.dispose();
    this.landmarkBeacon = null;
    this.water.dispose();
    this.sun?.dispose();
    this.dracoLoader?.dispose();

    this.disposeMeshes(this.scene);
    this.palette?.dispose();
    this.renderer?.dispose();
    canvas?.remove();
  }

  private disposeMeshes(root: THREE.Object3D): void {
    root.traverse((object) => {
      const mesh = object as THREE.Mesh;
      if (!mesh.isMesh) return;
      mesh.geometry?.dispose();
      const materials = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      for (const material of materials) {
        if (material !== this.palette?.material) material?.dispose();
      }
    });
  }
}
