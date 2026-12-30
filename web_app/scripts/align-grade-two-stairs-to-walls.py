"""Rebuild the middle Grade Two staircase along the two surveyed classroom walls."""
import argparse
import json
from importlib import import_module
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


STAIR = '22 高二学堂 · 中排贴墙双梯与护栏'
COLLISION = '22 高二学堂 · 中排贴墙双梯与楼板碰撞'
OLD_STAIR = '22 高二学堂 · 中排回字楼梯与护栏'
OLD_COLLISION = '22 高二学堂 · 中排楼梯与楼板碰撞'
PALETTE = {
    'deck': '高二学堂 · 米灰陶瓷方砖',
    'base': '高二学堂 · 暖白檐廊板底',
    'riser': '高二学堂 · 楼梯米色立面砖',
    'bars': '高二学堂 · 深灰钢栏杆',
    'grip': '高二学堂 · 红棕圆扶手',
    'groove': '高二学堂 · 踏步防滑细槽',
}
# Surveyed from the source central slab and classroom 2/3 masonry inner faces,
# converted to calibrated world coordinates. D increases away from the rear gallery.
REF_ORIGIN = Vector((-236.7755, -230.20761, 0))
REF_WIDE = Vector((.99946, .03278, 0))
REF_DEEP = Vector((.03278, -.99946, 0))
ORIGIN = REF_ORIGIN - 4.928 * REF_WIDE - 2.718 * REF_DEEP
WIDE = (.997992 * REF_WIDE + .06334 * REF_DEEP).normalized()
DEEP = (.06334 * REF_WIDE - .997992 * REF_DEEP).normalized()
UP = Vector((0, 0, 1))
BAY_WIDTH = 12.552
WALL_OFFSET = .045
RUN_WIDTH = 2.25
NEAR = 1.95
FAR = 9.07
INTERMEDIATE_DEPTH = 1.45
RISERS = 10
SLAB = .22
RAIL_INSET = .067
RAIL_HEIGHT = 1.06


def position(x, d, y):
    return ORIGIN + WIDE * x + DEEP * d + UP * y


def runtime(x, d, y):
    p = position(x, d, y)
    return [round(p.x, 5), round(p.z, 5), round(-p.y, 5)]


def rectangle(x0, x1, d0, d1):
    return [Vector(p) for p in ((x0, d0), (x1, d0), (x1, d1), (x0, d1))]


def platform(visible, physical, points, y):
    physical.prism(points, y - SLAB, y, 'base')
    visible.face([(p.x, p.y, y) for p in points], 'deck')
    visible.face([(p.x, p.y, y - SLAB) for p in reversed(points)], 'base')
    for a, b in zip(points, points[1:] + points[:1]):
        visible.face([(a.x, a.y, y - SLAB), (b.x, b.y, y - SLAB), (b.x, b.y, y), (a.x, a.y, y)], 'base')


def rail(visible, physical, geometry, a, b):
    a, b = Vector(a), Vector(b)
    half_width = .032
    axis = (b - a).to_2d().normalized()
    cross = Vector((-axis.y, axis.x)) * half_width
    edge = [a.to_2d() - cross, b.to_2d() - cross, b.to_2d() + cross, a.to_2d() + cross]
    lower = [a.z, b.z, b.z, a.z]
    physical.prism(edge, [y - .025 for y in lower], [y + RAIL_HEIGHT for y in lower], 'bars')
    geometry.tube(visible, a + UP * RAIL_HEIGHT, b + UP * RAIL_HEIGHT, .044, 'grip', sides=9)
    bar_count = ceil((b - a).length / .13)
    for i in range(bar_count + 1):
        p = a.lerp(b, i / bar_count)
        upright = .023 if i in (0, bar_count) else .011
        geometry.tube(visible, p + UP * .035, p + UP * RAIL_HEIGHT, upright, 'bars', sides=6)


def flight(visible, physical, x0, x1, a, b, low, high):
    points = [Vector(p) for p in ((x0, a), (x1, a), (x1, b), (x0, b))]
    heights = (low, low, high, high)
    physical.prism(points, [y - .27 for y in heights], list(heights), 'base')
    step_depth = (b - a) / RISERS
    rise = (high - low) / RISERS
    for index in range(RISERS):
        start = a + index * step_depth
        finish = start + step_depth
        sill, y = low + index * rise, low + (index + 1) * rise
        treads = rectangle(x0, x1, min(start, finish), max(start, finish))
        visible.face([(p.x, p.y, y) for p in treads], 'deck')
        riser = [(x0, start, sill), (x1, start, sill), (x1, start, y), (x0, start, y)]
        visible.face(riser if step_depth > 0 else riser[::-1], 'riser')
        chin = low + (index + .5) * rise - .27
        nose = [(x0, start, chin), (x0, finish, chin + rise), (x0, finish, y), (x0, start, y)]
        visible.face(nose[::-1] if step_depth > 0 else nose, 'base')
        visible.face([(x1, p[1], p[2]) for p in (nose if step_depth > 0 else nose[::-1])], 'base')
        for distance in (.038, .056):
            d = start + distance * (1 if step_depth > 0 else -1)
            groove = rectangle(x0 + .045, x1 - .045, d, d + .004)
            visible.face([(p.x, p.y, y + .0008) for p in groove], 'groove')
    underside = [(p.x, p.y, y - .27) for p, y in zip(points, heights)]
    visible.face(underside[::-1] if step_depth > 0 else underside, 'base')


