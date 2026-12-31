import { getCategoryKey, getCategoryLabel, getZoneLabel, getZoneMarker } from '../constants';
import type { Landmark } from '../types';

const LANDMARK_SEARCH_ALIASES: Record<string, readonly string[]> = {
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
