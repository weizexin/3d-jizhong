"""Reveal the two low asphalt branches beside the old science courts."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path

import numpy as np
from shapely import LineString, Polygon, box, prepare, union_all

clipper = import_module('cut-small-gym-west-road-cover')
ROUTE_IDS = {'东04/1', '东09/1', '东11/1'}
LOW_ROAD_LEVELS = (-0.22, 0.20)
SEARCH_HALF_WIDTH = 6.0


def asphalt_footprint(roads, corridors):
    tiles = []
    prepare(corridors)
    xmin, zmin, xmax, zmax = corridors.bounds
    for mesh in roads:
        vertices = np.asarray(mesh['positions']).reshape(-1, 3)
        faces = np.asarray(mesh['indices']).reshape(-1, 3)
        for face in vertices[faces]:
            low, high = face.min(axis=0), face.max(axis=0)
            if low[0] > xmax or high[0] < xmin or low[2] > zmax or high[2] < zmin:
                continue
            if low[1] < LOW_ROAD_LEVELS[0] or high[1] > LOW_ROAD_LEVELS[1]:
                continue
            plan = Polygon(face[:, (0, 2)])
            if plan.area > 1e-8 and corridors.intersects(plan):
                tiles.extend(clipper.polygons(plan.intersection(corridors)))
    return union_all(tiles, grid_size=1e-7)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('geometry', type=Path)
    parser.add_argument('routes', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    geometry = json.loads(args.geometry.read_text())
    routes = json.loads(args.routes.read_text())['polylines']
    selected = {row['segment_id']: row for row in routes if row.get('segment_id') in ROUTE_IDS}
    if selected.keys() != ROUTE_IDS:
        raise ValueError(f'Missing confirmed roads: {ROUTE_IDS - selected.keys()}')
    areas = {
        route: LineString(row['xz']).buffer(SEARCH_HALF_WIDTH)
        for route, row in selected.items()
    }
    # Stop at the historic terrace. The asphalt under the terrace is not a surface route.
    areas['东11/1'] = areas['东11/1'].intersection(box(-93, -31, -38.9, -14))
    corridors = union_all(list(areas.values()))
    footprint = asphalt_footprint(geometry['roads'], corridors)
    if not 550 < footprint.area < 1450:
        raise ValueError(f'Unexpected asphalt footprint: {footprint.area:.1f} square metres')
    for route, row in selected.items():
        centerline = LineString(row['xz']).intersection(areas[route])
        if centerline.intersection(footprint).length < centerline.length / 2:
            raise ValueError(f'Existing low asphalt covers too little of {route}')
    prepare(footprint)
    parts = []
    for position, mesh in enumerate(geometry['terrain']):
        if mesh['material'] != '校园 · 草木':
            parts.append(None)
            continue
        cover = {
            **mesh, 'rel': 'zones/zone_01_heritage_core.glb',
            'index': None, 'mesh': None, 'name': '校园轮廓 · 近似边界',
            'position': position,
        }
        parts.append(clipper.cut_cover(cover, footprint))
    changed = [patch for patch in parts if patch]
    if len(changed) != 1:
        raise ValueError(f'Expected one grass primitive, got {len(changed)}')
    stats = {key: changed[0][key] for key in ('removed_area_m2', 'modified_faces')}
    with args.output.open('x') as output:
        json.dump({'checksum': geometry['checksum'], 'parts': parts}, output, ensure_ascii=False)
    print(json.dumps({'asphalt_m2': round(footprint.area, 2), **stats}, ensure_ascii=False))


if __name__ == '__main__':
    main()
