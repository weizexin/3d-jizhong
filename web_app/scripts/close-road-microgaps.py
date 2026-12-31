"""Close two quantization cracks inside the north road, using its v22 footprint."""

from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path
from struct import pack, unpack
import sys
from tempfile import TemporaryDirectory

import bpy
from shapely import Polygon, box, constrained_delaunay_triangles, get_parts, union_all
from shapely.geometry.polygon import orient

AREAS = ((-136.7943, 178.9262), (-134.291, 178.60286))
LOCAL = box(-141, 175, -131, 183)
ROAD = '复核路网 · 沥青路面'
LAYERS = (
    (Path('zones/zone_02_campus_modern.glb'), ROAD),
    (Path('colliders/campus_collider.glb'), ROAD + '碰撞'),
)


def road_triangles(layout, helper, path, name, scratch):
    document, binary = helper.read_glb(path.read_bytes())
    active = layout.nodes_in_scene(document)
    selected = {index for index in active if layout.source(document, index) == name}
    if not selected:
        raise ValueError(f'No named asphalt mesh in {path}: {name}')
    scene, objects = layout.embedded_meshes(helper, document, binary, selected, scratch)
    faces = []
    for obj in objects:
        vertices = [tuple(vertex.co) for vertex in obj.data.vertices]
        obj.data.calc_loop_triangles()
        for face in obj.data.loop_triangles:
            points = [vertices[index] for index in face.vertices]
            if max(point[2] for point in points) < 4:
                continue
            outline = Polygon([point[:2] for point in points])
            if outline.area > 1e-9 and outline.intersects(LOCAL):
                faces.append((outline, points))
    bpy.data.scenes.remove(scene)
    if not faces:
        raise ValueError(f'No upper road triangles within the inspection footprint of {path}')
    return document, binary, faces


def float32(value):
    return unpack('<f', pack('<f', value))[0]


def select_gap(current, previous):
    coverage = union_all([polygon for polygon, _ in current])
    baseline = union_all([polygon for polygon, _ in previous]).intersection(LOCAL)
    around_probes = union_all([box(x-.22, y-.22, x+.22, y+.22) for x, y in AREAS])
    gaps = []
    for polygon in get_parts(baseline.difference(coverage)):
        if polygon.area < 1e-8 or not polygon.intersects(around_probes):
            continue
        if not isinstance(polygon, Polygon) or polygon.area > .055 or polygon.distance(LOCAL.boundary) < .02:
            raise ValueError('Target gap extends beyond the expected local asphalt seam')
        heights = [
            point[2] for triangle, points in current if triangle.distance(polygon) < .012
            for point in points
        ]
        if not heights or max(heights) - min(heights) > 1e-6:
            raise ValueError('Target crack is no longer surrounded by the same level asphalt')
        if polygon.intersection(coverage).area > 1e-10:
            raise ValueError('A repair would overlap existing road triangles')
        gaps.append((polygon, heights[0]))
    if not 2 <= len(gaps) <= 6 or not .01 <= sum(p.area for p, _ in gaps) <= .10:
        raise ValueError('The asphalt gaps do not match the verified defects')
    return gaps


def add_view(document, payload, data, target):
    while len(payload) % 4:
        payload.append(0)
    index = len(document['bufferViews'])
    document['bufferViews'].append({
        'buffer': 0,
        'byteOffset': len(payload),
        'byteLength': len(data),
        'target': target,
    })
    payload.extend(data)
    return index


def add_accessor(document, view, component_type, count, kind, **other):
    index = len(document['accessors'])
    document['accessors'].append({
        'bufferView': view, 'componentType': component_type, 'count': count, 'type': kind, **other,
    })
    return index


def attach_faces(document, binary, name, gaps):
    scene = document['scenes'][document['scene']]
    [mesh_node] = [document['nodes'][index] for index in scene['nodes']
                   if document['nodes'][index].get('name') == name]
    if set(mesh_node) & {'matrix', 'rotation', 'translation', 'scale'}:
        raise ValueError('Expected the calibrated asphalt to have identity world transform')
    primitives = document['meshes'][mesh_node['mesh']]['primitives']
    [original] = primitives
    vertices, indices, existing = [], [], {}
    for polygon, height in gaps:
        triangles = get_parts(constrained_delaunay_triangles(polygon))
        if abs(sum(face.area for face in triangles) - polygon.area) > 1e-9:
            raise ValueError('The triangulated repair does not fill its exact footprint')
        for triangle in triangles:
            for x, y in list(orient(triangle, sign=1).exterior.coords)[:-1]:
                point = (float32(x), float32(height), float32(-y))
                if point not in existing:
                    existing[point] = len(vertices)
                    vertices.append(point)
                indices.append(existing[point])

    payload = bytearray(binary)
    data = b''.join(pack('<fff', *point) for point in vertices)
    positions = add_accessor(document, add_view(document, payload, data, 34962), 5126, len(vertices), 'VEC3',
        min=[min(row) for row in zip(*vertices)], max=[max(row) for row in zip(*vertices)])
    normals = add_accessor(document, add_view(document, payload, pack('<fff', 0, 1, 0) * len(vertices), 34962),
        5126, len(vertices), 'VEC3')
    face_list = add_accessor(document,
        add_view(document, payload, pack(f'<{len(indices)}H', *indices), 34963), 5123, len(indices), 'SCALAR')
    primitive = {'attributes': {'POSITION': positions, 'NORMAL': normals}, 'indices': face_list, 'mode': 4}
    if 'material' in original:
        primitive['material'] = original['material']
    primitives.append(primitive)
    while len(payload) % 4:
        payload.append(0)
    document['buffers'][0]['byteLength'] = len(payload)
    return payload


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('reference_v22', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('scripts', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    sys.path.insert(0, str(args.scripts.resolve()))
    helper = import_module('rotate-heritage-halls')
    layout = import_module('relocate-qingling-square')
    codec = import_module('compact-campus-glb')
    args.output.mkdir()
    layers = []
    with TemporaryDirectory(dir=args.output) as temp:
        for relative, name in LAYERS:
            workspace = Path(temp)
            document, binary, current = road_triangles(layout, helper, args.source / relative, name, workspace / 'current.glb')
            _, _, previous = road_triangles(layout, helper, args.reference_v22 / relative, name, workspace / 'reference.glb')
            layers.append((relative, name, document, binary, select_gap(current, previous)))
        left, right = layers[0][-1], layers[1][-1]
        assert len(left) == len(right) and all(a.equals_exact(b, 1e-7) and abs(y-z) < 1e-7
            for (a, y), (b, z) in zip(left, right)), 'Visible and collision footprints must match exactly'
        for relative, name, document, binary, gaps in layers:
            body = attach_faces(document, binary[8:], name, gaps)
            destination = args.output / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open('xb') as output:
                output.write(codec.write_glb(document, body))
            print(f'{relative}: {len(gaps)} exact gap components, {sum(g.area for g, _ in gaps):.7f} m², '
                  f'Y {gaps[0][1]:.7f} m')
if __name__ == '__main__':
    main()
