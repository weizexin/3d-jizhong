"""Extend the flag sports terrace across the road to the adjacent three dorm buildings."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from shapely import get_parts
from shapely.geometry import LineString, Point, Polygon, box

sys.path.insert(0, str(Path(__file__).resolve().parent))
flag = import_module("align-flag-sports-terrace")
campus_collider = Path("colliders/campus_collider.glb")
LEVEL = flag.LEVEL
ROWS = {
    "南段": (.897, 630760456),
    "中段": (3.794, 630760457),
    "北段": (6.436, 630760458),
}
ROW_NAMES = {f"女生宿舍以北建筑（{section}）": datum for section, datum in ROWS.items()}
FRONTAGE = Polygon([
    (-254, 505), (-239, 502.5), (-224, 502.5), (-219, 505),
    (-217, 565), (-215.5, 602), (-217, 628),
    (-269, 628), (-269, 589), (-263, 556),
])
PATCH = FRONTAGE.buffer(13, quad_segs=5)
ROAD_BLEND = 25
LABEL = "升旗台 · 平接宿舍与校道"


def is_releveled_terrain(name):
    return name in flag.GROUND or name == flag.LABEL + "同标高场坪与接坡"


def is_main_road(name):
    return name.startswith(("复核路网 · 沥青路面", "复核路网 · 车道标线"))


def is_road_support(name):
    return name.startswith(("复核路网 · 路肩挡土收边", "校内道路 · 局部路基"))


def replace_object(scene, item, data, source):
    name = item.name
    bpy.data.objects.remove(item, do_unlink=True)
    replacement = bpy.data.objects.new("平接 " + name, data)
    replacement["source_object"] = source
    scene.collection.objects.link(replacement)


def trim_objects(scene, targets, region):
    kept = box(-3000, -3000, 3000, 3000).difference(region)
    for obj in targets:
        source = flag.clip.mesh_name(obj)
        replace_object(scene, obj, flag.clip.trim_surface(obj, kept), source)


def amend_asphalt(scene):
    for obj in list(scene.objects):
        source = flag.clip.mesh_name(obj)
        if is_road_support(source):
            trim_objects(scene, [obj], FRONTAGE)
            continue
        transform = obj.matrix_world.copy()
        inverse = transform.inverted()
        target = LEVEL + (.007 if "标线" in source else 0)
        for vertex in obj.data.vertices:
            point = transform @ vertex.co
            if point.x < -299 or point.x > -187 or point.y < 475 or point.y > 655:
                continue
            distance = FRONTAGE.distance(Point(point.x, point.y))
            if distance < ROAD_BLEND:
                weight = flag.original.smooth(1 - distance / ROAD_BLEND)
                point.z += (target - point.z) * weight
                vertex.co = inverse @ point
        obj.data.update()
        obj.name = "平接 " + obj.name


def add_terrain(scene, stadium, asphalt, collision):
    remove_old = PATCH.difference(stadium)
    edit = remove_old.difference(asphalt)
    core = FRONTAGE.intersection(edit)
    old_ground = list(scene.objects)
    legacy_height = flag.elevation_sampler(old_ground)
    terrain = flag.geometry.Mesh()

    def flat(_x, _y):
        return LEVEL

    def blended(x, y):
        point = Point(x, y)
        distance = point.distance(FRONTAGE)
        margin = point.distance(PATCH.boundary)
        weight = flag.original.smooth(distance / max(.001, distance + margin))
        target = legacy_height(x, y)
        if target is None:
            neighbours = [z for dx, dy in ((-1.7, 0), (0, -1.7), (0, 1.7), (1.7, 0))
                          if (z := legacy_height(x + dx, y + dy)) is not None]
            target = sum(neighbours) / len(neighbours) if neighbours else LEVEL
        return LEVEL + (target - LEVEL) * weight

    for coords in flag.terrain_triangles(core.simplify(.002)):
        flag.add_face(terrain, coords, flat, "ground")
    for coords in flag.terrain_triangles(edit.difference(core).simplify(.002)):
        flag.add_face(terrain, coords, blended, "ground")

    # Lowering the asphalt also removes the old hillside within its footprint.
    # Keeping that terrain would hide bits of road and the ground-floor facade.
    trim_objects(scene, old_ground, remove_old)
    skins = None
    if not collision:
        material = bpy.data.materials.get(flag.original.TINTS["ground"][0])
        skins = {"ground": material or flag.original.materials()["ground"]}
    obj = terrain.object(scene, LABEL, skins)
    for face in obj.data.polygons:
        face.use_smooth = True
    flag.merge_terrain_vertices(obj)


def dorm_shift(node):
    source = flag.root_name(node)
    for label, (before, _) in ROW_NAMES.items():
        if source == "北区校位 · " + label + " · 地基及挡土":
            return False
        if source.startswith(label + " · "):
            shift = LEVEL - before
            if "matrix" in node:
                node["matrix"][13] += shift
            else:
                output = node.setdefault("translation", [0, 0, 0])
                output[1] += shift
            return True
    return True


def patch_asset(assets, output, relative, accept, scratch, alter, collision, campus):
    doc, payload = flag.glb.read_glb((assets / relative).read_bytes())
    if any(flag.root_name(node) == LABEL for node in doc["nodes"]):
        raise ValueError("Frontage already relocated")
    scene = flag.import_subset(doc, payload, scratch / "input.glb", accept)
    if not scene.objects:
        raise ValueError(f"No meshes for {relative}")
    alter(scene)
    addon = scratch / (relative.stem + "-frontage.glb")
    flag.exporter.export_scene(scene, addon, collider=collision)
    roots = doc["scenes"][doc["scene"]]["nodes"]
    doc["scenes"][doc["scene"]]["nodes"] = [i for i in roots if not accept(flag.root_name(doc["nodes"][i]))
                                         and (campus or dorm_shift(doc["nodes"][i]))]
    flag.clip.prune_inactive_nodes(doc)
    materials = doc.setdefault("materials", [])
    known = {item["name"] for item in materials}
    extra, _ = flag.glb.read_glb(addon.read_bytes())
    materials.extend(item for item in extra.get("materials", []) if item["name"] not in known)
    packed = flag.graft(flag.glb, flag.glb.write_glb(doc, payload), addon.read_bytes())
    dest = output / relative
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("xb") as stream:
        stream.write(packed)
    return packed


def road_surface_checks(asphalt):
    points = []
    for y in range(509, 627, 2):
        section = asphalt.intersection(LineString([(-253, y), (-226, y)]))
        spans = [part for part in get_parts(section) if part.geom_type == "LineString" and part.length > 2.2]
        if spans:
            span = max(spans, key=lambda line: line.length)
            center = span.interpolate(.5, normalized=True)
            points.append([round(center.x, 4), LEVEL, -y])
    if len(points) < 50:
        raise ValueError("The dorm-side road is missing cross sections")
    return points


def update_landmarks(data, asphalt):
    data["local_revision"]["flag_dorm_frontage_v26"] = {
        "basis": "校友补充：升旗台体育区、相邻校道及对面宿舍前排同一场坪；背后教工宿舍排在更高的山坡",
        "grade_m": LEVEL,
        "frontage_xz": flag.outline(FRONTAGE),
        "adjusted_dorm_footprints": [way for _, way in ROWS.values()],
        "estimated_dorm_floor_offsets_m": {str(way): round(LEVEL - before, 3) for before, way in ROWS.values()},
        "higher_dorm_footprints": [630760513, 630760514, 630760516],
        "road_surface_checks_xyz": road_surface_checks(asphalt),
        "walks": [
            {"name": "低位校道横接南段宿舍与球场", "tolerance": .12,
             "points_xyz_m": [[-235.5, LEVEL, -529], [-229, LEVEL, -529], [-217.4, LEVEL, -529]]},
            {"name": "低位校道横接中段宿舍与足球场", "tolerance": .12,
             "points_xyz_m": [[-236.0, LEVEL, -575.1], [-233, LEVEL, -575.1], [-216.5, LEVEL, -575.1]]},
            {"name": "低位校道横接北段宿舍", "tolerance": .12,
             "points_xyz_m": [[-240.3, LEVEL, -610.5], [-238.8, LEVEL, -610.5], [-223, LEVEL, -610.5]]},
        ],
    }
    landmark = {
        "id": "dorm_building_19", "name": "19 栋 · 升旗台校道旁宿舍", "category": "residential",
        "zone": "zone_02_campus_modern", "zone_asset": "assets/zones/academies_v50.glb",
        "position": [-244.4, LEVEL + 2.1, -531.7], "walk_pos": [-235.5, LEVEL, -529],
        "camera_pos": [-214, LEVEL + 22, -516.2], "camera_target": [-244.4, LEVEL + 4, -531.7],
        "description": "卫星楼号与第 31 版轮廓交叉定位。低排宿舍门前校道与升旗台体育区同层。",
        "survey": {"footprints": [630760456], "match": "校友卫星楼号与第31版轮廓"},
    }
    data["landmarks"].append(landmark)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    args.output.mkdir(parents=True, exist_ok=True)
    data = json.loads((args.source / "landmarks.json").read_text(encoding="utf-8"))
    footprint = data["local_revision"]["flag_sports_terrace_v26"]["footprint_xz"]
    stadium = Polygon([(x, -z) for x, z in footprint])
    with TemporaryDirectory(dir=args.output) as temp:
        scratch = Path(temp)
        asphalt = flag.road_reference(args.source, scratch)
        for relative, campus, collision in ((flag.VISUAL, False, False), (flag.COLLIDER, False, True),
                                            (flag.ROAD, True, False), (campus_collider, True, True)):
            if campus:
                accept = lambda name: is_main_road(name) or is_road_support(name)
                alter = amend_asphalt
            else:
                accept = is_releveled_terrain
                alter = lambda scene: add_terrain(scene, stadium, asphalt, collision)
            packed = patch_asset(args.source, args.output, relative, accept, scratch, alter, collision, campus)
            flag.clip.update_stats(data["export_stats"], relative.name, packed, flag.glb.read_glb(packed)[0])
    update_landmarks(data, asphalt)
    flag.clip.write_json(args.output / "landmarks.json", data)


if __name__ == "__main__":
    main()
