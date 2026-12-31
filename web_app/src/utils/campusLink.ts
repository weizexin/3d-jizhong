import type { CameraViewpoint, PlayerMode } from '../types';

export interface CampusLink {
  view?: 'map';
  contours?: boolean;
  guide?: boolean;
  place?: string;
  route?: string;
  camera?: CameraViewpoint;
  revision?: string;
  walk?: boolean;
  reverse?: boolean;
}

function validId(value: string | null): string | undefined {
  return value && /^[a-z\d_-]{1,80}$/.test(value) ? value : undefined;
}

function readMode(value: string | null): PlayerMode | undefined {
  if (value === 'orbit' || value === 'tour' || value === 'walk') return value;
}

export function readCampusLink(href: string): CampusLink {
  const { searchParams } = new URL(href);
  const fields = searchParams.get('camera')?.split(',') ?? [];
  let camera: CameraViewpoint | undefined;
  if (fields.length === 6 && fields.every((field) => /^-?\d{1,6}(\.\d{1,4})?$/.test(field))) {
    const [x, y, z, tx, ty, tz] = fields.map(Number);
    camera = { position: [x, y, z], target: [tx, ty, tz], mode: readMode(searchParams.get('mode')) };
  }
  return {
    view: searchParams.get('view') === 'map' ? 'map' : undefined,
    guide: searchParams.get('guide') === '1',
    contours: searchParams.get('contours') === '1',
    place: validId(searchParams.get('place')),
    route: validId(searchParams.get('route')),
    revision: validId(searchParams.get('rev')),
    camera,
    walk: searchParams.get('walk') === '1' && camera?.mode === 'walk',
    reverse: searchParams.get('direction') === 'reverse',
  };
}

export function campusHref({ view, contours, place, route, camera, revision, walk, reverse }: CampusLink = {}): string {
  const url = new URL(window.location.pathname, window.location.origin);
  if (view) url.searchParams.set('view', view);
  if (view === 'map' && contours) url.searchParams.set('contours', '1');
  if (place) url.searchParams.set('place', place);
  if (route) url.searchParams.set('route', route);
  if (route && reverse) url.searchParams.set('direction', 'reverse');
  if (camera) {
    const values = [...camera.position, ...camera.target].map((coord) => coord.toFixed(3));
    url.searchParams.set('camera', values.join(','));
    if (camera.mode) url.searchParams.set('mode', camera.mode);
  }
  if (revision) url.searchParams.set('rev', revision);
  if (walk && camera?.mode === 'walk') url.searchParams.set('walk', '1');
  return url.href;
}
