"""Move the two-storey Grade One frontage, reconstructing its three teaching-row connections.

Blender must open the migration package's original v50 blend. Pass the v18
assets directory and an empty output directory after the script argument separator.
"""

from argparse import ArgumentParser
from collections import Counter
from importlib import import_module
from pathlib import Path
import json
import math
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

CORE = '19 高一学堂 · v50'
FRONT_DECOR = {'高一学堂 · 匾额金字', '高一学堂 · 实拍灰石门面细部'}
ASSETS = ('zones/academies_v50.glb', 'colliders/academies_v50_collider.glb')
AXIS = Vector((.9993907, .0348995, 0))
CROSS = Vector((.0348995, -.9993907, 0))
ORIGIN = Vector((-330, -151, 0))
SOURCE_X_SHIFT = 3.844
GRADE_ONE_PREFIX = '定位 · 19 高一 · '

FIXED = '教学楼'
RIGID = '两层前楼和前翼'
SIDE_LINK = '两侧内廊'
MID_LINK = '中桥'
YARD = '前楼小院'
APRON = '正门石板接地缓坡'
WING_DOOR = '两翼办公室内部门'


def local(point):
    return AXIS.dot(point - ORIGIN), CROSS.dot(point - ORIGIN)


def world(q, r, height):
    return ORIGIN + q * AXIS + r * CROSS + Vector((0, 0, height))


def xyz(q, r, height):
    x, y, z = world(q, r, height)
    return [round(x, 5), round(z, 5), round(-y, 5)]


def original_role(name, rear):
    if name.startswith('定位 · 19 二层中桥'):
        return MID_LINK
    if '内侧窄廊' in name:
        return SIDE_LINK
    if name == '前楼小院':
        return YARD
    if '办公室内部门' in name:
        return WING_DOOR
    if APRON in name:
        return APRON
    # These are old teaching-row end walls, on the teaching side of
    # the narrow corridor, despite having 前翼 in their source names.
    if '前翼侧墙' in name:
        return FIXED
    if ('前翼' in name or '前楼' in name or rear >= 28.75):
        return RIGID
    return FIXED


def clip(section, threshold, side):
    if not math.isfinite(threshold):
        return section
    result = []
    for i, b in enumerate(section):
        a = section[i-1]
        da, db = side * (local(a)[0] - threshold), side * (local(b)[0] - threshold)
        if (da >= 0) != (db >= 0):
            result.append(a.lerp(b, da / (da-db)))
        if db >= 0:
            result.append(b)
    return result


def reference_trees(data):
    placement = import_module('export-v50-academies')
    entrance = import_module('academy-entrance')
    scene = placement.scene_with_prefix('06')
    placement.select_scene(scene)
    objects = list(scene.collection.children['19 · 高一学堂'].all_objects)
    projected = placement.survey_transform()
    objects, _ = entrance.prepare_grade_one(scene, objects, projected)
    scale = data['horizontal_scale']
    extension = data['local_revision']['academy_classrooms']['grade_one']['forward_extension']
    rear, bay_end, front, link, gain = (extension[field] for field in
                                       ('rear_m', 'teaching_end_m', 'front_wall_m', 'front_link_m', 'meters'))
    sections = (-math.inf, rear, bay_end, front, link, math.inf)

    def previous(point):
        q, _ = local(point)
        if q < rear or q >= link:
            return point
        if q < bay_end:
            delta = gain * (q-rear) / (bay_end-rear)
        elif q < front:
            delta = gain
        else:
            delta = gain * (link-q) / (link-front)
        return point + delta * AXIS

    references = {}
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for obj in objects:
        if obj.type != 'MESH' or obj.hide_render or '庭树' in obj.name:
            continue
        matrix = projected @ obj.matrix_world
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        positions = []
        for vertex in mesh.vertices:
            point = matrix @ vertex.co
            positions.append(Vector((scale * point.x - SOURCE_X_SHIFT, scale * point.y, point.z)))
        stations = [local(p)[0] for p in positions]
        if not stations or max(stations) < 16:
            evaluated.to_mesh_clear()
            continue
        name = obj.name.removeprefix(GRADE_ONE_PREFIX)
        role = original_role(name, min(local(previous(p))[0] for p in positions))
        points, polygons = references.setdefault(role, ([], []))
        mesh.calc_loop_triangles()
        for face in mesh.loop_triangles:
            a, b, c = face.vertices
            near, far = min(stations[a], stations[b], stations[c]), max(stations[a], stations[b], stations[c])
            if far < 16:
                continue
            triangle = [positions[i] for i in (a, b, c)]
            for start, end in zip(sections, sections[1:]):
                if far < start or near >= end:
                    continue
                section = clip(clip(triangle, start, 1), end, -1)
                if len(section) < 3:
                    continue
                index = len(points)
                points.extend(previous(p) for p in section)
                polygons.extend((index, index + i, index + i + 1) for i in range(1, len(section) - 1))
        evaluated.to_mesh_clear()
    if references.keys() != {FIXED, RIGID, SIDE_LINK, MID_LINK, YARD, APRON, WING_DOOR}:
        raise ValueError(f'Unexpected v50 building groups {references.keys()}')
    return {role: BVHTree.FromPolygons(points, faces, all_triangles=True)
            for role, (points, faces) in references.items()}


