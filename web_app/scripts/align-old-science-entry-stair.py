"""Align the Old Science Hall stair foot to the neighboring Qingling Square stair."""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bmesh
from mathutils import Vector


VISUAL = Path('zones/zone_02_campus_modern.glb')
COLLIDER = Path('colliders/campus_collider.glb')
APPROACH = '旧科学馆 · 五层 · 初中侧入口和校友楼连接'
TRIM = '旧科学馆 · 五层 · 门廊、窗框与楼梯栏杆'
ENTRY_STAIR = '旧科学馆 · 初中侧首层对齐楼梯'
EAST_LINK = '旧科学馆 · 二层正门接板'
SQUARE_STAIR = '庆龄广场 · 28级下行石阶'
SHELL = '旧科学馆 · 五层 · 红砖外壳、楼板和屋顶'
MOVE_WITH_HALL = {
    SHELL, '旧科学馆 · 五层 · 机房和内隔墙', '旧科学馆 · 楼梯及楼层连通',
    '旧科学馆 · 内廊半高红砖栏墙', '43 旧科学馆 · 屋顶天文台穹顶',
    '旧科学馆 · 天文台小教室的砖墙与窗框', '旧科学馆 · 天文台小教室课桌椅与讲台',
    '旧科学馆 · 五层 · 科学馆门额',
}
OLD_FOOT = -180.705
OLD_PAD_START = -184.105
OLD_LANDING = -172.515
STAIR_CENTER_Y = 52.524
EAST_DOOR_Y = 49.0453
WIDTH = 4.30
RISERS = 12
FLIGHT_RUN = 3.00
FLIGHT_RISE = 2.00
PLATFORM_RUN = .35
LOW = .04
FLOOR = 2.73
EAST_FLOOR = 5.14
EAST_PAD_WIDTH = 12.20
EAST_PAD_DEPTH = 3.18
DEFAULT_SHIFT_X = -4.30


def remove_old_stair(obj):
    trim = obj['source_object'] == TRIM
    y_min = STAIR_CENTER_Y - WIDTH / 2 - .06
    y_max = STAIR_CENTER_Y + WIDTH / 2 + .06
    x_min = OLD_FOOT - .12 if trim else OLD_PAD_START - .04
    x_max = OLD_LANDING + .063 if trim else -169.79
    z_max = FLOOR + 1.16 if trim else FLOOR + .03
    mesh = bmesh.new()
    try:
        mesh.from_mesh(obj.data)
        deleted = [face for face in mesh.faces if all(
            x_min <= vertex.co.x <= x_max
            and y_min <= vertex.co.y <= y_max and -.20 <= vertex.co.z <= z_max
            for vertex in face.verts
        )]
        if len(deleted) < 180:
            raise ValueError(f'Expected the original western stair geometry at {obj.name}, found {len(deleted)} faces')
        bmesh.ops.delete(mesh, geom=deleted, context='FACES')
        mesh.to_mesh(obj.data)
        print(f'{obj.name}: removed {len(deleted)} old stair and foot components', flush=True)
    finally:
        mesh.free()


def move_entry_details(obj, delta, physical):
    selected = set()
    for face in obj.data.polygons:
        vertices = [obj.data.vertices[i].co for i in face.vertices]
        if physical:
            # The collision batch includes terrace surfaces and two entrance pillars.
            # Only the pillars sit inside this part of the original portico.
            move = all(-116.32 <= v.x <= -115.00 and 5.137 <= v.z <= 8.247 and
                       (43.21 <= v.y <= 43.97 or 54.29 <= v.y <= 55.06) for v in vertices)
        else:
            mat = obj.data.materials[face.material_index].name
            # Retain the shared paving and the aluminum guards at the far edges of
            # the terrace. The window trim, interior guards and portico stay with the hall.
            lower_court_rail = mat.endswith('门窗金属') and any(
                -123.72 <= v.x <= -123.61 and 29.85 <= v.y <= 33.97 for v in vertices
            )
            move = not mat.endswith('地砖') and not lower_court_rail and all(
                -170.93 <= v.x <= (-113.0 if mat.endswith('门窗金属') else -110.8)
                and 33.6 <= v.y <= 59.8 for v in vertices
            )
        if move:
            selected.update(face.vertices)
    if len(selected) < (20 if physical else 400):
        raise ValueError(f'Expected the portico and wall details at {obj.name}, found {len(selected)} vertices')
    for index in selected:
        obj.data.vertices[index].co.x += delta
    obj.data.update()
    print(f'{obj.name}: moved {len(selected)} portico and wall-detail vertices', flush=True)


