"""Furnish both academy layouts against the saved Blender classrooms.

blender -b --factory-startup --disable-autoexec <v50.blend> --python-exit-code 1 \
  --python scripts/finish-academy-classrooms.py -- <source-assets> <output-assets> <地图形体.json>
"""

from argparse import ArgumentParser
from copy import deepcopy
from dataclasses import dataclass
import importlib
import json
from math import ceil
from pathlib import Path
import re
from struct import pack
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector


RENDER = Path('zones/academies_v50.glb')
COLLISION = Path('colliders/academies_v50_collider.glb')
LANDMARKS = Path('landmarks.json')
GRADE_ONE = re.compile(r'定位 · 19 教室 · (北排|中排|南排) (\d{3})')
GRADE_TWO = re.compile(r'定位 · 22 高二 · (西南排|靠前排) · (\d层教室\d+) · 楼板')
ACADEMY_ROOT = '校园平面校准'
COLLECTION = '12  湖畔 · 教学区与场馆'


@dataclass
class Room:
    grade: int
    name: str
    matrix: Matrix
    width: float
    depth: float
    height: float
    walls: list
    windows: list
    doors: list


def points(obj, transform):
    world = transform @ obj.matrix_world
    return [world @ vertex.co for vertex in obj.data.vertices]


def bounds(vertices):
    return tuple(Vector(tuple(extreme(vertex[axis] for vertex in vertices) for axis in range(3)))
                 for extreme in (min, max))


def inside_frame(floor, grade):
    # The source floor is a box whose first and fourth horizontal edges meet at vertex 0.
    if len(floor) != 8:
        raise ValueError('Unexpected classroom floor mesh')
    one, two = floor[1] - floor[0], floor[3] - floor[0]
    if max(abs(one.z), abs(two.z), abs(one.normalized().dot(two.normalized()))) > .01:
        raise ValueError('Classroom floor no longer has rectangular edges')
    across, along = (-two, one) if grade == 1 else (one, two)
    outer_width, outer_depth = across.length, along.length
    lateral_clearance, end_clearance = (.17, .15) if grade == 1 else (.40, .37)
    center = (floor[4] + floor[6]) / 2 - along.normalized() * (outer_depth / 2 - end_clearance)
    frame = Matrix((across.normalized(), along.normalized(), Vector((0, 0, 1)))).transposed().to_4x4()
    frame.translation = center
    return frame, outer_width - 2 * lateral_clearance, outer_depth - 2 * end_clearance