def find_role(points, trees):
    q_far = max(local(p)[0] for p in points)
    if q_far < 22.4:
        return FIXED
    center = sum(points, Vector()) / len(points)
    tests = [center] + [center.lerp(p, .85) for p in points]
    scores = {}
    for role, tree in trees.items():
        distances = [tree.find_nearest(p)[3] for p in tests]
        scores[role] = max(distances) + .25 * sum(distances)
    choice = min(scores, key=scores.get)
    if scores[choice] > .12:
        # The v18 classroom exterior patch may add geometry on the fixed
        # teaching side. A novel face near the move boundary needs review.
        if q_far <= 26.15 or min(local(p)[0] for p in points) < 20:
            return FIXED
        raise ValueError(f'Failed to match an exterior triangle at {local(center)} z={center.z:.3f}: {scores}')
    return choice


def mapped_point(point, role, meters):
    q, r = local(point)
    if role == WING_DOOR:
        # Leave both doors visibly open against their original interior hinge.
        hinge_q, hinge_r, side = (33.63, -30.98, 1) if r < 0 else (33.63, 31.60, -1)
        return world(hinge_q + meters + side * (r - hinge_r), hinge_r - side * (q - hinge_q), point.z)
    if role == RIGID:
        return point + meters * AXIS
    if role == APRON:
        # The old end falls below the plaza. Land the stone at the measured
        # new plaza height while leaving the upper joint against the stairs.
        end_blend = max(0, min(1, (q - 44.65) / (48.076 - 44.65)))
        return point + meters * AXIS + Vector((0, 0, .36 * end_blend))
    if role == SIDE_LINK:
        start, end = 23.13, 25.54
    elif role in (MID_LINK, YARD):
        start, end = 23.16, 28.83
    else:
        return point.copy()
    return point + AXIS * (meters * max(0, min(1, (q - start) / (end - start))))


def reopen_teaching_corridors(mesh):
    # The old design capped the outer row galleries with railings. Only cut
    # the two upper-floor openings facing the retained narrow corridors.
    work = bmesh.new()
    work.from_mesh(mesh)
    for r0, r1 in ((-30.42, -28.62), (30.21, 32.17)):
        boundaries = (
            (world(22.62, 0, 0), AXIS), (world(23.43, 0, 0), AXIS),
            (world(0, r0, 0), CROSS), (world(0, r1, 0), CROSS),
            (Vector((0, 0, 4.284)), Vector((0, 0, 1))),
            (Vector((0, 0, 6.45)), Vector((0, 0, 1))),
        )
        def in_range(face):
            coords = [(q, r, v.co.z) for v in face.verts for q, r in [local(v.co)]]
            return all(min(c[i] for c in coords) <= hi and max(c[i] for c in coords) >= lo
                       for i, (lo, hi) in enumerate(((22.61,23.44),(r0-.01,r1+.01),(4.274,6.46))))
        for point, normal in boundaries:
            faces = [face for face in work.faces if in_range(face)]
            geometry = set(faces)
            geometry.update(edge for face in faces for edge in face.edges)
            geometry.update(vertex for face in faces for vertex in face.verts)
            bmesh.ops.bisect_plane(work, geom=list(geometry), dist=.0001, plane_co=point, plane_no=normal)
        removal = []
        for face in work.faces:
            center = face.calc_center_median()
            q, r = local(center)
            if 22.62 < q < 23.43 and r0 < r < r1 and 4.284 < center.z < 6.45:
                removal.append(face)
        if not removal:
            raise ValueError('Expected the teaching gallery side closure')
        bmesh.ops.delete(work, geom=removal, context='FACES_ONLY')
    work.to_mesh(mesh)
    work.free()
    mesh.update()


