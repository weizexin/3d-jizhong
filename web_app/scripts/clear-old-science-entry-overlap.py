"""Trim Qingling Square where it intrudes into the Old Science Hall and west stairs."""
from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import tessellate_polygon

PLAZA = '庆龄广场 · 上层旗台和下层庆龄堂广场'
STONE = '庆龄广场 · 台基麻灰石'
LANE_EDGE_X = -189.65
STAIR_SOUTH = 50.294
STAIR_NORTH = 54.744


def volume(corners, height):
    low = (min(p.x for p in corners), min(p.y for p in corners), height)
    high = (max(p.x for p in corners), max(p.y for p in corners), float('inf'))
    center = sum(corners, Vector((0, 0, 0))) / len(corners)
    planes = [(Vector((0, 0, 1)), height, 1)]
    for a, b in zip(corners, corners[1:] + corners[:1]):
        edge = b - a
        normal = Vector((-edge.y, edge.x, 0)).normalized()
        if (center - a).dot(normal) < 0:
            normal.negate()
        planes.append((normal, a.dot(normal), 1))
    return (low, high), planes


def clearances(hall, entry_x):
    def plan(ring):
        return [Vector((x, y, 0)) for x, y in ring]

    # The stored building survey is already registered in campus coordinates.
    slab = [Vector((x, y, 0)) for x, y in hall['survey_outline_blender']]
    zones = [volume(tuple(slab[i] for i in triangle), hall['raised_first_storey'] - .025)
             for triangle in tessellate_polygon([slab])]
    # Clear the original west flight and the short connection from the lower lane.
    x0, x1, y0, y1 = LANE_EDGE_X, entry_x, STAIR_SOUTH, STAIR_NORTH
    opening = plan(((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
    zones.append(volume(opening, .075))
    # The south edge of the former overlap left two detached pieces of high
    # paving after opening the stair mouth. Keep the connected north terrace.
    detached = plan(((x0, 46.424), (-174.705, 46.424),
                     (-174.705, 50.404), (x0, 50.404)))
    zones.append(volume(detached, .075))
    return zones


def connect_stair(scene, plaza, garden, physical, toe_x, entry_x):
    mesh = garden.Mesh()
    material = None if physical else {STONE: plaza.data.materials[STONE]}
    x0, x1, y1 = LANE_EDGE_X, entry_x, STAIR_NORTH

    def rectangle(left, right, south, north):
        return [Vector((x, y)) for x, y in
                ((left, south), (right, south), (right, north), (left, north))]

    # Overlap the stair base by 25 mm, with a tiny offset from the adjacent paving.
    mesh.prism(rectangle(x0, toe_x + .025, 50.374, 54.674), -.16, .038, STONE)
    source = plaza.data
    surface = BVHTree.FromPolygons([vertex.co for vertex in source.vertices],
                                  [list(face.vertices) for face in source.polygons])
    down = Vector((0, 0, -1))

    spans = []
    start = None
    for index in range(1 + round((x1 - x0) / .10)):
        x = min(x1, x0 + index * .10)
        hit = surface.ray_cast(Vector((x, y1 + .04, 12)), down)[0]
        height = hit.z if hit is not None and hit.z > 2.8 else None
        if start is None and height is not None:
            start = (x, height)
        elif start is not None and height is None:
            spans.append((start[0], x - .10, start[1]))
            start = None
    if start is not None:
        spans.append((start[0], x1, start[1]))
    for left, right, top in spans:
        if right - left > .05:
            mesh.prism(rectangle(left, right, y1 - .012, y1 + .115), .025, top - .012, STONE)
    mesh.object(scene, '旧科学馆 · 初中侧低坪接梯与挡墙收边', material)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    io = import_module('rotate-heritage-halls')
    layout = import_module('relocate-qingling-square')
    clipper = import_module('clear-academy-foliage')
    garden = import_module('v50-garden')
    codec = import_module('compact-campus-glb')
    graft = import_module('connect-heritage-gate').graft
    landmarks = json.loads((args.source / 'landmarks.json').read_text())
    hall = landmarks['local_revision']['old_science_hall']
    stair = hall['west_stair_alignment']
    toe_x = stair['toe_x_m']
    entry_x = stair.get('entry_wall_x_m', stair['landing_x_m'] + 2.65) + .12
    if not LANE_EDGE_X < toe_x < entry_x:
        raise ValueError('The west flight no longer connects the lower lane to the entrance')
    args.output.mkdir(parents=True)
    with TemporaryDirectory(dir=args.output) as folder:
        scratch = Path(folder)
        for physical, name in ((False, 'zones/zone_02_campus_modern.glb'),
                               (True, 'colliders/campus_collider.glb')):
            doc, binary = io.read_glb((args.source / name).read_bytes())
            active = layout.nodes_in_scene(doc)
            label = PLAZA + ('碰撞' if physical else '')
            target, = [i for i in active if layout.source(doc, i) == label]
            zones = clearances(hall, entry_x)
            scene, (obj,) = layout.embedded_meshes(io, doc, binary, {target}, scratch / 'plaza.glb')
            for material in obj.data.materials:
                if material.use_nodes and any(node.type == 'TEX_IMAGE' for node in material.node_tree.nodes):
                    raise ValueError('The plaza trim expects untextured materials')
            connect_stair(scene, obj, garden, physical, toe_x, entry_x)
            mesh, count = clipper.remove_overhang(obj, zones)
            if mesh is None:
                raise ValueError(f'Expected a plaza overlap in {name}')
            obj.data = mesh
            obj.name += ' · 科学馆入口净空'
            obj['source_object'] = label
            addition = layout.export_scene(scene, scratch / 'clipped.glb', physical=physical)
            layout.deactivate(doc, {target})
            merged = scratch / 'merged.glb'
            merged.write_bytes(graft(io, io.write_glb(doc, binary), addition))
            out = args.output / name
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(codec.write_glb(*codec.compact(*codec.read_glb(merged))))
            print(name, '修整广场与科学馆交叠的面', count, flush=True)
    hall['plaza_overlap_trimmed'] = True
    hall['west_stair_low_approach'] = {'elevation_m': .04, 'clear_width_m': stair['width_m']}
    (args.output / 'landmarks.json').write_text(json.dumps(landmarks, ensure_ascii=False, indent=2) + '\n')


if __name__ == '__main__':
    main()
