import * as THREE from 'three';
import type { PaletteData } from '../types';

export const PALETTE_MATERIAL_NAME = '__PALETTE_PBR__';
export const PALETTE_MESH_PREFIX = 'palette_opaque';

/** 判断网格是否为离线打包的调色板合批网格 */
export function isPaletteMesh(mesh: THREE.Mesh): boolean {
  if (mesh.name.startsWith(PALETTE_MESH_PREFIX)) return true;
  if (mesh.geometry?.hasAttribute('_mat_id') || mesh.geometry?.hasAttribute('_MAT_ID')) return true;
  const mat = mesh.material;
  if (Array.isArray(mat)) {
    return mat.some((m) => m?.name === PALETTE_MATERIAL_NAME);
  }
  return mat?.name === PALETTE_MATERIAL_NAME;
}

/** 兼容 glTF `_MAT_ID` / `_mat_id` 大小写差异，将 `_MAT_ID` 别名挂到 `_mat_id` */
export function normalizePaletteGeometry(geometry: THREE.BufferGeometry): boolean {
  if (geometry.hasAttribute('_mat_id')) return true;
  const upper = geometry.getAttribute('_MAT_ID');
  if (upper) {
    geometry.setAttribute('_mat_id', upper);
    geometry.deleteAttribute('_MAT_ID');
    return true;
  }
  return false;
}

/**
 * 零外观损毁 PBR 调色板共享材质：
 * 将全校无贴图不透明 MeshStandardMaterial 打包进 width × 2 Float32 DataTexture，
 * 片元着色器按顶点 `_mat_id` 精确查表还原 baseColor / roughness / metalness / emissive
 * 以及昼夜时段自发光增强，将数百次材质切换压缩为共享单一 PBR 着色器。
 */
export class CampusPaletteMaterial {
  readonly material: THREE.MeshStandardMaterial;
  readonly texture: THREE.DataTexture;
  readonly count: number;

  private readonly uniforms: {
    uPaletteTex: { value: THREE.DataTexture };
    uPaletteMaxIdx: { value: number };
    uEmissiveBoost: { value: number };
  };

