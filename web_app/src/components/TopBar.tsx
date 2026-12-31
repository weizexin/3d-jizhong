import { Check, Eye, EyeOff, ImagePlus, Map, MapPinned, Moon, Search, SlidersHorizontal, Sun, Sunrise, Sunset, Volume2, VolumeX, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ZONE_ORDER, ZONE_SHORT_LABELS } from '../constants';
import { TIME_OF_DAY_ORDER, TIME_OF_DAY_PRESETS } from '../engine/timeOfDay';
import { useAppStore, WALK_SPEED_RANGE } from '../store/useAppStore';
import type { QualityPreset, TimeOfDayKey, ZoneStatus } from '../types';

const TIME_ICONS = { morning: Sunrise, noon: Sun, sunset: Sunset, night: Moon } satisfies Record<TimeOfDayKey, typeof Sun>;
const QUALITY_OPTIONS: { value: QualityPreset; label: string }[] = [
  { value: 'smooth', label: '流畅' },
  { value: 'balanced', label: '均衡' },
  { value: 'ultra', label: '高清' },
];
const ZONE_STATUS_LABEL: Record<ZoneStatus, string> = {
  idle: '等待加载',
  loading: '加载中',
  ready: '已就绪',
  error: '加载失败',
};

function ViewSettings({ onClose }: { onClose: () => void }) {
  const timeOfDay = useAppStore((state) => state.timeOfDay);
  const setTimeOfDay = useAppStore((state) => state.setTimeOfDay);
  const quality = useAppStore((state) => state.qualityPreset);
  const setQuality = useAppStore((state) => state.setQualityPreset);
  const walkSpeedMultiplier = useAppStore((state) => state.walkSpeedMultiplier);
  const setWalkSpeedMultiplier = useAppStore((state) => state.setWalkSpeedMultiplier);
  const audioEnabled = useAppStore((state) => state.audioEnabled);
  const toggleAudio = useAppStore((state) => state.toggleAudio);
  const fps = useAppStore((state) => state.fps);
  const zoneStatus = useAppStore((state) => state.zoneStatus);
  const AudioIcon = audioEnabled ? Volume2 : VolumeX;
  const firstControlRef = useRef<HTMLButtonElement>(null);

  useEffect(() => firstControlRef.current?.focus(), []);

  return (
    <section id="atlas-view-settings" className="atlas-surface atlas-settings jz-sheet-scroll" aria-labelledby="atlas-settings-title">
      <div className="atlas-panel-heading">
        <h2 id="atlas-settings-title">场景设置</h2>
        <button ref={firstControlRef} type="button" className="atlas-button atlas-icon-button" onClick={onClose} aria-label="关闭场景设置">
          <X size={17} aria-hidden="true" />
        </button>
      </div>

      <fieldset className="atlas-settings-field">
        <legend>光照时段</legend>
        <div className="atlas-choices atlas-choices-time">
          {TIME_OF_DAY_ORDER.map((key) => {
            const Icon = TIME_ICONS[key];
            const preset = TIME_OF_DAY_PRESETS[key];
            return (
              <button key={key} type="button" className="atlas-button" onClick={() => setTimeOfDay(key)} aria-pressed={timeOfDay === key} title={preset.subtitle}>
                <Icon size={17} aria-hidden="true" />
                {preset.label}
              </button>
            );
          })}
        </div>
      </fieldset>

      <fieldset className="atlas-settings-field">
        <legend>画质</legend>
        <div className="atlas-choices">
          {QUALITY_OPTIONS.map(({ value, label }) => (
            <button key={value} type="button" className="atlas-button" onClick={() => setQuality(value)} aria-pressed={quality === value}>
              {label}
            </button>
          ))}
        </div>
      </fieldset>

      <div className="atlas-walk-speed">
        <div className="atlas-walk-speed-heading">
          <label htmlFor="atlas-walk-speed">步行速度</label>
          <output htmlFor="atlas-walk-speed" aria-hidden="true">{walkSpeedMultiplier}×</output>
        </div>
        <input
          id="atlas-walk-speed"
          type="range"
          min={WALK_SPEED_RANGE.min}
          max={WALK_SPEED_RANGE.max}
          step={WALK_SPEED_RANGE.step}
          value={walkSpeedMultiplier}
          aria-valuetext={`${walkSpeedMultiplier} 倍`}
          onChange={(event) => setWalkSpeedMultiplier(event.currentTarget.valueAsNumber)}
        />
      </div>

      <div className="atlas-settings-toggles">
        <button type="button" className="atlas-button" onClick={toggleAudio} aria-pressed={audioEnabled}>
          <AudioIcon size={16} aria-hidden="true" /> 环境音
        </button>
      </div>

      <div className="atlas-settings-status">
        {ZONE_ORDER.map((zone) => (
          <span className="atlas-zone-status" key={zone} data-status={zoneStatus[zone]}>
            {zoneStatus[zone] === 'ready' ? <Check size={12} aria-hidden="true" /> : <span className="atlas-status-dot" aria-hidden="true" />}
            <span>{ZONE_SHORT_LABELS[zone]}</span>
            <span className="sr-only">{ZONE_STATUS_LABEL[zoneStatus[zone]]}</span>
          </span>
        ))}
        {fps > 0 ? <span className="ml-auto tabular-nums">{fps} FPS</span> : null}
      </div>

      <details className="atlas-source-details">
        <summary>模型与资料来源</summary>
        <p>校园底模 <a href="https://github.com/Candy-985/modeling" target="_blank" rel="noreferrer">Candy-985/modeling</a></p>
        <p>网页模型与漫游引擎 <a href="https://github.com/Sulflower314/3d-jizhong" target="_blank" rel="noreferrer">Sulflower314/3d-jizhong</a></p>
        <p>教学楼修订来自 v50 校园工程。兰溪湖和桥线依据迁移包的定位资料。地图底稿包含 <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap 贡献者</a>数据。</p>
        <p>小地图等高线来自随附地形格网。第三饭堂与理科楼的相对高程按校友核对值用于三维场坪和石阶。</p>
      </details>
    </section>
  );
}

