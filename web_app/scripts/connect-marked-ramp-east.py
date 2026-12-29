"""Join the eastern marked branch to the existing red ramp and plaza walk."""

from argparse import ArgumentParser
from hashlib import sha256
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

MODERN = Path('zones/zone_02_campus_modern.glb')
HERITAGE = Path('zones/zone_01_heritage_core.glb')
COLLISION = Path('colliders/campus_collider.glb')
RAMP = '定向图 · 天象馆绕弯上行至校训牌'
ASPHALT = '定向图 · 校路铅灰沥青'
GRASS = '定向图 · 绿化缓坡'
ROADS = '校内道路 · 第31版及高德核对'
GROUND = ('三重台地 · 依山而上', '中山广场 · 分缝石铺与甬道', '校园轮廓 · 近似边界', ROADS)
TRACK = '田径场 · 塑胶场地与径赛八道'
CONNECTOR = '红坡弯口 · 东向联络短路'
RAIL = '田径场 · 东侧边缘护栏'
RAIL_MATERIAL = '田径场护栏 · 深灰钢'
HALF_WIDTH = 2.13
SHOULDER = 4.45
END_HALF_WIDTH = 1.48
END_X = -28.0
START_Y = -28.1
END_Y = -32.4
RAIL_X = -4.55
RAIL_LIMITS = (218.0, 257.0)


def smooth(value):
    value = min(1., max(0., value))
    return value * value * (3.0 - 2.0 * value)


def interpolate(a, b, factor):
    return a + (b - a) * factor


def selected_meshes(path, names, temp, helpers, layout):
    doc, bin_data = helpers.read_glb(path.read_bytes())
    indices = {
        idx for idx in layout.nodes_in_scene(doc)
        if 'mesh' in doc['nodes'][idx] and layout.source(doc, idx) in names
    }
    if not indices:
        raise ValueError(f'{path} contains none of {names}')
    _, objects = layout.embedded_meshes(helpers, doc, bin_data, indices, temp)
    return {obj['source_object']: obj for obj in objects}


def triangles(obj, material=None):
    mesh = obj.data
    mesh.calc_loop_triangles()
    for tri in mesh.loop_triangles:
        if material and mesh.materials[mesh.polygons[tri.polygon_index].material_index].name != material:
            continue
        yield tuple(obj.matrix_world @ mesh.vertices[idx].co for idx in tri.vertices)


def tree(objects):
    verts, faces = [], []
    for obj in objects:
        for tri in triangles(obj):
            faces.append(tuple(range(len(verts), len(verts) + 3)))
            verts.extend(tri)
    return BVHTree.FromPolygons(verts, faces, all_triangles=True)


def raycast(surface, x, y):
    hit, *_ = surface.ray_cast(Vector((x, y, 30.0)), Vector((0, 0, -1)), 60.0)
    return hit.z if hit is not None else None


def max_ground(surfaces, x, y):
    hits = [h for surface in surfaces if (h := raycast(surface, x, y)) is not None]
    if not hits:
        raise ValueError(f'Missing ground at ({x:.3f}, {-y:.3f})')
    return max(hits)


def ramp_edges(obj):
    edges = []
    for tri in triangles(obj, ASPHALT):
        if min(v.y for v in tri) <= START_Y + SHOULDER and max(v.y for v in tri) >= START_Y - SHOULDER:
            edges.extend(zip(tri, (*tri[1:], tri[0])))
    if not edges:
        raise ValueError('No asphalt geometry near the marked bend')
    return edges


def east_edge(edges, y):
    candidates = []
    for a, b in edges:
        if min(a.y, b.y) <= y <= max(a.y, b.y) and abs(b.y - a.y) > 1e-6:
            candidates.append(a.lerp(b, (y - a.y) / (b.y - a.y)))
    if not candidates:
        raise ValueError(f'No ramp edge at {y}')
    return max(candidates, key=lambda p: p.x)


def connector_geometry(garden, edges, base):
    offsets = {-SHOULDER, -HALF_WIDTH, 0., HALF_WIDTH, SHOULDER}
    offsets.update(round(v.y - START_Y, 4) for pair in edges for v in pair
                   if -SHOULDER < v.y - START_Y < SHOULDER)
    offsets = sorted(offsets)
    seam = [east_edge(edges, START_Y + off) for off in offsets]
    base_end = [max_ground(base, END_X, END_Y + off * END_HALF_WIDTH / HALF_WIDTH)
                for off in offsets]
    mesh = garden.Mesh()
    rows = []
    steps = 65
    for station in range(steps + 1):
        t = station / steps
        row = []
        for off, start, finish in zip(offsets, seam, base_end):
            # Taper only at the end, where the road meets the existing walk.
            taper = smooth((t - .72) / .28)
            x = interpolate(start.x, END_X, t)
            y = interpolate(START_Y, END_Y, t) + interpolate(off, off * END_HALF_WIDTH / HALF_WIDTH, taper)
            land = max_ground(base, x, y)
            clearance = interpolate(.008, .003, taper)
            surface = max(interpolate(start.z, finish + .003, smooth(t)), land + clearance)
            if abs(off) > HALF_WIDTH:
                outer = smooth((abs(off) - HALF_WIDTH) / (SHOULDER - HALF_WIDTH))
                surface = interpolate(surface, land + clearance, outer * smooth(t / .12))
            row.append((x, y, start.z if station == 0 else surface))
        if rows:
            before = rows[-1]
            for i in range(len(row) - 1):
                material = 'asphalt' if -HALF_WIDTH <= (offsets[i] + offsets[i + 1]) / 2 <= HALF_WIDTH else 'grass'
                for face in ((before[i], row[i], row[i + 1]), (before[i], row[i + 1], before[i + 1])):
                    a, b, c = map(Vector, face)
                    mesh.face(face if (b - a).cross(c - a).z >= 0 else face[::-1], material)
        rows.append(row)
    center = offsets.index(0.0)
    return mesh, rows, offsets, center