  constructor(data: PaletteData) {
    const entries = Array.isArray(data.entries) && data.entries.length > 0
      ? data.entries
      : [{
          baseColor: [0.8, 0.8, 0.8] as [number, number, number],
          roughness: 0.8,
          metalness: 0,
          emissive: [0, 0, 0] as [number, number, number],
          emissiveKind: 0 as const,
        }];

    const width = entries.length;
    this.count = width;

    // width × 2 RGBA32F DataTexture:
    // Row 0 (y=0): baseColor.rgb, roughness
    // Row 1 (y=1): emissive.rgb, emissiveKind * 2.0 + clamp(metalness, 0, 1)
    const pixels = new Float32Array(width * 2 * 4);
    for (let i = 0; i < width; i += 1) {
      const entry = entries[i];
      const row0 = i * 4;
      pixels[row0] = entry.baseColor[0];
      pixels[row0 + 1] = entry.baseColor[1];
      pixels[row0 + 2] = entry.baseColor[2];
      pixels[row0 + 3] = Math.min(Math.max(entry.roughness, 0), 1);

      const row1 = (width + i) * 4;
      const metalness = Math.min(Math.max(entry.metalness, 0), 1);
      pixels[row1] = entry.emissive[0];
      pixels[row1 + 1] = entry.emissive[1];
      pixels[row1 + 2] = entry.emissive[2];
      pixels[row1 + 3] = entry.emissiveKind * 2.0 + metalness;
    }

    this.texture = new THREE.DataTexture(pixels, width, 2, THREE.RGBAFormat, THREE.FloatType);
    this.texture.name = 'CampusPbrPalette';
    this.texture.minFilter = THREE.NearestFilter;
    this.texture.magFilter = THREE.NearestFilter;
    this.texture.wrapS = THREE.ClampToEdgeWrapping;
    this.texture.wrapT = THREE.ClampToEdgeWrapping;
    this.texture.generateMipmaps = false;
    this.texture.flipY = false;
    this.texture.colorSpace = THREE.NoColorSpace;
    this.texture.needsUpdate = true;

    this.uniforms = {
      uPaletteTex: { value: this.texture },
      uPaletteMaxIdx: { value: width - 1 },
      uEmissiveBoost: { value: 0 },
    };

    const material = new THREE.MeshStandardMaterial({
      name: PALETTE_MATERIAL_NAME,
      color: 0xffffff,
      roughness: 1,
      metalness: 1,
      // 严守零穿帮红线：保持 DoubleSide 与原 GLB 材质双面渲染一致
      side: THREE.DoubleSide,
    });

    material.customProgramCacheKey = () => 'campus-palette-pbr-v1';
    material.onBeforeCompile = (shader) => {
      shader.uniforms.uPaletteTex = this.uniforms.uPaletteTex;
      shader.uniforms.uPaletteMaxIdx = this.uniforms.uPaletteMaxIdx;
      shader.uniforms.uEmissiveBoost = this.uniforms.uEmissiveBoost;

      shader.vertexShader = `
        attribute float _mat_id;
        varying float vPaletteMatId;
      ${shader.vertexShader}`.replace(
        '#include <begin_vertex>',
        `
        #include <begin_vertex>
        vPaletteMatId = _mat_id;
        `,
      );

      shader.fragmentShader = `
        uniform sampler2D uPaletteTex;
        uniform int uPaletteMaxIdx;
        uniform float uEmissiveBoost;
        varying float vPaletteMatId;
      ${shader.fragmentShader}`
        .replace(
          '#include <color_fragment>',
          `
          #include <color_fragment>
          int pMatIdx = clamp(int(vPaletteMatId + 0.5), 0, uPaletteMaxIdx);
          vec4 pRow0 = texelFetch(uPaletteTex, ivec2(pMatIdx, 0), 0);
          vec4 pRow1 = texelFetch(uPaletteTex, ivec2(pMatIdx, 1), 0);
          float pKindF = floor((pRow1.a + 0.25) * 0.5);
          int pEmissiveKind = int(pKindF + 0.5);
          float pMetalness = clamp(pRow1.a - pKindF * 2.0, 0.0, 1.0);
          diffuseColor.rgb = pRow0.rgb;
          `,
        )
        .replace(
          '#include <roughnessmap_fragment>',
          `
          #include <roughnessmap_fragment>
          roughnessFactor = pRow0.a;
          `,
        )
        .replace(
          '#include <metalnessmap_fragment>',
          `
          #include <metalnessmap_fragment>
          metalnessFactor = pMetalness;
          `,
        )
        .replace(
          '#include <emissivemap_fragment>',
          `
          #include <emissivemap_fragment>
          if (pRow1.r + pRow1.g + pRow1.b > 0.002) {
            totalEmissiveRadiance = pRow1.rgb * (1.0 + uEmissiveBoost * 2.6);
          } else if (pEmissiveKind == 1) {
            totalEmissiveRadiance = vec3(1.0, 0.74, 0.42) * (uEmissiveBoost * 2.2);
          } else if (pEmissiveKind == 2) {
            totalEmissiveRadiance = vec3(1.0, 0.12, 0.08) * (uEmissiveBoost * 1.6);
          } else if (pEmissiveKind == 3) {
            totalEmissiveRadiance = vec3(1.0, 0.82, 0.55) * (uEmissiveBoost * 0.2);
          } else {
            totalEmissiveRadiance = vec3(0.0);
          }
          `,
        );
    };

    this.material = material;
  }

  /** 将共享调色板材质绑定到网格并释放原占位材质 */
  bindToMesh(mesh: THREE.Mesh): boolean {
    if (!normalizePaletteGeometry(mesh.geometry)) return false;
    const prev = mesh.material;
    if (prev !== this.material) {
      if (Array.isArray(prev)) {
        for (const m of prev) {
          if (m && m !== this.material) m.dispose();
        }
      } else if (prev) {
        prev.dispose();
      }
      mesh.material = this.material;
    }
    return true;
  }

  setEmissiveBoost(boost: number): void {
    this.uniforms.uEmissiveBoost.value = boost;
  }

  dispose(): void {
    this.texture.dispose();
    this.material.dispose();
  }
}