def outline_x_at_y(a, b, y):
    return a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1])


def build_stair(scene, geometry, base, toe, entry_wall, palette):
    physical = palette is None
    mesh = geometry.Mesh()
    frame = geometry.Frame((toe, STAIR_CENTER_Y), (1, 0, 0))
    flight_top = toe + FLIGHT_RUN
    flight_level = LOW + FLIGHT_RISE
    ramp_start = flight_top + PLATFORM_RUN
    landing = entry_wall - .22
    end = entry_wall + .26
    tread = FLIGHT_RUN / RISERS
    rise = FLIGHT_RISE / RISERS
    for index in range(RISERS):
        front = index * tread
        back = (index + 1) * tread
        top = LOW + (index + 1) * rise
        if index:
            front -= .003
        base.band(mesh, frame, (-WIDTH / 2, WIDTH / 2), (top - rise - .20, top),
                  '地砖', (front + back) / 2, back - front)
        if not physical:
            base.band(mesh, frame, (-WIDTH / 2 + .022, WIDTH / 2 - .022), (top, top + .007),
                      '踏步防滑边', index * tread + .034, .027)
    y0, y1 = STAIR_CENTER_Y - WIDTH / 2, STAIR_CENTER_Y + WIDTH / 2
    base.rect(mesh, (flight_top, y0, ramp_start, y1), LOW - .19, flight_level, '地砖')
    ramp_end = landing
    ramp = [Vector(point) for point in ((ramp_start, y0), (ramp_end, y0), (ramp_end, y1), (ramp_start, y1))]
    mesh.prism(ramp, LOW - .19, [flight_level, FLOOR, FLOOR, flight_level], '地砖')
    base.rect(mesh, (landing, y0, end, y1), FLOOR - .22, FLOOR, '地砖')
    if not physical:
        stations = ((toe + .07, LOW), (flight_top, flight_level),
                    (ramp_start, flight_level), (landing, FLOOR))
        for y in (y0, y1):
            rail = [Vector((x, y, z)) for x, z in stations]
            for a, b in zip(rail, rail[1:]):
                geometry.tube(mesh, a + Vector((0, 0, 1.06)), b + Vector((0, 0, 1.06)), .032, '门窗金属', 7)
                count = ceil((b-a).length / .18)
                for index in range(count):
                    post = a.lerp(b, index / count)
                    geometry.tube(mesh, post, post + Vector((0, 0, 1.04)), .012, '门窗金属', 5)
            geometry.tube(mesh, rail[-1], rail[-1] + Vector((0, 0, 1.04)), .012, '门窗金属', 5)
    mesh.object(scene, ENTRY_STAIR, palette)


