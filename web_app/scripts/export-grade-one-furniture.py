"""Export the furniture for the new four-room Grade One floor plans.

Run within Blender:
  blender -b --factory-startup --python-exit-code 1 --python export-grade-one-furniture.py -- ROOM_LAYOUT_JSON DESTINATION --scripts WEB_APP_SCRIPTS

The GLBs use world Three.js coordinates. Attach their nodes to the GLB scene root,
or apply the inverse of the receiving parent transform.
"""
from argparse import ArgumentParser
from hashlib import sha256
from importlib import import_module
import json
from math import hypot, isfinite
from pathlib import Path
import sys

import bpy
from mathutils import Matrix, Vector


VISUAL_NODE = '高一学堂 · 教室家具与灯具'
COLLISION_NODE = '高一学堂 · 独立教室家具碰撞'
BUFFER = .10


def number(value):
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError(f'Expected a finite number, got {value!r}')
    return float(value)


def xz(pair):
    x, z = map(number, pair)
    return x, z


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def verify_axis(pair):
    axis = xz(pair)
    if abs(hypot(*axis) - 1) > .001:
        raise ValueError(f'Axis must be normalized: {pair!r}')
    return axis


def frame(room):
    origin_x, origin_z = xz(room['origin_xz'])
    along_x, along_z = verify_axis(room['depth_axis_xz'])
    across_x, across_z = verify_axis(room['width_axis_xz'])
    if abs(dot((along_x, along_z), (across_x, across_z))) > .001:
        raise ValueError(f'{room["id"]}: width and depth must be perpendicular')
    # Convert the requested Y-up world placement to Blender's X, -Z, Y axes.
    return Matrix(((across_x, along_x, 0, origin_x), (-across_z, -along_z, 0, -origin_z),
                   (0, 0, 1, number(room['floor_y'])), (0, 0, 0, 1)))


def side_number(value):
    if type(value) is not int or value not in (-1, 1):
        raise ValueError(f'Corridor side must be ±1, got {value!r}')
    return value


def opening(entry, depth):
    side = side_number(entry['side'])
    start, end = number(entry['start']), number(entry['end'])
    if not 0 <= start < end <= depth:
        raise ValueError(f'Invalid side opening at {entry!r} for a room of depth {depth:.3f}')
    return side, start, end


def windows_for_room(room, depth, height, doors, sides):
    specified = room.get('curtain_windows')
    if specified is None:
        # This matches the two interior window bays in the suggested floor plan.
        specified = [{'side': side, 'start': start * depth, 'end': end * depth,
                      'sill': 1.04, 'head': min(2.39, height - .24)}
                     for side in sides for start, end in ((.22, .43), (.57, .78))]
    windows = []
    for entry in specified:
        side, start, end = opening(entry, depth)
        sill, head = number(entry['sill']), number(entry['head'])
        if not 0 <= sill < head <= height:
            raise ValueError(f'{room["id"]}: invalid window sill/head {entry!r}')
        # Match existing room builders: a curtain never overlaps a door or its trim.
        blocked = any(side == door_side and end > low - BUFFER and start < high + BUFFER
                      for door_side, low, high in doors)
        if not blocked and end - start >= .70 and head - sill + .24 >= .50:
            windows.append(('left' if side < 0 else 'right', start, end, sill, head))
    return windows


def append_mesh(target, local, transform):
    first = len(target.faces)
    target.append_transformed(local, transform)
    if transform.to_3x3().determinant() < 0:
        for i in range(first, len(target.faces)):
            target.faces[i] = target.faces[i][::-1]
            if target.face_uvs[i] is not None:
                target.face_uvs[i] = target.face_uvs[i][::-1]


def world_point(transform, local):
    x, z_flipped, y = transform @ Vector(local)
    return [round(x, 5), round(y, 5), round(-z_flipped, 5)]


def clearance(width, depth, desks):
    left = min(x - w / 2 for x, _, w, _ in desks)
    right = max(x + w / 2 for x, _, w, _ in desks)
    aisle_left = max(x + w / 2 for x, _, w, _ in desks if x < 0)
    aisle_right = min(x - w / 2 for x, _, w, _ in desks if x > 0)
    rear = max(y + .605 for _, y, _, _ in desks)
    return {
        'left_aisle': left + width / 2, 'center_aisle': aisle_right - aisle_left,
        'right_aisle': width / 2 - right, 'rear_cross_aisle': depth - rear,
    }


def route_points(width, depth, desks, doors, sides):
    rear = max(y + .605 for _, y, _, _ in desks)
    rear_y = (depth + rear) / 2
    front = min(y - d / 2 for _, y, _, d in desks)
    last_center = front + .48
    points = {}
    edge_desk = max(abs(x) + w / 2 for x, _, w, _ in desks)
    for side in sides:
        entries = [(start + end) / 2 for sign, start, end in doors if side == sign]
        if not entries:
            entries = [depth * .50]
        side_x = side * (edge_desk + width / 2) / 2
        for index, y in enumerate(entries, 1):
            points[f'{side}:{index}'] = [
                (side * (width / 2 - .37), y, 0),
                (side_x, y, 0),
                (side_x, rear_y, 0),
                (0, rear_y, 0),
                (0, last_center, 0),
            ]
    return points


