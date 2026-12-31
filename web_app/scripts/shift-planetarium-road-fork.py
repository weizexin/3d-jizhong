"""Fit the lower three-way junction to the satellite mark near the planetarium."""

from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from shapely import LineString, Point, box, get_parts, union_all

PAVING = '复核路网 · 沥青路面'
SHOULDER = '复核路网 · 路肩挡土收边'
PAINT = '复核路网 · 车道标线'
WALK_AND_BANK = {
    '定向图黄线 · 转盘至初中教学楼步梯',
    '定向图 · 天象馆绕弯上行至校训牌 · 保留两端',
}
WALK_AND_BANK_COLLISION = {
    '定向图黄线 · 转盘至初中教学楼步梯碰撞',
    '定向图 · 天象馆绕弯上行至校训牌碰撞 · 保留两端',
}
OLD_JUNCTION = (-126.246, 48.662)
JUNCTION = (-129.314, 55.297)
OLD_ROUTES = (
    (OLD_JUNCTION, (-137.28, 69.0)),
    (OLD_JUNCTION, (-108.0, 43.59)),
    (OLD_JUNCTION, (-139.198, 36.99), (-144.31, 32.98)),
)
ROUTES = (
    (JUNCTION, (-137.28, 69.0)),
    (JUNCTION, (-125.45, 52.37), (-118.25, 46.65), (-108.0, 43.59)),
    (JUNCTION, (-130.95, 48.52), (-136.11, 40.47), (-144.31, 32.98)),
)


def corridor(polyline, radius, end_extension=0):
    points = [Vector((x, -z)) for x, z in polyline]
    if end_extension:
        points[-1] += (points[-1] - points[-2]).normalized() * end_extension
    return LineString(points).buffer(radius, cap_style=2)


def road(scene, geometry, footprint, palette):
    mesh = geometry.Mesh()
    for part in get_parts(footprint):
        if part.interiors:
            raise ValueError('The 3-arm junction should not enclose any region')
        points = [Vector(v) for v in list(part.exterior.coords)[:-1]]
        mesh.polygon(points, -.042, 'asphalt')
    physical = palette is None
    name = PAVING + ('碰撞' if physical else '') + ' · 天象馆转盘侧三岔'
    obj = mesh.object(scene, name, palette)
    if physical:
        obj['collider_kind'] = 'walkable_surface'
    obj['layout_source'] = '用户卫星标注下方三岔'


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    args.output.mkdir()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    helper = import_module('rotate-heritage-halls')
    layout = import_module('relocate-qingling-square')
    clip = import_module('clip-campus-boundary')
    codec = import_module('compact-campus-glb')
    geometry = import_module('v50-garden')
    graft = import_module('connect-heritage-gate').graft
    old = union_all([corridor(leg, 3.65) for leg in OLD_ROUTES])
    new = union_all([corridor(leg, 3.0, .35) for leg in ROUTES])
    world = box(-2000, -2000, 2000, 2000)
    keep = world.difference(old)
    clear_pavement = world.difference(new.buffer(.06))
    # Remove the wall fragment across the blue court junction. Its ends
    # outside the overlapping road surfaces still retain the verge.
    clear_shoulder = keep.difference(Point(-52.93, -29.51).buffer(1.25))
    with TemporaryDirectory(dir=args.output) as folder:
        scratch = Path(folder)
        for relative, physical in (('zones/zone_02_campus_modern.glb', False), ('colliders/campus_collider.glb', True)):
            source = args.source / relative
            document, binary = helper.read_glb(source.read_bytes())
            labels = {PAVING + '碰撞', SHOULDER + '碰撞'} if physical else {PAVING, SHOULDER, PAINT}
            obstacles = WALK_AND_BANK_COLLISION if physical else WALK_AND_BANK
            targets = {i for i in layout.nodes_in_scene(document) if layout.source(document, i) in labels | obstacles}
            scene, objects = layout.embedded_meshes(helper, document, binary, targets, scratch / 'roads.glb')
            scene_materials = {m['name'] for m in document.get('materials', [])}
            if not physical:
                for obj in objects:
                    for slot, material in enumerate(obj.data.materials):
                        if material.name in scene_materials:
                            continue
                        name, _, suffix = material.name.rpartition('.')
                        if not suffix.isdecimal() or name not in scene_materials:
                            raise ValueError(f'Unexpected material in road fork: {material.name}')
                        obj.data.materials[slot] = bpy.data.materials[name]
            for obj in objects:
                name = obj.get('source_object', obj.name)
                region = keep
                if name in obstacles:
                    region = clear_pavement
                elif name in {SHOULDER, SHOULDER + '碰撞'}:
                    region = clear_shoulder
                obj.data = clip.trim_surface(obj, region)
            layout.deactivate(document, targets)
            asphalt = None if physical else next(m for obj in objects for m in obj.data.materials if m.name == '校道 · 铅灰')
            road(scene, geometry, new, None if physical else {'asphalt': asphalt})
            if not physical:
                layout.existing_palette(scene, scene_materials)
            overlay = layout.export_scene(scene, scratch / 'fork.glb', physical=physical)
            combined = scratch / 'combined.glb'
            combined.write_bytes(graft(helper, helper.write_glb(document, binary), overlay))
            packed, payload = codec.compact(*codec.read_glb(combined))
            target = args.output / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(codec.write_glb(packed, payload))
    print(f'天象馆转盘侧三岔 {OLD_JUNCTION} → {JUNCTION}')


if __name__ == '__main__':
    main()