def replace_core_mesh(obj, trees, meters):
    source = obj.data
    point_ids, points, faces, polygons, normals = {}, [], [], [], []
    role_counts = Counter()
    for face in source.polygons:
        role = find_role([source.vertices[i].co for i in face.vertices], trees)
        role_counts[role] += 1
        indices = []
        for i in face.vertices:
            key = (i, role)
            if key not in point_ids:
                point_ids[key] = len(points)
                points.append(mapped_point(source.vertices[i].co, role, meters))
            indices.append(point_ids[key])
        polygons.append((face, role))
        faces.append(indices)
    if role_counts[RIGID] < 500 or any(not role_counts[role] for role in (SIDE_LINK, MID_LINK, APRON)):
        raise ValueError(f'Incomplete old-front match: {role_counts}')
    data = bpy.data.meshes.new(source.name + ' · 前楼平移')
    data.from_pydata(points, [], faces)
    for material in source.materials:
        data.materials.append(material)
    for old_layer in source.uv_layers:
        layer = data.uv_layers.new(name=old_layer.name)
        for (original, _), rebuilt in zip(polygons, data.polygons):
            for a, b in zip(original.loop_indices, rebuilt.loop_indices):
                layer.uv[b].vector = old_layer.uv[a].vector
    for (original, role), rebuilt in zip(polygons, data.polygons):
        rebuilt.material_index = original.material_index
        rebuilt.use_smooth = original.use_smooth
        for a in original.loop_indices:
            # Preserve imported per-loop normals for the rigid building.
            normal = source.corner_normals[a].vector.copy()
            if role == WING_DOOR:
                _, across = local(source.vertices[source.loops[a].vertex_index].co)
                side = 1 if across < 0 else -1
                normal = side * (AXIS * normal.dot(CROSS) - CROSS * normal.dot(AXIS)) + Vector((0, 0, normal.z))
            elif role in (SIDE_LINK, MID_LINK, YARD, APRON):
                i = source.loops[a].vertex_index
                q, _ = local(source.vertices[i].co)
                if role == SIDE_LINK and 23.13 < q < 25.54:
                    normal += AXIS * normal.dot(AXIS) * (1 / (1 + meters / 2.41) - 1)
                elif role in (MID_LINK, YARD) and 23.16 < q < 28.83:
                    normal += AXIS * normal.dot(AXIS) * (1 / (1 + meters / 5.67) - 1)
                elif role == APRON and 44.65 < q < 48.076:
                    normal -= AXIS * (normal.z * .36 / (48.076 - 44.65))
            normals.append(normal.normalized())
    data.normals_split_custom_set(normals)
    reopen_teaching_corridors(data)
    obj.data = data
    print('建筑构件匹配', dict(role_counts), flush=True)


def connectors(scene, geo, meters, material=None, gallery_material=None):
    deck = geo.Mesh()
    # Fill the former footprint with a low walkable plaza. The perimeter
    # tapers into the adjacent bridge forecourt without moving the shoreline.
    def slab(q0, q1, r0, r1, top, bottom, name):
        corners = [world(q, r, 0).xy for q, r in ((q0,r0),(q0,r1),(q1,r1),(q1,r0))]
        deck.prism(corners, bottom, top, name)

    slab(25.4, 44.9 + meters, -27.2, 28.3, .245, .13, 'paving')
    slab(43.3 + meters, 49.65 + meters, -7.05, 8.2, .195, -.165, 'paving')
    # The front edge joins the existing dry terrain before the lake. Match
    # its surveyed surface and leave space between the join and the water.
    edge, toe = 49.65 + meters, 50.40 + meters
    top = [world(q, r, y) for q, r, y in (
        (edge, -7.05, .195), (edge, 8.2, .195), (toe, 8.2, -.160), (toe, -7.05, -.175),
    )]
    deck.face(top, 'paving')
    for points in ((top[0], top[3]), (top[2], top[1])):
        a, b = points
        deck.face((a, b, Vector((b.x,b.y,-.185)), Vector((a.x,a.y,-.185))), 'paving')
    deck.object(scene, '高一学堂 · 前场接地', {'paving': material} if material else None)
    thresholds = geo.Mesh()
    for r in (-29.98, 30.62):
        corners = [world(q + meters, r + offset, 0).xy
                   for q, offset in ((33.24,-.84),(33.24,.84),(33.81,.84),(33.81,-.84))]
        for height in (.73, 4.28):
            thresholds.prism(corners, height - .17, height, 'tile')
    thresholds.object(scene, '高一学堂 · 前翼门槛接板', {'tile': gallery_material} if gallery_material else None)


