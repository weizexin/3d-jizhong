import { BookOpen, Info, Map, MapPinned, RotateCcw } from 'lucide-react';
import { resolveAssetUrl } from '../engine/assetUrl';
import { useAppStore } from '../store/useAppStore';
import './LoadingScreen.css';

const BYTES_PER_MB = 1_000_000;
const CAMPUS_COVER = resolveAssetUrl('assets/campus-cover-v25.jpg');

type LoadingScreenProps = {
  onOpenAbout: () => void;
  onOpenGuide: () => void;
  mapHref: string;
};

export function LoadingScreen({ onOpenAbout, onOpenGuide, mapHref }: LoadingScreenProps) {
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
    <div className="atlas-loading atlas-launch">
      <div className="atlas-launch-sheet">
        <header className="atlas-launch-heading">
          <span className="atlas-launch-mark"><MapPinned size={22} aria-hidden="true" /></span>
          <div>
            <h1>漫游纪中</h1>
            <p className="atlas-loading-subtitle">3D 校园地图</p>
          </div>
        </header>
        <figure className="atlas-loading-map">
          <img src={CAMPUS_COVER} alt="中山纪念中学校门牌坊与中山广场" width={1440} height={900} decoding="async" fetchPriority="low" />
        </figure>
        <div className="atlas-launch-controls">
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
                <strong aria-hidden="true">{percent}%</strong>
              </div>
              <progress className="atlas-progress" max={100} value={percent} aria-label="校园模型加载进度" />
              {download ? <small>{download}</small> : null}
            </div>
          )}
          <div className="atlas-launch-links">
            <button type="button" className="atlas-launch-about" aria-haspopup="dialog" onClick={onOpenGuide}>
              <BookOpen size={16} aria-hidden="true" /> 使用攻略
            </button>
            <a href={mapHref} className="atlas-launch-about">
              <Map size={15} aria-hidden="true" /> 校园平面图
            </a>
            <button type="button" className="atlas-launch-about" aria-haspopup="dialog" onClick={onOpenAbout}>
              <Info size={15} aria-hidden="true" /> 关于项目
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
