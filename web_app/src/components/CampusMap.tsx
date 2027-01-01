import { BookOpen, Box, Compass, Info, Layers, LocateFixed, MapPinned, MessageSquarePlus, Minus, Plus, Search } from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type PointerEvent } from 'react';
import atlas, { type MapLandmark, type WalkingGuide } from 'virtual:campus-map';
import { getCategoryKey, getCategoryColor, getCategoryLabel } from '../constants';
import { CAMPUS_ASSET_REVISION, resolveAssetUrl } from '../engine/assetUrl';
import type { CameraViewpoint } from '../types';
import { campusHref, readCampusLink } from '../utils/campusLink';
import { matchesLandmark, normalizeSearch, searchRank } from '../utils/landmarkSearch';
import { loadTerrainContours, type TerrainContours } from '../utils/terrainContours';
import { ContributionModal } from './ContributionModal';
import { CampusGuide } from './CampusGuide';
import { ProjectAbout } from './ProjectAbout';
import { ShareCampusLink } from './ShareCampusLink';
import './CampusMap.css';

const { min, max, north_direction: north = [0, -1] } = atlas.bounds;
const width = max[0] - min[0];
const height = max[2] - min[2];
const centerX = min[0] + width / 2;
const centerZ = min[2] + height / 2;
const northAngle = Math.atan2(north[0], -north[1]) * 180 / Math.PI;
const keepWithin = (value: number, minValue: number, maxValue: number) => Math.max(minValue, Math.min(maxValue, value));
const campusView = { x: centerX, z: centerZ, zoom: 1 };
const shoupingOutline = atlas.shoupingOutline ?? [];
const backgroundWebP = resolveAssetUrl(`assets/minimap_bg.webp?rev=${CAMPUS_ASSET_REVISION}`);
const backgroundPng = resolveAssetUrl(`assets/minimap_bg.png?rev=${CAMPUS_ASSET_REVISION}`);

const revisions: Record<string, { version: string; text: string }> = {
  flag_platform_basketball: { version: 'v26', text: '六片篮球场、三片羽毛球场和足球场落在同一层，中间疏排种树。' },
  dorm_building_19: { version: 'v36', text: '校正升旗台对面低排宿舍的门窗、屋面与碰撞。' },
  jianjun_outdoor_basketball: { version: 'v26', text: '根据航拍补齐馆外两排五片篮球场。' },
  grade_two: { version: 'v26', text: '完善首层格栅、悬檐和转角通道，补出青少年邮局。' },
  west_gate_stone: { version: 'v37', text: '景石放在外侧圆形转盘，斜对后方两栋楼。' },
  youth_post_office: { version: 'v37', text: '邮局和门岗亭沿路相连，招牌朝校内。' },
  boys_dorm_two: { version: 'v37', text: '更正为女生宿舍四区，保留旧分享链接。' },
  xiangshan_hillside_platform_v37: { version: 'v37', text: '文科楼旁的山侧平台为试建，入口和外缘待核对。' },
  gate_paifang: { version: 'v25', text: '从中山广场望向校园牌坊的机位用于启动封面。' },
  xiaoyoumei_art_museum: { version: 'v38', text: '调整圆厅和音乐楼的位置，补建楼间连廊和临湖木平台。连廊接入楼层仍待核对。' },
  science_courts: { version: 'v27', text: '三片篮球场和长排球场共用连续水泥坪，场间补刷涂层。' },
  upper_plaza: { version: 'v37', text: '补齐男生三区上层广场铺装、西侧栏杆和第三饭堂窗檐。' },
  terrace_stairs: { version: 'v27', text: '参照等高线重整两侧草坡，保留六跑五平台与中央花坛。' },
};

