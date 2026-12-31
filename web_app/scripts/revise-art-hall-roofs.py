"""Rebuild the lake-side music block roof and its raised link in a new asset directory."""

from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Vector
from shapely import MultiPoint, Polygon, box
from shapely.geometry import shape


HALL = '湖畔 · 弧形场馆'
DETAIL = '艺术馆 · 金属屋面、采光天窗和门厅'
MUSIC = 'O6 · 艺术馆银白展馆'
MUSIC_DETAIL = MUSIC + ' · 细部'
ANNEX = 'O6 · 艺术馆方形附楼'
ANNEX_DETAIL = ANNEX + ' · 细部'
OVAL_CAP = '艺术厅 · 石墨灰椭圆屋面'
RECTANGULAR_SKYLIGHT = '音乐教学楼 · 深色矩形天窗'
SOUTH_STRIP = '音乐教学楼 · 南端深绿窄檐'
CONNECTOR = '艺术厅 · 音乐教学楼高架连廊'
PALETTE = {
    'oval': ('艺术厅 · 石墨灰金属屋面', (.168, .165, .156), .83),
    'dark': ('音乐教学楼 · 墨灰屋面玻璃', (.030, .045, .052), .33),
    'frame': ('音乐教学楼 · 碳灰天窗压边', (.058, .071, .073), .68),
    'green': ('音乐教学楼 · 深绿收边', (.068, .110, .092), .72),
    'brown': ('艺术厅连廊 · 灰褐屋面', (.282, .236, .201), .84),
    'brick': ('艺术厅连廊 · 红砖柱和条墙', (.330, .117, .077), .86),
    'glass': ('艺术厅连廊 · 深青窗带', (.058, .101, .110), .40),
    'sill': ('艺术厅连廊 · 暖灰连梁', (.514, .442, .358), .76),
}
VISUAL = Path('zones/zone_02_campus_modern.glb')
COLLISION = Path('colliders/campus_collider.glb')
CAMPUS_SCALE = 1.078
MUSIC_BOUNDS = (-151.5 * CAMPUS_SCALE, -136.5 * CAMPUS_SCALE)
MUSIC_WIDTH = 23.6
MUSIC_NORTH = 202 * CAMPUS_SCALE
MUSIC_SOUTH = 240 * CAMPUS_SCALE
BRIDGE = ((-158.12, 202.1), (-153.42, 202.1), (-148.95, 217.85), (-156.60, 217.85))
BRIDGE_SOFFIT = 3.46
ANNEX_TAIL = 4.06


def ring(bounds):
    x1, z1, x2, z2 = bounds
    return [Vector((x, -z)) for x, z in ((x1, z1), (x2, z1), (x2, z2), (x1, z2))]


def material_palette():
    result = {}
    for key, (name, color, roughness) in PALETTE.items():
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        shader = material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value = (*color, 1)
        shader.inputs['Roughness'].default_value = roughness
        result[key] = material
    return result


def cut_above(mesh, ceiling):
    edit = bmesh.new()
    try:
        edit.from_mesh(mesh)
        bmesh.ops.bisect_plane(edit, geom=list(edit.verts) + list(edit.edges) + list(edit.faces),
                              dist=1e-6, plane_co=(0, 0, ceiling), plane_no=(0, 0, 1),
                              clear_inner=False, clear_outer=True)
        edit.to_mesh(mesh)
        mesh.update()
    finally:
        edit.free()


def remove_materials(mesh, names):
    indices = {slot for slot, material in enumerate(mesh.materials) if material.name in names}
    if len(indices) != len(names):
        raise ValueError('The original music skylight and its backing have changed')
    edit = bmesh.new()
    try:
        edit.from_mesh(mesh)
        bmesh.ops.delete(edit, geom=[face for face in edit.faces if face.material_index in indices], context='FACES')
        edit.to_mesh(mesh)
        mesh.update()
    finally:
        edit.free()


