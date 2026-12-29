"""Add the two-storey clinic row east of the path north of Alumni Hall."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


NAME = '医务室 · 两层排屋'
LANDMARK_ID = 'campus_clinic'
VISUAL = Path('zones/academies_v50.glb')
COLLIDER = Path('colliders/academies_v50_collider.glb')
LEFT, RIGHT = -118.2, -111.4
NORTH, SOUTH = -153.5, -136.5
CENTER = round((LEFT + RIGHT) / 2, 2)
FLOOR = .04
ROOF = 6.35
COLORS = {
    'wall': ((.71, .66, .54), .84),
    'trim': ((.78, .76, .68), .8),
    'base': ((.37, .37, .33), .86),
    'roof': ((.23, .24, .23), .87),
    'glass': ((.23, .34, .38), .28),
    'frame': ((.19, .24, .22), .62),
    'door': ((.19, .30, .26), .69),
}


def footprint(left, right, north, south):
    return [Vector((x, -z)) for x, z in ((left, south), (right, south), (right, north), (left, north))]


def block(mesh, left, right, north, south, bottom, top, material):
    mesh.prism(footprint(left, right, north, south), bottom, top, material)


def materials():
    palette = {}
    for key, (color, roughness) in COLORS.items():
        material = bpy.data.materials.new(f'{NAME} · {key}')
        material.use_nodes = True
        material.diffuse_color = (*color, 1)
        shader = material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value = (*color, 1)
        shader.inputs['Roughness'].default_value = roughness
        palette[key] = material
    return palette


def build(scene, physical):
    garden = import_module('v50-garden')
    mesh = garden.Mesh()
    block(mesh, LEFT, RIGHT, NORTH, SOUTH, -.25, FLOOR, 'base')
    block(mesh, LEFT, RIGHT, NORTH, SOUTH, FLOOR, ROOF, 'wall')
    block(mesh, LEFT - .22, RIGHT + .22, NORTH - .22, SOUTH + .22, ROOF, ROOF + .18, 'roof')
    block(mesh, CENTER - 1.26, CENTER + 1.26, SOUTH, -135.2, -.24, FLOOR, 'base')
    mesh.prism(footprint(CENTER - 1.26, CENTER + 1.26, -135.2, -129.7),
               -.24, [-.028, -.028, FLOOR, FLOOR], 'base')
    if not physical:
        for y in (FLOOR + .24, 3.2):
            block(mesh, LEFT - .025, RIGHT + .025, NORTH - .025, SOUTH + .025,
                  y, y + .20, 'trim')
        for y in (1.1, 4.12):
            for z in (-150.7, -147.8, -144.9, -142.0, -139.1):
                for left, right, glass_left, glass_right in (
                    (LEFT - .065, LEFT, LEFT - .073, LEFT - .065),
                    (RIGHT, RIGHT + .065, RIGHT + .065, RIGHT + .073),
                ):
                    block(mesh, left, right, z - .84, z + .84, y, y + 1.28, 'trim')
                    block(mesh, glass_left, glass_right, z - .72, z + .72, y + .11, y + 1.17, 'glass')
                    block(mesh, min(left, glass_left), max(right, glass_right), z - .027, z + .027,
                          y + .10, y + 1.18, 'frame')
        block(mesh, CENTER - .97, CENTER + .97, SOUTH, SOUTH + .08, FLOOR, 2.43, 'trim')
        block(mesh, CENTER - .80, CENTER + .80, SOUTH + .08, SOUTH + .11, FLOOR + .04, 2.29, 'door')
        block(mesh, CENTER - 1.21, CENTER + 1.21, SOUTH, SOUTH + .73, 2.52, 2.69, 'trim')
    obj = mesh.object(scene, NAME + (' · 碰撞' if physical else ''), None if physical else materials())
    obj['layout_source'] = '定向图右侧医务室箭头与模型地形；轮廓和外立面为估拟'
    if physical:
        obj['collider_kind'] = 'real_structure'


def append_to(source, target, physical, scratch):
    helper = import_module('rotate-heritage-halls')
    layout = import_module('relocate-qingling-square')
    graft = import_module('connect-heritage-gate').graft
    document, binary = helper.read_glb(source.read_bytes())
    scene = bpy.data.scenes.new('Campus clinic')
    bpy.context.window.scene = scene
    build(scene, physical)
    extra = layout.export_scene(scene, scratch, physical=physical)
    if not physical:
        addon, _ = helper.read_glb(extra)
        document.setdefault('materials', []).extend(addon['materials'])
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(graft(helper, helper.write_glb(document, binary), extra))


def update_landmarks(source, target):
    data = json.loads(source.read_text())
    if any(item['id'] == LANDMARK_ID for item in data['landmarks']):
        raise ValueError('Clinic landmark already exists')
    data['landmarks'].append({
        'id': LANDMARK_ID, 'name': '医务室', 'category': 'other',
        'zone': 'zone_02_campus_modern', 'zone_asset': f'assets/{VISUAL.as_posix()}',
        'position': [CENTER, FLOOR, (NORTH + SOUTH) / 2],
        'camera_pos': [-101.8, 14.6, -124.8], 'camera_target': [CENTER, 2.7, -144.5],
        'walk_pos': [CENTER, -.025, -130.1],
        'description': '校友楼北侧、步道东面的两层医务室排屋。位置按定向图标注估拟。',
    })
    data['local_revision']['campus_clinic'] = {
        'footprint_xz': [LEFT, NORTH, RIGHT, SOUTH],
        'storeys': 2, 'floor_y': FLOOR, 'eaves_y': ROOF,
        'source': '用户右图标注；轮廓、外立面和入口走向为模型估值',
    }
    target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    args.output.mkdir(parents=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    with TemporaryDirectory(dir=args.output) as scratch:
        for path, physical in ((VISUAL, False), (COLLIDER, True)):
            append_to(args.source / path, args.output / path, physical, Path(scratch) / path.name)
    update_landmarks(args.source / 'landmarks.json', args.output / 'landmarks.json')
    print(f'CLINIC {LEFT, NORTH, RIGHT, SOUTH} floor={FLOOR} roof={ROOF}')


if __name__ == '__main__':
    main()
