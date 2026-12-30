"""Bring upstream paving and planting beds into the calibrated new science hall.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python transplant-science-courtyard.py -- CURRENT_ASSETS UPSTREAM_ACADEMIES_GLB OUTPUT_ASSETS
"""

from argparse import ArgumentParser
from copy import deepcopy
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True

glb = import_module('rotate-heritage-halls')
layout = import_module('relocate-qingling-square')
compact = import_module('compact-campus-glb')
graft = import_module('connect-heritage-gate').graft
PrismMesh = import_module('v50-science').Mesh

RENDER = Path('zones/academies_v50.glb')
COLLIDER = Path('colliders/academies_v50_collider.glb')
PREFIX = '29 新科学馆 · '
GARDEN = PREFIX + '中庭景观'
PAVING = PREFIX + '石板铺装与植栽'
BEDS = PREFIX + '植栽碰撞'
HALL = PREFIX + '红砖绿瓦馆舍'
PLATFORM = PREFIX + '场坪与中庭'
GROUND = PREFIX + '场坪碰撞'
BUILDING = PREFIX + '馆舍碰撞'
RAMP = PREFIX + '桥北岸坡道碰撞'
HEDGE_PREFIX = '绿篱'
LOAM = '深褐种植土'
FINISH_PREFIX = '新科学馆中庭 · '
FINISHES = {
    '石缝', '浅灰石板', '细纹石板', '银灰石板', '暖灰石板', '深灰石板',
    LOAM, '草面暗绿', '草面浅绿', '草面橄榄绿', '绿篱暗叶', '绿篱绿叶', '绿篱嫩叶',
    '乔灌木暗叶', '乔灌木嫩叶', '乔灌木绿叶', '枝干', '深红月季', '鲜红月季',
}
UP = Vector((0, 0, 1))
PLAYER_CLEARANCE = .37
PLAYER_HEIGHT = 1.72


def node_id(document, name):
    index, = [i for i in layout.nodes_in_scene(document) if layout.source(document, i) == name]
    return index


def import_objects(document, binary, names, path):
    _, objects = layout.embedded_meshes(
        glb, document, binary, {node_id(document, name) for name in names}, path
    )
    return {obj['source_object']: obj for obj in objects}


def mesh_tree(obj):
    return BVHTree.FromPolygons([v.co for v in obj.data.vertices], [p.vertices for p in obj.data.polygons])


def surface_z(tree, pos):
    hit, _, _, _ = tree.ray_cast(Vector((*pos, 30)), -UP, 40)
    return hit.z if hit is not None else None


def assert_plan_alignment(current, upstream):
    for source in (HALL, PLATFORM):
        def extents(document):
            node = document['nodes'][node_id(document, source)]
            if node.keys() & {'matrix', 'translation', 'rotation', 'scale'}:
                raise ValueError(f'Expected baked model coordinates at {source}')
            mesh = document['meshes'][node['mesh']]
            positions = [document['accessors'][prim['attributes']['POSITION']] for prim in mesh['primitives']]
            return [fn(attr[key][axis] for attr in positions)
                    for axis in (0, 2) for fn, key in ((min, 'min'), (max, 'max'))]

        if any(abs(a-b) > .01 for a, b in zip(extents(current), extents(upstream))):
            raise ValueError(f'Upstream and current plan no longer match at {source}')


def paving_geometry(upstream, payload):
    selected = layout.isolate(upstream, {node_id(upstream, GARDEN)})
    node = selected['nodes'][node_id(selected, GARDEN)]
    mesh = selected['meshes'][node['mesh']]
    def finish(primitive):
        return selected['materials'][primitive['material']]['name'].removeprefix(FINISH_PREFIX)

    mesh['primitives'] = [p for p in mesh['primitives'] if finish(p) in FINISHES]
    if {finish(p) for p in mesh['primitives']} != FINISHES:
        raise ValueError('Upstream paving and planting materials have changed')
    report = json.loads(node['extras']['courtyard_layout'])
    node['name'] = PAVING
    node['extras'] = {
        'source_object': PAVING,
        'source_collection': '12  湖畔 · 教学区与场馆',
        'layout_source': '上游 f98704b 中庭石板与植栽，按本版场坪标高校准',
    }
    mesh['name'] = PAVING
    return (*compact.compact(selected, payload), report)


def bed_collision(paving, centre, east, north, floor_height):
    # The four soil islands give the plantable area, and the hedge top gives
    # the physical ledge height. Leave the stone paths and perimeters clear.
    mesh = paving.data
    indices = [i for i, mat in enumerate(mesh.materials) if mat.name == FINISH_PREFIX + LOAM]
    if len(indices) != 1:
        raise ValueError('Expected one planting soil material')
    finish, = indices
    quadrants = {key: [] for key in ((-1, -1), (-1, 1), (1, -1), (1, 1))}
    for face in mesh.polygons:
        if face.material_index != finish:
            continue
        for index in face.vertices:
            relative = mesh.vertices[index].co.to_2d() - centre
            x, y = relative.dot(east), relative.dot(north)
            quadrants[(-1 if x < 0 else 1, -1 if y < 0 else 1)].append((x, y))
    collision = PrismMesh()
    hedge_top = max(
        mesh.vertices[i].co.z for face in mesh.polygons
        if mesh.materials[face.material_index].name.startswith(FINISH_PREFIX + HEDGE_PREFIX)
        for i in face.vertices
    )
    if not .32 < hedge_top-floor_height < .55:
        raise ValueError('Planting edge does not match the expected height')
    for coords in quadrants.values():
        xs, ys = zip(*coords)
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        collision.prism(
            [centre + x*east + y*north for x, y in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))],
            floor_height-.015, hedge_top-.055, None
        )
    return collision


