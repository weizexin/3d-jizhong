"""Build one continuous level for Jianjun Gym and its five surveyed outdoor courts."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from shapely import union_all
from shapely.geometry import Point, Polygon, box
from shapely.ops import nearest_points

parser = ArgumentParser(description=__doc__)
for name in ('source', 'output', 'scripts', 'map'):
    parser.add_argument(name, type=Path)
args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
sys.path.insert(0, str(args.scripts))

flag = import_module('align-flag-sports-terrace')
clip, glb = flag.clip, flag.glb
geometry, northwest = flag.geometry, flag.original
label = '建军大球馆室外篮球场 · '
groups = ((630760537, 630760536), (630760538, 630760539, 630760540))
court_ids = tuple(key for group in groups for key in group)
other_ids = tuple(range(630760541, 630760547))
vicinity = box(-145, 388, 8, 555)
source_names = {'西北校区 · 按图地形和心境湖岸', '西北校区 · 山坡道路和场地碰撞',
                '地形连续修补 · 校内过渡地表', '西南校区 · 红线等高坡地'}


def source_shapes(metadata):
    project = flag.exporter.survey_transform()
    scale = metadata['horizontal_scale']
    shapes = {}
    for key, _, points in json.loads(args.map.read_text(encoding='utf-8-sig')):
        if key in (*court_ids, *other_ids, 630760547):
            projected = [project @ Vector((x, y, 0)) for x, y in points[:-1]]
            shape = Polygon([(v.x * scale, v.y * scale) for v in projected])
            assert shape.is_valid and shape.area > 30, key
            shapes[key] = shape
    assert set(shapes) == {*court_ids, *other_ids, 630760547}
    return shapes


def import_match(relative, scratch, accepted):
    document, payload = glb.read_glb((args.source / relative).read_bytes())
    assert not any(flag.root_name(node).startswith(label) for node in document['nodes'])
    scene = flag.import_subset(document, payload, scratch / 'subset.glb', accepted)
    return document, payload, scene


def surface_outline(objects):
    polys = []
    for points in flag.triangles(objects):
        shape = Polygon([tuple(point.xy) for point in points])
        if shape.is_valid and shape.area > 0.001 and shape.intersects(vicinity):
            polys.append(shape.intersection(vicinity))
    return union_all(polys)


def grade_samples(shape, height):
    min_x, min_y, max_x, max_y = shape.bounds
    return [
        value
        for x in range(int(min_x), int(max_x), 2)
        for y in range(int(min_y), int(max_y), 2)
        if shape.covers(Point(x + 0.5, y + 0.5)) and (value := height(x + 0.5, y + 0.5)) is not None
    ]


def floor_mesh(terrace, level, edit, height, edge_cover):
    mesh = geometry.Mesh()
    edge = edit.boundary
    flat = lambda _x, _y: level
    for coords in flag.terrain_triangles(terrace):
        flag.add_face(mesh, coords, flat, 'walkway')

    def blend(x, y):
        point = Point(x, y)
        nearest = point.distance(terrace)
        available = point.distance(edge)
        target = height(x, y)
        if target is None:
            nearby = [height(x + dx, y + dy) for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]]
            target = next((value for value in nearby if value is not None), level)
        limit = nearest + available
        weight = northwest.smooth(nearest / limit) if limit > .0001 else 0
        return level + (target - level) * weight

    ramps = edit.difference(terrace).simplify(.001, preserve_topology=True)
    for coords in flag.terrain_triangles(ramps):
        flag.add_face(mesh, coords, blend, 'ground')
    if edge_cover is not None:
        def fit_overlap(x, y):
            if edit.covers(Point(x, y)):
                return blend(x, y) + .018
            return (height(x, y) or blend(x, y)) + .018

        for coords in flag.terrain_triangles(edge_cover):
            if all(height(x, y) is not None for x, y in coords):
                flag.add_face(mesh, coords, fit_overlap, 'ground')
    return mesh


def sports_geometry(shapes, level, collision):
    drawing = geometry.Mesh()
    checks = []
    for key in court_ids:
        points = [Vector(point) for point in list(shapes[key].exterior.coords)[:-1]]
        frame, length, width = northwest.sports_frame(geometry, northwest.Outline(points))
        if not collision:
            drawing.polygon(points, level + .003, 'court_outer')
            northwest.basketball(geometry, drawing, frame, length, width, level)
        posts = [frame.point(sign * length * .485, 0, level) for sign in (-1, 1)]
        if collision:
            for post in posts:
                geometry.tube(drawing, post, post + Vector((0, 0, 3.61)), .084, 'hoop', 8)
        checks.append((key, frame.point(0, 0, level), length, width, posts))
    return drawing, checks


def graft_increment(relative, scratch, shapes, terrace, level, edit, height, edge_cover, collision):
    document, payload, scene = import_match(relative, scratch, source_names.__contains__)
    grounds = list(scene.objects)
    replacement_geometry = floor_mesh(terrace, level, edit, height, None if collision else edge_cover)
    details, checks = sports_geometry(shapes, level, collision)
    keep_region = box(-3000, -3000, 3000, 3000).difference(edit)
    for obj in grounds:
        name = clip.mesh_name(obj)
        trimmed = clip.trim_surface(obj, keep_region)
        bpy.data.objects.remove(obj, do_unlink=True)
        replacement = bpy.data.objects.new('馆外场裁接 · ' + name, trimmed)
        replacement['source_object'] = name
        scene.collection.objects.link(replacement)

    skins = None
    if not collision:
        northwest.TINTS['walkway'] = ('建军馆室外场混凝土', (.41, .415, .389), .87)
        materials = northwest.materials()
        skins = {key: bpy.data.materials.get(northwest.TINTS[key][0]) or value for key, value in materials.items()}
    ground = replacement_geometry.object(scene, label + '馆前同层场坪与边坡', skins)
    if not collision:
        for polygon, material in zip(ground.data.polygons, replacement_geometry.materials):
            polygon.use_smooth = material == 'ground'
    flag.merge_terrain_vertices(ground)
    stand = details.object(scene, label + ('篮柱碰撞' if collision else '五篮场线与十座篮架'), skins)
    sampled = flag.elevation_sampler([ground])
    structures = flag.elevation_sampler([stand])
    for key, center, _, _, posts in checks:
        supplied = grade_samples(shapes[key].buffer(-.25), sampled)
        assert len(supplied) > 85 and max(abs(value - center.z) for value in supplied) < .003, key
        for post in posts:
            top = structures(post.x, post.y)
            assert top is not None and top > post.z + 3.1, (key, top)
        print('TERRACE', relative, key, 'samples', len(supplied),
              'height', tuple(round(a, 4) for a in (min(supplied), max(supplied))), flush=True)

    addon = scratch / ('collision.glb' if collision else 'visual.glb')
    flag.exporter.export_scene(scene, addon, collider=collision)
    base_scene = document['scenes'][document['scene']]
    base_scene['nodes'] = [index for index in base_scene['nodes'] if flag.root_name(document['nodes'][index]) not in source_names]
    clip.prune_inactive_nodes(document)
    materials = document.setdefault('materials', [])
    known = {value['name'] for value in materials}
    added, _ = glb.read_glb(addon.read_bytes())
    materials.extend(value for value in added.get('materials', []) if value['name'] not in known)
    final_bytes = flag.graft(glb, glb.write_glb(document, payload), addon.read_bytes())
    path = args.output / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as target:
        target.write(final_bytes)
    return final_bytes, checks


def record(metadata, checks, shapes, level, terrace, entrance, meeting, road_distance, gym_distance):
    assert not any(item['id'] == 'jianjun_outdoor_basketball' for item in metadata['landmarks'])
    position = flag.xyz(checks[3][1])
    gym = next(item for item in metadata['landmarks'] if item['id'] == 'jianjun_gym')
    gym['walk_pos'] = [entrance.x, level, -entrance.y]
    gym['blender_walk_pos'] = [entrance.x, entrance.y, level]
    gym['description'] = '位于西北运动区，馆前入口与旁边五片室外篮球场在同一层场坪。'
    metadata['landmarks'].append({
        'id': 'jianjun_outdoor_basketball', 'name': '建军篮球馆外篮球场',
        'category': 'sports', 'zone': 'zone_02_campus_modern',
        'zone_asset': 'assets/zones/academies_v50.glb',
        'position': position, 'walk_pos': position,
        'camera_pos': [position[0] - 42, position[1] + 33, position[2] + 50],
        'camera_target': position,
        'description': '建军篮球馆外两排共五片篮球场。球场与馆前入口在同一层场坪。',
        'survey': {'footprints': list(court_ids), 'map_version': 31},
    })
    data = {
        'source': '用户提供的卫星图，校园定位图第31版球场轮廓，OpenStreetMap ODbL',
        'grade_source': '校友确认同层，馆外旧步行锚附近既有基脚外沿实模射线定标',
        'terrace_y_m': [level, level],
        'level_y_m': level,
        'terrace_outline_xz_m': flag.outline(terrace),
        'gym_entry_xz_m': [round(entrance.x, 5), round(-entrance.y, 5)],
        'gym_edge_reference_xyz_m': [round(meeting.x, 5), level, round(-meeting.y, 5)],
        'clearance_from_gym_m': round(gym_distance, 3),
        'clearance_from_asphalt_m': round(road_distance, 3),
        'courts': [{
            'way_id': key, 'center_xyz_m': flag.xyz(center),
            'footprint_xz_m': flag.outline(shapes[key]),
            'dimensions_m': [round(length, 3), round(width, 3)],
            'hoop_ground_xyz_m': [flag.xyz(post) for post in posts],
        } for key, center, length, width, posts in checks],
        'other_pitches_pending': [
            {'way_id': key, 'footprint_xz_m': flag.outline(shapes[key])} for key in other_ids
        ],
    }
    metadata.setdefault('local_revision', {})['jianjun_outdoor_courts_v26'] = data
    print('RESULT', json.dumps(data, ensure_ascii=False), flush=True)


def main():
    args.output.mkdir(parents=True, exist_ok=True)
    metadata = json.loads((args.source / 'landmarks.json').read_text(encoding='utf-8'))
    shapes = source_shapes(metadata)
    surfaces = union_all([shapes[key] for key in court_ids])
    campus = Polygon([(x, -z) for x, z in metadata['world_bounds']['campus_outline']]).buffer(0)
    with TemporaryDirectory(dir=args.output) as folder:
        scratch = Path(folder)
        _, _, scene = import_match(flag.ROAD, scratch, lambda name: '沥青路面' in name)
        road = surface_outline(scene.objects)
        assert road.area > 0 and not surfaces.intersects(road)
        _, _, scene = import_match(flag.VISUAL, scratch, lambda name: name in source_names or '建军大球馆' in name)
        gym = surface_outline(obj for obj in scene.objects if '建军大球馆' in clip.mesh_name(obj))
        assert gym.area > 900 and not surfaces.intersects(gym)
        height = flag.elevation_sampler([obj for obj in scene.objects if clip.mesh_name(obj) in source_names])
        x, _, z = next(item['walk_pos'] for item in metadata['landmarks'] if item['id'] == 'jianjun_gym')
        entrance = Point(x, -z)
        meeting = nearest_points(entrance, gym.boundary)[1]
        level = round(height(meeting.x, meeting.y), 3)
        unconfirmed = union_all([shapes[key] for key in other_ids])
        terrace = union_all([surfaces, gym, entrance.buffer(2.0)]).convex_hull.buffer(.8, join_style='mitre')
        # The reserved outlines have no playable surfaces or markings in this model.
        terrace = terrace.difference(unconfirmed)
        assert terrace.geom_type == 'Polygon' and terrace.covers(surfaces) and terrace.covers(entrance)
        assert not terrace.intersects(road)
        edit = terrace.buffer(24, quad_segs=8).intersection(campus).difference(road.buffer(.2))
        assert edit.covers(terrace), (terrace.difference(edit).area, terrace.bounds, edit.bounds)
        # Cover sub-centimetre cracks between independently quantized, cut terrain meshes.
        edge_cover = edit.boundary.buffer(.42).intersection(campus).difference(road.buffer(.2)).difference(terrace)
        print('LEVEL', level, 'entry', entrance, 'existing base tie', meeting,
              'court buffer to gym', surfaces.distance(gym), 'plate buffer to road', terrace.distance(road), flush=True)
        for relative, collision in [(flag.VISUAL, False), (flag.COLLIDER, True)]:
            result, checks = graft_increment(relative, scratch, shapes, terrace, level, edit, height, edge_cover, collision)
            clip.update_stats(metadata['export_stats'], relative.name, result, glb.read_glb(result)[0])
        record(metadata, checks, shapes, level, terrace, entrance, meeting, terrace.distance(road), surfaces.distance(gym))
    clip.write_json(args.output / 'landmarks.json', metadata)


if __name__ == '__main__':
    main()
