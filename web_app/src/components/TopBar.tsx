import { BookOpen, Check, ChevronRight, Eye, EyeOff, Image, Info, Map, MapPinned, MessageSquarePlus, Moon, Pause, Play, Search, SlidersHorizontal, Sun, Sunrise, Sunset, Volume2, VolumeX, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useIsMobile } from '../hooks/useIsMobile';
import { useBackgroundMusic } from '../hooks/useBackgroundMusic';
import { ZONE_ORDER, ZONE_SHORT_LABELS } from '../constants';
import { CAMPUS_ASSET_REVISION } from '../engine/assetUrl';
import { TIME_OF_DAY_ORDER, TIME_OF_DAY_PRESETS } from '../engine/timeOfDay';
import { useAppStore, WALK_SPEED_RANGE } from '../store/useAppStore';
import type { QualityPreset, TimeOfDayKey, ZoneStatus } from '../types';
import { campusHref } from '../utils/campusLink';
import { ShareCampusLink } from './ShareCampusLink';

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

function ViewSettings({ onClose, onOpenAbout, onChooseReference, music }: {
  onClose: () => void; onOpenAbout: () => void; onChooseReference: () => void;
  music: ReturnType<typeof useBackgroundMusic>;
}) {
  const timeOfDay = useAppStore((state) => state.timeOfDay);
  const setTimeOfDay = useAppStore((state) => state.setTimeOfDay);
  const quality = useAppStore((state) => state.qualityPreset);
  const setQuality = useAppStore((state) => state.setQualityPreset);
  const walkSpeedMultiplier = useAppStore((state) => state.walkSpeedMultiplier);
  const setWalkSpeedMultiplier = useAppStore((state) => state.setWalkSpeedMultiplier);
  const audioEnabled = useAppStore((state) => state.audioEnabled);
  const toggleAudio = useAppStore((state) => state.toggleAudio);
  const showLabels = useAppStore((state) => state.showLabels);
  const toggleLabels = useAppStore((state) => state.toggleLabels);
  const fps = useAppStore((state) => state.fps);
  const zoneStatus = useAppStore((state) => state.zoneStatus);
  const AudioIcon = audioEnabled ? Volume2 : VolumeX;
  const isMobile = useIsMobile();
  const freeLook = useAppStore((state) => state.freeLook);
  const setFreeLook = useAppStore((state) => state.setFreeLook);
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

      {!isMobile ? (
        <fieldset className="atlas-settings-field">
          <legend>步行视角</legend>
          <div className="atlas-choices">
            <button type="button" className="atlas-button" aria-pressed={!freeLook} onClick={() => setFreeLook(false)}>按住拖动</button>
            <button type="button" className="atlas-button" aria-pressed={freeLook} onClick={() => setFreeLook(true)}>鼠标自由环顾</button>
          </div>
        </fieldset>
      ) : null}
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

      <fieldset className="atlas-settings-field">
        <legend>声音</legend>
        <button type="button" className="atlas-button atlas-sound-toggle" onClick={toggleAudio} aria-pressed={audioEnabled}>
          <AudioIcon size={16} aria-hidden="true" /> 环境音
        </button>
        {music.tracks?.length ? (
          <div className="atlas-music">
            <label htmlFor="atlas-music-track">背景音乐</label>
            <div className="atlas-music-row">
              <select id="atlas-music-track" value={music.selected?.id ?? ''} onChange={(event) => music.choose(event.currentTarget.value)}>
                {music.tracks.map((track) => <option key={track.id} value={track.id}>{track.label}</option>)}
              </select>
              <button type="button" className="atlas-button" onClick={music.toggle} aria-label={music.active ? '暂停背景音乐' : '播放背景音乐'}>
                {music.active ? <Pause size={16} aria-hidden="true" /> : <Play size={16} aria-hidden="true" />}
                {music.active ? '暂停' : '播放'}
              </button>
            </div>
            <div className="atlas-music-volume">
              <label htmlFor="atlas-music-volume">音乐音量</label>
              <input id="atlas-music-volume" type="range" min={0} max={1} step={0.05} value={music.volume}
                aria-valuetext={`${Math.round(music.volume * 100)}%`}
                onChange={(event) => music.changeVolume(event.currentTarget.valueAsNumber)} />
            </div>
            {music.playback === 'loading' ? <p role="status">正在加载音乐…</p> : null}
            {music.playback === 'error' ? <p role="status">音乐暂时无法播放，请再试一次。</p> : null}
          </div>
        ) : null}
      </fieldset>

      <div className="atlas-settings-toggles">
        <button type="button" className="atlas-button atlas-settings-label-toggle" onClick={toggleLabels} aria-pressed={showLabels}>
          <Eye size={16} aria-hidden="true" /> 地标标签
        </button>
        <ShareCampusLink label="分享当前机位" href={() => {
          const { engine, selectedLandmark } = useAppStore.getState();
          const camera = engine?.getCameraViewpoint();
          return camera ? campusHref({ place: selectedLandmark?.id, camera, revision: CAMPUS_ASSET_REVISION }) : null;
        }} />
        <button type="button" className="atlas-button" onClick={() => { onChooseReference(); onClose(); }}>
          <Image size={16} aria-hidden="true" /> 对照本地实拍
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

      <button type="button" className="atlas-button atlas-project-open" aria-haspopup="dialog" onClick={onOpenAbout}>
        <Info size={16} aria-hidden="true" />
        关于项目
        <ChevronRight size={15} aria-hidden="true" />
      </button>
    </section>
  );
}

