"""Trim planted branches from the measured volumes of the academy classrooms.

Run under Blender: --python scripts/clear-academy-foliage.py -- \
  <input-foliage.glb> <classroom-layout.json> <output.glb>
"""

from argparse import ArgumentParser
import importlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


def blender_position(point):
    x, y, z = point
    return Vector((x, -z, y))


def box_limits(vertices):
    return tuple(tuple(extreme(v[i] for v in vertices) for i in range(3)) for extreme in (min, max))


def overlaps(a, b):
    return all(a[0][i] <= b[1][i] and b[0][i] <= a[1][i] for i in range(3))


def room_volume(room):
    origin = blender_position(room['board_origin'])
    x = blender_position(room['width_axis']).normalized()
    y = Vector((-x.y, x.x, 0))
    z = Vector((0, 0, 1))
    pad = .13
    lo = (-room['width'] / 2 - pad, -pad, -.22)
    hi = (room['width'] / 2 + pad, room['depth'] + pad, room['height'] + .08)
    corners = [origin + a*x + b*y + c*z for a in (lo[0], hi[0]) for b in (lo[1], hi[1])
               for c in (lo[2], hi[2])]
    planes = [(axis, origin.dot(axis) + value, sign) for i, axis in enumerate((x, y, z))
              for value, sign in ((lo[i], 1), (hi[i], -1))]
    return box_limits(corners), planes


def cut(points, axis, threshold, sign):
    clipped = []
    for a, b in zip(points, points[1:] + points[:1]):
        da, db = (a.dot(axis)-threshold)*sign, (b.dot(axis)-threshold)*sign
        if da >= 0:
            clipped.append(a)
        if (da >= 0) != (db >= 0):
            clipped.append(a.lerp(b, da/(da-db)))
    return clipped


def subtract(points, planes):
    # Keep the outside of each successive plane, then discard the final interior.
    outside, inside = [], points
    for axis, value, sign in planes:
        rejected = cut(inside, axis, value, -sign)
        if len(rejected) >= 3:
            outside.append(rejected)
        inside = cut(inside, axis, value, sign)
        if len(inside) < 3:
            return [points], False
    return outside, True


def remove_overhang(obj, rooms):
    matrix = obj.matrix_world
    limits = box_limits([matrix @ Vector(corner) for corner in obj.bound_box])
    candidates = [room for room in rooms if overlaps(room[0], limits)]
    if not candidates:
        return None, 0
    points = [matrix @ v.co for v in obj.data.vertices]
    vertices, faces, styles = points.copy(), [], []
    count = 0
    for face in obj.data.polygons:
        polygon = [points[i] for i in face.vertices]
        bounds = box_limits(polygon)
        pieces = [polygon]
        for room_bounds, planes in candidates:
            if overlaps(bounds, room_bounds):
                remains = []
                for piece in pieces:
                    clipped, changed = subtract(piece, planes)
                    remains.extend(clipped)
                    count += changed
                pieces = remains
        for piece in pieces:
            if piece is polygon:
                faces.append(tuple(face.vertices))
            else:
                offset = len(vertices)
                vertices.extend(piece)
                faces.append(tuple(range(offset, len(vertices))))
            styles.append((face.material_index, face.use_smooth))
    if not count:
        return None, 0
    used = sorted({index for face in faces for index in face})
    indices = {old: new for new, old in enumerate(used)}
    mesh = bpy.data.meshes.new(obj.name + ' · 教室净空')
    mesh.from_pydata([vertices[i] for i in used], [], [[indices[i] for i in face] for face in faces])
    for material in obj.data.materials:
        mesh.materials.append(material)
    for polygon, (index, smooth) in zip(mesh.polygons, styles):
        polygon.material_index = index
        polygon.use_smooth = smooth
    mesh.update()
    return mesh, count


def active_nodes(doc):
    found = {}

    def visit(index, parent):
        node = doc['nodes'][index]
        found[node['name']] = (index, parent)
        for child in node.get('children', ()):
            visit(child, node['children'])

    roots = doc['scenes'][doc['scene']]['nodes']
    for index in roots:
        visit(index, roots)
    return found


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ('input', 'layout', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    helpers = importlib.import_module('rotate-heritage-halls')
    graft = importlib.import_module('connect-heritage-gate').graft
    rooms = [room_volume(room) for room in json.loads(args.layout.read_text(encoding='utf-8'))]
    result = args.input.read_bytes()
    doc, binary = helpers.read_glb(result)
    nodes = active_nodes(doc)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(args.input), loglevel=4)
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action='DESELECT')
    changes = 0
    for obj in tuple(scene.objects):
        name = obj.get('source_object', obj.name)
        if obj.type != 'MESH' or obj.name not in nodes or not name.startswith('Foliage_'):
            continue
        mesh, amount = remove_overhang(obj, rooms)
        if not amount:
            continue
        if any(mat.use_nodes and any(node.type == 'TEX_IMAGE' for node in mat.node_tree.nodes)
               for mat in obj.data.materials):
            raise ValueError(f'Unexpected textured foliage: {name}')
        replacement = bpy.data.objects.new('教室树枝净空 · ' + name, mesh)
        replacement['source_object'] = name
        if 'source_collection' in obj:
            replacement['source_collection'] = obj['source_collection']
        scene.collection.objects.link(replacement)
        replacement.select_set(True)
        index, parent = nodes[obj.name]
        parent.remove(index)
        doc['nodes'][index].pop('mesh')
        changes += amount
        print(f'{name}: trimmed {amount} faces', flush=True)
    if changes:
        with TemporaryDirectory() as temporary:
            addon = Path(temporary) / 'foliage.glb'
            bpy.ops.export_scene.gltf(
                filepath=str(addon), use_selection=True, export_extras=True, export_animations=False,
                export_draco_mesh_compression_enable=True, export_draco_position_quantization=18,
            )
            result = graft(helpers, helpers.write_glb(doc, binary), addon.read_bytes())
    with args.output.open('xb') as stream:
        stream.write(result)
    print(f'Pruned {changes} branch surfaces in the classroom volumes.', flush=True)


if __name__ == '__main__':
    main()
