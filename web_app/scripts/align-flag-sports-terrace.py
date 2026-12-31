"""Rebuild the flag courts and the level football and service-building terrace."""

from argparse import ArgumentParser
from copy import deepcopy
from functools import lru_cache
from importlib import import_module
import json
from math import floor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from shapely import union_all
from shapely.affinity import affine_transform
from shapely.geometry import Point, Polygon, box
from shapely.ops import nearest_points

sys.path.insert(0, str(Path(__file__).resolve().parent))
clip = import_module("clip-campus-boundary")
geometry = import_module("v50-garden")
original = import_module("v50-northwest-terrain")
crown = import_module("refine-zheshen-square").round_crown
glb = import_module("rotate-heritage-halls")
exporter = import_module("export-v50-academies")
graft = import_module("connect-heritage-gate").graft
terrain_triangles = import_module("revise-campus-roads").terrain_triangles

VISUAL = Path("zones/academies_v50.glb")
COLLIDER = Path("colliders/academies_v50_collider.glb")
ROAD = Path("zones/zone_02_campus_modern.glb")
SERVICE = "升旗台篮球场 · 器材室与卫生间"
FOUNDATION = "北区校位 · 升旗台球场器材室与卫生间 · 地基及挡土"
OLD_BUILDING = Vector((-137.11255, 525.84857, 10.85))
GROUND = {"西北校区 · 按图地形和心境湖岸", "西北校区 · 山坡道路和场地碰撞",
          "地形连续修补 · 校内过渡地表", "西南校区 · 红线等高坡地"}
SPORTS = "10/11/13/15 西北球场"
LABEL = "升旗台体育区 · "
ANCHOR = (-222.6, 509.12)
LEVEL = 1.64
LENGTH, WIDTH = 26.12, 14.68
ROWS = 3
ROW_INTERVAL = 16.60
BADMINTON_STRIP = 9.5
COURT_LINE_LENGTH = LENGTH * .914
COLUMN_INTERVAL = COURT_LINE_LENGTH + 5
COURT_DEPTH = WIDTH + (ROWS - 1) * ROW_INTERVAL + 1.2
CONCRETE_WIDTH = BADMINTON_STRIP + 2 * COURT_LINE_LENGTH + 5 + 2.9
FOOTBALL_WIDTH, FOOTBALL_DEPTH = 64.4, 35.1
FINISHES = {
    "concrete": ("升旗台体育区水泥", (.45, .455, .431), .86),
    "tree_trunk": ("升旗台行列树树干", (.17, .12, .078), .97),
    "tree_leaf": ("升旗台行列树绿叶", (.106, .23, .085), .92),
    "tree_light": ("升旗台行列树浅叶", (.158, .296, .108), .92),
    "tree_soil": ("升旗台树池透水格", (.21, .196, .157), .9),
}


def root_name(node):
    return node.get("extras", {}).get("source_object", node["name"])


def frame_at(site, x, y):
    return geometry.Frame(site.point(x, y, 0).xy, site.front)


def row_center(row):
    return .6 + WIDTH / 2 + row * ROW_INTERVAL


def rect(site, left, bottom, right, top):
    return to_world(site, box(left, bottom, right, top))


def to_world(site, polygon):
    return affine_transform(polygon, [site.right.x, site.front.x, site.right.y, site.front.y,
                                      site.center.x, site.center.y])


def import_subset(document, binary, target, accept):
    document = deepcopy(document)
    scene = document["scenes"][document["scene"]]
    scene["nodes"] = [i for i in scene["nodes"] if accept(root_name(document["nodes"][i]))]
    clip.prune_inactive_nodes(document)
    target.write_bytes(glb.write_glb(document, binary))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(target))
    bpy.context.view_layer.update()
    return bpy.context.scene


def triangles(objects):
    for obj in objects:
        obj.data.calc_loop_triangles()
        points = [obj.matrix_world @ vert.co for vert in obj.data.vertices]
        for tri in obj.data.loop_triangles:
            yield [points[i] for i in tri.vertices]


def elevation_sampler(objects):
    vertices = []
    faces = []
    for face in triangles(objects):
        faces.append(tuple(range(len(vertices), len(vertices) + 3)))
        vertices.extend(face)
    tree = BVHTree.FromPolygons(vertices, faces, all_triangles=True)

    def height(x, y):
        hit, _, _, _ = tree.ray_cast(Vector((x, y, 80)), Vector((0, 0, -1)))
        return hit.z if hit is not None else None

    return height


