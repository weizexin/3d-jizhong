"""Match the Grade Two stairs and covered galleries to the supplied photos.

Blender background usage:
  blender -b --python refine-grade-two-stairs-photo.py -- INPUT_GLTF LANDMARKS_JSON OUTPUT_GLTF
  Supply --scripts if running apart from the other campus export scripts.
"""

from argparse import ArgumentParser
from collections import defaultdict
from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

import bpy
from mathutils import Vector
import numpy as np


WARM = '高二学堂 · 米灰陶瓷方砖'
RISER = '高二学堂 · 楼梯米色立面砖'
NOSE = '高二学堂 · 踏步防滑细槽'
CAP = '高二学堂 · 红棕圆扶手'
SOFFIT = '高二学堂 · 二楼廊梁暖白'
PORTAL = '高二学堂 · 后楼梯间砖门楣'
RAIL = '高二学堂 · 深灰钢栏杆'
UP = Vector((0, 0, 1))
STEP_WIDTH = 2.30


def atlas(value, scale):
    x, y, z = value
    return Vector((x / scale, -z / scale, y))


def survey(data):
    marker = next(item for item in data['landmarks'] if item['id'] == 'grade_two_middle_stairs')
    state = marker['stair_route']
    scale = data['horizontal_scale']
    if state['flights_per_storey'] != 3:
        raise ValueError('The accepted three-flight stair layout was not found')
    routes = [[atlas(coordinates, scale) for coordinates in route] for route in state['routes']]
    along = (routes[0][2] - routes[0][1]).to_2d().normalized().to_3d()
    treads = []
    for route in routes:
        for first in (1, 4, 7):
            a, b = route[first:first+2]
            axis = (b - a).to_2d().normalized().to_3d()
            for index in range(7):
                nose = a.lerp(b, index / 7)
                nose.z = a.z + (b.z - a.z) * (index + 1) / 7
                treads.append((nose, axis, (a - b).to_2d().length / 7))
    return along, treads


def soft_fill(material, value):
    shader = material.node_tree.nodes['Principled BSDF']
    shader.inputs['Emission Color'].default_value = (*value, 1)
    shader.inputs['Emission Strength'].default_value = .06


def floor_material(finish):
    room = finish.solid(WARM, (.62, .54, .40), .66)
    size = 256
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    x, y = (x + .5) / size, (y + .5) / size
    rng = np.random.default_rng(82)
    tx, ty = (x * 2) % 1, (y * 2) % 1
    border = np.minimum(np.minimum(tx, 1-tx), np.minimum(ty, 1-ty))
    grout = np.clip((.012 - border) / .006, 0, 1)
    hue = np.array([.79, .74, .65])
    variation = rng.normal(0, .005, (size, size))
    variation += np.array([[.01, -.01], [.003, -.006]])[(y*2).astype(int), (x*2).astype(int)]
    variation += .004 * np.cos(x * 17 + y * 12) * np.sin(y * 29 - x * 9)
    pixels = np.ones((size, size, 4), np.float32)
    pixels[:, :, :3] = (hue + variation[:, :, None]) * (1-grout[:, :, None])
    pixels[:, :, :3] += grout[:, :, None] * np.array([.52, .49, .42])
    image = bpy.data.images.new(WARM, size, size, alpha=False)
    image.colorspace_settings.name = 'sRGB'
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    image.pack()
    texture = room.node_tree.nodes.new('ShaderNodeTexImage')
    texture.image = image
    room.node_tree.links.new(texture.outputs['Color'], room.node_tree.nodes['Principled BSDF'].inputs['Base Color'])
    soft_fill(room,(.54,.47,.35))
    riser = room.copy()
    riser.name = RISER
    return room, riser


def corridor_details(geometry, add, along):
    # Existing three pairs of rear central brick columns and their upper slabs.
    # The cross-beams are exposed in the corridor reference, in the plane of the columns.
    first = Vector((-215.40, -216.24, 0))
    rear = along.cross(UP)
    detail = geometry.Mesh()

    def box(center, x_half, y_half, bottom, top, material):
        outline = [(center + along * x + rear * y).to_2d()
                   for x, y in ((-x_half,-y_half),(x_half,-y_half),
                                (x_half,y_half),(-x_half,y_half))]
        detail.prism(outline,bottom,top,material)

    for index in range(3):
        box(first + rear * (index*6.87), 5.77, .20, 7.23, 7.472, SOFFIT)

    # The stairwell is already open at the rear. Span its existing opening
    # above head height so that both ascending and descending routes remain clear.
    mouth = first + rear * 20.20
    box(mouth, 5.12, .18, 6.69, 7.235, PORTAL)
    box(mouth, 5.12, .21, 7.235, 7.472, SOFFIT)
    for sign in (-1, 1):
        box(mouth + along * (sign*4.99), .25, .16, 6.15, 6.69, PORTAL)
        box(first + rear * 6.87 + along*(sign*5.53), .08, 10.12, 4.14, 4.24, WARM)

    for face, key in zip(detail.faces, detail.materials):
        points = [detail.vertices[index] for index in face]
        normal = (points[1]-points[0]).cross(points[2]-points[0]).normalized()
        if key == PORTAL:
            tangent = UP.cross(normal).normalized()
            uv = [(p.dot(tangent) / 1.92, p.z / .60) for p in points]
        else:
            uv = [(p.dot(along) / 1.02, p.dot(rear) / 1.02) for p in points]
        add(points,key,uv,[normal] * len(points))


