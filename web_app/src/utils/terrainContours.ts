import { CAMPUS_ASSET_REVISION, resolveAssetUrl } from '../engine/assetUrl';

export interface TerrainContours {
  source: string;
  interval: number;
  contours: { elevation: number; points: [x: number, z: number][] }[];
}

function isTerrainContours(data: unknown): data is TerrainContours {
  if (!data || typeof data !== 'object') return false;
  const { source, interval, contours } = data as Partial<TerrainContours>;
  return typeof source === 'string' && typeof interval === 'number' && Number.isFinite(interval) && interval > 0
    && Array.isArray(contours) && contours.length > 0
    && contours.every((line) => line && Number.isFinite(line.elevation)
      && Array.isArray(line.points) && line.points.length >= 2
      && line.points.every((point) => Array.isArray(point) && point.length === 2 && point.every(Number.isFinite)));
}

export async function loadTerrainContours(signal: AbortSignal): Promise<TerrainContours> {
  const response = await fetch(resolveAssetUrl(`assets/terrain_contours.json?rev=${CAMPUS_ASSET_REVISION}`), { signal });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const data: unknown = await response.json();
  if (!isTerrainContours(data)) throw new Error('等高线数据格式错误');
  return data;
}
