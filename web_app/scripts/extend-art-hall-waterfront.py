"""Continue the arts hall timber deck around the lakeside edge of the annex."""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from mathutils import Vector
from shapely import LineString, Point, box, constrained_delaunay_triangles, get_parts
from shapely.geometry import shape
from shapely.ops import split

DECK = '萧友梅艺术馆 · 右转木栈道'
RAIL = '萧友梅艺术馆 · 右转木栈道临水栏杆'
WOOD = '萧友梅艺术馆 · 临湖环馆木栈道 · '
FINISH = {
    'wood': WOOD + '顺向木板', 'light': WOOD + '淡色木板',
    'dark': WOOD + '深色木板', 'metal': '艺术厅连廊 · 暖灰连梁',
}
ROUTE = (
    (-155.2, .30, 210.6), (-154.9, .29, 212.1), (-156.4, .33, 213.9),
    (-169.7, .48, 214.4), (-175.45, .49, 214.9), (-178.55, .485, 217.4),
    (-178.68, .46, 231.9), (-178.35, .405, 234.75), (-176.65, .27, 237.75),
    (-173.8, .177, 238.9),
)
# Only the submerged edge needs a guard; the existing deck overlaps the
# entrance, and the far end transitions onto the stone forecourt.
WATER_EDGE = (
    (-177.55, 214.0), (-180.48, 217.03), (-180.59, 222.0), (-180.64, 229.0),
    (-180.58, 231.9), (-180.25, 234.65), (-178.36, 238.45),
)
VISUAL = Path('zones/zone_02_campus_modern.glb')
COLLIDER = Path('colliders/campus_collider.glb')


def deck_surface(geometry, scene, palette, physical, original):
    line = LineString([(x, z) for x, _, z in ROUTE])
    annex = box(-176.253, 217.217, -164.395, 233.135)
    outline = line.buffer(2.02, cap_style=2, join_style=1)
    outline = outline.difference(original.buffer(-.004)).difference(annex.buffer(.015))
    original_edge = original.buffer(.012)
    stations = [line.project(Point(x, z)) for x, _, z in ROUTE]

    def grade(x, z):
        at = line.project(Point(x, z))
        for i, end in enumerate(stations[1:], 1):
            if at <= end:
                ratio = (at - stations[i - 1]) / (end - stations[i - 1])
                return ROUTE[i - 1][1] + ratio * (ROUTE[i][1] - ROUTE[i - 1][1])
        return ROUTE[-1][1]

    mesh = geometry.Mesh()
    cuts = ceil(line.length / (.82 if physical else .26))
    pieces = list(get_parts(outline))
    for i in range(1, cuts):
        at = i * line.length / cuts
        point = line.interpolate(at)
        along = line.interpolate(at + .035)
        normal = Vector((point.y - along.y, along.x - point.x)).normalized() * 2.8
        cutter = LineString([(point.x - normal.x, point.y - normal.y),
                             (point.x + normal.x, point.y + normal.y)])
        pieces = [part for region in pieces for part in get_parts(split(region, cutter)) if part.area > .00006]
    colors = ('wood', 'dark', 'wood', 'light', 'wood', 'dark', 'light')
    for index, polygon in enumerate(pieces):
        for tri in get_parts(constrained_delaunay_triangles(polygon)):
            ring = list(tri.exterior.coords)[:-1]
            if tri.exterior.is_ccw:
                ring.reverse()
            mesh.face([(x, -z, grade(x, z)) for x, z in ring], colors[index % len(colors)])
    for polygon in get_parts(outline):
        points = list(polygon.exterior.coords)
        for (x, z), (tx, tz) in zip(points, points[1:]):
            if original_edge.covers(Point((x + tx) / 2, (z + tz) / 2)):
                continue
            first, last = grade(x, z), grade(tx, tz)
            mesh.face([(x, -z, first), (x, -z, first - .14),
                       (tx, -tz, last - .14), (tx, -tz, last)], 'dark')
    walk = mesh.object(scene, DECK + ('碰撞' if physical else ''), palette)
    walk['collider_kind'] = 'walkable_surface'
    walk['layout_source'] = '现场批注和临湖实拍；折角后沿附楼临湖面延伸，远端按模型地坪估接'

    mesh = geometry.Mesh()
    up = Vector((0, 0, 1))
    for start, end in zip(WATER_EDGE, WATER_EDGE[1:]):
        a, b = [Vector((x, -z, grade(x, z))) for x, z in (start, end)]
        if physical:
            geometry.beam(mesh, a + up * .18, b + up * .18, .07, .39, 'metal')
            continue
        for top in (.11, .22, .32, .385):
            width = .027 if top > .38 else .009
            geometry.beam(mesh, a + up * top, b + up * top, width, width, 'metal')
        count = ceil((b - a).length / 1.22)
        for i in range(count):
            foot = a.lerp(b, i / count)
            bend = foot + Vector((-.15, 0, .27))
            geometry.beam(mesh, foot, bend, .06, .03, 'metal')
            geometry.beam(mesh, bend, foot + up * .385, .052, .028, 'metal')
    mesh.object(scene, RAIL + ('碰撞' if physical else ''), palette)
    if not physical:
        piers = geometry.Mesh()
        for x, z in ((-179.72, 218.9), (-177.53, 218.9), (-179.81, 224.2),
                     (-177.62, 224.2), (-179.80, 229.8), (-177.62, 229.8),
                     (-179.02, 234.15), (-176.94, 234.15)):
            corners = [Vector((x + dx, -z + dy)) for dx, dy in
                       ((-.13, -.13), (.13, -.13), (.13, .13), (-.13, .13))]
            piers.prism(corners, -.58, grade(x, z) - .12, 'metal')
        piers.object(scene, DECK + ' · 架台支座', palette)


def main():
    import bpy

    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    args.output.mkdir()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    helpers = import_module('rotate-heritage-halls')
    build = import_module('v50-garden')
    layout = import_module('relocate-qingling-square')
    codec = import_module('compact-campus-glb')
    graft = import_module('connect-heritage-gate').graft
    doc = json.loads((args.source / 'landmarks.json').read_text())
    link = doc['road_rework_stage']['local_pedestrian_links']['lanxi_art_boardwalk']
    old_outline = shape(link['deck_outline_xz'])
    for relative, physical in ((VISUAL, False), (COLLIDER, True)):
        with TemporaryDirectory(dir=args.output) as folder:
            scratch = Path(folder)
            base = (args.source / relative).read_bytes()
            document, _ = helpers.read_glb(base)
            scene = bpy.data.scenes.new('临湖木栈道延伸')
            palette = None
            if not physical:
                names = {material['name'] for material in document['materials']}
                assert set(FINISH.values()) <= names
                for material in bpy.data.materials:
                    if material.name in names:
                        material.name = 'Previous ' + material.name
                palette = {key: bpy.data.materials.new(name) for key, name in FINISH.items()}
            deck_surface(build, scene, palette, physical, old_outline)
            overlay = layout.export_scene(scene, scratch / 'deck.glb', physical=physical)
            joined = scratch / 'joined.glb'
            joined.write_bytes(graft(helpers, base, overlay))
            packed, payload = codec.compact(*codec.read_glb(joined))
            target = args.output / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(codec.write_glb(packed, payload))
    route = [(-156.45, .43, 208.7), *ROUTE, (-172.8, .163, 239.35)]
    (args.output / '栈道走线.json').write_text(json.dumps(route, indent=2) + '\n')


if __name__ == '__main__':
    main()
