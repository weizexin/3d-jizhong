import { getCategoryKey, getCategoryLabel, getZoneLabel, getZoneMarker } from '../constants';
import type { Landmark } from '../types';

const LANDMARK_SEARCH_ALIASES: Record<string, readonly string[]> = {
  xiaoyoumei_art_museum: ['艺术厅', '艺术堂', '藝術堂', '萧友梅艺术厅', '音乐厅', '音乐楼', '白顶楼', '木平台', '临湖木廊'],
  west_gate_stone: ['西门', '西门转盘'],
  third_canteen: ['三饭', '三饭堂'],
  grade_two: ['新综合楼', '综合楼'],
  junior_academy: ['旧高二学堂'],
  student_canteen_two: ['二饭', '第二饭堂', '第二食堂'],
  planetarium_sundial: ['天象馆旁日冕', '天象馆旁日晷'],
  jianjun_gym: ['建军篮球馆', '建军球馆'],
  jianjun_outdoor_basketball: ['建军篮球馆外', '室外篮球场'],
  dorm_building_19: ['19栋', '升旗台宿舍', '女生宿舍旁'],
};

export function normalizeSearch(value: string): string {
  return value.normalize('NFKC').toLowerCase().trim();
}

export function matchesLandmark(
  item: Pick<Landmark, 'id' | 'name' | 'category' | 'zone' | 'description' | 'search_aliases'>,
  terms: string[],
): boolean {
  if (terms.length === 0) return true;
  const category = getCategoryKey(item.category);
  const text = normalizeSearch([
    item.name, item.category, getCategoryLabel(category), item.description,
    getZoneLabel(item.zone), getZoneMarker(item.zone).label,
    ...(LANDMARK_SEARCH_ALIASES[item.id] ?? []),
    ...(item.search_aliases ?? []),
  ].join(' '));
  return terms.every((term) => text.includes(term));
}

export function searchRank(item: Pick<Landmark, 'id' | 'name' | 'search_aliases'>, query: string) {
  if (!query) return 0;
  const name = normalizeSearch(item.name);
  const aliases = [...(LANDMARK_SEARCH_ALIASES[item.id] ?? []), ...(item.search_aliases ?? [])].map(normalizeSearch);
  if (name === query) return 0;
  if (aliases.includes(query)) return 1;
  if (name.includes(query)) return 2;
  return aliases.some(alias => alias.includes(query)) ? 3 : 4;
}