function guideView(guide: WalkingGuide, index: number, reverse: boolean): CameraViewpoint {
  const [x, y, z] = guide.points[index];
  const step = reverse ? -1 : 1;
  const adjacent = guide.points[index + step] ?? guide.points[index - step];
  const sign = guide.points[index + step] ? 1 : -1;
  const vx = sign * (adjacent[0] - x);
  const vz = sign * (adjacent[2] - z);
  const unit = Math.hypot(vx, vz) || 1;
  return {
    position: [x, y + 1.65, z],
    target: [x + vx * 12 / unit, y + 0.9, z + vz * 12 / unit],
    mode: 'walk',
  };
}

function routeDistance(guide: WalkingGuide): number {
  return guide.points.reduce((total, point, index, path) => {
    const prev = path[index - 1];
    return prev ? total + Math.hypot(point[0] - prev[0], point[1] - prev[1], point[2] - prev[2]) : 0;
  }, 0);
}

function fitMapPoints(points: [number, number][]) {
  const xs = points.map(([x]) => x);
  const zs = points.map(([, z]) => z);
  const left = Math.min(...xs);
  const right = Math.max(...xs);
  const top = Math.min(...zs);
  const bottom = Math.max(...zs);
  return {
    x: (left + right) / 2, z: (top + bottom) / 2,
    zoom: keepWithin(Math.min(width / (right - left + 50), height / (bottom - top + 90)), 1, 12),
  };
}

function fitGuide(guide: WalkingGuide) {
  return fitMapPoints(guide.points.map(([x, , z]) => [x, z]));
}