def bay_far(x):
    return 10.027 - .002 * x


def build(geometry, levels):
    visible, physical = geometry.Mesh(), geometry.Mesh()
    left = (WALL_OFFSET, WALL_OFFSET + RUN_WIDTH)
    right = (BAY_WIDTH - WALL_OFFSET - RUN_WIDTH, BAY_WIDTH - WALL_OFFSET)
    near_deck = [Vector(p) for p in ((0, -.034), (BAY_WIDTH, -.064), (BAY_WIDTH, NEAR), (0, NEAR))]
    for y in levels[1:]:
        platform(visible, physical, near_deck, y)
        for x0, x1, is_left in ((0, left[1], True), (right[0], BAY_WIDTH, False)):
            pad = [Vector(p) for p in ((x0, FAR), (x1, FAR), (x1, bay_far(x1)), (x0, bay_far(x0)))]
            platform(visible, physical, pad, y)
            inside = x1 - RAIL_INSET if is_left else x0 + RAIL_INSET
            rail(visible, physical, geometry, (inside, FAR, y), (inside, bay_far(inside), y))
        rail(visible, physical, geometry, (left[1] - RAIL_INSET, NEAR - RAIL_INSET, y),
             (right[0] + RAIL_INSET, NEAR - RAIL_INSET, y))
        # The original corridor beyond the far edge remains accessible from both stair pads.
        # Guard its stairwell edge where the former cross-deck is removed.
        rail(visible, physical, geometry, (left[1] - RAIL_INSET, bay_far(left[1]) + .05, y),
             (right[0] + RAIL_INSET, bay_far(right[0]) + .05, y))

    routes, measurements = [], []
    for low, high in zip(levels, levels[1:]):
        middle = (low + high) / 2
        storey_routes = {}
        for name, (x0, x1), a, b in (('left', left, FAR, NEAR), ('right', right, NEAR, FAR)):
            direction = 1 if b > a else -1
            section = (abs(b - a) - INTERMEDIATE_DEPTH) / 2
            m0 = a + direction * section
            m1 = m0 + direction * INTERMEDIATE_DEPTH
            flight(visible, physical, x0, x1, a, m0, low, middle)
            platform(visible, physical, rectangle(x0, x1, min(m0, m1), max(m0, m1)), middle)
            flight(visible, physical, x0, x1, m1, b, middle, high)
            inside = x1 - RAIL_INSET if name == 'left' else x0 + RAIL_INSET
            for da, ya, db, yb in ((a, low, m0, middle), (m0, middle, m1, middle), (m1, middle, b, high)):
                rail(visible, physical, geometry, (inside, da, ya), (inside, db, yb))
            x = (x0 + x1) / 2
            storey_routes[name] = [runtime(x, d, y) for d, y in (
                (a - direction * 1.10, low), (a, low), (m0, middle), (m1, middle),
                (b, high), (b + direction * 1.1, high))]
            measurements.append({'side': name, 'rise': high-low, 'going_m': round(section / RISERS, 4),
                                 'rise_per_step_m': round((high-low)/(2*RISERS), 4), 'steps': RISERS*2,
                                 'outer_edge_to_wall_m': WALL_OFFSET})
        routes.append(storey_routes)
    return visible, physical, routes, measurements


def make_object(scene, mesh, name, visual):
    mesh.vertices = [position(*p) for p in mesh.vertices]
    palette = {key: bpy.data.materials.new(name) for key, name in PALETTE.items()} if visual else None
    obj = mesh.object(scene, name, palette)
    obj['layout_source'] = '高二学堂靠前排教室2/3内侧墙和用户确认的两侧贴墙梯'
    if not visual:
        return
    uv_layer = obj.data.uv_layers.new(name='UVMap')
    for poly in obj.data.polygons:
        normal = poly.normal
        for index in poly.loop_indices:
            p = obj.data.vertices[obj.data.loops[index].vertex_index].co - ORIGIN
            x, d = p.dot(WIDE), p.dot(DEEP)
            uv = (x, d) if abs(normal.z) > .55 else (x if abs(normal.dot(DEEP)) > .55 else d, p.z)
            uv_layer.data[index].uv = (uv[0] / .92, uv[1] / .92)