def road_reference(assets, scratch):
    document, binary = glb.read_glb((assets / ROAD).read_bytes())
    scene = import_subset(document, binary, scratch / "road.glb",
                          lambda name: name == "复核路网 · 沥青路面")
    objects = [obj for obj in scene.objects if obj.type == "MESH"]
    if not objects:
        raise ValueError("The surveyed asphalt surface is missing")
    vicinity = box(-250, 485, -132, 635)
    faces = [Polygon([point.xy for point in face]) for face in triangles(objects)]
    return union_all([face for face in faces if face.is_valid and face.intersects(vicinity)]).intersection(vicinity)


def layout():
    site = geometry.Frame(Vector(ANCHOR), Vector((.04, .9992)))
    courts = rect(site, 0, 0, CONCRETE_WIDTH, COURT_DEPTH)
    rooms = rect(site, CONCRETE_WIDTH, 9, CONCRETE_WIDTH + 13, 48)
    field = rect(site, 0, COURT_DEPTH + 5, FOOTBALL_WIDTH, COURT_DEPTH + 5 + FOOTBALL_DEPTH)
    divider = rect(site, 0, COURT_DEPTH, FOOTBALL_WIDTH, COURT_DEPTH + 5)
    court_sites = [frame_at(site, BADMINTON_STRIP + 1.45 + COURT_LINE_LENGTH / 2 + col * COLUMN_INTERVAL,
                            row_center(row)) for row in range(ROWS) for col in range(2)]
    room_origin = site.point(CONCRETE_WIDTH + 8, 28, LEVEL)
    local_level = union_all([
        box(0, 0, CONCRETE_WIDTH, COURT_DEPTH),
        box(CONCRETE_WIDTH, 9, CONCRETE_WIDTH + 13, 48),
        box(0, COURT_DEPTH, min(CONCRETE_WIDTH, FOOTBALL_WIDTH), COURT_DEPTH + 5),
        box(0, COURT_DEPTH + 5, FOOTBALL_WIDTH, COURT_DEPTH + 5 + FOOTBALL_DEPTH),
    ])
    level = to_world(site, local_level)
    hill_toe = rect(site, CONCRETE_WIDTH + 13, 5, CONCRETE_WIDTH + 43, 53)
    old_grounds = box(-226, 493, -131, 552)
    edit = union_all([level.buffer(15, quad_segs=5), hill_toe.buffer(6, quad_segs=5), old_grounds])
    edit = edit.intersection(rect(site, -8.5, -15.0, 130, 135))
    return site, courts, rooms, field, divider, court_sites, room_origin, level, edit


def add_face(mesh, coords, height, material):
    points = [Vector((x, y, height(x, y))) for x, y in coords]
    if (points[1] - points[0]).cross(points[2] - points[0]).z < 0:
        points.reverse()
    mesh.face(points, material)


def terrace_mesh(field, level, edit, road, height):
    mesh = geometry.Mesh()
    flat = lambda _x, _y: LEVEL
    for shape, material in ((level.difference(field).simplify(.002), "concrete"), (field, "pitch")):
        for coords in terrain_triangles(shape):
            add_face(mesh, coords, flat, material)

    edge = edit.boundary
    road_edge = road.boundary
    former_base = box(-144.5, 509, -131, 542.5)
    spacing = 4

    def old_ground(x, y):
        if former_base.covers(Point(x, y)):
            return None
        return height(x, y)

    @lru_cache(maxsize=None)
    def smooth_sample(ix, iy):
        x, y = ix * spacing, iy * spacing
        taps = [(0, 0), (-4, 0), (4, 0), (0, -4), (0, 4),
                (-6, -6), (-6, 6), (6, -6), (6, 6)]
        values = [sample for dx, dy in taps if (sample := old_ground(x + dx, y + dy)) is not None]
        if not values:
            return LEVEL
        values.sort()
        start = 1 if len(values) >= 5 else 0
        stop = len(values) - start
        return sum(values[start:stop]) / (stop - start)

    def blended(x, y):
        point = Point(x, y)
        distance = point.distance(level)
        margin = point.distance(edge)
        t = distance / (distance + margin) if distance + margin > 1e-6 else 0
        u, v = x / spacing, y / spacing
        ix, iy = floor(u), floor(v)
        a, b = u - ix, v - iy
        smooth = ((1 - a) * (1 - b) * smooth_sample(ix, iy) + a * (1 - b) * smooth_sample(ix + 1, iy)
                  + (1 - a) * b * smooth_sample(ix, iy + 1) + a * b * smooth_sample(ix + 1, iy + 1))
        target = old_ground(x, y)
        # Old terrain can contain an intentional slot for the separately meshed road.
        if target is None:
            next_to_road = nearest_points(point, road_edge)[1]
            if point.distance(next_to_road) < .3:
                target = old_ground(next_to_road.x, next_to_road.y)
        if target is None:
            target = smooth
        smoothing = original.smooth(margin / 4)
        target += (smooth - target) * smoothing
        return LEVEL + (target - LEVEL) * original.smooth(t)

    embankment = edit.difference(level).difference(road).simplify(.002)
    for coords in terrain_triangles(embankment):
        add_face(mesh, coords, blended, "ground")
    return mesh


