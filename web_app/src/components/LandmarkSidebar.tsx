import { ChevronDown, Search, X } from 'lucide-react';
import { useEffect, useId, useMemo, useRef, useState } from 'react';
import {
  CATEGORY_ORDER,
  getCategoryColor,
  getCategoryKey,
  getCategoryLabel,
  getZoneLabel,
  getZoneMarker,
} from '../constants';
import { useIsMobile } from '../hooks/useIsMobile';
import { useAppStore } from '../store/useAppStore';
import type { Landmark } from '../types';

const LANDMARK_SEARCH_ALIASES: Record<string, readonly string[]> = {
  grade_two: ['新综合楼', '综合楼'],
  junior_academy: ['旧高二学堂'],
  student_canteen_two: ['二饭', '第二饭堂', '第二食堂'],
  planetarium_sundial: ['天象馆旁日冕', '天象馆旁日晷'],
};

function normalizeSearch(value: string) {
  return value.normalize('NFKC').toLowerCase();
}

export function LandmarkSidebar() {
  const isMobile = useIsMobile();
  const landmarks = useAppStore((state) => state.landmarks);
  const selected = useAppStore((state) => state.selectedLandmark);
  const selectLandmark = useAppStore((state) => state.selectLandmark);
  const landmarkPanel = useAppStore((state) => state.landmarkPanel);
  const setLandmarkPanel = useAppStore((state) => state.setLandmarkPanel);
  const [query, setQuery] = useState('');
  const [collapsedGroups, setCollapsedGroups] = useState<string[]>([]);
  const [collapsedSearchGroups, setCollapsedSearchGroups] = useState<string[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const sheetRef = useRef<HTMLElement>(null);
  const groupId = useId();
  const searchQuery = normalizeSearch(query).trim();
  const searching = searchQuery.length > 0;

  const groups = useMemo(() => {
    const byCategory = new Map(
      CATEGORY_ORDER.map((category) => [category, [] as Landmark[]] as const),
    );
    const terms = searchQuery ? searchQuery.split(/\s+/) : [];

    for (const item of landmarks) {
      const category = getCategoryKey(item.category);
      if (terms.length > 0) {
        const text = normalizeSearch([
          item.name, item.category, getCategoryLabel(category), item.description,
          getZoneLabel(item.zone), getZoneMarker(item.zone).label,
          ...(LANDMARK_SEARCH_ALIASES[item.id] ?? []),
        ].join(' '));
        if (!terms.every((term) => text.includes(term))) continue;
      }
      byCategory.get(category)?.push(item);
    }
    return Array.from(byCategory, ([category, items]) => ({ category, items }))
      .filter(({ items }) => items.length > 0);
  }, [landmarks, searchQuery]);
  const matchCount = groups.reduce((count, group) => count + group.items.length, 0);
  const open = landmarkPanel === 'landmarks' && landmarks.length > 0;

  useEffect(() => {
    if (open && !isMobile) inputRef.current?.focus();
  }, [open, isMobile]);

  useEffect(() => {
    const sheet = sheetRef.current;
    const viewport = window.visualViewport;
    if (!open || !isMobile || !sheet || !viewport) return;

    // 手机软键盘可能只缩小可视区域，把抽屉留在键盘上方。
    const fitSheet = () => {
      const inset = Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop);
      sheet.style.bottom = inset > 0 ? `${inset}px` : '';
      sheet.style.maxHeight = inset > 0 ? `min(55vh, ${viewport.height}px)` : '';
    };
    fitSheet();
    viewport.addEventListener('resize', fitSheet);
    viewport.addEventListener('scroll', fitSheet);
    return () => {
      viewport.removeEventListener('resize', fitSheet);
      viewport.removeEventListener('scroll', fitSheet);
    };
  }, [isMobile, open]);

  if (!open) return null;

  const updateQuery = (value: string) => {
    setQuery(value);
    setCollapsedSearchGroups([]);
    if (listRef.current) listRef.current.scrollTop = 0;
  };

  const searchBox = (
    <div className="shrink-0 px-3 pb-2 pt-2">
      <div className="atlas-search-field">
        <Search aria-hidden="true" className="pointer-events-none absolute left-3 h-4 w-4" />
        <input
          ref={inputRef}
          type="text"
          role="searchbox"
          inputMode="search"
          aria-label="搜索地标"
          autoComplete="off"
          value={query}
          onChange={(event) => updateQuery(event.target.value)}
          placeholder="搜地标、分类或简介"
          className={`w-full min-w-0 select-text rounded-lg bg-transparent py-2 pl-9 pr-11 outline-none placeholder:text-[#5f736d] ${isMobile ? 'min-h-11 text-base' : 'text-xs'}`}
        />
        {query && (
          <button
            type="button"
            aria-label="清除搜索"
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => {
              updateQuery('');
              inputRef.current?.focus();
            }}
            className="absolute inset-y-0 right-0 grid w-11 place-items-center rounded-r-lg"
          >
            <X aria-hidden="true" className="h-4 w-4" />
          </button>
        )}
      </div>
    </div>
  );

  const listContent = (onPick: (landmark: Landmark) => void) => {
    if (matchCount === 0) {
      return <p className="px-3 py-5 text-center text-sm">没有找到匹配的地标</p>;
    }

    const collapsed = searching ? collapsedSearchGroups : collapsedGroups;
    const setCollapsed = searching ? setCollapsedSearchGroups : setCollapsedGroups;
    return groups.map((group) => {
      const { category } = group;
      const expanded = !collapsed.includes(category);
      const listId = `${groupId}-${category}`;
      return (
        <div key={category} className="mb-2 last:mb-0">
          <h3>
            <button
              type="button"
              aria-expanded={expanded}
              aria-controls={listId}
              onClick={() => setCollapsed((current) =>
                current.includes(category)
                  ? current.filter((item) => item !== category)
                  : [...current, category],
              )}
              className={`flex w-full items-center gap-2 atlas-landmark-group rounded-md px-2.5 py-1.5 text-left text-sm ${isMobile ? 'min-h-11' : ''}`}
            >
              <span aria-hidden="true" className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: getCategoryColor(category) }} />
              <span className="flex-1 tracking-wide">{getCategoryLabel(category)}</span>
              <span aria-label={`${group.items.length} 处地标`} className="px-1.5 py-0.5 text-xs tabular-nums">
                {group.items.length}
              </span>
              <ChevronDown aria-hidden="true" className={`h-3.5 w-3.5 shrink-0 transition-transform ${expanded ? '' : '-rotate-90'}`} />
            </button>
          </h3>
          <ul id={listId} hidden={!expanded} className="mt-0.5 space-y-0.5">
            {group.items.map((landmark) => {
              const active = selected?.id === landmark.id;
              const zone = getZoneMarker(landmark.zone);
              return (
                <li key={landmark.id}>
                  <button
                    type="button"
                    onClick={() => onPick(landmark)}
                    aria-current={active ? 'true' : undefined}
                    className="atlas-landmark-row"
                  >
                    <span className="tracking-wide">{landmark.name}</span>
                    <span className="atlas-panel-note flex items-center gap-1.5">
                      <span aria-hidden="true" className="h-1.5 w-1.5 shrink-0 rounded-full" style={{ backgroundColor: zone.color }} />
                      {zone.label}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      );
    });
  };

  return (
    <>
      {isMobile ? (
        <div className="atlas-panel-backdrop" onClick={() => setLandmarkPanel('none')} aria-hidden="true" />
      ) : null}
      <aside ref={sheetRef} id="atlas-landmarks" aria-labelledby="atlas-landmarks-title" className={`atlas-surface atlas-landmark-panel ${isMobile ? 'is-mobile' : ''}`}>
        <div className="atlas-panel-heading">
          <div>
            <h2 id="atlas-landmarks-title">校园地标</h2>
            <p role="status" className="atlas-panel-note">{searching ? `找到 ${matchCount} 处` : `共 ${landmarks.length} 处地标`}</p>
          </div>
          <button type="button" className="atlas-button atlas-icon-button" onClick={() => setLandmarkPanel('none')} aria-label="关闭地标列表">
            <X size={17} aria-hidden="true" />
          </button>
        </div>
        {searchBox}
        <div ref={listRef} className="atlas-landmark-list jz-scroll jz-sheet-scroll">
          {listContent(selectLandmark)}
        </div>
      </aside>
    </>
  );
}