def verify_room(room, imported, default_height, visible, physical):
    room_id = room['id']
    width, depth = number(room['width']), number(room['depth'])
    height = number(room.get('height', default_height))
    if width <= 0 or depth <= 0 or not 2.4 <= height <= 4.5:
        raise ValueError(f'{room_id}: invalid clear dimensions')
    transform = frame(room)
    sides = list(map(side_number, room['corridor_sides']))
    if len(sides) != len(set(sides)) or not sides:
        raise ValueError(f'{room_id}: expected a non-empty list of unique corridor sides')
    doors = [opening(entry, depth) for entry in room.get('door_openings', [])]
    if any(side not in sides for side, _, _ in doors):
        raise ValueError(f'{room_id}: door assigned to a wall without a corridor')
    curtains = windows_for_room(room, depth, height, doors, sides)
    desks = imported.desk_positions(width, depth, ())
    assert len(desks) == 28 and len({y for _, y, _, _ in desks}) == 7
    assert len({x for x, _, _, _ in desks}) == 4
    aisles = clearance(width, depth, desks)
    if min(aisles.values()) < .74:
        raise ValueError(f'{room_id}: cannot fit 56 seats with accessible circulation {aisles!r}')
    seed = int.from_bytes(sha256(room_id.encode('utf-8')).digest()[:4], 'little')
    kit, blockers = imported.build_classroom(
        width, depth, height, curtain_windows=curtains, variant='classic', seed=seed)
    append_mesh(visible, kit, transform)

    # Furniture groups remain protected by their original common envelope. The
    # short gap between individual desks is below the player's capsule width.
    only_blockers = imported.ClassroomMesh()
    for cx, cy, cz, sx, sy, sz in blockers:
        only_blockers.box((cx, cy, cz), (sx, sy, sz), 'desk_frame')
    # The 12cm raised platform is traversable and must support the player's feet.
    platform_width = min(width * .73, 5.9)
    platform_depth = min(1.35, depth * .21)
    only_blockers.box((0, platform_depth / 2, .06), (platform_width, platform_depth, .12), 'desk_frame')
    append_mesh(physical, only_blockers, transform)
    routes = {side: [world_point(transform, (x, local_z, floor)) for x, local_z, floor in path]
              for side, path in route_points(width, depth, desks, doors, sides).items()}
    return {
        'id': room_id, 'width': width, 'depth': depth, 'height': height,
        'rows': 7, 'groups_per_row': 4, 'desks': 56, 'chairs': 56,
        'row_pitch': round(sorted({y for _, y, _, _ in desks})[1] - desks[0][1], 4),
        'aisles': {name: round(value, 4) for name, value in aisles.items()},
        'corridor_sides': sides, 'curtained_windows': [list(window) for window in curtains],
        'door_openings': doors, 'route_points': routes,
        'row_one_pair_centres': [world_point(transform, (x, y, imported.DESK_TOP)) for x, y, _, _ in desks[:4]],
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('layout', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--scripts', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--height', type=float, default=3.24)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    sys.path.insert(0, str(args.scripts.resolve()))
    furniture = import_module('classroom_furniture')
    export = import_module('export-v50-academies').export_scene
    rooms = json.loads(args.layout.read_text(encoding='utf-8'))['rooms']
    if not rooms or any(not isinstance(room['id'], str) or not room['id'] for room in rooms):
        raise ValueError('Each classroom needs a distinct ID')
    if len({room['id'] for room in rooms}) != len(rooms):
        raise ValueError('Duplicate classroom id')
    args.output.mkdir(parents=True, exist_ok=False)
    visual_scene = bpy.data.scenes.new('Grade One student furniture')
    collider_scene = bpy.data.scenes.new('Grade One furniture collisions')
    visible = furniture.ClassroomMesh()
    physical = furniture.ClassroomMesh()
    details = [verify_room(room, furniture, args.height, visible, physical) for room in rooms]
    for kit, scene, name, collider, filename in (
        (visible, visual_scene, VISUAL_NODE, False, 'grade-one-furniture.glb'),
        (physical, collider_scene, COLLISION_NODE, True, 'grade-one-furniture-collider.glb'),
    ):
        built = kit.emit(name, collection=scene.collection)
        built['source_object'] = name
        built['layout_source'] = '高一学堂三排四开间 · 中排首层中间两开间留空 · 校园坐标'
        built['coordinate_system'] = 'Three.js world Y-up'
        export(scene, args.output / filename, collider=collider)
    report = {'room_count': len(rooms), 'desk_count': len(rooms) * 56, 'rooms': details}
    (args.output / 'grade-one-furniture-layout.json').write_text(json.dumps(
        report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    for room in details:
        print(room['id'], room['row_pitch'], room['aisles'], len(room['curtained_windows']), flush=True)


if __name__ == '__main__':
    main()