def merge_terrain_vertices(obj):
    mesh = bmesh.new()
    mesh.from_mesh(obj.data)
    bmesh.ops.remove_doubles(mesh, verts=list(mesh.verts), dist=.001)
    mesh.to_mesh(obj.data)
    mesh.free()
    obj.data.update()


def badminton(mesh, posts, frame):
    mark, lines = original.mark, original.lines
    top = LEVEL + .018
    lines(geometry, mesh, frame, (-3.05, 3.05), (-6.70, 6.70), top)
    for side in (-1, 1):
        mark(geometry, mesh, frame, (side * 2.59, -6.70), (side * 2.59, 6.70), top)
        for y in (side * 1.98, side * 5.94):
            mark(geometry, mesh, frame, (-3.05, y), (3.05, y), top)
        mark(geometry, mesh, frame, (0, side * 1.98), (0, side * 6.70), top)
        for target in (mesh, posts):
            geometry.tube(target, frame.point(side * 3.10, 0, LEVEL),
                          frame.point(side * 3.10, 0, LEVEL + 1.55), .035, "hoop", 8)
    for height in (1.48, 1.32, 1.16, 1.00):
        geometry.tube(mesh, frame.point(-3.10, 0, LEVEL + height),
                      frame.point(3.10, 0, LEVEL + height), .008, "hoop", 5)
    for index in range(-15, 16):
        x = index * .2
        geometry.tube(mesh, frame.point(x, 0, LEVEL + 1.0),
                      frame.point(x, 0, LEVEL + 1.48), .006, "hoop", 5)


def tree_centers(site):
    middle = BADMINTON_STRIP + 1.45 + COURT_LINE_LENGTH + 2.5
    for row in range(ROWS):
        yield site.point(middle, row_center(row), LEVEL)
    for row in range(ROWS - 1):
        for offset in (5, 17.8, 39, 51.5):
            yield site.point(BADMINTON_STRIP + offset, row_center(row) + ROW_INTERVAL / 2, LEVEL)


def add_tree(mesh, posts, site, location, index):
    frame = geometry.Frame(location.xy, site.front)
    mesh.prism(frame.rect(0, 0, .95, .95), LEVEL, LEVEL + .016, "tree_soil")
    height = 2.65 + (index % 4) * .16
    top = location + Vector((.035, -.028, height))
    for target in (mesh, posts):
        geometry.tube(target, location, top, .12 + (index % 3) * .012, "tree_trunk", 8)
    crown(mesh, top.x, top.y, top.z + 1.0, 1.48, 2.45, "tree_leaf")
    crown(mesh, top.x + .57, top.y - .46, top.z + .83, 1.02, 1.64, "tree_light")
    crown(mesh, top.x - .70, top.y + .24, top.z + .55, 1.13, 1.72, "tree_leaf")


def decorations(site, court_sites):
    mesh, posts = geometry.Mesh(), geometry.Mesh()
    for court in court_sites:
        original.basketball(geometry, mesh, court, LENGTH, WIDTH, LEVEL, paint_surface=False)
        for sign in (-1, 1):
            x = sign * LENGTH * .485
            geometry.tube(posts, court.point(x, 0, LEVEL), court.point(x, 0, LEVEL + 3.61), .085, "hoop", 8)
    for row in range(ROWS):
        badminton(mesh, posts, frame_at(site, BADMINTON_STRIP / 2, row_center(row)))
    for index, location in enumerate(tree_centers(site)):
        add_tree(mesh, posts, site, location, index)
    pitch = frame_at(site, FOOTBALL_WIDTH / 2, COURT_DEPTH + 5 + FOOTBALL_DEPTH / 2)
    original.soccer(geometry, mesh, pitch, FOOTBALL_WIDTH, FOOTBALL_DEPTH, LEVEL)
    flag = frame_at(site, FOOTBALL_WIDTH - 3.2, COURT_DEPTH + 2.5)
    for target in (mesh, posts):
        target.prism(flag.rect(0, 0, 1.45, 1.35), LEVEL, LEVEL + .19, "concrete")
        target.prism(flag.rect(0, 0, 1.08, 1.01), LEVEL + .19, LEVEL + .38, "concrete")
        geometry.tube(target, flag.point(0, 0, LEVEL + .38), flag.point(0, 0, LEVEL + 7.2), .085, "hoop", 10)
    return mesh, posts