def build_east_link(scene, geometry, base, east_wall, palette):
    if east_wall > -118.5:
        raise ValueError('The relocated east wall must be on the hall side of the original terrace')
    mesh = geometry.Mesh()
    x0, pad_end, x1 = east_wall - .29, east_wall + EAST_PAD_DEPTH, -117.88
    y0, y1 = EAST_DOOR_Y - 2.30, EAST_DOOR_Y + 2.30
    wide_y0, wide_y1 = EAST_DOOR_Y - EAST_PAD_WIDTH / 2, EAST_DOOR_Y + EAST_PAD_WIDTH / 2
    base.rect(mesh, (x0, wide_y0, pad_end, wide_y1), EAST_FLOOR - .38, EAST_FLOOR, '地砖')
    base.rect(mesh, (pad_end, y0, x1, y1), EAST_FLOOR - .28, EAST_FLOOR, '地砖')
    for rim_y, bridge_y in ((wide_y0, y0), (wide_y1, y1)):
        segments = (
            ((x0 + .24, rim_y), (pad_end, rim_y)),
            ((pad_end, rim_y), (pad_end, bridge_y)),
            ((pad_end, bridge_y), (x1 - .07, bridge_y)),
        )
        for (ax, ay), (bx, by) in segments:
            if palette is None:
                base.rect(mesh, (min(ax, bx) - .027, min(ay, by) - .027,
                                 max(ax, bx) + .027, max(ay, by) + .027),
                          EAST_FLOOR, EAST_FLOOR + 1.06, '门窗金属')
            else:
                base.guard(geometry, mesh, (ax, ay, EAST_FLOOR), (bx, by, EAST_FLOOR))
    mesh.object(scene, EAST_LINK, palette)


