import { useEffect, useRef, useState } from 'react';
import { ContributionModal } from './components/ContributionModal';
import { CampusRecovery } from './components/ErrorBoundary';
import { FloatingLabels } from './components/FloatingLabels';
import { LandmarkCard } from './components/LandmarkCard';
import { LandmarkSidebar } from './components/LandmarkSidebar';
import { LoadingScreen } from './components/LoadingScreen';
import { Minimap } from './components/Minimap';
import { MobileControls } from './components/MobileControls';
import { ModeSwitcher } from './components/ModeSwitcher';
import { PhotoFrameModal } from './components/PhotoFrameModal';
import { ProjectAbout } from './components/ProjectAbout';
import { TopBar } from './components/TopBar';
import { WalkHints } from './components/WalkHints';
import { WorldEngine } from './engine/WorldEngine';
import { useAppStore } from './store/useAppStore';
import type { WalkStatus } from './types';

export default function App() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [contextLost, setContextLost] = useState(false);
  const [dialog, setDialog] = useState<'contribution' | 'about' | null>(null);
  const phase = useAppStore((state) => state.phase);
  const toast = useAppStore((state) => state.toast);
  const engine = useAppStore((state) => state.engine);
  const audioEnabled = useAppStore((state) => state.audioEnabled);
  const selectedLandmark = useAppStore((state) => state.selectedLandmark);
  const [walkStatus, setWalkStatus] = useState<WalkStatus>(null);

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
        if (data) {
          useAppStore.getState().setLandmarks(data.landmarks, data.world_bounds);
        }
        useAppStore.getState().setReady();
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
  }, []);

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
        case 'm': store.toggleAudio(); break;
        case 'l': store.toggleLabels(); break;
        case 'r': store.resetToGate(); break;
        case 'escape':
          if (store.photoDataUrl) store.closePhoto();
          else if (store.landmarkPanel !== 'none') store.setLandmarkPanel('none');
          else return;
          break;
        default: return;
      }
      event.preventDefault();
    };

    window.addEventListener('keydown', handleShortcut);
    return () => window.removeEventListener('keydown', handleShortcut);
  }, [engine, phase, contextLost, dialog]);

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
          />
          <LandmarkSidebar />
          <LandmarkCard />
          <Minimap />
          {!contextLost ? <MobileControls /> : null}
          <WalkHints />
          <ModeSwitcher walkStatus={walkStatus} />
          <PhotoFrameModal />
        </>
      ) : null}

      <ContributionModal
        open={dialog === 'contribution'}
        initialLocation={selectedLandmark?.name ?? ''}
        onClose={() => setDialog(null)}
      />

      <ProjectAbout open={dialog === 'about'} onClose={() => setDialog(null)} />

      <LoadingScreen onOpenAbout={() => setDialog('about')} />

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
