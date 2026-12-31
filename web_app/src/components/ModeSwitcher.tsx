import { Camera, Compass, Footprints, Play, RotateCcw } from 'lucide-react';
import { useIsMobile } from '../hooks/useIsMobile';
import { useAppStore } from '../store/useAppStore';
import type { PlayerMode, WalkStatus } from '../types';

const MODES = [
  { key: 'orbit', label: '鸟瞰', shortcut: '2', icon: Compass },
  { key: 'walk', label: '步行', shortcut: '1', icon: Footprints },
  { key: 'tour', label: '巡游', shortcut: '3', icon: Play },
] satisfies { key: PlayerMode; label: string; shortcut: string; icon: typeof Compass }[];

const WALK_STATUS_LABEL = {
  loading: '正在准备步行…',
  error: '步行加载失败，请再次尝试',
  unavailable: '这个地标暂无可用的步行落点',
} satisfies Record<NonNullable<WalkStatus>, string>;

export function ModeSwitcher({ walkStatus }: { walkStatus: WalkStatus }) {
  const isMobile = useIsMobile();
  const mode = useAppStore((state) => state.mode);
  const setMode = useAppStore((state) => state.setMode);
  const resetToGate = useAppStore((state) => state.resetToGate);
  const capturePhoto = useAppStore((state) => state.capturePhoto);
  const tourStep = useAppStore((state) => state.tourStep);

  return (
    <div className={`atlas-mode-dock ${isMobile ? 'is-mobile' : ''}`}>
      <nav className="atlas-surface atlas-mode-switcher" aria-label="漫游方式">
        {MODES.map(({ key, label, shortcut, icon: Icon }) => (
          <button key={key} type="button" className="atlas-button atlas-mode-button" aria-pressed={mode === key} aria-keyshortcuts={isMobile ? undefined : shortcut} onClick={() => setMode(key)}>
            <Icon size={17} aria-hidden="true" />
            <span>{label}</span>
            {isMobile ? null : <kbd aria-hidden="true">{shortcut}</kbd>}
          </button>
        ))}
        <div className="atlas-mode-actions">
          <button type="button" className="atlas-button atlas-icon-button" onClick={resetToGate} aria-label="回到校门" title="回到校门">
            <RotateCcw size={17} aria-hidden="true" />
          </button>
          <button type="button" className="atlas-button atlas-icon-button" onClick={capturePhoto} aria-label="拍摄明信片" title="拍摄明信片">
            <Camera size={17} aria-hidden="true" />
          </button>
        </div>
      </nav>
      {walkStatus ? (
        <p className="atlas-surface atlas-tour-step" role="status">
          {WALK_STATUS_LABEL[walkStatus]}
        </p>
      ) : null}
      {mode === 'tour' && tourStep ? (
        <p className="atlas-surface atlas-tour-step" aria-live="polite">第 {tourStep.index + 1} 站 <strong>{tourStep.name}</strong></p>
      ) : null}
    </div>
  );
}