export function TopBar({ onOpenContribution, onOpenAbout, onChooseReference, onOpenGuide, mapHref }: {
  onOpenContribution: () => void;
  onOpenAbout: () => void;
  onChooseReference: () => void;
  onOpenGuide: () => void;
  mapHref: string;
}) {
  const landmarkPanel = useAppStore((state) => state.landmarkPanel);
  const setLandmarkPanel = useAppStore((state) => state.setLandmarkPanel);
  const showMap = useAppStore((state) => state.showMap);
  const toggleMap = useAppStore((state) => state.toggleMap);
  const showLabels = useAppStore((state) => state.showLabels);
  const toggleLabels = useAppStore((state) => state.toggleLabels);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const music = useBackgroundMusic(settingsOpen);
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
            <h1>漫游纪中</h1>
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
            <MapPinned size={17} aria-hidden="true" /> <span>小地图</span>
          </button>
          <a className="atlas-button" href={mapHref} aria-label="校园平面图" title="校园平面图">
            <Map size={17} aria-hidden="true" /> <span>平面图</span>
          </a>
          <button type="button" className="atlas-button atlas-toolbar-label-toggle" aria-label="地标标签" aria-pressed={showLabels}
            title={showLabels ? '隐藏地标标签' : '显示地标标签'} onClick={toggleLabels}>
            <LabelIcon size={17} aria-hidden="true" /> <span>标签</span>
          </button>
          <button type="button" className="atlas-button atlas-contribution-entry" aria-haspopup="dialog" aria-label="补充资料" onClick={() => {
            setSettingsOpen(false);
            onOpenContribution();
          }}>
            <MessageSquarePlus size={17} aria-hidden="true" /> <span>补充资料</span>
          </button>
          <button type="button" className="atlas-button atlas-guide-entry" aria-haspopup="dialog" aria-label="使用攻略" onClick={() => {
            setSettingsOpen(false);
            onOpenGuide();
          }}><BookOpen size={17} aria-hidden="true" /> <span>攻略</span></button>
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
          <ViewSettings music={music} onClose={closeSettings} onOpenAbout={onOpenAbout} onChooseReference={onChooseReference} />
        </>
      ) : null}
    </header>
  );
}