def recalibrate_objects(meshes, physical):
    for obj in meshes:
        name = obj.get('source_object', obj.name)
        if name == DETAIL:
            cut_above(obj.data, 17.44)
        elif name in (MUSIC, MUSIC_DETAIL):
            if name == MUSIC_DETAIL:
                remove_materials(obj.data, {'O6 · 浅灰', 'O6 · 灰蓝玻璃'})
            west, east = MUSIC_BOUNDS
            factor = MUSIC_WIDTH / (east - west)
            for vertex in obj.data.vertices:
                vertex.co.x = west + factor * (vertex.co.x - west)
        elif name in (ANNEX, ANNEX_DETAIL):
            north, south = (201.5 * CAMPUS_SCALE, 212.5 * CAMPUS_SCALE)
            factor = 1 + ANNEX_TAIL / (south - north)
            for vertex in obj.data.vertices:
                vertex.co.y = -north + factor * (vertex.co.y + north)
        obj.data.update()
    if physical and not any(obj.get('source_object') == DETAIL for obj in meshes):
        raise ValueError('Missing the original roof collision mesh')


def roof_hull(layout, helpers, document, binary, scratch):
    [index] = [index for index in layout.nodes_in_scene(document) if layout.source(document, index) == HALL]
    scene, [hall] = layout.embedded_meshes(helpers, document, binary, {index}, scratch / 'hall-reference.glb')
    vertices = {
        index for polygon in hall.data.polygons
        if hall.data.materials[polygon.material_index].name == 'O11 · 剧场石墨灰铝板'
        for index in polygon.vertices
        if hall.data.vertices[index].co.z > 17.085
    }
    hull = MultiPoint([tuple(hall.data.vertices[index].co.xy) for index in vertices]).convex_hull
    if not 1250 < hull.area < 1500:
        raise ValueError(f'Unexpected original oval roof area {hull.area:.1f} m²')
    bpy.data.scenes.remove(scene)
    return [Vector(point) for point in hull.exterior.coords[:-1]]


def add_cap(geometry, scene, palette, outline):
    mesh = geometry.Mesh()
    mesh.prism(outline, 17.27, 17.456, 'oval')
    obj = mesh.object(scene, OVAL_CAP, palette)
    obj['layout_source'] = '用户卫星图所示连续深灰屋面；边界取现有椭圆外壳'


def add_music_roof(geometry, scene, palette):
    mesh = geometry.Mesh()
    center = MUSIC_BOUNDS[0] + MUSIC_WIDTH / 2
    center_z = (MUSIC_NORTH + MUSIC_SOUTH) / 2 - .18
    west, east = center - 4.62, center + 4.62
    north, south = center_z - 10.53, center_z + 10.53
    mesh.prism(ring((west - .18, north - .18, east + .18, south + .18)), 11.919, 12.11, 'frame')
    mesh.prism(ring((west, north, east, south)), 12.105, 12.18, 'dark')
    for index in range(1, 6):
        z = north + index * (south - north) / 6
        mesh.prism(ring((west, z - .028, east, z + .028)), 12.179, 12.185, 'frame')
    roof = mesh.object(scene, RECTANGULAR_SKYLIGHT, palette)
    roof['layout_source'] = '卫星图可见的白顶中部连续深矩形；内部构造暂按天窗估建'
    mesh = geometry.Mesh()
    west = MUSIC_BOUNDS[0] + .04
    east = MUSIC_BOUNDS[0] + MUSIC_WIDTH - .04
    mesh.prism(ring((west, MUSIC_SOUTH - 3.1, east, MUSIC_SOUTH - .05)), 11.921, 12.17, 'green')
    mesh.object(scene, SOUTH_STRIP, palette)


def bridge(geometry, scene, palette, physical=False):
    mesh = geometry.Mesh()
    outline = [Vector((x, -z)) for x, z in BRIDGE]
    mesh.prism(outline, BRIDGE_SOFFIT, 3.88, 'sill')
    mesh.prism(outline, 6.45, 6.78, 'brown')
    # The roof alignment is visible in the photo. Keep the new high-level link
    # outside the public walk network until its access doors can be verified.
    for first, end in ((BRIDGE[0], BRIDGE[3]), (BRIDGE[1], BRIDGE[2])):
        a, b = (Vector((point[0], -point[1])) for point in (first, end))
        along = b - a
        delta = Vector((-along.y, along.x)).normalized() * .11
        mesh.prism([a - delta, b - delta, b + delta, a + delta], 3.88, 4.48, 'brick')
        mesh.prism([a - delta * .76, b - delta * .76, b + delta * .76, a + delta * .76], 4.48, 6.45, 'glass')
        for index in range(1, 7):
            point = a + along * index / 7
            mesh.prism([point - delta * 1.1 - along.normalized() * .11,
                        point - delta * 1.1 + along.normalized() * .11,
                        point + delta * 1.1 + along.normalized() * .11,
                        point + delta * 1.1 - along.normalized() * .11], 4.4, 6.45, 'brick')
    obj = mesh.object(scene, CONNECTOR + ('碰撞' if physical else ''), palette)
    obj['layout_source'] = '用户卫星图和航拍批注：椭圆艺术厅连接白顶音乐楼；层高按现有台地估建'