def grade_one_components(obj, transform):
    vertices = points(obj, transform)
    # These compound source meshes were built from independent eight-vertex wall,
    # window and floor boxes. Read their original material to identify the glass.
    if len(vertices) % 8 or any(len({v // 8 for v in face.vertices}) != 1 for face in obj.data.polygons):
        raise ValueError(f'Unexpected Grade One component geometry in {obj.name}')
    materials = {face.vertices[0] // 8: obj.data.materials[face.material_index].name
                 for face in obj.data.polygons}
    parts = [(name, vertices[start * 8:start * 8 + 8]) for start, name in materials.items() if start]
    return vertices[:8], parts


def room_layout(grade, label, floor, parts):
    matrix, width, depth = inside_frame(floor, grade)
    to_local = matrix.inverted()
    walls, windows, doors = [], [], []
    height = 0.0
    for tag, vertices in parts:
        lo, hi = bounds([to_local @ vertex for vertex in vertices])
        if hi.z < .10:
            continue
        height = max(height, hi.z)
        if hi.x - lo.x > .80 or hi.y - lo.y < .30:
            continue
        sign = -1 if lo.x + hi.x < 0 else 1
        start, end = max(0, lo.y), min(depth, hi.y)
        if end - start < .04:
            continue
        bottom = max(0, lo.z)
        is_window = '玻璃' in tag
        is_door = '门楣' in tag or (grade == 1 and 2.37 < bottom < 2.50 and 1.78 < end - start < 2.15)
        if is_window:
            windows.append((sign, start, end, bottom, hi.z, (lo.x + hi.x) / 2))
        elif '门窗深灰' not in tag:
            walls.append((sign, start, end, bottom, hi.z))
            if is_door:
                doors.append((sign, start, end, bottom, (lo.x + hi.x) / 2))
    if not (windows and doors and 2.8 < height < 4.0 and width > 7.5 and depth > 8.5):
        raise ValueError(f'Incomplete classroom {label}: {len(windows)} windows, {len(doors)} doors, '
                         f'{width:.2f} × {depth:.2f} × {height:.2f}')
    return Room(grade, label, matrix, width, depth, round(height, 4), walls, windows, doors)


def read_rooms(shapes, exporter, entrance):
    scene = exporter.scene_with_prefix('06')
    exporter.select_scene(scene)
    one = list(scene.collection.children['19 · 高一学堂'].all_objects)
    two = list(scene.collection.children['定位 · 22 高二 · 按标注定位'].all_objects)
    projected = exporter.survey_transform()
    two_by_name = {obj.name.removeprefix(entrance.GRADE_TWO): obj for obj in two
                   if obj.type == 'MESH' and obj.name.startswith(entrance.GRADE_TWO)}
    alignment, *_ = entrance.row_alignment(two_by_name, shapes, projected)
    two_transform = alignment @ projected
    rooms = []
    for obj in sorted(one, key=lambda obj: obj.name):
        if match := GRADE_ONE.fullmatch(obj.name):
            floor, parts = grade_one_components(obj, projected)
            rooms.append(room_layout(1, ' '.join(match.groups()), floor, parts))
    for obj in sorted(two, key=lambda obj: obj.name):
        if match := GRADE_TWO.fullmatch(obj.name):
            prefix = obj.name.removesuffix('楼板')
            parts = [(part.name.removeprefix(prefix), points(part, two_transform)) for part in two
                     if part != obj and part.type == 'MESH' and part.name.startswith(prefix)]
            rooms.append(room_layout(2, ' '.join(match.groups()), points(obj, two_transform), parts))
    return rooms


def solid_material(name, color, geometry, fill=0):
    rgb = tuple(geometry.linear(int(color[i:i + 2], 16) / 255) for i in (0, 2, 4))
    material = bpy.data.materials.new(f'教室装修 · {name}')
    material.diffuse_color = (*rgb, 1)
    material.use_nodes = True
    shader = material.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = (*rgb, 1)
    shader.inputs['Roughness'].default_value = .81
    if fill:
        shader.inputs['Emission Color'].default_value = (*rgb, 1)
        shader.inputs['Emission Strength'].default_value = fill
    return material


def rect(x0, y0, x1, y1):
    return [Vector((x0, y0)), Vector((x1, y0)), Vector((x1, y1)), Vector((x0, y1))]


def box(mesh, room, center, size, material):
    x, y, z = center
    sx, sy, sz = (length / 2 for length in size)
    vertices = [room.matrix @ corner.to_3d() for corner in rect(x-sx, y-sy, x+sx, y+sy)]
    mesh.prism(vertices, room.matrix.translation.z + z-sz, room.matrix.translation.z + z+sz, material)


def surface(mesh, room, points_, material, reverse=False):
    mesh.face([room.matrix @ Vector(point) for point in (points_[::-1] if reverse else points_)], material)


def side_panel(mesh, room, sign, start, end, bottom, top, material, inset=0):
    x = sign * (room.width / 2 - inset)
    surface(mesh, room, [(x, start, bottom), (x, end, bottom), (x, end, top), (x, start, top)],
            material, reverse=sign > 0)


def shell(mesh, blockers, room, index):
    half, depth, ceiling = room.width / 2, room.depth, room.height - .07
    corners = [(-half, 0), (half, 0), (half, depth), (-half, depth)]
    surface(mesh, room, [(x, y, .008) for x, y in corners], 'grout')
    surface(mesh, room, [(x, y, ceiling) for x, y in corners], 'ceiling', reverse=True)
    nx, ny = ceil(room.width / .64), ceil(depth / .64)
    for ix in range(nx):
        x0, x1 = -half + room.width * ix / nx + .004, -half + room.width * (ix + 1) / nx - .004
        for iy in range(ny):
            y0, y1 = depth * iy / ny + .004, depth * (iy + 1) / ny - .004
            tone = (ix * 17 + iy * 41 + (ix * iy) * 11 + index * 13) % 13
            key = 'tile_warm' if tone == 1 else 'tile_light' if tone < 4 else 'tile'
            surface(mesh, room, [(x0,y0,.013), (x1,y0,.013), (x1,y1,.013), (x0,y1,.013)], key)

    for y in (0, depth):
        wall = [(x, y, z) for x, z in ((-half, 0), (half, 0), (half, ceiling), (-half, ceiling))]
        surface(mesh, room, wall, 'plaster', reverse=y > 0)
        band_y = y + (.01 if y == 0 else -.01)
        surface(mesh, room, [(x, band_y, z) for x, z in (
            (-half, 0), (half, 0), (half, .095), (-half, .095))], 'skirting', reverse=y > 0)
    for sign, start, end, bottom, top in room.walls:
        side_panel(mesh, room, sign, start, end, bottom, min(top, ceiling), 'plaster')
        if bottom < .01:
            side_panel(mesh, room, sign, start, end, 0, .095, 'skirting', inset=.009)
    for y in (depth * .31, depth * .67):
        box(mesh, room, (0, y, ceiling-.075), (room.width, .26, .17), 'ceiling')

    for sign, start, end, bottom, top, x in room.windows:
        if any(door_sign == sign and end > door_start-.10 and start < door_end+.10
               for door_sign, door_start, door_end, *_ in room.doors):
            continue
        material = 'warm_frame' if room.grade == 1 else 'window_frame'
        frame_x = sign * min(abs(x), half+.055)
        for y in (start+.035, start+(end-start)/3, start+2*(end-start)/3, end-.035):
            box(mesh, room, (frame_x, y, (bottom+top)/2), (.058, .048, top-bottom), material)
        for z in (bottom+.025, bottom+.72*(top-bottom), top-.025):
            box(mesh, room, (frame_x, (start+end)/2, z), (.058, end-start, .049), material)
        if room.grade == 2:
            # The façade carries the mullions. The source collider skips glass.
            box(blockers, room, (x, (start + end) / 2, (bottom + top) / 2),
                (.09, end - start, top - bottom), 'collision')

    for _, start, end, top, x in room.doors:
        # The existing opening remains clear. The trim follows the actual lintel.
        for y in (start-.013, end+.013):
            box(mesh, room, (x, y, top / 2), (.42, .065, top), 'wood')
        box(mesh, room, (x, (start+end)/2, top+.012), (.42, end-start+.09, .065), 'wood')


def three_coords(point, study_scale):
    return [round(point.x * study_scale, 5), round(point.z, 5), round(-point.y * study_scale, 5)]


def visits(room, scale, blockers):
    doors = []
    for sign, start, end, height, x in room.doors:
        y = (start + end) / 2
        if room.grade == 1 and room.name.startswith('中排') and room.name.endswith('01'):
            y += .40  # Original pier trims the front side of these six openings.
        doors.append(dict(
            clear_width=round(end-start-.04, 3), clear_height=round(height-.03, 3),
            room=three_coords(room.matrix @ Vector((sign*(room.width/2-.65), y, 0)), scale),
            threshold=three_coords(room.matrix @ Vector((x, y, 0)), scale),
            corridor=three_coords(room.matrix @ Vector((x+sign*.72, y, 0)), scale),
        ))
    camera_y = room.depth - .72
    if any(abs(cy-camera_y) < sy/2+.32 and abs(cx) < sx/2+.32
           for cx,cy,cz,sx,sy,sz in blockers):
        raise ValueError(f'Furnishings obstruct the rear aisle in {room.name}')
    x_dir, y_dir, _ = room.matrix.to_3x3().col
    return dict(grade=room.grade, room=room.name, doors=doors,
                board_origin=three_coords(room.matrix.translation, scale),
                width_axis=three_coords(x_dir, 1), depth_axis=three_coords(y_dir, 1),
                width=round(room.width * scale,3), depth=round(room.depth * scale,3), height=room.height,
                walk_pos=three_coords(room.matrix @ Vector((0, camera_y, 0)), scale),
                camera_pos=three_coords(room.matrix @ Vector((0, camera_y, 1.65)), scale),
                camera_target=three_coords(room.matrix @ Vector((0, .07, 1.53)), scale))


def build_assets(rooms, exporter, geometry, furniture, scale):
    visible = bpy.data.scenes.new('Academy classroom interiors')
    collision = bpy.data.scenes.new('Academy classroom furniture collisions')
    finishes = {'plaster': ('暖白墙面', 'dbd6c9'), 'ceiling': ('白色顶板与梁', 'e5e0d6'),
                'grout': ('地砖灰缝', '929088'), 'tile': ('米灰地砖', 'b9b3a5'),
                'tile_light': ('米灰地砖浅色', 'c1bcb0'), 'tile_warm': ('米灰地砖暖色', 'b8ac9a'),
                'skirting': ('灰色踢脚砖', '8e8b85'), 'wood': ('深色门框', '543427'),
                'warm_frame': ('浅棕窗框', '9d806b'), 'window_frame': ('深灰窗框', '4a5552')}
    # Approximate bounced fixture light in the web renderer's indoor shadows.
    fill = {'ceiling': .17, 'plaster': .10, 'tile': .045, 'tile_light': .045, 'tile_warm': .045}
    material = {key: solid_material(*value, geometry, fill.get(key, 0)) for key,value in finishes.items()}
    report = []
    for grade, style in ((1, 'classic'), (2, 'modern')):
        grade_rooms = [room for room in rooms if room.grade == grade]
        if not grade_rooms:
            raise ValueError(f'No Grade {grade} classrooms found')
        architecture, collision_mesh = geometry.Mesh(), geometry.Mesh()
        all_kit = None
        label = '高一' if grade == 1 else '高二'
        for index, room in enumerate(grade_rooms):
            shell(architecture, collision_mesh, room, index)
            curtains = [('left' if sign < 0 else 'right', start, end, bottom, top)
                        for sign, start, end, bottom, top, _ in room.windows
                        if all(door_sign != sign or end <= door_start-.10 or start >= door_end+.10
                               for door_sign, door_start, door_end, *_ in room.doors)]
            kit, blockers = furniture.build_classroom(
                room.width, room.depth, room.height - .08, curtain_windows=curtains,
                entry_centers=tuple((start + end) / 2 for _, start, end, _, _ in room.doors),
                ac_side='left' if all(sign > 0 for sign, *_ in room.doors) else 'right',
                seed=grade * 100 + index, variant=style,
            )
            if all_kit is None:
                all_kit = type(kit)()
            all_kit.append_transformed(kit, room.matrix)
            for cx,cy,cz,sx,sy,sz in blockers:
                box(collision_mesh, room, (cx,cy,cz), (sx,sy,sz), 'collision')
            report.append(visits(room, scale, blockers))

        finish = architecture.object(visible, f'{label}学堂 · 教室墙面地砖与门框', material)
        collider = collision_mesh.object(collision, f'{label}学堂 · 教室家具和窗碰撞')
        for obj in (finish, collider):
            obj['layout_source'] = 'v50 学堂门窗与楼板定位及教室实拍'
        furnishings = bpy.data.collections.new(f'{label}学堂教室家具')
        visible.collection.children.link(furnishings)
        obj = all_kit.emit(f'{label}学堂 · 教室家具与灯具', Matrix.Identity(4), furnishings)
        obj['source_object'] = obj.name
        obj['source_collection'] = COLLECTION
    return visible, collision, report


def allow_daylight(document):
    names = {'19 高一学堂 · v50': {'玻璃蓝.002'},
             '22 高二学堂 · v34': {'高二前翼 · 深灰玻璃', '玻璃蓝.002'}}
    materials = document['materials']
    lighter = {}
    for node in document['nodes']:
        if node.get('name') not in names:
            continue
        for primitive in document['meshes'][node['mesh']]['primitives']:
            index = primitive.get('material')
            if index is None or materials[index]['name'] not in names[node['name']]:
                continue
            if index not in lighter:
                material = deepcopy(materials[index])
                material['name'] += ' · 教学楼透光'
                material['alphaMode'] = 'BLEND'
                material['doubleSided'] = False
                pbr = material.setdefault('pbrMetallicRoughness', {})
                pbr['baseColorFactor'] = [.28, .36, .37, .24]
                pbr['metallicFactor'] = .08
                pbr['roughnessFactor'] = .30
                lighter[index] = len(materials)
                materials.append(material)
            primitive['material'] = lighter[index]


def graft(original, supplement, helpers, *, collision, previous_grade_two_shift=None, update_daylight=True):
    # The additions use solid materials and share the surveyed academy's parent transform.
    base, binary = helpers.read_glb(original)
    addon, payload = helpers.read_glb(supplement)
    if len(base['buffers']) != 1 or len(addon['buffers']) != 1 or 'images' in addon:
        raise ValueError('Expected a single-buffer supplement with solid materials')
    if previous_grade_two_shift is not None:
        layout = importlib.import_module('relocate-qingling-square')
        labels = {'高一学堂', '高二学堂'}
        suffixes = {'教室墙面地砖与门框', '教室家具和窗碰撞', '教室家具与灯具'}
        obsolete = {i for i in layout.nodes_in_scene(base)
                    if len(parts := layout.source(base,i).split(' · ')) == 2
                    and parts[0] in labels and parts[1] in suffixes}
        expected = 2 if collision else 4
        if len(obsolete) != expected:
            raise ValueError(f'Expected {expected} replaceable classroom meshes, found {len(obsolete)}')
        layout.deactivate(base, obsolete)
        for node in addon['nodes']:
            name = node.get('extras', {}).get('source_object', node.get('name',''))
            if name.startswith('高二学堂 · 教室'):
                dx,dz = previous_grade_two_shift
                node['translation'] = [dx,0,dz]
    parent = next(node for node in base['nodes'] if node['name'] == ACADEMY_ROOT)
    existing = {node['name'] for node in base['nodes']}
    if existing.intersection(node['name'] for node in addon['nodes']):
        raise ValueError('Classroom geometry is already present')
    if not collision and previous_grade_two_shift is None and update_daylight:
        allow_daylight(base)
    keys = ('bufferViews', 'accessors', 'materials', 'meshes', 'nodes')
    offsets = {key: len(base.get(key, [])) for key in keys}
    binary, payload = binary[8:], payload[8:]
    for view in addon['bufferViews']:
        view['byteOffset'] = len(binary) + view.get('byteOffset', 0)
    for accessor in addon['accessors']:
        if 'bufferView' in accessor:
            accessor['bufferView'] += offsets['bufferViews']
    for mesh in addon['meshes']:
        for primitive in mesh['primitives']:
            primitive['attributes'] = {key: index + offsets['accessors']
                                       for key, index in primitive['attributes'].items()}
            primitive['indices'] += offsets['accessors']
            if 'material' in primitive:
                primitive['material'] += offsets['materials']
            draco = primitive.get('extensions', {}).get('KHR_draco_mesh_compression')
            if draco:
                draco['bufferView'] += offsets['bufferViews']
    parent['children'].extend(index + offsets['nodes'] for index in addon['scenes'][addon['scene']]['nodes'])
    for node in addon['nodes']:
        if 'mesh' in node:
            node['mesh'] += offsets['meshes']
        if 'children' in node:
            node['children'] = [index + offsets['nodes'] for index in node['children']]
    for key in keys + ('extensionsUsed', 'extensionsRequired'):
        if key in addon:
            if key.startswith('extensions'):
                base[key] = sorted(set(base.get(key, [])) | set(addon[key]))
            else:
                base.setdefault(key, []).extend(addon[key])
    total = len(binary) + len(payload)
    base['buffers'][0]['byteLength'] = total
    return helpers.write_glb(base, pack('<I4s',total,b'BIN\0') + binary + payload)


def update_landmarks(source, output, report):
    data = json.loads((source / LANDMARKS).read_text(encoding='utf-8'))
    landmarks = data['landmarks']
    tours = (
        ('grade_one', 'grade_one_classroom', '高一学堂教室', '北排 101',
         '北排一层教室。木色课桌上摆着书本，窗侧设深绿布帘，讲台上方是绿板、教学屏与条形灯。'),
        ('junior_academy', 'grade_two_classroom', '高二学堂教室', '靠前排 1层教室1',
         '靠前排一层教室。走廊的红砖柱与灰地砖衔接教室门口，室内摆放并排的暖黄色单人课桌，配有绿板、教学屏和吊扇。'),
    )
    for parent, key, name, room_name, description in tours:
        old = next((item for item in landmarks if item['id'] == key), None)
        if old:
            landmarks.remove(old)
        index = next(i for i, item in enumerate(landmarks) if item['id'] == parent)
        view = next(item for item in report if item['room'] == room_name)
        position = [view['camera_target'][0], view['walk_pos'][1], view['camera_target'][2]]
        item = dict(id=key, name=name, category='teaching', zone='zone_02_campus_modern',
                    zone_asset=f'assets/{RENDER.as_posix()}', position=position, description=description)
        for field in ('walk_pos', 'camera_pos', 'camera_target'):
            item[field] = view[field]
        for field in ('position', 'walk_pos', 'camera_pos', 'camera_target'):
            x, y, z = item[field]
            item['blender_' + field] = [x, -z, y]
        landmarks.insert(index + 1, item)
    (output / LANDMARKS).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('survey', type=Path)
    parser.add_argument('--layout-only', action='store_true')
    parser.add_argument('--replace-existing', nargs=2, type=float, metavar=('WORLD_X','WORLD_Z'))
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    exporter = importlib.import_module('export-v50-academies')
    entrance = importlib.import_module('academy-entrance')
    geometry = importlib.import_module('v50-garden')
    helpers = importlib.import_module('rotate-heritage-halls')
    doc, _ = helpers.read_glb((args.source / RENDER).read_bytes())
    scale = next(node['scale'][0] for node in doc['nodes'] if node['name'] == ACADEMY_ROOT)
    survey = json.loads(args.survey.read_text(encoding='utf-8'))
    rooms = read_rooms(survey, exporter, entrance)
    shift = tuple(value / scale for value in args.replace_existing) if args.replace_existing else None
    args.output.mkdir(parents=True, exist_ok=True)
    if args.layout_only:
        report = [visits(room,scale,[]) for room in rooms]
    else:
        furniture = importlib.import_module('classroom_furniture')
        visible, colliders, report = build_assets(rooms, exporter, geometry, furniture, scale)
        with TemporaryDirectory(dir=args.output) as temporary:
            for scene, path, collision in ((visible, RENDER, False), (colliders, COLLISION, True)):
                original = (args.source / path).read_bytes()
                addon = Path(temporary) / path.name
                exporter.export_scene(scene, addon, collider=collision)
                output = args.output / path
                output.parent.mkdir(parents=True, exist_ok=True)
                with output.open('xb') as stream:
                    stream.write(graft(original, addon.read_bytes(), helpers, collision=collision,
                                       previous_grade_two_shift=shift))
                if shift is not None:
                    codec = importlib.import_module('compact-campus-glb')
                    document, payload = codec.read_glb(output)
                    document, payload = codec.compact(document, payload)
                    output.write_bytes(codec.write_glb(document, payload))
        if args.replace_existing:
            old = (args.source / LANDMARKS).read_bytes()
            (args.output / LANDMARKS).write_bytes(old)
            dx,dz = args.replace_existing
            for view in report:
                if view['grade'] == 2:
                    for key in ('board_origin','walk_pos','camera_pos','camera_target'):
                        x,y,z = view[key]
                        view[key] = [round(x+dx,5),y,round(z+dz,5)]
                    for door in view['doors']:
                        for key in ('corridor','threshold','room'):
                            x,y,z = door[key]
                            door[key] = [round(x+dx,5),y,round(z+dz,5)]
        else:
            update_landmarks(args.source, args.output, report)
    (args.output / 'classroom-layout.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8',
    )
    print(f'Fitted Grade One = {sum(room.grade == 1 for room in rooms)}, '
          f'Grade Two = {sum(room.grade == 2 for room in rooms)}.', flush=True)


if __name__ == '__main__':
    main()
