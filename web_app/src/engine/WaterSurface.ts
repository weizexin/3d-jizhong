import * as THREE from 'three';
import type { EnvState } from './timeOfDay';

const TEXTURE_SIZE = 256;
const WATER_NAME = /[水湖波溪池]/;
const SOLID_NAME = /滴水|新校 · 湖光|湖岸|松石|透水铺装|深蓝线|近水|水平|驳岸|清水砼|石柱|链栏|池缘|线标|池底砖/;

interface WaterProfile {
  readonly kind: 'lake' | 'pool';
  readonly roughness: number;
  readonly metalness: number;
  readonly period: number;
  readonly normalStrength: number;
  readonly reflBase: number;
  readonly reflFresnel: number;
}

const LAKE_WATER_NAMES = new Set([
  '46 · 逸仙湖水面',
  '心境湖水面',
  'v31 · 兰溪湖水',
  '书香园 · 书香园池水',
]);

const POOL_WATER_NAMES = new Set([
  '泳池 · 日光水纹',
]);

const LAKE_PROFILE: WaterProfile = {
  kind: 'lake',
  roughness: 0.12,
  metalness: 0.08,
  period: 20.0,
  normalStrength: 0.55,
  reflBase: 0.14,
  reflFresnel: 0.42,
};

const POOL_PROFILE: WaterProfile = {
  kind: 'pool',
  roughness: 0.16,
  metalness: 0.06,
  period: 8.0,
  normalStrength: 0.85,
  reflBase: 0.06,
  reflFresnel: 0.22,
};

function resolveWaterProfile(name: string): WaterProfile | null {
  if (!WATER_NAME.test(name) || SOLID_NAME.test(name)) return null;
  if (POOL_WATER_NAMES.has(name)) return POOL_PROFILE;
  if (LAKE_WATER_NAMES.has(name)) return LAKE_PROFILE;
  return /泳池/.test(name) ? POOL_PROFILE : LAKE_PROFILE;
}

function createRippleMap(): THREE.CanvasTexture | null {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = TEXTURE_SIZE;
  const context = canvas.getContext('2d');
  if (!context) return null;

  const image = context.createImageData(TEXTURE_SIZE, TEXTURE_SIZE);
  const angleStep = 2 * Math.PI / TEXTURE_SIZE;
  for (let y = 0; y < TEXTURE_SIZE; y += 1) {
    for (let x = 0; x < TEXTURE_SIZE; x += 1) {
      // 整数频率跨过贴图边缘时相位连续，各方向叠加成缓和的水纹。
      const a = Math.cos((2 * x + 3 * y) * angleStep);
      const b = Math.cos((5 * x - 2 * y) * angleStep + 0.8);
      const c = Math.cos((7 * x + 8 * y) * angleStep + 2.1);
      const nx = -0.13 * a - 0.10 * b - 0.04 * c;
      const ny = 0.195 * a - 0.04 * b + 0.046 * c;
      const scale = 127.5 / Math.hypot(nx, ny, 1);
      const i = (y * TEXTURE_SIZE + x) * 4;
      image.data[i] = 127.5 + nx * scale;
      image.data[i + 1] = 127.5 + ny * scale;
      image.data[i + 2] = 127.5 + scale;
      image.data[i + 3] = 255;
    }
  }
  context.putImageData(image, 0, 0);

  const texture = new THREE.CanvasTexture(canvas);
  texture.name = 'Campus water ripples';
  texture.wrapS = texture.wrapT = THREE.RepeatWrapping;
  return texture;
}

export class WaterSurface {
  private readonly materials = new Map<THREE.MeshStandardMaterial, WaterProfile>();
  private readonly rippleStrength = { value: 0 };
  private texture: THREE.CanvasTexture | null | undefined;
  private enabled = false;

  constructor(private readonly env: EnvState) {}

  register(material: THREE.Material): boolean {
    const standard = material as THREE.MeshStandardMaterial;
    if (!standard.isMeshStandardMaterial) return false;

    const profile = resolveWaterProfile(standard.name);
    if (!profile) return false;

    if (!this.materials.has(standard)) {
      this.materials.set(standard, profile);
      standard.roughness = profile.roughness;
      standard.metalness = profile.metalness;
      if (this.texture === undefined) this.texture = createRippleMap();
      if (this.texture) {
        // 仅在首次注册时绑定法线贴图与着色器钩子，后续切换画质仅改 uniform，零 Shader 重编译卡顿
        standard.normalMap = this.texture;
        standard.normalScale.setScalar(this.enabled ? profile.normalStrength : 0);
        standard.customProgramCacheKey = () => `water-sky-reflection-v1-${profile.kind}`;
        standard.onBeforeCompile = this.createSkyReflectionHandler(profile);
        standard.needsUpdate = true;
      }
    }
    return true;
  }

  setEnabled(enabled: boolean): void {
    if (enabled === this.enabled) return;
    this.enabled = enabled;
    this.rippleStrength.value = enabled ? 1 : 0;
    for (const [material, profile] of this.materials) {
      material.normalScale.setScalar(enabled ? profile.normalStrength : 0);
    }
  }

  private createSkyReflectionHandler(
    profile: WaterProfile,
  ): THREE.MeshStandardMaterial['onBeforeCompile'] {
    return (shader) => {
      shader.uniforms.waterSkyTop = { value: this.env.skyTop };
      shader.uniforms.waterSkyHorizon = { value: this.env.skyHorizon };
      shader.uniforms.uRippleStrength = this.rippleStrength;
      shader.uniforms.uWaterPeriod = { value: profile.period };
      shader.uniforms.uReflectionBase = { value: profile.reflBase };
      shader.uniforms.uReflectionFresnel = { value: profile.reflFresnel };
      // 湖面 GLB 没有 UV。用世界 XZ 连续采样，水纹跨分块对齐。
      shader.vertexShader = `
        uniform float uWaterPeriod;
      ${shader.vertexShader}`.replace('#include <uv_vertex>', `
        #include <uv_vertex>
        vec2 waterUv = (modelMatrix * vec4(position, 1.0)).xz / uWaterPeriod;
        vNormalMapUv = (normalMapTransform * vec3(waterUv, 1.0)).xy;
      `);
      shader.fragmentShader = `
        uniform vec3 waterSkyTop;
        uniform vec3 waterSkyHorizon;
        uniform float uRippleStrength;
        uniform float uReflectionBase;
        uniform float uReflectionFresnel;
      ${shader.fragmentShader}`.replace('#include <opaque_fragment>', `
        if (uRippleStrength > 0.001) {
          vec3 waterView = normalize(vViewPosition);
          vec3 waterReflection = reflect(-waterView, normal);
          float waterSkyHeight = clamp(dot(waterReflection, viewMatrix[1].xyz), 0.0, 1.0);
          float waterGrazing = 1.0 - clamp(dot(normal, waterView), 0.0, 1.0);
          vec3 waterSky = mix(waterSkyHorizon, waterSkyTop, smoothstep(0.0, 0.85, waterSkyHeight));
          outgoingLight = mix(
            outgoingLight,
            waterSky,
            (uReflectionBase + uReflectionFresnel * waterGrazing * waterGrazing) * uRippleStrength
          );
        }
        #include <opaque_fragment>
      `);
    };
  }

  update(dt: number): void {
    if (!this.enabled || !this.texture) return;
    const offset = this.texture.offset;
    offset.set((offset.x + dt * 0.021) % 1, (offset.y + dt * 0.012) % 1);
  }

  dispose(): void {
    this.texture?.dispose();
    this.texture = undefined;
    this.materials.clear();
  }
}
