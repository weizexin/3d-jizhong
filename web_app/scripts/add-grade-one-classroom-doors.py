"""Attach fixed-open classroom door leaves to the v18/v19 Grade One campus models.

Run with Blender:
  blender -b --factory-startup --python-exit-code 1 --python add-grade-one-classroom-doors.py \
    -- INPUT_ASSETS OUTPUT_ASSETS
"""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import cos, radians, sin
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


ASSETS = ('zones/academies_v50.glb', 'colliders/academies_v50_collider.glb')
NAMES = ('高一学堂 · 教室常开门扇', '高一学堂 · 教室门扇碰撞')
OPEN_ANGLE = 110
OPEN_COS = cos(radians(OPEN_ANGLE))
OPEN_SIN = sin(radians(OPEN_ANGLE))
DOOR_THICKNESS = .044
SIDE_GAP = .058
BASE_GAP = .026
REPRESENTATIVE_ROOMS = {'north-101', 'north-304', 'middle-101', 'middle-302', 'south-101', 'south-304'}


class OpenDoor:
    def __init__(self, room, opening, door_top):
        side = opening['side']
        start, end = opening['start'], opening['end']
        from_end = start >= room['depth'] / 2
        end_direction = -1 if from_end else 1
        self.level = room['floor_y']
        self.width = end - start - 2 * SIDE_GAP
        self.height = door_top - .060
        along = Vector((room['depth_axis_xz'][0], -room['depth_axis_xz'][1]))
        across = Vector((room['width_axis_xz'][0], -room['width_axis_xz'][1]))
        origin = Vector((room['origin_xz'][0], -room['origin_xz'][1]))
        hinge_along = start + SIDE_GAP if not from_end else end - SIDE_GAP
        hinge_across = side * (room['width'] / 2 + .021)
        self.hinge = origin + along * hinge_along + across * hinge_across
        self.direction = along * (end_direction * OPEN_COS) - across * (side * OPEN_SIN)
        self.normal = Vector((-self.direction.y, self.direction.x))

    def point(self, span, depth, height=0):
        p = self.hinge + self.direction * span + self.normal * depth
        return Vector((p.x, p.y, self.level + height))

    def box(self, mesh, start, end, lower, upper, depth, material):
        points = [self.point(u, v).xy for u, v in ((start,-depth),(end,-depth),(end,depth),(start,depth))]
        mesh.prism(points, self.level + lower, self.level + upper, material)

    def build(self, geo, visible, physical):
        stile, top = .092, self.height
        half_thickness = DOOR_THICKNESS / 2
        width = self.width
        window_low, window_high = 1.48, top - .145
        self.box(physical, 0, width, BASE_GAP, top, half_thickness, 'wood')
        for start, end in ((0,stile),(width-stile,width)):
            self.box(visible, start, end, BASE_GAP, top, half_thickness, 'frame')
        self.box(visible, stile, width-stile, BASE_GAP, window_low, half_thickness-.003, 'wood')
        self.box(visible, stile, width-stile, window_high, top, half_thickness, 'frame')
        self.box(visible, stile, width-stile, window_low-.02, window_low+.026, half_thickness, 'frame')
        self.box(visible, stile, width-stile, window_low+.026, window_high, .006, 'glass')
        for h in (.23, 1.17, 2.08):
            geo.tube(visible, self.point(.011,0,h), self.point(.011,0,h+.093), .014, 'metal', 8)

        # Put a low-profile lever and its spindle on both faces of the leaf.
        for side in (-1, 1):
            at = width - .056
            geo.tube(visible, self.point(at,0,1.03), self.point(at,side*.051,1.03), .018, 'metal', 10)
            geo.tube(visible, self.point(at,side*.051,1.03), self.point(at-.105,side*.051,1.03),
                     .011, 'metal', 8)
            geo.tube(visible, self.point(at,side*.020,1.03), self.point(at,side*.026,1.03),
                     .030, 'metal', 10)