def make_patch(geometry, scene, original, finish, along, treads, palette):
    source = original['source_object']
    is_stair = source == finish.STAIRS
    replaced = {finish.STONE}
    if is_stair:
        replaced.update((finish.GREY, RAIL))
    mesh = original.data
    by_material = defaultdict(list)
    for poly in mesh.polygons:
        name = finish.basename(mesh.materials[poly.material_index].name)
        if name in replaced:
            by_material[name].append(poly)
    if replaced != by_material.keys():
        raise ValueError(f'Missing surface materials in {source}: {replaced - by_material.keys()}')
    old_uv = mesh.uv_layers.active.data
    # Imported Draco meshes have exact triangle grouping and split normals.
    positions, faces, assignments, uv, normals = [], [], [], [], []
    touched = defaultdict(int)
    lateral = UP.cross(along)

    def add(points, key, uv_coordinates, shading=None):
        start = len(positions)
        positions.extend(points)
        faces.append(tuple(range(start, start + len(points))))
        assignments.append(key)
        uv.extend(uv_coordinates)
        normals.extend(shading if shading is not None else (UP,) * len(points))
        touched[key] += 1

    caps = set()
    if is_stair:
        for piece in finish.component_faces(original, by_material[RAIL]):
            pts = [mesh.vertices[i].co for poly in piece for i in poly.vertices]
            dx = max(p.x for p in pts) - min(p.x for p in pts)
            dy = max(p.y for p in pts) - min(p.y for p in pts)
            if max(dx, dy) > 0.95:
                caps.update(poly.index for poly in piece)
        if len(caps) < 600:
            raise ValueError(f'Only {len(caps)} round handrail facets found')

    risers = set()
    if is_stair:
        for poly in by_material[finish.GREY]:
            for edge, axis, _ in treads:
                delta = poly.center - edge
                if (poly.normal.dot(axis) < -.99 and abs(delta.dot(axis)) < .005
                        and -.30 < delta.z < -.03 and abs(delta.dot(UP.cross(axis))) < STEP_WIDTH / 2):
                    risers.add(poly.index)
                    break
        if len(risers) != len(treads) * 2:
            raise ValueError(f'Expected 2 triangles per riser, found {len(risers)} for {len(treads)} treads')

    for original_name in sorted(replaced):
        for poly in by_material[original_name]:
            points = [mesh.vertices[i].co.copy() for i in poly.vertices]
            key = original_name
            coords = [old_uv[i].uv.copy() for i in poly.loop_indices]
            # Keep the bridge approach and the stone entrance at their prior finish.
            if original_name == finish.STONE and (is_stair or (poly.center.y < -195.7 and poly.center.z > .55)):
                key = WARM
                coords = [(p.dot(along) / 1.02, p.dot(lateral) / 1.02) for p in points]
            elif poly.index in risers:
                tangent = UP.cross(poly.normal).normalized()
                high = max(p.z for p in points)
                key = RISER
                coords = [(p.dot(tangent) / 1.02, .05 + (p.z - high) * 1.39) for p in points]
            elif poly.index in caps:
                key = CAP
            add(points, key, coords, tuple(mesh.corner_normals[i].vector.copy() for i in poly.loop_indices))

    if is_stair:
        for edge, axis, going in treads:
            cross = UP.cross(axis)
            for setback in (.025, .038, .051, .064):
                a = edge + axis * min(setback, going / 3) + UP * .0015
                h = cross * (STEP_WIDTH / 2 - .045)
                b = a + axis * .004
                add((a-h, b-h, b+h, a+h), NOSE, [(0,0)] * 4)
    else:
        corridor_details(geometry, add, along)

    data = bpy.data.meshes.new(source + ' · 实拍修缮面')
    data.from_pydata(positions, [], faces)
    indices = {name: index for index, name in enumerate(dict.fromkeys(assignments))}
    for key in indices:
        material = palette[key] if key in palette else finish.source_color(original,key)
        data.materials.append(material)
    for poly, key in zip(data.polygons, assignments):
        poly.material_index = indices[key]
        poly.use_smooth = True
    layer = data.uv_layers.new(name='UVMap')
    for index, value in enumerate(uv):
        layer.uv[index].vector = value
    data.update()
    data.normals_split_custom_set(normals)
    obj = bpy.data.objects.new(source + ' · 实拍修缮面', data)
    obj['source_object'] = source
    scene.collection.objects.link(obj)
    print(f'{source}: {dict(touched)}', flush=True)
    return replaced


