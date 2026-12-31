"""Restore the visible Small Ball Gym western link by exposing the current paved surface."""

from argparse import ArgumentParser
import json
from pathlib import Path

import numpy as np
from shapely import LineString, Point, Polygon
from shapely import constrained_delaunay_triangles, get_parts, prepare, union_all


def polygons(shape):
    if shape.geom_type == 'Polygon' and shape.area > 1e-10:
        yield shape
    elif shape.geom_type in {'GeometryCollection', 'MultiPolygon'}:
        for part in get_parts(shape):
            yield from polygons(part)


def cut_cover(part, footprint):
    positions = np.asarray(part['positions']).reshape(-1, 3)
    normals = np.asarray(part['normals']).reshape(-1, 3)
    indices = np.asarray(part['indices']).reshape(-1, 3)
    new_pos, new_norm = positions.tolist(), normals.tolist()
    new_faces = []
    modified = 0
    removed_area = 0

    for triangle in indices:
        bounds = positions[triangle]
        xz = bounds[:, [0, 2]]
        surface = Polygon(xz)
        if bounds[:, 1].max() > 1.5 or not footprint.intersects(surface):
            new_faces.append(triangle.tolist())
            continue
        if surface.area <= 1e-9:
            # Interior vertical faces of the parking-limit strips have no projected area.
            if all(footprint.contains(Point(point)) for point in xz):
                modified += 1
                continue
            new_faces.append(triangle.tolist())
            continue
        covered = surface.intersection(footprint).area
        if covered < 1e-8:
            new_faces.append(triangle.tolist())
            continue
        modified += 1
        removed_area += covered
        difference = surface.difference(footprint)
        basis = (xz[1:] - xz[0]).T
        inverse = np.linalg.inv(basis)
        orientation = np.linalg.det(basis)
        for remainder in polygons(difference):
            for face in get_parts(constrained_delaunay_triangles(remainder)):
                if face.area < 1e-10:
                    continue
                corners = np.asarray(face.exterior.coords[:3])
                turn = np.linalg.det((corners[1:] - corners[0]).T)
                if turn * orientation < 0:
                    corners = corners[::-1]
                result = []
                for x, z in corners:
                    u, v = inverse @ ([x, z] - xz[0])
                    weights = np.array([1 - u - v, u, v])
                    y = weights @ bounds[:, 1]
                    normal = weights @ normals[triangle]
                    length = np.linalg.norm(normal)
                    if length > 1e-6:
                        normal = normal / length
                    result.append(len(new_pos))
                    new_pos.append([x, y, z])
                    new_norm.append(normal.tolist())
                new_faces.append(result)

    if not modified:
        return None
    kept = sorted({i for face in new_faces for i in face})
    remap = {old: new for new, old in enumerate(kept)}
    return {
        **{key: part[key] for key in ['rel', 'index', 'mesh', 'name', 'position', 'material']},
        'positions': [n for i in kept for n in new_pos[i]],
        'normals': [n for i in kept for n in new_norm[i]],
        'indices': [remap[i] for face in new_faces for i in face],
        'removed_area_m2': round(removed_area, 3), 'modified_faces': modified,
    }


def clear_tree_from_road(part):
    vertices = np.asarray(part['positions']).reshape(-1, 3)
    faces = np.asarray(part['indices']).reshape(-1, 3)
    # One existing tree, rooted at XZ (-365.34, 112.48), stands inside the western connector.
    inside = ((vertices[:, 0] >= -368.35) & (vertices[:, 0] <= -361.95)
              & (vertices[:, 2] >= 108.8) & (vertices[:, 2] <= 116.35))
    if np.any(inside[faces].any(axis=1) != inside[faces].all(axis=1)):
        raise ValueError(f"The tree selection crosses a foliage triangle of {part['material']}")
    kept_faces = faces[~inside[faces].all(axis=1)]
    removed = len(faces) - len(kept_faces)
    if not removed:
        return None
    kept = np.unique(kept_faces)
    remap = np.full(len(vertices), -1, dtype=np.int32)
    remap[kept] = np.arange(len(kept))
    normals = np.asarray(part['normals']).reshape(-1, 3)
    return {
        **{key: part[key] for key in ['rel', 'index', 'mesh', 'name', 'position', 'material']},
        'positions': vertices[kept].ravel().tolist(),
        'normals': normals[kept].ravel().tolist(),
        'indices': remap[kept_faces].ravel().tolist(),
        'removed_area_m2': 0, 'modified_faces': removed,
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('geometry', type=Path)
    parser.add_argument('routes', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    geometry = json.loads(args.geometry.read_text())
    routes = json.loads(args.routes.read_text())['polylines']
    route_area = union_all([LineString(route['xz']).buffer(7) for route in routes])
    prepare(route_area)
    tiles = []
    for mesh in geometry['asphalt']:
        vertices = np.asarray(mesh['positions']).reshape(-1, 3)
        for ids in np.asarray(mesh['indices']).reshape(-1, 3):
            points = vertices[ids]
            if abs(points[:, 1]).max() > 1.25:
                continue
            tile = Polygon(points[:, [0, 2]])
            if tile.area > 1e-9 and route_area.intersects(tile):
                tiles.extend(polygons(route_area.intersection(tile)))
    # Cutting the exact asphalt footprint keeps both the existing shoulder and the asphalt edge intact.
    footprint = union_all(tiles, grid_size=1e-7)
    if not 650 < footprint.area < 1500:
        raise ValueError(f'Unexpected west link asphalt footprint: {footprint.area:.2f}')
    prepare(footprint)
    patches = []
    for cover in geometry['covers']:
        patch = clear_tree_from_road(cover) if cover['role'] == 'tree' else cut_cover(cover, footprint)
        if patch:
            patches.append(patch)
    args.output.write_text(json.dumps({'covers': patches, 'parking': geometry['parking']}, ensure_ascii=False))
    print(json.dumps({
        'asphalt_area_m2': round(footprint.area, 3),
        'covers': [{k: p[k] for k in ['material', 'removed_area_m2', 'modified_faces']} for p in patches],
        'removed_parking_objects': [obj['name'] for obj in geometry['parking']],
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