def front_walks(meters):
    north = [(21.10,-29.20),(38.50,-29.20),(38.50,-29.40),(41.30,-29.40),(41.30,-29.80)]
    south_ground = [(21.10,29.40),(23.10,29.40),(23.10,30.20),(30.30,30.20),
                    (30.30,30.60),(30.50,30.60),(30.50,30.80),(41.30,30.80),(41.30,30.60)]
    south_upper = [(21.10,29.40),(22.50,29.40),(22.50,30.60),(41.30,30.60)]
    middle = [(22.50,.60,4.28),(33.90,.60,4.28),(33.90,1.80,4.28),
              (34.10,1.80,4.28),(34.10,2.00,4.28),(36.30,2.00,4.25),(36.30,.60,4.25)]
    gate = [(54.16,.53,.195),(51.50,.53,.205),(49.05,.53,.35),
            (47.75,.53,.61),(45.60,.53,.68),(42.50,.53,.68)]
    walks = []

    def add(name, points, start, finish):
        stations = []
        for q, r, height in points:
            blend = 1 if start is None else max(0, min(1, (q-start)/(finish-start)))
            stations.append(xyz(q + (meters-5.2) * blend, r, height))
        walks.append({'name':name,'points_xyz_m':stations,'tolerance':.25})

    for name, path, height in (
        ('西北教学廊接前翼一层',north,.73), ('西北教学廊接前翼二层',north,4.28),
        ('东南教学廊接前翼一层',south_ground,.73), ('东南教学廊接前翼二层',south_upper,4.28),
    ):
        add(name, [(q,r,height) for q,r in path], 23.13, 30.74)
    add('中排二层中心廊接前楼', middle, 23.16, 34.03)
    add('新正门三级台阶至前场', gate, None, None)
    return walks


def update_metadata(data, meters):
    landmark = next(item for item in data['landmarks'] if item['id'] == 'grade_one')
    dx, dz = meters * AXIS.x, -meters * AXIS.y
    def moved(point):
        return [round(point[0]+dx, 5), point[1], round(point[2]+dz, 5)]
    for key in ('camera_target', 'walk_pos'):
        landmark[key] = moved(landmark[key])
        x, y, z = landmark[key]
        if key == 'walk_pos':
            y = landmark[key][1] = .245
        landmark['blender_' + key] = [x, -z, y]
    landmark['entrance']['position'] = moved(landmark['entrance']['position'])
    x, _, z = landmark['entrance']['position']
    landmark['placement_entrance_xz_m'] = [x, z]
    landmark['description'] += '临状元桥的原两层前楼整体前移，与三排教室重新接廊。'
    data['local_revision']['grade_one_front_move'] = {
        'meters': meters,
        'translation_xz_m': [round(dx, 5), round(dz, 5)],
        'historic_storeys': 2,
        'clearances_m': {
            'teaching_wall_to_nearest_front_wing': round(7.738 + meters, 3),
            'apron_end_to_visible_water_along_teaching_axis': round(55.96 - (48.076 + meters), 3),
            'north_bridge_end_to_apron_along_teaching_axis': round(54.43 - (48.076 + meters), 3),
        },
        'walks': front_walks(meters),
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--meters', type=float, default=5.2)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    if not 0 < args.meters <= 5.2:
        raise ValueError('Front move exceeds the checked forecourt envelope')
    sys.path.insert(0, str(Path(__file__).parent))
    glb = import_module('rotate-heritage-halls')
    merge = import_module('connect-heritage-gate').graft
    isolate = import_module('relocate-qingling-square')
    codec = import_module('compact-campus-glb')
    geo = import_module('v50-garden')
    data = json.loads((args.source/'landmarks.json').read_text(encoding='utf-8'))
    trees = reference_trees(data)
    args.destination.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(dir=args.destination.parent) as folder:
        for i, asset in enumerate(ASSETS):
            physical = i == 1
            original, payload = glb.read_glb((args.source/asset).read_bytes())
            selected = {n for n in isolate.nodes_in_scene(original) if isolate.source(original, n) in {CORE, *FRONT_DECOR}}
            if len(selected) != (1 if physical else 3):
                raise ValueError(f'Unexpected old-front nodes in {asset}')
            scene, objects = isolate.embedded_meshes(glb, original, payload, selected, Path(folder)/f'in-{i}.glb')
            for obj in objects:
                if obj['source_object'] == CORE:
                    replace_core_mesh(obj, trees, args.meters)
                else:
                    obj.data.transform(Matrix.Translation(AXIS * args.meters))
            if physical:
                paving = gallery = None
            else:
                paving_name = 'v31 · 学堂铺地 · 网页'
                palette = isolate.existing_palette(scene, {m['name'] for m in original['materials']}, [paving_name])
                paving, gallery = palette[paving_name], palette['连廊地砖']
            connectors(scene, geo, args.meters, paving, gallery)
            supplement = isolate.export_scene(scene, Path(folder)/f'out-{i}.glb', physical)
            isolate.deactivate(original, selected)
            result = merge(glb, glb.write_glb(original, payload), supplement)
            intermediate = Path(folder)/f'combined-{i}.glb'
            intermediate.write_bytes(result)
            out = args.destination/asset
            out.parent.mkdir(exist_ok=True)
            out.write_bytes(codec.write_glb(*codec.compact(*codec.read_glb(intermediate))))
            print('写入', out, flush=True)
    update_metadata(data, args.meters)
    (args.destination/'landmarks.json').write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    main()