export function TopBar({ onOpenContribution }: { onOpenContribution: () => void }) {
  const landmarkPanel = useAppStore((state) => state.landmarkPanel);
  const setLandmarkPanel = useAppStore((state) => state.setLandmarkPanel);
  const showMap = useAppStore((state) => state.showMap);
  const toggleMap = useAppStore((state) => state.toggleMap);
  const showLabels = useAppStore((state) => state.showLabels);
  const toggleLabels = useAppStore((state) => state.toggleLabels);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const settingsButtonRef = useRef<HTMLButtonElement>(null);
  const landmarksOpen = landmarkPanel === 'landmarks';
  const LabelIcon = showLabels ? Eye : EyeOff;

  const closeSettings = () => {
    setSettingsOpen(false);
    settingsButtonRef.current?.focus();
  };

  return (
    <header className="atlas-topbar" onKeyDown={(event) => {
      if (settingsOpen && event.key === 'Escape') {
        event.preventDefault();
        closeSettings();
      }
    }}>
      <div className="atlas-surface atlas-toolbar">
        <div className="atlas-brand">
          <span className="atlas-brand-mark"><MapPinned size={21} aria-hidden="true" /></span>
          <div>
            <h1>中山纪念中学</h1>
            <p>3D 校园地图</p>
          </div>
        </div>
        <nav className="atlas-tools" aria-label="校园地图工具">
          <button type="button" className="atlas-button" aria-label="搜索地标" aria-expanded={landmarksOpen} aria-controls={landmarksOpen ? 'atlas-landmarks' : undefined} onClick={() => {
            setSettingsOpen(false);
            setLandmarkPanel(landmarksOpen ? 'none' : 'landmarks');
          }}>
            <Search size={17} aria-hidden="true" /> <span>地标</span>
          </button>
          <button type="button" className="atlas-button" aria-label="小地图" aria-pressed={showMap} onClick={toggleMap}>
            <Map size={17} aria-hidden="true" /> <span>小地图</span>
          </button>
          <button type="button" className="atlas-button" aria-label="地标标签" aria-pressed={showLabels}
            title={showLabels ? '隐藏地标标签' : '显示地标标签'} onClick={toggleLabels}>
            <LabelIcon size={17} aria-hidden="true" /> <span>标签</span>
          </button>
          <button type="button" className="atlas-button atlas-contribution-entry" aria-haspopup="dialog" aria-label="补充资料" onClick={() => {
            setSettingsOpen(false);
            onOpenContribution();
          }}>
            <ImagePlus size={17} aria-hidden="true" /> <span>补充资料</span>
          </button>
          <button ref={settingsButtonRef} type="button" className="atlas-button" aria-label="场景设置" aria-expanded={settingsOpen} aria-controls={settingsOpen ? 'atlas-view-settings' : undefined} onClick={() => {
            if (settingsOpen) {
              closeSettings();
            } else {
              setLandmarkPanel('none');
              setSettingsOpen(true);
            }
          }}>
            <SlidersHorizontal size={17} aria-hidden="true" /> <span>设置</span>
          </button>
        </nav>
      </div>
      {settingsOpen ? (
        <>
          <div className="atlas-menu-backdrop" onClick={closeSettings} aria-hidden="true" />
          <ViewSettings onClose={closeSettings} />
        </>
      ) : null}
    </header>
  );
}
