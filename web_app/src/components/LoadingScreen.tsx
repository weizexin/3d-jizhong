import { MapPinned, RotateCcw } from 'lucide-react';
import { resolveAssetUrl } from '../engine/assetUrl';
import { useAppStore } from '../store/useAppStore';

const BYTES_PER_MB = 1_000_000;
const CAMPUS_COVER = resolveAssetUrl('assets/campus-cover-v19.jpg');

export function LoadingScreen() {
  const phase = useAppStore((state) => state.phase);
  const progress = useAppStore((state) => state.progress);
  const label = useAppStore((state) => state.loadLabel);
  const loadedBytes = useAppStore((state) => state.loadedBytes);
  const totalBytes = useAppStore((state) => state.totalBytes);
  const errorMessage = useAppStore((state) => state.errorMessage);

  if (phase === 'ready') return null;

  const percent = Math.min(100, Math.max(0, Math.round(progress)));
  const download = totalBytes > 0
    ? `${(loadedBytes / BYTES_PER_MB).toFixed(1)} / ${(totalBytes / BYTES_PER_MB).toFixed(1)} MB`
    : null;

  return (
    <div className="atlas-loading">
      <div className="atlas-loading-copy">
        <span className="atlas-brand-mark atlas-loading-mark"><MapPinned size={23} aria-hidden="true" /></span>
        <h1>中山纪念中学</h1>
        <p className="atlas-loading-subtitle">翠亨校本部 · 3D 校园地图</p>
        {phase === 'error' ? (
          <div role="alert" className="atlas-load-error">
            <p>校园模型加载失败</p>
            {errorMessage ? <small>{errorMessage}</small> : null}
            <button type="button" className="atlas-button atlas-primary-button" onClick={() => window.location.reload()}>
              <RotateCcw size={17} aria-hidden="true" /> 重新加载
            </button>
          </div>
        ) : (
          <div className="atlas-loading-status">
            <div className="atlas-progress-label">
              <span>{label}</span>
              <strong>{percent}%</strong>
            </div>
            <progress className="atlas-progress" max={100} value={percent} aria-label="校园模型加载进度" />
            {download ? <small>{download}</small> : null}
          </div>
        )}
      </div>
      <div className="atlas-loading-map">
        <img src={CAMPUS_COVER} alt="中山纪念中学翠亨校本部三维鸟瞰" width={1440} height={900} decoding="async" fetchPriority="low" />
      </div>
    </div>
  );
}