def campus_right_x(outline, z):
    return max(x + (z - depth) / (next_depth - depth) * (next_x - x)
               for (x, depth), (next_x, next_depth) in zip(outline, (*outline[1:], outline[0]))
               if (depth > z) != (next_depth > z))


def guard_geometry(garden, track, base, outline, physical):
    """Only add the surveyed straight segment, with clearance from the existing oval."""
    mesh = garden.Mesh()
    grounds = []
    begin, end = RAIL_LIMITS
    for station in range(ceil(end - begin) + 1):
        z = interpolate(begin, end, station / ceil(end - begin))
        outside_clearance = campus_right_x(outline, z) - RAIL_X
        if outside_clearance < .45 or raycast(track, RAIL_X - .65, -z) is not None:
            raise ValueError(f'Insufficient guard clearance at {z:.1f}')
        reference = raycast(track, RAIL_X - 2.5, -z)
        if reference is None:
            raise ValueError(f'Guard has no adjacent running track at {z:.1f}')
        grade = max_ground(base, RAIL_X, -z)
        if abs(reference - grade) > .75:
            raise ValueError(f'Unexpected guard support height at {z:.1f}')
        grounds.append((RAIL_X, -z, grade))
    for a, b in zip(grounds, grounds[1:]):
        if physical:
            footprint = [Vector((x, y)) for x, y in ((a[0] - .045, a[1]), (b[0] - .045, b[1]),
                         (b[0] + .045, b[1]), (a[0] + .045, a[1]))]
            mesh.prism(footprint, [a[2] - .04, b[2] - .04, b[2] - .04, a[2] - .04],
                       [a[2] + 1.08, b[2] + 1.08, b[2] + 1.08, a[2] + 1.08], 'rail')
        else:
            for rail in (.15, 1.06):
                garden.tube(mesh, (a[0], a[1], a[2] + rail), (b[0], b[1], b[2] + rail), .023, 'rail', 8)
            for j in range(4):
                x, y, grade = [interpolate(p, q, j / 4) for p, q in zip(a, b)]
                size = .036 if j == 0 else .012
                garden.tube(mesh, (x, y, grade - .03 if j == 0 else grade + .15), (x, y, grade + 1.06), size, 'rail', 6)
    if not physical:
        x, y, grade = grounds[-1]
        garden.tube(mesh, (x, y, grade - .03), (x, y, grade + 1.06), .036, 'rail', 6)
    return mesh, grounds