def graft_asset(source, target, mesh, scratch, helpers, layout, graft, compact, physical):
    graph, binary = helpers.read_glb(source.read_bytes())
    replaced = {i for i in layout.nodes_in_scene(graph) if layout.source(graph, i) ==
                (OLD_COLLISION if physical else OLD_STAIR)}
    if len(replaced) != 1:
        raise ValueError(f'Expected one original Grade Two middle staircase in {source}')
    layout.deactivate(graph, replaced)
    scene = bpy.data.scenes.new('Grade Two middle stair collider' if physical else 'Grade Two middle stair visual')
    make_object(scene, mesh, COLLISION if physical else STAIR, not physical)
    supplement = layout.export_scene(scene, scratch / ('collision.glb' if physical else 'stair.glb'), physical)
    result = graft.graft(helpers, helpers.write_glb(graph, binary), supplement)
    target.write_bytes(result)
    document, payload = compact.read_glb(target)
    document, payload = compact.compact(document, payload)
    target.write_bytes(compact.write_glb(document, payload))


def update_metadata(source, target, levels, routes, measurements):
    document = json.loads(source.read_text(encoding='utf-8'))
    matches = [landmark for landmark in document['landmarks'] if landmark.get('id') == 'grade_two_middle_stairs']
    if len(matches) != 1:
        raise ValueError('Expected one grade_two_middle_stairs landmark')
    landmark = matches[0]
    eye_level = levels[1]
    landmarks = {
        'position': runtime(BAY_WIDTH / 2, .95, eye_level),
        'walk_pos': runtime(BAY_WIDTH / 2, -2.25, eye_level),
        'camera_pos': runtime(BAY_WIDTH / 2, -2.25, eye_level + 1.58),
        'camera_target': runtime(BAY_WIDTH / 2, 6.3, eye_level + .55),
    }
    for key, (x, y, z) in landmarks.items():
        landmark[key] = [x, y, z]
        landmark[f'blender_{key}'] = [x, -z, y]
    primary = [span['left' if i % 2 == 0 else 'right'] for i, span in enumerate(routes)]
    proofs = landmark.get('stair_route', {}).get('door_alignment', {})
    faces = proofs.get('classroom_door_faces', [])
    if len(faces) == 3 and len(levels) == 4:
        faces = [*faces, [[x, levels[-1], z] for x, _, z in faces[-1]]]
    landmark.update({
        'description': '高二学堂中排的左右楼梯沿教室侧墙布置，由原有回廊连通各层。',
        'stair_route': {
            'storey_levels_m': levels,
            'routes': primary,
            'paths_by_side': routes,
            'entries': [route[0] for route in primary] + [primary[-1][-1]],
            'exits': [primary[0][0]] + [route[-1] for route in primary],
            'width_m': RUN_WIDTH,
            'handrail_clear_width_m': round(RUN_WIDTH - RAIL_INSET - .044, 3),
            'flights_per_storey': 2,
            'risers_per_storey': RISERS * 2,
            'door_alignment': {'classroom_door_faces': faces},
        },
    })
    document.setdefault('local_revision', {})['grade_two_wall_aligned_middle_stairs'] = {
        'landing_levels_m': levels,
        'alignment_source': '靠前排教室2/3和中央楼板原模型墙角',
        'bay_width_m': BAY_WIDTH,
        'intermediate_landing_depth_m': INTERMEDIATE_DEPTH,
        'flight_measurements': measurements,
        'side_wall_unit_xz': [round(DEEP.x, 6), round(-DEEP.y, 6)],
        'clear_well_width_m': round(BAY_WIDTH - 2*(WALL_OFFSET + RUN_WIDTH), 3),
    }
    target.write_text(json.dumps(document, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assets', type=Path, help='Input assets root containing zones, colliders and landmarks')
    parser.add_argument('output', type=Path, help='Separate output assets root')
    parser.add_argument('--scripts', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--levels', type=float, nargs='+', default=[.59, 4.14, 7.69])
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    if args.assets.resolve() == args.output.resolve():
        parser.error('Input and output directories must differ')
    if len(args.levels) not in (3, 4) or any(not 3.2 <= b-a <= 3.8 for a, b in zip(args.levels, args.levels[1:])):
        parser.error('Specify three or four finished floor elevations with a 3.2–3.8m rise')
    sys.path.insert(0, str(args.scripts))
    geometry = import_module('v50-garden')
    helpers = import_module('rotate-heritage-halls')
    layout = import_module('relocate-qingling-square')
    graft = import_module('connect-heritage-gate')
    compact = import_module('compact-campus-glb')
    visible, physical, routes, measurements = build(geometry, args.levels)
    with TemporaryDirectory(dir=args.output.parent) as directory:
        for part, mesh, collision in (
                ('zones/academies_v50.glb', visible, False),
                ('colliders/academies_v50_collider.glb', physical, True)):
            target = args.output / part
            target.parent.mkdir(parents=True, exist_ok=True)
            graft_asset(args.assets / part, target, mesh, Path(directory), helpers, layout, graft, compact, collision)
    update_metadata(args.assets / 'landmarks.json', args.output / 'landmarks.json', args.levels, routes, measurements)


if __name__ == '__main__':
    main()
