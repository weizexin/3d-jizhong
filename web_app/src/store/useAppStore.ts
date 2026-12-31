import { create } from 'zustand';
import type { WorldEngine } from '../engine/WorldEngine';
import { detectMobile } from '../hooks/useIsMobile';
import type {
  Landmark,
  PlayerMode,
  QualityPreset,
  TimeOfDayKey,
  WorldBounds,
  ZoneId,
  ZoneStatus,
} from '../types';

export type AppPhase = 'loading' | 'ready' | 'error';
type LandmarkPanel = 'none' | 'landmarks' | 'detail';

export const WALK_SPEED_RANGE = { min: 0.5, max: 2, step: 0.05, initial: 1 } as const;

interface AppState {
  phase: AppPhase;
  progress: number;
  loadLabel: string;
  loadedBytes: number;
  totalBytes: number;
  errorMessage: string | null;

  landmarks: Landmark[];
  worldBounds: WorldBounds | null;

  mode: PlayerMode;
  timeOfDay: TimeOfDayKey;
  qualityPreset: QualityPreset;
  walkSpeedMultiplier: number;
  freeLook: boolean;
  showLabels: boolean;
  audioEnabled: boolean;
  fps: number;
  zoneStatus: Record<ZoneId, ZoneStatus>;
  selectedLandmark: Landmark | null;
  tourStep: { index: number; name: string } | null;
  photoDataUrl: string | null;
  toast: string | null;

  landmarkPanel: LandmarkPanel;
  showMap: boolean;

  /** 引擎实例（非响应式数据，仅用于派发动作） */
  engine: WorldEngine | null;

  setEngine: (engine: WorldEngine | null) => void;
  setProgress: (progress: number, label: string, loadedBytes?: number, totalBytes?: number) => void;
  setReady: () => void;
  setError: (message: string) => void;
  setLandmarks: (landmarks: Landmark[], bounds: WorldBounds) => void;
  setMode: (mode: PlayerMode) => void;
  applyModeFromEngine: (mode: PlayerMode) => void;
  setTimeOfDay: (key: TimeOfDayKey) => void;
  setQualityPreset: (preset: QualityPreset) => void;
  setFreeLook: (enabled: boolean) => void;
  setWalkSpeedMultiplier: (multiplier: number) => void;
  toggleLabels: () => void;
  toggleAudio: () => void;
  setFps: (fps: number) => void;
  setZoneStatus: (zone: ZoneId, status: ZoneStatus) => void;
  selectLandmark: (landmark: Landmark, options?: { fly?: boolean }) => void;
  clearSelection: () => void;
  walkToLandmark: (landmark: Landmark) => void;
  resetToGate: () => void;
  capturePhoto: () => void;
  closePhoto: () => void;
  setTourStep: (index: number, name: string) => void;
  showToast: (message: string) => void;
  clearToast: () => void;
  setLandmarkPanel: (panel: LandmarkPanel) => void;
  toggleMap: () => void;
}

export const useAppStore = create<AppState>((set, get) => ({
  phase: 'loading',
  progress: 0,
  loadLabel: '正在准备校园模型…',
  loadedBytes: 0,
  totalBytes: 0,
  errorMessage: null,

  landmarks: [],
  worldBounds: null,

  mode: 'orbit',
  timeOfDay: 'sunset',
  qualityPreset: detectMobile() ? 'balanced' : 'ultra',
  walkSpeedMultiplier: WALK_SPEED_RANGE.initial,
  freeLook: false,
  showLabels: true,
  audioEnabled: false,
  fps: 0,
  zoneStatus: {
    zone_01_heritage_core: 'loading',
    zone_02_campus_modern: 'idle',
    zone_03_foliage: 'idle',
  },
  selectedLandmark: null,
  tourStep: null,
  photoDataUrl: null,
  toast: null,

  landmarkPanel: 'none',
  showMap: !detectMobile(),

  engine: null,

  setEngine: (engine) => {
    engine?.setFreeLook(get().freeLook);
    engine?.setWalkSpeedMultiplier(get().walkSpeedMultiplier);
    set({ engine });
  },

  setProgress: (progress, label, loadedBytes = 0, totalBytes = 0) =>
    set({ progress, loadLabel: label, loadedBytes, totalBytes }),

  setReady: () => set({ phase: 'ready', progress: 100 }),

  setError: (message) => set({ phase: 'error', errorMessage: message }),

  setLandmarks: (landmarks, bounds) => set({ landmarks, worldBounds: bounds }),

  setMode: (mode) => {
    get().engine?.setMode(mode);
  },

  applyModeFromEngine: (mode) =>
    set((state) => ({ mode, tourStep: mode === 'tour' ? state.tourStep : null })),

  setTimeOfDay: (key) => {
    set({ timeOfDay: key });
    get().engine?.setTimeOfDay(key);
  },

  setQualityPreset: (preset) => {
    set({ qualityPreset: preset });
    get().engine?.setQualityPreset(preset);
  },

  setWalkSpeedMultiplier: (multiplier) => {
    if (!Number.isFinite(multiplier)) return;
    const walkSpeedMultiplier = Math.min(WALK_SPEED_RANGE.max, Math.max(WALK_SPEED_RANGE.min, multiplier));
    set({ walkSpeedMultiplier });
    get().engine?.setWalkSpeedMultiplier(walkSpeedMultiplier);
  },

  setFreeLook: (enabled) => {
    get().engine?.setFreeLook(enabled);
    set({ freeLook: enabled });
  },

  toggleLabels: () => set((state) => ({ showLabels: !state.showLabels })),

  toggleAudio: () => {
    const next = !get().audioEnabled;
    set({ audioEnabled: next });
    // 在点击事件同步链中直接触发，兼容 iOS Safari AudioContext 自动播放解锁策略
    get().engine?.setAudioEnabled(next);
  },

  setFps: (fps) => set({ fps }),

  setZoneStatus: (zone, status) =>
    set((state) => ({ zoneStatus: { ...state.zoneStatus, [zone]: status } })),

  selectLandmark: (landmark, { fly = true } = {}) => {
    set({ selectedLandmark: landmark, landmarkPanel: 'detail' });
    if (fly && get().mode !== 'walk') get().engine?.flyToLandmark(landmark);
  },

  clearSelection: () => set((state) => ({
    selectedLandmark: null,
    landmarkPanel: state.landmarkPanel === 'detail' ? 'none' : state.landmarkPanel,
  })),

  walkToLandmark: (landmark) => {
    set({ selectedLandmark: landmark });
    get().engine?.walkToLandmark(landmark);
  },

  resetToGate: () => {
    get().clearSelection();
    get().engine?.resetToGate();
  },

  capturePhoto: () => {
    const engine = get().engine;
    if (!engine) return;
    try {
      const dataUrl = engine.captureScreenshot();
      set({ photoDataUrl: dataUrl });
    } catch (error) {
      console.error('[App] 截图失败', error);
      set({ toast: '拍照失败，请稍后重试' });
    }
  },

  closePhoto: () => set({ photoDataUrl: null }),

  setTourStep: (index, name) => set({ tourStep: { index, name } }),

  showToast: (message) => set({ toast: message }),

  clearToast: () => set({ toast: null }),

  setLandmarkPanel: (panel) => set((state) => ({
    landmarkPanel: panel,
    selectedLandmark: state.landmarkPanel === 'detail' && panel !== 'detail' ? null : state.selectedLandmark,
  })),

  toggleMap: () => set((state) => ({ showMap: !state.showMap })),
}));