def edit(source, destination, toe, entry_wall, east_wall, delta, physical,
         layout, helper, codec, base, geometry, graft):
    document, binary = helper.read_glb(source.read_bytes())
    names = {APPROACH} if physical else {APPROACH, TRIM}
    chosen = {i for i in layout.nodes_in_scene(document) if layout.source(document, i) in names}
    if len(chosen) != len(names):
        raise ValueError(f'Unexpected Old Science Hall meshes in {source}')
    scene_roots = document['scenes'][document['scene']]['nodes']
    rigid = [i for i in layout.nodes_in_scene(document) if layout.source(document, i) in MOVE_WITH_HALL]
    if len(rigid) != (4 if physical else 8) or any(i not in scene_roots for i in rigid):
        raise ValueError(f'Expected the independently placed science-hall nodes in {source}: {rigid}')
    for i in rigid:
        node = document['nodes'][i]
        if 'matrix' in node:
            node['matrix'][12] += delta
        else:
            node.setdefault('translation', [0., 0., 0.])[0] += delta
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as folder:
        temp = Path(folder)
        scene, objects = layout.embedded_meshes(helper, document, binary, chosen, temp / 'stair-in.glb')
        for obj in objects:
            remove_old_stair(obj)
            if physical or obj['source_object'] == TRIM:
                move_entry_details(obj, delta, physical)
        palette = None
        if not physical:
            finishes = ['地砖', '踏步防滑边', '门窗金属']
            material_names = {material['name'] for material in document['materials']}
            mapping = layout.existing_palette(scene, material_names, [base.PREFIX + name for name in finishes])
            palette = {name: mapping[base.PREFIX + name] for name in finishes}
        build_stair(scene, geometry, base, toe, entry_wall, palette)
        build_east_link(scene, geometry, base, east_wall, palette)
        supplement = layout.export_scene(scene, temp / 'stair-out.glb', physical=physical)
        layout.deactivate(document, chosen)
        combined = temp / 'combined.glb'
        combined.write_bytes(graft(helper, helper.write_glb(document, binary), supplement))
        compacted = codec.write_glb(*codec.compact(*codec.read_glb(combined)))
        with destination.open('xb') as stream:
            stream.write(compacted)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--shift-x', type=float, default=DEFAULT_SHIFT_X)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    layout = import_module('relocate-qingling-square')
    helper = import_module('rotate-heritage-halls')
    codec = import_module('compact-campus-glb')
    base = import_module('rebuild-old-science-hall')
    geometry = import_module('v50-garden')
    graft = import_module('connect-heritage-gate').graft

    data = json.loads((args.source / 'landmarks.json').read_text(encoding='utf-8'))
    hall = data['local_revision']['old_science_hall']
    if 'west_stair_alignment' in hall:
        raise ValueError('The west stair already has the aligned foot')
    wide_stair = data['local_revision']['qingling_square']['steps']
    gltf, _ = helper.read_glb((args.source / VISUAL).read_bytes())
    square, = [gltf['nodes'][i] for i in layout.nodes_in_scene(gltf) if layout.source(gltf, i) == SQUARE_STAIR]
    matrix = square['matrix']
    if matrix[0] != 1 or matrix[5] != 1 or matrix[10] != 1:
        raise ValueError('Unexpected Qingling Square stair reference transform')
    toe = round(min(point[0] for point in wide_stair['extent_blender']) + matrix[12], 6)
    if abs(toe - OLD_FOOT) < 5 or abs(toe - OLD_FOOT) > 9:
        raise ValueError(f'Unexpected start to align the western stairs: {toe}')

    delta = args.shift_x
    if not -4.45 <= delta <= -3.6:
        raise ValueError('The checked envelope preserves the neighboring wide stair')
    outline = hall['survey_outline_blender']
    entry_wall = round(outline_x_at_y(outline[-1], outline[0], STAIR_CENTER_Y) + delta, 6)
    east_wall = round(outline_x_at_y(outline[3], outline[4], EAST_DOOR_Y) + delta, 6)
    landing = round(entry_wall - .22, 6)
    args.destination.mkdir(parents=True, exist_ok=False)
    for relative, physical in ((VISUAL, False), (COLLIDER, True)):
        edit(args.source / relative, args.destination / relative, toe, entry_wall, east_wall,
             delta, physical, layout, helper, codec, base, geometry, graft)

    hall['west_stair_alignment'] = {
        'building_shift_x_m': delta,
        'toe_x_m': toe,
        'wide_stair_toe_x_m': toe,
        'previous_toe_x_m': OLD_FOOT,
        'flight_top_x_m': round(toe + FLIGHT_RUN, 6),
        'flight_top_elevation_m': LOW + FLIGHT_RISE,
        'entry_wall_x_m': entry_wall,
        'landing_x_m': landing,
        'center_z_m': -STAIR_CENTER_Y,
        'width_m': WIDTH,
        'low_elevation_m': LOW,
        'landing_elevation_m': FLOOR,
        'risers': RISERS,
        'tread_run_m': FLIGHT_RUN,
        'rise_m': FLIGHT_RISE,
        'transition_platform_run_m': PLATFORM_RUN,
        'transition_ramp_start_x_m': round(toe + FLIGHT_RUN + PLATFORM_RUN, 6),
        'transition_ramp_grade': round((FLOOR - LOW - FLIGHT_RISE) /
                                       (landing - toe - FLIGHT_RUN - PLATFORM_RUN), 6),
        'stair_node': ENTRY_STAIR,
    }
    hall['east_portico_connection'] = {
        'entrance_x_m': east_wall, 'fixed_yard_x_m': -117.88, 'width_m': 4.60,
        'elevation_m': EAST_FLOOR, 'model_node': EAST_LINK,
        'column_pad_width_m': EAST_PAD_WIDTH, 'column_pad_depth_m': EAST_PAD_DEPTH,
    }
    hall['survey_outline_blender'] = [[round(x + delta, 6), y] for x, y in outline]
    inner = hall['inner_corridors']
    inner['model_translation_xyz_m'][0] += delta
    inner['edge_coordinates_xz_m'] = [[[round(x + delta, 6), z] for x, z in segment]
                                     for segment in inner['edge_coordinates_xz_m']]
    for marker in data['landmarks']:
        identifier = marker['id']
        if not identifier.startswith('old_science_') or identifier == 'old_science_court_stairs':
            continue
        for field in ('position', 'walk_pos', 'camera_pos', 'camera_target'):
            if field in marker:
                x, y, z = marker[field]
                marker[field] = [round(x + delta, 6), y, z]
                marker['blender_' + field] = [marker[field][0], -z, y]
    landmark = next(item for item in data['landmarks'] if item['id'] == 'old_science_hall')
    landmark['walk_pos'] = [round(toe - .55, 6), LOW, -STAIR_CENTER_Y]
    x, y, z = landmark['walk_pos']
    landmark['blender_walk_pos'] = [x, -z, y]
    (args.destination / 'landmarks.json').write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n',
                                                     encoding='utf-8')
    print('Aligned stairs', hall['west_stair_alignment'], flush=True)


if __name__ == '__main__':
    main()