def verify_route(route, supports, obstacles, height):
    samples = 0
    for start, end in zip(route, route[1:]):
        steps = ceil((end-start).length/.12)
        tangent = (end-start).normalized()
        side = Vector((-tangent.y, tangent.x)) * PLAYER_CLEARANCE
        for step in range(steps+1):
            p = start.lerp(end, step/steps)
            for position in (p-side, p, p+side):
                floors = [z for tree in supports if (z := surface_z(tree, position)) is not None]
                if not floors or abs(max(floors)-height) > .13:
                    raise ValueError(f'Courtyard route loses its existing floor at {tuple(position)}')
                ray_start = Vector((*position, max(floors)+.025))
                if any(tree.ray_cast(ray_start, UP, PLAYER_HEIGHT)[0] is not None for tree in obstacles):
                    raise ValueError(f'Courtyard route is obstructed at {tuple(position)}')
                samples += 1
    return samples


def build(source_assets, upstream_path, work):
    visual = (source_assets/RENDER).read_bytes()
    physical = (source_assets/COLLIDER).read_bytes()
    render_doc, render_bin = glb.read_glb(visual)
    collision_doc, collision_bin = glb.read_glb(physical)
    upstream_doc, upstream_payload = compact.read_glb(upstream_path)
    assert_plan_alignment(render_doc, upstream_doc)
    addon, payload, report = paving_geometry(upstream_doc, upstream_payload)

    centre = Vector(report['center_xy'])
    west, east_corner = map(Vector, (report['inner_wall_corners_xy'][3], report['inner_wall_corners_xy'][2]))
    east = (east_corner-west).normalized()
    north = Vector((-east.y, east.x))
    render = import_objects(render_doc, render_bin, (HALL, PLATFORM), work/'hall.glb')
    colliders = import_objects(collision_doc, collision_bin, (GROUND, BUILDING, RAMP), work/'ground.glb')
    supports = [mesh_tree(colliders[name]) for name in (GROUND, RAMP)]
    hall_tree = mesh_tree(render[HALL])
    floor = surface_z(mesh_tree(render[PLATFORM]), centre)
    collision_floor = surface_z(supports[0], centre)
    if floor is None or collision_floor is None or abs(floor-collision_floor) > .008:
        raise ValueError('Visible courtyard floor does not match its collision surface')
    offset = floor-report['ground_z']
    addon['nodes'][0]['translation'] = [0, offset, 0]
    exported = compact.write_glb(addon, payload)
    _, binary = glb.read_glb(exported)
    planting = import_objects(addon, binary, (PAVING,), work/'paving.glb')[PAVING]
    if mesh_tree(planting).overlap(hall_tree):
        raise ValueError('The selected planting or paving intersects the hall')

    physics_scene = bpy.data.scenes.new('Science courtyard planting collision')
    mesh = bed_collision(planting, centre, east, north, floor)
    obstacle = bpy.data.meshes.new(BEDS)
    obstacle.from_pydata(mesh.vertices, [], mesh.faces)
    obstacle.update()
    beds = bpy.data.objects.new(BEDS, obstacle)
    beds['source_object'] = BEDS
    physics_scene.collection.objects.link(beds)
    bed_tree = mesh_tree(beds)
    if bed_tree.overlap(hall_tree):
        raise ValueError('Planting collision crosses the building')
    points = report['portal_to_plaza_xyz']
    route = [Vector(p[:2]) for p in points]
    # Follow the central cross and its two landscape-side perimeter paths.
    def along(x, y):
        return centre+x*east+y*north

    routes = (
        route,
        [route[-1], along(19.5, 0)],
        [along(0, -8.5), centre, along(0, 8.5)],
        [along(-21.6, -8.5), along(-21.6, 8.5), along(21.6, 8.5), along(21.6, -8.5), along(-21.6, -8.5)],
    )
    obstacles = [mesh_tree(colliders[BUILDING]), bed_tree]
    samples = sum(verify_route(path, supports, obstacles, points[0][2]+offset) for path in routes)
    collision_addon = layout.export_scene(physics_scene, work/'beds.glb', physical=True)
    if 'images' in addon:
        raise ValueError('Expected a texture-free static courtyard supplement')
    existing_names = {mat['name'] for mat in render_doc['materials']}
    if existing_names & {mat['name'] for mat in addon['materials']}:
        raise ValueError('Courtyard materials already present')
    render_doc['materials'].extend(deepcopy(addon['materials']))

    print(f'COURTYARD floor={floor:.4f} m adjustment={offset:+.4f} m beds=4 route_samples={samples}')
    return {
        RENDER: graft(glb, glb.write_glb(render_doc, render_bin), exported),
        COLLIDER: graft(glb, physical, collision_addon),
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source_assets', type=Path)
    parser.add_argument('reference_glb', type=Path)
    parser.add_argument('output_assets', type=Path)
    argv = sys.argv[sys.argv.index('--')+1:]
    args = parser.parse_args(argv)
    if any((args.output_assets/relative).exists() for relative in (RENDER, COLLIDER)):
        raise FileExistsError('Output courtyard GLBs already exist')
    args.output_assets.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output_assets) as directory:
        for relative, data in build(args.source_assets, args.reference_glb, Path(directory)).items():
            glb.read_glb(data)
            output = args.output_assets/relative
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open('xb') as file:
                file.write(data)
            print(f'WROTE {output} {len(data)} bytes')


if __name__ == '__main__':
    main()