export default function CampusMap() {
  const [initial] = useState(() => readCampusLink(window.location.href));
  const [selected, setSelected] = useState(() => atlas.landmarks.find(({ id }) => id === initial.place));
  const [guide, setGuide] = useState(() => atlas.guides.find(({ id }) => id === initial.route));
  const [tab, setTab] = useState<'places' | 'routes'>(initial.route ? 'routes' : 'places');
  const [dialog, setDialog] = useState<'contribution' | 'about' | 'guide' | null>(initial.guide ? 'guide' : null);
  const [background, setBackground] = useState(backgroundWebP);
  const [mapStatus, setMapStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [query, setQuery] = useState('');
  const [contoursEnabled, setContoursEnabled] = useState(initial.contours ?? false);
  const [contours, setContours] = useState<TerrainContours | null>(null);
  const [contoursError, setContoursError] = useState(false);
  const [reverse, setReverse] = useState(initial.reverse ?? false);
  const [view, setView] = useState(() => {
    if (guide) return fitGuide(guide);
    if (selected) return { x: selected.position[0], z: selected.position[2], zoom: 5 };
    return campusView;
  });
  const drag = useRef<{ id: number; x: number; y: number; started: boolean } | null>(null);
  const moved = useRef(false);
  const contentRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<SVGSVGElement>(null);
  const [mapPixels, setMapPixels] = useState({ width: 0, height: 0 });
  const matching = useMemo(() => {
    const search = normalizeSearch(query);
    const terms = search ? search.split(/\s+/) : [];
    const items = atlas.landmarks.filter((landmark) => matchesLandmark(landmark, terms));
    return search ? items.sort((a, b) => searchRank(a, search) - searchRank(b, search)) : items;
  }, [query]);

  const viewWidth = width / view.zoom;
  const viewHeight = height / view.zoom;
  const viewX = view.x - viewWidth / 2;
  const viewZ = view.z - viewHeight / 2;
  const mapScale = Math.min(mapPixels.width / viewWidth, mapPixels.height / viewHeight);
  const activeRevision = selected && revisions[selected.id];
  const showParkOutline = shoupingOutline.length > 0 &&
    (selected?.id === 'shouping_park_entrance' || selected?.id === 'shouping_deck' || guide?.id === 'shouping-park-entry');
  const stops = guide ? (reverse ? [...guide.stops].reverse() : guide.stops) : [];
  const showLabels = view.zoom >= 5 && !guide;
  const dot = (view.zoom >= 4 ? 5.5 : 6.7) / Math.sqrt(view.zoom);
  const step = (scale: number) => setView((current) => ({ ...current, zoom: keepWithin(current.zoom * scale, 1, 12) }));
  const contourLabels = useMemo(() => {
    if (!contoursEnabled || !contours || view.zoom < 4 || !mapScale) return [];
    const labels: { elevation: number; x: number; z: number }[] = [];
    const separation = 42 / mapScale;
    for (const { elevation, points } of contours.contours) {
      if (elevation % (contours.interval * 5) !== 0 || labels.some((label) => label.elevation === elevation)) continue;
      const point = points.find(([x, z]) => Math.abs(view.x - x) < viewWidth * 0.36 &&
        Math.abs(view.z - z) < viewHeight * 0.33 &&
        labels.every((label) => Math.hypot(label.x - x, label.z - z) > separation));
      if (point) labels.push({ elevation, x: point[0], z: point[1] });
    }
    return labels;
  }, [contours, contoursEnabled, mapScale, view, viewWidth, viewHeight]);

  useEffect(() => {
    const element = mapRef.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      setMapPixels({ width, height });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const href = campusHref({ view: 'map', place: selected?.id, route: guide?.id, reverse, contours: contoursEnabled });
    if (href !== window.location.href) window.history.replaceState(null, '', href);
  }, [contoursEnabled, guide, reverse, selected]);

  useEffect(() => {
    if (!contoursEnabled || contours) return;
    const request = new AbortController();
    loadTerrainContours(request.signal).then((data) => {
      if (!request.signal.aborted) setContours(data);
    }).catch(() => {
      if (request.signal.aborted) return;
      setContoursEnabled(false);
      setContoursError(true);
    });
    return () => request.abort();
  }, [contours, contoursEnabled]);

  useEffect(() => {
    const image = new Image();
    image.onload = () => setMapStatus('ready');
    image.onerror = () => {
      if (background === backgroundWebP) setBackground(backgroundPng);
      else setMapStatus('error');
    };
    image.src = background;
    return () => {
      image.onload = null;
      image.onerror = null;
    };
  }, [background]);

  function selectPlace(place: MapLandmark) {
    setSelected(place);
    setGuide(undefined);
    setTab('places');
    setView({ x: place.position[0], z: place.position[2], zoom: Math.max(5, view.zoom) });
    if (contentRef.current) contentRef.current.scrollTop = 0;
  }

  function selectGuide(route: WalkingGuide) {
    setSelected(undefined);
    setGuide(route);
    setReverse(false);
    setView(fitGuide(route));
    if (contentRef.current) contentRef.current.scrollTop = 0;
  }

  function startPan(event: PointerEvent<SVGSVGElement>) {
    if (event.button !== 0 || drag.current) return;
    moved.current = false;
    drag.current = { id: event.pointerId, x: event.clientX, y: event.clientY, started: false };
  }

  function pan(event: PointerEvent<SVGSVGElement>) {
    const source = drag.current;
    if (!source || source.id !== event.pointerId) return;
    if (!source.started) {
      if (Math.hypot(event.clientX - source.x, event.clientY - source.y) < 6) return;
      source.started = true;
      moved.current = true;
      event.currentTarget.setPointerCapture(event.pointerId);
    }
    const scale = event.currentTarget.getScreenCTM()?.a;
    if (!scale) return;
    const dx = (source.x - event.clientX) / scale;
    const dz = (source.y - event.clientY) / scale;
    setView((current) => ({ ...current, x: keepWithin(current.x + dx, min[0], max[0]), z: keepWithin(current.z + dz, min[2], max[2]) }));
    source.x = event.clientX;
    source.y = event.clientY;
  }

  function endPan(event: PointerEvent<SVGSVGElement>) {
    if (drag.current?.id === event.pointerId) drag.current = null;
  }

  return (
    <main className="campus-flat atlas-surface">
      <header className="campus-flat-header">
        <div className="atlas-brand">
          <span className="atlas-brand-mark"><MapPinned size={22} aria-hidden="true" /></span>
          <div><h1>漫游纪中</h1><p>校园平面图</p></div>
        </div>
        <div className="campus-flat-tools">
          <button type="button" className="atlas-button" onClick={() => setDialog('about')}
            aria-label="关于项目" title="关于项目" aria-haspopup="dialog">
            <Info size={16} aria-hidden="true" /><span className="campus-flat-toolbar-optional">关于项目 · </span>征图
          </button>
          <button type="button" className="atlas-button" onClick={() => setDialog('guide')}
            aria-label="使用攻略" aria-haspopup="dialog">
            <BookOpen size={16} aria-hidden="true" /><span><span className="campus-flat-toolbar-optional">使用</span>攻略</span>
          </button>
          <a className="atlas-button atlas-primary-button" aria-label="进入三维" href={campusHref({ place: selected?.id })}>
            <Box size={17} aria-hidden="true" /><span><span className="campus-flat-toolbar-optional">进入</span>三维</span>
          </a>
        </div>
      </header>
      <div className="campus-flat-layout">
        <section className="campus-flat-map" aria-label="校园平面图与缩放">
          <svg
            ref={mapRef}
            tabIndex={0}
            aria-label="校园地图。方向键平移，加号减号缩放"
            role="img"
            viewBox={`${viewX} ${viewZ} ${viewWidth} ${viewHeight}`}
            onPointerDown={startPan}
            onPointerMove={pan}
            onPointerUp={endPan}
            onPointerCancel={endPan}
            onPointerLeave={endPan}
            onKeyDown={(event) => {
              if (event.key === '+' || event.key === '=') step(1.4);
              else if (event.key === '-') step(1 / 1.4);
              else {
                const movements: Record<string, [number, number]> = {
                  ArrowLeft: [-0.1, 0], ArrowRight: [0.1, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1],
                };
                const offset = movements[event.key];
                if (!offset) return;
                setView((current) => ({
                  ...current,
                  x: keepWithin(current.x + offset[0] * viewWidth, min[0], max[0]),
                  z: keepWithin(current.z + offset[1] * viewHeight, min[2], max[2]),
                }));
              }
              event.preventDefault();
            }}
          >
            {mapStatus === 'ready' && (
              <image href={background} x={min[0]} y={min[2]} width={width} height={height}
                preserveAspectRatio="none" />
            )}
            {showParkOutline ? (
              <polygon className="campus-flat-park-outline" points={shoupingOutline.map((point) => point.join(',')).join(' ')}>
                <title>寿屏公园参考范围 · OpenStreetMap</title>
              </polygon>
            ) : null}
            {contoursEnabled && contours ? (
              <g className="campus-flat-contours" aria-hidden="true">
                {contours.contours.map(({ elevation, points }, index) => (
                  <polyline key={index} points={points.map((point) => point.join(',')).join(' ')}
                    strokeWidth={elevation % (contours.interval * 5) === 0 ? 1.4 : 0.7} />
                ))}
                {contourLabels.map(({ elevation, x, z }) => (
                  <text key={elevation} className="campus-flat-contour-label" x={x} y={z}
                    fontSize={12 / mapScale}>{elevation} 米</text>
                ))}
              </g>
            ) : null}
            {guide ? (
              <g aria-hidden="true">
                <polyline points={guide.points.map(([x, , z]) => `${x},${z}`).join(' ')} className="campus-flat-route-halo" />
                <polyline points={guide.points.map(([x, , z]) => `${x},${z}`).join(' ')} className="campus-flat-route-line" />
                {stops.map(({ index, name }, stopNumber) => {
                  const [x, , z] = guide.points[index];
                  return (
                    <g key={name}>
                      <circle cx={x} cy={z} r={3.7} fill="#174c42" stroke="#fff" strokeWidth={0.7} />
                      <text x={x} y={z + 0.35} className="campus-flat-stop-number">{stopNumber + 1}</text>
                    </g>
                  );
                })}
              </g>
            ) : null}
            {guide ? null : matching.map((place) => {
              const [x, , z] = place.position;
              const isSelected = selected?.id === place.id;
              return (
                <g
                  key={place.id}
                  aria-hidden="true"
                  className="campus-flat-point"
                  onClick={() => { if (!moved.current) selectPlace(place); }}
                >
                  <circle cx={x} cy={z} r={dot * 2} fill="transparent" />
                  <circle cx={x} cy={z} r={isSelected ? dot * 1.4 : dot} stroke={isSelected ? '#174c42' : '#356055'} strokeWidth={isSelected ? 1.3 : 0.7}
                    fill={isSelected ? '#fff' : getCategoryColor(getCategoryKey(place.category))} />
                  {isSelected || showLabels ? (
                    <text x={x + dot * 1.6} y={z + dot * 0.4} fontSize={dot * 2.5} className="campus-flat-label">{place.name}</text>
                  ) : null}
                </g>
              );
            })}
          </svg>
          {mapStatus === 'ready' ? null : (
            <p className="campus-flat-map-status" role="status">{mapStatus === 'loading' ? '正在加载校园底图…' : '校园底图暂时不可用'}</p>
          )}
          <div className="campus-flat-north" aria-label="北向">
            <svg width="30" height="30" viewBox="0 0 30 30" aria-hidden="true">
              <path d="M15 3 22 23 15 19 8 23Z" fill="currentColor" transform={`rotate(${northAngle} 15 15)`} />
            </svg>
            <span>北</span>
          </div>
          <div className="campus-flat-zoom">
            <button type="button" className="atlas-button atlas-icon-button" onClick={() => step(1.45)} disabled={view.zoom >= 12} aria-label="放大">
              <Plus size={20} aria-hidden="true" />
            </button>
            <button type="button" className="atlas-button atlas-icon-button" onClick={() => step(1 / 1.45)} disabled={view.zoom <= 1} aria-label="缩小">
              <Minus size={20} aria-hidden="true" />
            </button>
            <button type="button" className="atlas-button atlas-icon-button" onClick={() => setView(campusView)} aria-label="查看全校范围">
              <LocateFixed size={18} aria-hidden="true" />
            </button>
            <button type="button" className="atlas-button atlas-icon-button" aria-label="等高线" title="显示等高线"
              aria-pressed={contoursEnabled} onClick={() => { setContoursError(false); setContoursEnabled(!contoursEnabled); }}>
              <Layers size={18} aria-hidden="true" />
            </button>
          </div>
          {contoursEnabled || contoursError ? (
            <p className="campus-flat-contour-caption" role="status" title={contours?.source}>
              {contoursError ? '加载失败，点等高线重试' : contours ? `等高距 ${contours.interval} 米` : '正在加载等高线…'}
            </p>
          ) : null}
          <a className="campus-flat-attribution" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a>
        </section>

        <aside className="campus-flat-sidebar" aria-label="地标和步行路线">
          <nav className="campus-flat-tabs" aria-label="平面图工具">
            <button type="button" className="atlas-button" aria-pressed={tab === 'places'} onClick={() => { setTab('places'); setGuide(undefined); }}>地标</button>
            <button type="button" className="atlas-button" aria-pressed={tab === 'routes'} onClick={() => { setTab('routes'); setSelected(undefined); }}>步行导览</button>
          </nav>
          {tab === 'places' ? (
            <label className="campus-flat-search">
              <Search size={17} aria-hidden="true" />
              <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="搜索地点" aria-label="搜索地点" />
            </label>
          ) : null}
          <div ref={contentRef} className="campus-flat-content jz-scroll">
            {tab === 'places' ? (
              <>
                {selected ? (
                  <section className="campus-flat-detail" aria-labelledby="campus-map-selection">
                    <p>{getCategoryLabel(selected.category)}</p>
                    <h2 id="campus-map-selection">{selected.name}</h2>
                    <p>{selected.description}</p>
                    {activeRevision ? (
                      <details>
                        <summary>地图修订 · {activeRevision.version}</summary>
                        <p>{activeRevision.text}</p>
                      </details>
                    ) : null}
                    <div className="campus-flat-actions">
                      <a className="atlas-button atlas-primary-button" href={campusHref({ place: selected.id })}>
                        <Compass size={17} aria-hidden="true" /> 查看机位
                      </a>
                      <ShareCampusLink label="分享地点" href={() => campusHref({ view: 'map', place: selected.id, contours: contoursEnabled })} />
                      {showParkOutline ? (
                        <button type="button" className="atlas-button" onClick={() => setView(fitMapPoints(shoupingOutline))}>查看公园范围</button>
                      ) : null}
                      <button type="button" className="atlas-button" onClick={() => setDialog('contribution')} aria-haspopup="dialog"
                        title="补充资料或反馈纠错">
                        <MessageSquarePlus size={17} aria-hidden="true" /> 补充资料
                      </button>
                    </div>
                  </section>
                ) : null}
                {matching.length === 0 ? <p className="campus-flat-empty" role="status">没有找到匹配的地标</p> : (
                  <ul className="campus-flat-results">
                    {matching.map((place) => (
                      <li key={place.id}>
                        <button type="button" className="atlas-button" aria-current={selected?.id === place.id ? 'true' : undefined} onClick={() => selectPlace(place)}>
                          <span style={{ background: getCategoryColor(getCategoryKey(place.category)) }} aria-hidden="true" />
                          {place.name}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </>
            ) : (
              <>
                <div className="campus-flat-route-picker">
                  {atlas.guides.map((item) => (
                    <button key={item.id} type="button" className="atlas-button" aria-pressed={guide?.id === item.id} onClick={() => selectGuide(item)}>
                      {item.name}<small>约 {Math.round(routeDistance(item))} 米</small>
                    </button>
                  ))}
                </div>
                {guide ? (
                  <section className="campus-flat-detail" aria-labelledby="campus-guide-selected">
                    <h2 id="campus-guide-selected">{guide.name}</h2>
                    <p>{guide.note}</p>
                    <ol className="campus-flat-route-stops">
                      {stops.map(({ index, name }, stopNumber) => (
                        <li key={name}>
                          <span>{stopNumber + 1}</span>
                          <a className="atlas-button" href={campusHref({ route: guide.id, camera: guideView(guide, index, reverse), revision: CAMPUS_ASSET_REVISION, reverse })}>
                            {name}<Box size={15} aria-label="查看三维机位" />
                          </a>
                        </li>
                      ))}
                    </ol>
                    <div className="campus-flat-actions">
                      {stops[0] ? (
                        <a className="atlas-button atlas-primary-button" href={campusHref({
                          route: guide.id, camera: guideView(guide, stops[0].index, reverse), revision: CAMPUS_ASSET_REVISION, walk: true, reverse,
                        })}>从起点开始走</a>
                      ) : null}
                      <button type="button" className="atlas-button" onClick={() => setReverse(!reverse)}>反向查看</button>
                      {showParkOutline ? (
                        <button type="button" className="atlas-button" onClick={() => setView(fitMapPoints(shoupingOutline))}>查看公园范围</button>
                      ) : null}
                      <ShareCampusLink label="分享路线" href={() => campusHref({ view: 'map', route: guide.id, reverse, contours: contoursEnabled })} />
                    </div>
                  </section>
                ) : null}
              </>
            )}
          </div>
        </aside>
      </div>
      <CampusGuide open={dialog === 'guide'} onClose={() => setDialog(null)} />
      <ProjectAbout open={dialog === 'about'} onClose={() => setDialog(null)} onContribute={() => setDialog('contribution')} />
      <ContributionModal
        open={dialog === 'contribution'}
        initialLocation={selected?.name ?? ''}
        mapLandmarkId={selected?.id}
        onClose={() => setDialog(null)}
      />
    </main>
  );
}