def report_patch(garden, layout, helpers, codec, graft, relative, source, output, temp, models, physical):
    scene = bpy.data.scenes.new('Candidate road and guard')
    bpy.context.window.scene = scene
    palette = None
    if not physical:
        colors = {'asphalt': (ASPHALT, (.177, .187, .173)), 'grass': (GRASS, (.233, .304, .117)),
                  'rail': (RAIL_MATERIAL, (.098, .124, .112))}
        palette = {}
        for key, (name, color) in colors.items():
            existing = bpy.data.materials.get(name)
            if existing:
                existing.name = 'Survey reference · ' + existing.name
            mat = bpy.data.materials.new(name)
            mat.use_nodes = True
            shader = mat.node_tree.nodes.get('Principled BSDF')
            shader.inputs['Base Color'].default_value = (*color, 1.0)
            shader.inputs['Roughness'].default_value = .82
            palette[key] = mat
    for name, mesh in models:
        name = name + '碰撞' if physical else name
        obj = mesh.object(scene, name, palette)
        obj['layout_source'] = '右图补充标注与既有路缘或场界对照'
    patch = layout.export_scene(scene, temp / (relative.stem + '-patch.glb'), physical=physical)
    doc, bin_data = helpers.read_glb((source / relative).read_bytes())
    if not physical and any(name == RAIL for name, _ in models):
        addition, _ = helpers.read_glb(patch)
        doc['materials'].extend(m for m in addition['materials'] if m['name'] == RAIL_MATERIAL)
    merged = temp / (relative.stem + '-joined.glb')
    merged.write_bytes(graft(helpers, helpers.write_glb(doc, bin_data), patch))
    graph, packed = codec.compact(*codec.read_glb(merged))
    data = codec.write_glb(graph, packed)
    destination = output / relative
    destination.parent.mkdir(exist_ok=True)
    with destination.open('xb') as out:
        out.write(data)
    return graph, data


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('scripts', type=Path)
    cli.add_argument('source', type=Path)
    cli.add_argument('output', type=Path)
    cli.add_argument('--east-guard', action='store_true')
    args = cli.parse_args(sys.argv[sys.argv.index('--') + 1:])
    sys.path.insert(0, str(args.scripts))
    layout = import_module('relocate-qingling-square')
    helpers = import_module('rotate-heritage-halls')
    codec = import_module('compact-campus-glb')
    graft = import_module('connect-heritage-gate').graft
    garden = import_module('v50-garden')
    metadata = json.loads((args.source / 'landmarks.json').read_text())
    args.output.mkdir()
    with TemporaryDirectory(dir=args.output) as tmp:
        temp = Path(tmp)
        modern = selected_meshes(args.source / MODERN, (*GROUND, RAMP), temp / 'modern.glb', helpers, layout)
        edges = ramp_edges(modern[RAMP])
        visual = selected_meshes(args.source / HERITAGE, GROUND, temp / 'heritage.glb', helpers, layout)
        physical = selected_meshes(args.source / COLLISION, (*GROUND, RAMP + '碰撞', TRACK),
                                   temp / 'terrain.glb', helpers, layout)
        ground = tree([obj for name, obj in physical.items() if name in GROUND])
        visible = tree([obj for name, obj in {**modern, **visual}.items() if name in GROUND])
        base = (ground, visible)
        ramp = tree([physical[RAMP + '碰撞']])
        reference, rows, offsets, center = connector_geometry(garden, edges, base)
        deviation = []
        for x, y, h in rows[0]:
            existing = raycast(ramp, x - .025, y)
            if existing is None:
                raise ValueError(f'Existing collision road is absent near the asphalt seam at {x, y}')
            deviation.append(abs(existing - h))
        max_delta = max(deviation)
        if max_delta > .02:
            raise ValueError(f'Road seam is not coincident with the existing grade: {max_delta:.5f} m')
        positions = [row[center] for row in rows]
        max_grade = max(abs((b[2] - a[2]) / (b[0] - a[0])) for a, b in zip(positions, positions[1:]))
        if max_grade > .14:
            raise ValueError(f'Connector center reaches an excessive grade: {max_grade:.3f}')
        visual_models, physical_models = [(CONNECTOR, reference)], [(CONNECTOR, reference)]
        rail_positions = []
        if args.east_guard:
            track = tree([physical[TRACK]])
            outline = metadata['world_bounds']['campus_outline']
            visual_rail, rail_positions = guard_geometry(garden, track, base, outline, False)
            physical_rail, _ = guard_geometry(garden, track, base, outline, True)
            visual_models.append((RAIL, visual_rail))
            physical_models.append((RAIL, physical_rail))
        for relative, is_physical, models in ((MODERN, False, visual_models), (COLLISION, True, physical_models)):
            doc, content = report_patch(garden, layout, helpers, codec, graft, relative, args.source,
                                        args.output, temp, models, is_physical)
            metadata['export_stats'][relative.name].update(
                bytes=len(content), size_mb=round(len(content) / 1048576, 3),
                size_mb_decimal=round(len(content) / 1_000_000, 3), sha256=sha256(content).hexdigest(),
                objects=sum('mesh' in n for n in doc['nodes']), materials_count=len(doc.get('materials', [])),
                faces=sum(doc['accessors'][p['indices']]['count'] // 3 for n in doc['meshes'] for p in n['primitives']))
    centerline = [[round(v, 4) for v in p] for p in positions]
    report = {
        'source': '用户右图蓝线和后续说明。红坡接缝采用现有模型沥青东缘，东端接现有中山广场南缘步道',
        'connects_east_staff_dorms': False,
        'centerline_blender': centerline,
        'west_edge_samples_blender': [[round(v, 5) for v in p] for p in rows[0]],
        'width_at_join_m': 2 * HALF_WIDTH,
        'width_at_walk_m': 2 * END_HALF_WIDTH,
        'west_edge_span_x_z': [[round(p[0], 4), round(-p[1], 4)] for p, d in zip(rows[0], offsets) if abs(d) == HALF_WIDTH],
        'west_edge_center_height_m': centerline[0][2],
        'east_walk_center_height_m': centerline[-1][2],
        'red_ramp_max_sample_delta_m': round(max_delta, 5),
        'max_centerline_grade_percent': round(max_grade * 100, 3),
    }
    if rail_positions:
        report['east_track_guard_blender'] = rail_positions
    metadata['local_revision']['marked_ramp_east_junction'] = report
    (args.output / 'landmarks.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n')
    (args.output / '模型量测.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({name: value for name, value in report.items() if not name.endswith('blender')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