def splice(compact, finish, base, binary, extra, extra_binary, replace):
    compact.validate_static(base, binary)
    compact.validate_static(extra, extra_binary)
    offsets = {table: len(base.get(table, [])) for table in compact.ARRAYS}
    remap = {table: {i: offsets[table]+i for i in range(len(extra.get(table, [])))}
             for table in compact.ARRAYS}
    for table in ('materials', 'textures', 'images', 'samplers', 'accessors', 'bufferViews'):
        additions = [compact.rewrite(table, row, remap) for row in extra.get(table, [])]
        if table == 'bufferViews':
            for addition in additions:
                addition['byteOffset'] = len(binary) + addition.get('byteOffset', 0)
        if additions:
            base.setdefault(table, []).extend(additions)
    for source, materials in replace.items():
        mesh = base['meshes'][finish.matched_node(base, source)['mesh']]
        retained = [primitive for primitive in mesh['primitives']
                    if base['materials'][primitive['material']]['name'] not in materials]
        addition = extra['meshes'][finish.matched_node(extra, source)['mesh']]
        retained.extend(compact.rewrite('meshes', addition, remap)['primitives'])
        mesh['primitives'] = retained
    payload = bytes(binary) + bytes(extra_binary)
    base['buffers'][0]['byteLength'] = len(payload)
    graph, packed = compact.compact(base, payload)
    if compact.fingerprint(base,payload) != compact.fingerprint(graph,packed):
        raise ValueError('Compaction changed the active geometry')
    return compact.write_glb(graph, bytes(packed))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('landmarks', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--scripts', type=Path, default=Path(__file__).parent)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0,str(args.scripts.resolve()))
    finish = import_module('patch-grade-two-finish')
    geometry = import_module('v50-garden')
    helper = import_module('rotate-heritage-halls')
    compact = import_module('compact-campus-glb')
    along, treads = survey(json.loads(args.landmarks.read_text(encoding='utf-8')))
    base, binary = compact.read_glb(args.source)
    if any(WARM == material['name'] for material in base['materials']):
        raise ValueError('The photo finishes are already present')
    with TemporaryDirectory() as directory:
        directory = Path(directory)
        isolated = directory/'input.glb'
        graph, original = helper.read_glb(args.source.read_bytes())
        finish.isolate(helper,graph,original,isolated)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(isolated),loglevel=4)
        objects = {obj.get('source_object'):obj for obj in bpy.context.scene.objects if obj.type == 'MESH'}
        scene = bpy.data.scenes.new('Grade Two stair and corridor photo finish')
        warm, riser = floor_material(finish)
        palette = {
            WARM: warm, RISER: riser,
            CAP: finish.solid(CAP, (.27,.061,.037), .38, .05),
            NOSE: finish.solid(NOSE, (.46,.390,.30), .70),
            SOFFIT: finish.solid(SOFFIT, (.78,.72,.63), .85),
        }
        # A weak, neutral bounce is baked only into the newly added corridor soffit.
        soft_fill(palette[SOFFIT], (.78,.72,.63))
        brick = finish.source_color(objects[finish.BUILDING], finish.CLAY).copy()
        brick.name = PORTAL
        soft_fill(brick,(.27,.10,.065))
        palette[PORTAL] = brick
        replace = {}
        for name in (finish.BUILDING, finish.STAIRS):
            replace[name] = make_patch(geometry, scene, objects[name], finish, along, treads, palette)
        bpy.context.window.scene = scene
        output = directory/'photo-surfaces.glb'
        bpy.ops.export_scene.gltf(filepath=str(output), export_format='GLB', use_active_scene=True,
                                  export_extras=True, export_animations=False, export_yup=True,
                                  export_draco_mesh_compression_enable=True,
                                  export_draco_position_quantization=18, export_draco_texcoord_quantization=16)
        extra, extra_binary = compact.read_glb(output)
        result = splice(compact, finish, base, binary, extra, extra_binary, replace)
    with args.output.open('xb') as stream:
        stream.write(result)


if __name__ == '__main__':
    main()