def assert_plan_clearance(asset):
    import json
    model = json.loads((asset / 'landmarks.json').read_text())
    boardwalk = model['road_rework_stage']['local_pedestrian_links']['lanxi_art_boardwalk']
    deck = shape(boardwalk['deck_outline_xz'])
    music = box(MUSIC_BOUNDS[0], MUSIC_NORTH, MUSIC_BOUNDS[0] + MUSIC_WIDTH, MUSIC_SOUTH)
    annex = box(-163.5 * CAMPUS_SCALE, 201.5 * CAMPUS_SCALE,
                -152.5 * CAMPUS_SCALE, 212.5 * CAMPUS_SCALE + ANNEX_TAIL)
    assert music.distance(deck) >= 5.8 and annex.distance(deck) >= 4
    assert music.distance(annex) >= .9
    assert Polygon(BRIDGE).intersection(deck).area > 1
    clearance = BRIDGE_SOFFIT - max(point[1] for point in boardwalk['centerline_xyz'])
    assert clearance >= 2.8
    return clearance


def update_asset(source, target, physical, tools, directory):
    helpers, layout, geometry, codec, graft = tools
    document, binary = helpers.read_glb(source.read_bytes())
    wanted = {DETAIL, MUSIC, ANNEX}
    if not physical:
        wanted.update((MUSIC_DETAIL, ANNEX_DETAIL))
        outline = roof_hull(layout, helpers, document, binary, directory)
    selected = {index for index in layout.nodes_in_scene(document)
                if layout.source(document, index) in wanted}
    assert len(selected) == len(wanted), f'Unexpected art complex nodes: {selected}'
    scene, originals = layout.embedded_meshes(helpers, document, binary, selected, directory / 'old-parts.glb')
    recalibrate_objects(originals, physical)
    if physical:
        bridge(geometry, scene, None, physical=True)
    else:
        palette = material_palette()
        add_cap(geometry, scene, palette, outline)
        add_music_roof(geometry, scene, palette)
        bridge(geometry, scene, palette)
    for obj in scene.objects:
        obj.name = obj.get('source_object', obj.name)
    names = {material['name'] for material in document.get('materials', [])}
    if not physical:
        # Reuse exact pre-existing material slots and export only the new finishes.
        old_materials = {material for obj in originals for material in obj.data.materials}
        saved = {material.name: material for material in old_materials}
        assert saved.keys() <= names
        for name, material in saved.items():
            material.name = 'Imported ' + name
        replacements = {name: bpy.data.materials.new(name) for name in saved}
        for obj in originals:
            for index, material in enumerate(obj.data.materials):
                obj.data.materials[index] = replacements[material.name.removeprefix('Imported ')]
    addon = layout.export_scene(scene, directory / 'art-roof-patch.glb', physical=physical)
    if not physical:
        added, _ = helpers.read_glb(addon)
        document['materials'].extend(material for material in added['materials'] if material['name'] not in names)
    layout.deactivate(document, selected)
    joined = directory / 'combined.glb'
    joined.write_bytes(graft(helpers, helpers.write_glb(document, binary), addon))
    transformed, payload = codec.compact(*codec.read_glb(joined))
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as output:
        output.write(codec.write_glb(transformed, payload))
    print(f'{target.name} 更新 {len(selected)} 个艺术厅原节点', flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('scripts', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    assert args.source.resolve() != args.output.resolve()
    args.output.mkdir()
    sys.path.insert(0, str(args.scripts.resolve()))
    tools = (
        import_module('rotate-heritage-halls'),
        import_module('relocate-qingling-square'),
        import_module('v50-garden'),
        import_module('compact-campus-glb'),
        import_module('connect-heritage-gate').graft,
    )
    measured = assert_plan_clearance(args.source)
    for relative, physical in ((VISUAL, False), (COLLISION, True)):
        with TemporaryDirectory(dir=args.output) as folder:
            update_asset(args.source / relative, args.output / relative, physical, tools, Path(folder))
    print(f'木廊至新增连廊底面净高至少 {measured:.2f} 米', flush=True)


if __name__ == '__main__':
    main()