def write_candidate(assets, relative, out, road, model, scratch, collision):
    document, binary = glb.read_glb((assets / relative).read_bytes())
    if any(root_name(node).startswith(LABEL) for node in document["nodes"]):
        raise ValueError("The flag terrace is already present")
    select = lambda name: name in GROUND or name == SPORTS
    scene = import_subset(document, binary, scratch / "before.glb", select)
    grounds = [obj for obj in scene.objects if clip.mesh_name(obj) in GROUND]
    assert len(grounds) >= 2
    site, courts, rooms, field, divider, court_sites, room_origin, level, edit = model
    height = elevation_sampler(grounds)
    terrace = terrace_mesh(field, level, edit, road, height)
    details, poles = decorations(site, court_sites)
    exterior = box(-2000, -2000, 2000, 2000).difference(edit.difference(road))
    retained_sports = box(-2000, -2000, 2000, 2000).difference(box(-227, 492, -143, 600))
    for obj in list(scene.objects):
        source = clip.mesh_name(obj)
        clip_region = exterior if source in GROUND else retained_sports
        trimmed = clip.trim_surface(obj, clip_region)
        bpy.data.objects.remove(obj, do_unlink=True)
        while source in bpy.data.objects:
            source += " "
        replacement = bpy.data.objects.new("v26 " + source, trimmed)
        replacement["source_object"] = source
        scene.collection.objects.link(replacement)

    skins = None
    if not collision:
        original.TINTS.update(FINISHES)
        # Imported materials supply the polygon styles of trimmed meshes.
        templates = original.materials()
        skins = {key: bpy.data.materials.get(original.TINTS[key][0]) or material
                 for key, material in templates.items()}
    ground = terrace.object(scene, LABEL + "同标高场坪与接坡", skins)
    if not collision:
        for face, material in zip(ground.data.polygons, terrace.materials):
            face.use_smooth = material == "ground"
    merge_terrain_vertices(ground)
    (poles if collision else details).object(scene, LABEL + ("球架碰撞与旗杆" if collision else "球场线、篮架与旗杆"), skins)
    addition = scratch / ("physics.glb" if collision else "view.glb")
    exporter.export_scene(scene, addition, collider=collision)

    movement = room_origin - OLD_BUILDING
    selected = []
    for index in document["scenes"][document["scene"]]["nodes"]:
        node = document["nodes"][index]
        name = root_name(node)
        if select(name) or name == FOUNDATION or name.startswith(SERVICE) and name.endswith(("楼梯扶手", "球场边石阶")):
            continue
        if name.startswith(SERVICE):
            translation = [movement.x, movement.z, -movement.y]
            if "matrix" in node:
                for axis, delta in enumerate(translation):
                    node["matrix"][12 + axis] += delta
            else:
                node["translation"] = [base + delta for base, delta in zip(node.get("translation", (0, 0, 0)), translation)]
        selected.append(index)
    document["scenes"][document["scene"]]["nodes"] = selected
    clip.prune_inactive_nodes(document)
    materials = document.setdefault("materials", [])
    known = {item["name"] for item in materials}
    added, _ = glb.read_glb(addition.read_bytes())
    materials.extend(item for item in added.get("materials", []) if item["name"] not in known)
    result = graft(glb, glb.write_glb(document, binary), addition.read_bytes())
    path = out / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as handle:
        handle.write(result)
    return result


def xyz(point, height=None):
    return [round(float(v), 5) for v in (point.x, point.z if height is None else height, -point.y)]


def outline(polygon):
    return [[round(x, 4), round(-y, 4)] for x, y in list(polygon.exterior.coords)[:-1]]


def terrace_walks(site):
    paths = {
        "篮球场到足球场": [(17.5, 3), (17.5, 44), (17.5, COURT_DEPTH + 10)],
        "羽毛球场到篮球场": [(4.75, 27.5), (10.5, 27.5), (28, 27.5)],
        "篮球场到器材室前坪": [(CONCRETE_WIDTH - 10, 36.5), (CONCRETE_WIDTH, 36.5),
                            (CONCRETE_WIDTH + 3.25, 36.5)],
    }
    return [{"name": name, "tolerance": .08,
             "points_xyz_m": [xyz(site.point(x, y, LEVEL)) for x, y in line]}
            for name, line in paths.items()]


