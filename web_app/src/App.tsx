import { useEffect, useRef, useState } from 'react';
import { CampusGuide } from './components/CampusGuide';
import { ContributionModal } from './components/ContributionModal';
import { CampusRecovery } from './components/ErrorBoundary';
import { FloatingLabels } from './components/FloatingLabels';
import { LandmarkCard } from './components/LandmarkCard';
import { LandmarkSidebar } from './components/LandmarkSidebar';
import { LoadingScreen } from './components/LoadingScreen';
import { Minimap } from './components/Minimap';
import { MobileControls } from './components/MobileControls';
import { ModeSwitcher } from './components/ModeSwitcher';
import { PhotoComparison } from './components/PhotoComparison';
import { PhotoFrameModal } from './components/PhotoFrameModal';
import { ProjectAbout } from './components/ProjectAbout';
import { TopBar } from './components/TopBar';
import { WalkHints } from './components/WalkHints';
import { WorldEngine } from './engine/WorldEngine';
import { CAMPUS_ASSET_REVISION } from './engine/assetUrl';
import { useAppStore } from './store/useAppStore';
import type { WalkStatus } from './types';
import { campusHref, readCampusLink } from './utils/campusLink';

export default function App() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [contextLost, setContextLost] = useState(false);
  const [entry] = useState(() => readCampusLink(window.location.href));
  const [dialog, setDialog] = useState<'contribution' | 'about' | 'guide' | null>(() =>
    entry.guide ? 'guide' : null);
  const phase = useAppStore((state) => state.phase);
  const toast = useAppStore((state) => state.toast);
  const engine = useAppStore((state) => state.engine);
  const audioEnabled = useAppStore((state) => state.audioEnabled);
  const selectedLandmark = useAppStore((state) => state.selectedLandmark);
  const [walkStatus, setWalkStatus] = useState<WalkStatus>(null);
  const [referencePhoto, setReferencePhoto] = useState<File | null>(null);
  const referenceFile = useRef<HTMLInputElement>(null);
  const flatMap = campusHref({
    view: 'map', place: selectedLandmark?.id ?? entry.place,
    route: selectedLandmark ? undefined : entry.route, reverse: entry.reverse,
  });

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    const engine = new WorldEngine(container, {
      onProgress: (progress, label, loadedBytes, totalBytes) => {
        useAppStore.getState().setProgress(progress * 100, label, loadedBytes, totalBytes);
      },
      onLandmarkSelect: (landmark) => {
        useAppStore.getState().selectLandmark(landmark, { fly: false });
      },
      onReady: () => {
        const data = engine.getData();
        const store = useAppStore.getState();
        if (data) {
          store.setLandmarks(data.landmarks, data.world_bounds);
          const place = data.landmarks.find(({ id }) => id === entry.place);
          const viewApplied = entry.camera ? engine.showCameraViewpoint(entry.camera) : false;
          if (place) {
            store.selectLandmark(place, { fly: false });
            if (!viewApplied) engine.showCameraViewpoint({ position: place.camera_pos, target: place.camera_target, mode: 'orbit' });
          }
          if (entry.camera && viewApplied) {
            if (entry.revision && entry.revision !== CAMPUS_ASSET_REVISION) store.showToast('正在用现行模型打开旧版机位');
            if (entry.walk) engine.walkFromViewpoint(entry.camera);
          } else if (entry.camera || (entry.place && !place)) {
            store.showToast('链接中的地点或机位暂不可用');
          }
        }
        store.setReady();
      },
      onError: (message) => {
        useAppStore.getState().setError(message);
      },
      onContextLost: setContextLost,
      onZoneStatus: (zone, status) => {
        useAppStore.getState().setZoneStatus(zone, status);
      },
      onFps: (fps) => {
        useAppStore.getState().setFps(fps);
      },
      onModeChange: (mode) => {
        useAppStore.getState().applyModeFromEngine(mode);
      },
      onTourStep: (index, name) => {
        useAppStore.getState().setTourStep(index, name);
      },
      onWalkStatus: setWalkStatus,
      onWalkRecovery: (local) => {
        const store = useAppStore.getState();
        if (local) store.showToast('已回到附近安全地面');
        else store.showToast(store.mode === 'orbit' ? '未找到安全地面，已切回鸟瞰' : '已回到校门安全起点');
      },
    });

    const store = useAppStore.getState();
    engine.setQualityPreset(store.qualityPreset);
    store.setEngine(engine);
    engine.init().catch((error) => {
      console.error('[App] 引擎初始化失败', error);
    });

    return () => {
      useAppStore.getState().setEngine(null);
      engine.dispose();
    };
  }, [entry]);

  useEffect(() => {
    engine?.setAudioEnabled(audioEnabled);
  }, [engine, audioEnabled]);

  useEffect(() => {
    engine?.setSelectedLandmark(selectedLandmark);
  }, [engine, selectedLandmark]);

  useEffect(() => {
    engine?.setUiInputBlocked(dialog !== null);
  }, [engine, dialog]);

  useEffect(() => {
    if (phase !== 'ready' || engine?.isMobile || contextLost || dialog) return;

    const handleShortcut = (event: KeyboardEvent) => {
      if (event.repeat || event.isComposing || event.defaultPrevented ||
          event.altKey || event.ctrlKey || event.metaKey) return;
      const target = event.target;
      if (event.key !== 'Escape' && target instanceof HTMLElement &&
          (target.isContentEditable || target.closest('input, textarea, select, [role="textbox"]'))) return;

      const store = useAppStore.getState();
      switch (event.key.toLowerCase()) {
        case '1': store.setMode('walk'); break;
        case '2': store.setMode('orbit'); break;
        case '3': store.setMode('tour'); break;
        case '?': setDialog('guide'); break;
        case 'm': store.toggleAudio(); break;
        case 'l': store.toggleLabels(); break;
        case 'r': store.resetToGate(); break;
        case 'escape':
          if (store.photoDataUrl) store.closePhoto();
          else if (referencePhoto) setReferencePhoto(null);
          else if (store.landmarkPanel !== 'none') store.setLandmarkPanel('none');
          else return;
          break;
        default: return;
      }
      event.preventDefault();
    };

    window.addEventListener('keydown', handleShortcut);
    return () => window.removeEventListener('keydown', handleShortcut);
  }, [engine, phase, contextLost, dialog, referencePhoto]);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => {
      useAppStore.getState().clearToast();
    }, 3200);
    return () => window.clearTimeout(timer);
  }, [toast]);

  return (
    <div className="relative h-full w-full overflow-hidden bg-[#163c37]">
      <main ref={containerRef} aria-label="三维校园" className="absolute inset-0" />

      {phase === 'ready' ? (
        <>
          <FloatingLabels />
          <TopBar
            onOpenContribution={() => setDialog('contribution')}
            onOpenAbout={() => setDialog('about')}
            onOpenGuide={() => setDialog('guide')}
            onChooseReference={() => referenceFile.current?.click()}
            mapHref={flatMap}
          />
          <LandmarkSidebar />
          <LandmarkCard />
          <Minimap />
          {!contextLost ? <MobileControls /> : null}
          <WalkHints />
          <ModeSwitcher walkStatus={walkStatus} />
          <PhotoFrameModal />
          {referencePhoto ? <PhotoComparison photo={referencePhoto} onClose={() => setReferencePhoto(null)} /> : null}
          <input
            ref={referenceFile}
            type="file"
            accept="image/jpeg,image/png,image/webp,image/avif"
            aria-label="选择本地对照照片"
            hidden
            onChange={(event) => {
              const file = event.currentTarget.files?.[0];
              event.currentTarget.value = '';
              if (file) setReferencePhoto(file);
            }}
          />
        </>
      ) : null}

      <ProjectAbout open={dialog === 'about'} onClose={() => setDialog(null)} onContribute={() => setDialog('contribution')} />

      <ContributionModal
        open={dialog === 'contribution'}
        initialLocation={selectedLandmark?.name ?? ''}
        onClose={() => setDialog(null)}
      />

      <CampusGuide open={dialog === 'guide'} onClose={() => setDialog(null)} />
      <LoadingScreen onOpenAbout={() => setDialog('about')} onOpenGuide={() => setDialog('guide')} mapHref={flatMap} />

      {contextLost ? (
        <CampusRecovery title="校园画面暂时中断" description="正在等待图形环境恢复，也可以重新加载校园。" />
      ) : null}

      {toast ? (
        <div role="status" className="atlas-surface pointer-events-none fixed left-1/2 top-24 z-50 -translate-x-1/2 rounded-lg px-4 py-2 text-sm">
          {toast}
        </div>
      ) : null}
    </div>
  );
}