def door_materials(geo, classroom):
    materials = {}
    base = {key: classroom.COLORS[key][1:] for key in ('doorframe', 'glass')}
    for name, (color, roughness) in (
        ('frame',base['doorframe']), ('wood',('76513e',.66)), ('glass',base['glass']), ('metal',('8d9494',.32)),
    ):
        label = {'frame':'棕色边框','wood':'深棕木饰面','glass':'上部透光玻璃','metal':'拉丝金属'}[name]
        mat = bpy.data.materials.new(f'高一学堂教室门 · {label}')
        rgb = tuple(geo.linear(int(color[n:n+2], 16) / 255) for n in (0,2,4))
        mat.diffuse_color = (*rgb, 1)
        mat.use_nodes = True
        shader = mat.node_tree.nodes['Principled BSDF']
        shader.inputs['Base Color'].default_value = (*rgb, 1)
        shader.inputs['Roughness'].default_value = roughness
        if name == 'glass':
            mat.surface_render_method = 'BLENDED'
            shader.inputs['Alpha'].default_value = .30
        if name == 'metal':
            shader.inputs['Metallic'].default_value = .56
        materials[name] = mat
    return materials


def door_walk(room, side, start, end, ordinal):
    along = (start + end) / 2
    half_width = room['width'] / 2
    stops = []
    for offset in (.66, .12, -.70):
        across = side * (half_width + offset)
        x, z = [round(p + along*a + across*b, 5) for p,a,b in zip(
            room['origin_xz'], room['depth_axis_xz'], room['width_axis_xz'],
        )]
        stops.append([x, room['floor_y'], z])
    label = '负向走廊' if side < 0 else '正向走廊'
    return {'name': f"高一{room['room']} {label}第{ordinal}门", 'points_xyz_m': stops, 'tolerance': .13}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    geo = import_module('v50-garden')
    classroom = import_module('export-grade-one-classroom-shell')
    layout = import_module('create-grade-one-classroom-layout')
    export = import_module('export-v50-academies').export_scene
    compact = import_module('compact-campus-glb')
    graft = import_module('graft-world-models')
    data = json.loads((args.source/'landmarks.json').read_text(encoding='utf-8'))
    revision = data['local_revision']
    grade = revision['academy_classrooms']['grade_one']
    rooms = layout.build(grade['forward_extension']['meters'])['rooms']
    if not (len(rooms) == grade['classroom_count'] == 34 and grade['bays_per_floor_per_row'] == 4):
        raise ValueError('Expected the v18 Grade One 34-classroom teaching layout')
    visible, physical = geo.Mesh(), geo.Mesh()
    widths, walks = [], []
    for room in rooms:
        door_counts = {}
        for opening in room['door_openings']:
            door = OpenDoor(room, opening, classroom.DOOR_TOP)
            door.build(geo, visible, physical)
            widths.append(door.width)
            side = opening['side']
            door_counts[side] = door_counts.get(side, 0) + 1
            if room['id'] in REPRESENTATIVE_ROOMS:
                walks.append(door_walk(room, side, opening['start'], opening['end'], door_counts[side]))
    if len(widths) != 88:
        raise ValueError('Expected all 88 doorways across the three teaching rows')

    args.destination.mkdir(parents=True, exist_ok=False)
    materials = door_materials(geo, classroom)
    with TemporaryDirectory(dir=args.destination.parent) as path:
        for i, (asset, name, mesh) in enumerate(zip(ASSETS, NAMES, (visible,physical))):
            collider = i == 1
            scene = bpy.data.scenes.new(name)
            obj = mesh.object(scene, name, None if collider else materials)
            obj['layout_source'] = '高一三排教室门洞、室内外走廊和原门框尺寸'
            addon = Path(path)/Path(asset).name
            export(scene, addon, collider=collider)
            output = args.destination/asset
            output.parent.mkdir(exist_ok=True)
            output.write_bytes(graft.append_models(compact, args.source/asset, [addon]))
    # The leaf projects into the opening only at the hinge. The opposite
    # jamb consumes 45 mm inside the original clear wall opening.
    net_width = min(widths) + SIDE_GAP - DOOR_THICKNESS / 2 * OPEN_SIN - .045
    grade['door_leaves'] = {
        'count': len(widths), 'walks': walks,
        'leaf_width_m': round(min(widths), 3), 'minimum_clear_width_m': round(net_width, 3),
        'inward_angle_deg': OPEN_ANGLE, 'visible_node': NAMES[0], 'collider_node': NAMES[1],
    }
    (args.destination/'landmarks.json').write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