def update_landmarks(metadata, model, road):
    site, courts, rooms, field, divider, court_sites, room_origin, level, _ = model
    by_id = {entry["id"]: entry for entry in metadata["landmarks"]}
    for key, p, note in (
        ("flag_platform_basketball", site.point(CONCRETE_WIDTH / 2, 21, LEVEL),
         "靠女生宿舍对面校道，两列各三片篮球场共用一块水平水泥坪，列间净距约 5 米，场间疏排种树。"),
        ("flag_platform_football", site.point(FOOTBALL_WIDTH / 2, COURT_DEPTH + 22, LEVEL),
         "与篮球场相隔约 5 米，同一标高。"),
        ("flag_court_service_building", room_origin,
         "紧邻篮球场，器材室和卫生间门前是同标高的水泥空地，山坡从用房背后开始。"),
    ):
        landmark = by_id[key]
        walk = p if key != "flag_court_service_building" else p - 5.5 * site.right.to_3d()
        landmark.update(position=xyz(p, LEVEL + (1.43 if key.endswith("building") else 0)), walk_pos=xyz(walk),
                        camera_pos=xyz(p + Vector((-40, -38, 36))), camera_target=xyz(p, LEVEL + .9),
                        description=note)
        for attr in ("position", "walk_pos", "camera_pos", "camera_target"):
            x, y, z = landmark[attr]
            landmark["blender_" + attr] = [x, -z, y]
    by_id["flag_court_service_building"]["placement_entrance_xz_m"] = xyz(room_origin - 4 * site.right.to_3d())[::2]
    badminton_center = site.point(BADMINTON_STRIP / 2, 21, LEVEL)
    metadata["landmarks"].append({
        "id": "flag_platform_badminton", "name": "升旗台羽毛球场", "category": "sports",
        "zone": "zone_02_campus_modern", "zone_asset": "assets/zones/academies_v50.glb",
        "position": xyz(badminton_center), "walk_pos": xyz(badminton_center),
        "camera_pos": xyz(badminton_center + Vector((-31, -25, 25))),
        "camera_target": xyz(badminton_center), "description": "篮球场靠女生宿舍一侧的三片羽毛球场，共用同标高水泥场坪。",
    })
    data = metadata.setdefault("local_revision", {})
    data["flag_court_service"].update(floor_height_m=LEVEL, outline_xz=outline(
        rect(site, CONCRETE_WIDTH + 4, 13, CONCRETE_WIDTH + 12, 43)))
    data["flag_sports_terrace_v26"] = {
        "source": "校友确认的六篮三羽航拍及校道、女生宿舍和器材室相对位置；篮球长度及足球尺度沿用定位图场线",
        "floor_y_m": LEVEL, "basketball_courts": 2 * ROWS, "basketball_hoops": 4 * ROWS,
        "badminton_courts": ROWS, "tree_centers_xyz": [xyz(center) for center in tree_centers(site)],
        "column_line_gap_m": 5, "football_gap_m": round(courts.distance(field), 3),
        "asphalt_gap_m": round(courts.distance(road), 3), "concrete_xz": outline(courts),
        "soccer_xz": outline(field), "service_apron_xz": outline(rooms),
        "joint_xz": outline(divider), "footprint_xz": outline(level),
        "court_centers_xyz": [xyz(court.point(0, 0, LEVEL)) for court in court_sites],
        "flag_base_xyz": xyz(site.point(FOOTBALL_WIDTH - 3.2, COURT_DEPTH + 2.5, LEVEL)),
        "walks": terrace_walks(site),
    }
    print(json.dumps(data["flag_sports_terrace_v26"], ensure_ascii=False), flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    args.output.mkdir(parents=True, exist_ok=True)
    metadata = json.loads((args.source / "landmarks.json").read_text(encoding="utf-8"))
    model = layout()
    with TemporaryDirectory(dir=args.output) as folder:
        scratch = Path(folder)
        road = road_reference(args.source, scratch)
        assert not road.intersects(model[-2]), "The planned terrace intersects the campus road"
        update_landmarks(metadata, model, road)
        for relative, collision in ((VISUAL, False), (COLLIDER, True)):
            result = write_candidate(args.source, relative, args.output, road, model, scratch, collision)
            clip.update_stats(metadata["export_stats"], relative.name, result, glb.read_glb(result)[0])
    clip.write_json(args.output / "landmarks.json", metadata)


if __name__ == "__main__":
    main()
