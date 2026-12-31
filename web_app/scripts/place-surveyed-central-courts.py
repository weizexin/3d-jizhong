"""Place the three basketball courts and the long volleyball area from survey outlines."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import bpy
from mathutils import Vector
from shapely import Polygon, box, union_all

MODERN = Path('zones/zone_02_campus_modern.glb')
COLLIDER = Path('colliders/campus_collider.glb')
TREES = Path('zones/zone_03_foliage.glb')
OLD = '旧科学馆旁篮球场'
COURT = '旧科学馆旁 · 三片篮球场'
VOLLEY = '旧科学馆旁 · 长排球场'
COURT_ACCESS = '旧科学馆 · 球场低坪短接步道'
FLOOR = -.006


def ring(polygon):
    return [Vector((x, -z)) for x, z in list(polygon.exterior.coords)[:-1]]


def frame(geometry, sports, polygon):
    points = ring(polygon)
    center = sum(points, Vector((0, 0))) / len(points)
    return sports.sports_frame(geometry, SimpleNamespace(points=points, center=center))


def basketball(scene, geometry, sports, pitches, palette):
    mesh = geometry.Mesh()
    for pitch in pitches:
        mesh.prism(ring(pitch), -.22, FLOOR, 'court_outer')
        if palette is None:
            continue
        axes, length, width = frame(geometry, sports, pitch)
        sports.basketball(geometry, mesh, axes, length, width, FLOOR)
        for side in (-1, 1):
            mesh.polygon(axes.rect(side * (length * .457 - width * .16), 0,
                                   width * .32, width * .34), FLOOR + .013, 'key')
    obj = mesh.object(scene, COURT, palette)
    obj['layout_source'] = '卫星图体育场轮廓与用户标注航拍'
    if palette is None:
        obj['collider_kind'] = 'terrain'


def volleyball(scene, geometry, sports, lanes, platform, palette):
    mesh = geometry.Mesh()
    mesh.prism(ring(platform), -.22, FLOOR, 'court_outer')
    if palette is not None:
        for lane in lanes:
            axes, length, width = frame(geometry, sports, lane)
            half_length, half_width = length * .482, width * .475
            mesh.polygon(axes.rect(0, 0, half_length * 2, half_width * 2), FLOOR + .006, 'volley')
            sports.lines(geometry, mesh, axes, (-half_length, half_length), (-half_width, half_width), FLOOR + .024)
            for x in (-3, 0, 3):
                sports.mark(geometry, mesh, axes, (x, -half_width), (x, half_width), FLOOR + .024)
            post = half_width + .20
            for y in (-post, post):
                geometry.tube(mesh, axes.point(0, y, FLOOR), axes.point(0, y, FLOOR + 2.56), .046, 'hoop', 8)
            for height in (1.44, 1.69, 1.94, 2.19, 2.43):
                geometry.tube(mesh, axes.point(0, -post, FLOOR + height),
                              axes.point(0, post, FLOOR + height), .008, 'lines', 4)
            for column in range(1, 32):
                y = -post + column * 2 * post / 32
                geometry.tube(mesh, axes.point(0, y, FLOOR + 1.44),
                              axes.point(0, y, FLOOR + 2.43), .005, 'lines', 4)
    obj = mesh.object(scene, VOLLEY, palette)
    obj['layout_source'] = '用户确认的路边长排球场，场内标线参考卫星影像'
    if palette is None:
        obj['collider_kind'] = 'terrain'


def trim_approach(helper, layout, clip, document, binary, scene, footprint, scratch):
    [index] = [index for index in layout.nodes_in_scene(document)
               if layout.source(document, index) == COURT_ACCESS]
    imported, [source] = layout.embedded_meshes(helper, document, binary, {index}, scratch / 'court-approach.glb')
    retained = box(-1000, -1000, 1000, 1000).difference(footprint)
    mesh = clip.trim_surface(source, retained)
    if not mesh.polygons:
        raise ValueError('The stone approach must still meet the basketball apron')
    obj = bpy.data.objects.new(COURT_ACCESS, mesh)
    for key, value in source.items():
        obj[key] = value
    scene.collection.objects.link(obj)
    bpy.context.window.scene = scene
    bpy.data.scenes.remove(imported)
    layout.deactivate(document, {index})


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('survey', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    args.output.mkdir()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    helper = import_module('rotate-heritage-halls')
    layout = import_module('relocate-qingling-square')
    clip = import_module('clip-campus-boundary')
    align = import_module('align-old-science-courts')
    codec = import_module('compact-campus-glb')
    geometry = import_module('v50-garden')
    sports = import_module('v50-northwest-terrain')
    graft = import_module('connect-heritage-gate').graft
    survey = json.loads(args.survey.read_text())
    courts = [Polygon(item['outline_xz']) for name, item in survey.items() if name.startswith('主场')]
    lanes = [Polygon(item['outline_xz']) for name, item in survey.items() if name.startswith('小场')]
    if len(courts) != 3 or len(lanes) != 2:
        raise ValueError('Expected three main courts and two outlines on a shared volleyball surface')
    platform = union_all(lanes).minimum_rotated_rectangle
    planar_area = union_all([*courts, platform])
    # Foliage clipping is in Blender XY while the survey is in Three.js XZ.
    foliage_clearance = union_all([Polygon(ring(pitch)) for pitch in [*courts, platform]]).buffer(.25)
    court_aprons = union_all([Polygon(ring(pitch)) for pitch in courts])
    style_names = {
        **align.MATERIALS,
        'court_inner': '旧科学馆篮球场 · 浅青铺面',
        'key': '旧科学馆篮球场 · 砖红罚球区',
        'volley': 'O6 · 球场绿',
    }
    with TemporaryDirectory(dir=args.output) as folder:
        scratch = Path(folder)
        for path in (MODERN, COLLIDER, TREES):
            source = args.source / path
            document, binary = helper.read_glb(source.read_bytes())
            scene = bpy.data.scenes.new(path.stem)
            bpy.context.window.scene = scene
            if path == TREES:
                align.prune_court_trees(scene, clip, document, source, foliage_clearance)
            else:
                old = {index for index in layout.nodes_in_scene(document)
                       if layout.source(document, index).startswith(OLD)}
                if len(old) != (2 if path == MODERN else 1):
                    raise ValueError(f'Unexpected previous court nodes in {path}: {old}')
                layout.deactivate(document, old)
                trim_approach(helper, layout, clip, document, binary, scene, court_aprons, scratch)
                palette = {key: bpy.data.materials.new(name) for key, name in style_names.items()} if path == MODERN else None
                basketball(scene, geometry, sports, courts, palette)
                volleyball(scene, geometry, sports, lanes, platform, palette)
            base = helper.write_glb(document, binary)
            if scene.objects:
                layout.existing_palette(scene, {m['name'] for m in document.get('materials', [])})
                overlay = layout.export_scene(scene, scratch / 'central-courts.glb', physical=path == COLLIDER)
                base = graft(helper, base, overlay)
            joined = scratch / 'joined.glb'
            joined.write_bytes(base)
            packed, payload = codec.compact(*codec.read_glb(joined))
            target = args.output / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(codec.write_glb(packed, payload))
    print(f'旧科学馆球场改按卫星图铺设，三片篮球场及长排球场总面积 {planar_area.area:.2f} 平方米')


if __name__ == '__main__':
    main()
