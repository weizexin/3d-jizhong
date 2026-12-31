"""按已确认的 62 号宽梯端点和最新尺寸重建两侧梯跑。"""

from argparse import ArgumentParser
from copy import deepcopy
from importlib import import_module
import json
from math import ceil, hypot
from pathlib import Path
from random import Random
import re
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from shapely.geometry import Polygon, box


VISIBLE = Path("zones/academies_v50.glb")
PHYSICAL = Path("colliders/academies_v50_collider.glb")
BASE_COLLISION = Path("colliders/campus_collider.glb")
PAVING = "62 广场下行楼梯 · 五平台石阶"
SUPPORT = "地形连续修补 · 广场宽梯收窄后坡面"
WALLS = "62 广场下行楼梯 · 两侧毛石低墙"
UPPER_APPROACH = "62 广场下行楼梯 · 上层广场接道"
LOWER_APPROACH = "62 广场下行楼梯 · 理科楼侧接道"
PLANTER = "62 广场下行楼梯 · 中央花坛"
OLD_STAIRS = {
    "62 广场下行楼梯 · 石阶和护栏",
    "62 广场下行楼梯 · 步行碰撞",
    PLANTER, PLANTER + "碰撞", PLANTER + " · 层叠灌木",
}
TERRAIN = (
    "校园轮廓 · 近似边界", "校舍基面与广场", "14–61 第三饭堂及男生三区 · 山坡",
    "16–14 文科楼至第三饭堂 · 渐进山坡", "西南校区 · 红线等高坡地",
    "西北校区 · 山坡道路和场地碰撞", "西北校区 · 按图地形和心境湖岸",
    "男三上层广场与宿舍 · 等高线台地", "62 广场下行楼梯 · 直梯及原折返坡面收口",
    "62 广场下行楼梯 · 扩宽台阶与坡脚基底",
)
LAYOUT_SOURCE = "沿已确认的端点和上层平台，按用户实拍与 4–5 个约 4–5 米宽的平台重排"
FLIGHTS, STEPS = 6, 23
LANDING_DEPTH = 4.5
SIDE_CLEAR = 4.5
BED_WIDTH = 2.6
WALL_WIDTH = .22
BOTTOM_CENTER_Z = -356.65
SAMPLE_MARGIN = .055


def mix(a, b, t):
    return a + (b - a) * t


def smooth(t):
    t = min(1., max(0., t))
    return t * t * (3. - 2. * t)


def polyline(record):
    return [round(float(p), 5) for p in record]


def mesh_name(node):
    return node.get("extras", {}).get("source_object", node.get("name", ""))


def node_label(obj):
    return obj.get("source_object", obj.name)


def stamp(obj, physical):
    obj["source_object"] = obj.name
    obj["source_collection"] = "13  北区 · 教学与生活区"
    obj["layout_source"] = LAYOUT_SOURCE
    if physical:
        obj["collider_kind"] = "terrain" if obj.name == SUPPORT else "static"


class Stair:
    def __init__(self, old, roof, approach):
        self.old = old
        self.x0, _, self.z0 = old["start"]
        self.x1 = old["end"][0]
        self.z1 = BOTTOM_CENTER_Z
        self.run_x = self.x1 - self.x0
        self.run = hypot(self.run_x, self.z1 - self.z0)
        self.a = self.run_x / self.run
        self.y0 = approach(self.x0 - FIRST_TIE, -self.z0)
        self.y1 = approach(self.x1 + FIRST_TIE, -self.z1)
        if self.y0 is None or self.y1 is None:
            raise ValueError("两端校道接面超出已有数据。")
        if not 8.0 <= self.y0 - roof <= 8.7 or not 1.3 <= self.y1 <= 3:
            raise ValueError((self.y0, self.y1, roof))
        self.rise = self.y0 - self.y1
        self.bed = BED_WIDTH / self.a
        self.lane = SIDE_CLEAR / self.a
        self.wall = WALL_WIDTH / self.a
        self.half_width = self.bed / 2 + self.lane + self.wall
        self.flight = (self.run - (FLIGHTS - 1) * LANDING_DEPTH) / FLIGHTS
        self.tread = self.flight / STEPS
        self.riser = self.rise / (FLIGHTS * STEPS)
        assert .29 < self.tread < .36 and .154 < self.riser < .182, (self.run, self.tread, self.riser)
        self.parts = []
        station = 0.
        for index in range(FLIGHTS):
            top, bottom = mix(self.y0, self.y1, index / FLIGHTS), mix(self.y0, self.y1, (index + 1) / FLIGHTS)
            self.parts.append((station, station + self.flight, top, bottom, False))
            station += self.flight
            if index + 1 < FLIGHTS:
                self.parts.append((station, station + LANDING_DEPTH, bottom, bottom, True))
                station += LANDING_DEPTH
        assert abs(station - self.run) < .0001

    def xyz(self, at, offset=0., height=None):
        t = at / self.run
        return (mix(self.x0, self.x1, t), self.grade(at) if height is None else height, mix(self.z0, self.z1, t) + offset)

    def point(self, at, offset=0., height=None):
        x, level, z = self.xyz(at, offset, height)
        return Vector((x, -z, level))

    def grade(self, at):
        if at <= 0:
            return self.y0
        for first, last, high, low, _ in self.parts:
            if at <= last:
                return mix(high, low, (at - first) / (last - first))
        return self.y1

    def cross_offsets(self):
        return [-self.bed / 2 - .78 * self.lane, -self.bed / 2 - .30 * self.lane,
                self.bed / 2 + .30 * self.lane, self.bed / 2 + .78 * self.lane]

    def route(self, offset):
        return [polyline(self.xyz(point, offset, grade)) for point, grade in (
            (0., self.y0), *((last, low) for _, last, _, low, _ in self.parts),
        )]


FIRST_TIE = .08


def source_geometry(source, old_polygon):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    terrain_layers = []
    approach_layers = []
    area = old_polygon.buffer(22.)
    for path in (BASE_COLLISION, PHYSICAL):
        previous = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(source / path))
        bpy.context.view_layer.update()
        for obj in set(bpy.data.objects) - previous:
            if obj.type != "MESH":
                continue
            tag = node_label(obj)
            is_terrain = tag.startswith(TERRAIN)
            is_approach = is_approach_label(tag)
            if not (is_terrain or is_approach):
                continue
            corners = [obj.matrix_world @ Vector(coordinate) for coordinate in obj.bound_box]
            xs, ys = zip(*[(p.x, p.y) for p in corners])
            bounds = box(min(xs), min(ys), max(xs), max(ys))
            if not bounds.intersects(area):
                continue
            data = [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]
            tree = BVHTree.FromPolygons(data, [tuple(face.vertices) for face in obj.data.polygons])
            if is_terrain:
                terrain_layers.append((bounds.bounds, tree))
            if is_approach:
                approach_layers.append((bounds.bounds, tree))

    def heights(layers):
        def sample(x, y):
            ray = Vector((x, y, 65.))
            hits = [hit.z for (x0, y0, x1, y1), tree in layers if x0 <= x <= x1 and y0 <= y <= y1
                    if (hit := tree.ray_cast(ray, Vector((0., 0., -1.)), 100.)[0]) is not None]
            return max(hits, default=None)
        return sample

    return heights(terrain_layers), heights(approach_layers)


def is_approach_label(tag):
    return tag.startswith((UPPER_APPROACH, LOWER_APPROACH, "复核路网 · 沥青路面",
                           "男三区 · 上层广场直路", "12–16 高三文理教学区 · 场坪和步道",
                           "O6 · 坡脚林荫步道", "O6 · 高三下层平台", "O6 · 下层步道"))


def export(scene, path, physical, selected=False):
    bpy.context.window.scene = scene
    bpy.ops.export_scene.gltf(filepath=str(path), export_format="GLB", use_selection=selected, use_active_scene=True,
                            export_extras=True, export_animations=False,
                            export_materials="NONE" if physical else "EXPORT",
                            export_draco_mesh_compression_enable=True, export_draco_position_quantization=18)
    return path.read_bytes()


def graft_with_materials(reader, graft, base, addon):
    original, payload = reader.read_glb(base)
    extra, extra_binary = reader.read_glb(addon)
    existing = {part["name"] for part in original.get("materials", [])}
    for material in extra.get("materials", []):
        label = material["name"]
        plain = re.sub(r"\.\d{3}$", "", label)
        if plain in existing:
            material["name"] = plain
        elif label not in existing:
            original.setdefault("materials", []).append(material.copy())
            existing.add(label)
    return graft(reader, reader.write_glb(original, payload), reader.write_glb(extra, extra_binary))


def trim_source(source, physical, cut, temporary, reader, clip, graft, codec):
    glb, binary = reader.read_glb(source.read_bytes())
    clip.prune_inactive_nodes(glb)
    nodes = clip.scene_nodes(glb)
    filtered = temporary / ("before-collider.glb" if physical else "before-visible.glb")
    inspection = deepcopy(glb)
    for index, _ in nodes.values():
        node = inspection["nodes"][index]
        tag = mesh_name(node)
        if "mesh" in node and tag not in OLD_STAIRS and not tag.startswith(TERRAIN):
            node.pop("mesh")
    selection, compact = codec.compact(inspection, binary[8:])
    filtered.write_bytes(codec.write_glb(selection, compact))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(filtered))
    bpy.context.view_layer.update()
    scene = bpy.context.scene
    replaced, removed = [], []
    outside = box(-2000, -2000, 2000, 2200).difference(cut)
    for obj in tuple(scene.objects):
        if obj.type != "MESH":
            continue
        tag = node_label(obj)
        if tag not in OLD_STAIRS and (not tag.startswith(TERRAIN) or clip.in_bounds(obj, outside)):
            continue
        clip.drop_node(glb, nodes[obj.name])
        if tag in OLD_STAIRS:
            removed.append(tag)
            continue
        data = clip.trim_surface(obj, outside)
        if data.polygons:
            rec = bpy.data.objects.new(f"62 北区坡肩保留面 {len(replaced) + 1}", data)
            rec["source_object"] = tag
            for key in ("source_collection", "layout_source"):
                if key in obj:
                    rec[key] = obj[key]
            scene.collection.objects.link(rec)
            replaced.append(rec)

    active = clip.scene_nodes(glb)
    assert not any(mesh_name(glb["nodes"][i]) in OLD_STAIRS for i, _ in active.values())
    assert len(removed) == (2 if physical else 3), removed
    clip.prune_inactive_nodes(glb)
    glb, payload = codec.compact(glb, binary[8:])
    base = codec.write_glb(glb, payload)
    if replaced:
        for obj in scene.objects:
            obj.select_set(obj in replaced)
        new = export(scene, temporary / ("edge-p.glb" if physical else "edge-v.glb"), physical, selected=True)
        base = graft_with_materials(reader, graft, base, new)
    print("旧梯和花坛去除，裁旧坡面", physical, removed, [node_label(obj) for obj in replaced], flush=True)
    return base


def build_banks(stair, space, baseline, mesh):
    old_edges = sorted({(round(x, 4), round(y, 4)) for x, y in space.exterior.coords})
    south0, north0 = sorted(y for x, y in old_edges if abs(x - stair.x0) < .001)[:2]
    south1, north1 = sorted(y for x, y in old_edges if abs(x - stair.x1) < .001)[:2]

    def grade(x, y):
        ratio = (x - stair.x0) / stair.run_x
        station = ratio * stair.run
        center = -stair.xyz(station)[2]
        half = stair.half_width
        side = -1 if y < center else 1
        edge = mix(south0, south1, ratio) if side < 0 else mix(north0, north1, ratio)
        natural = baseline(x, edge)
        if natural is None:
            natural = baseline(x, edge + side * SAMPLE_MARGIN)
        core = stair.grade(station) - .36
        if natural is None:
            natural = core
        lateral = (abs(y - center) - half) / max(.10, abs(edge - center) - half)
        along_edge = min(x - stair.x0, stair.x1 - x)
        mix_ratio = smooth(lateral)
        surface = mix(core, natural, mix_ratio)
        if lateral > .002 and along_edge < 1.60:
            previous = baseline(x, y)
            if previous is not None:
                surface = mix(previous, surface, smooth(along_edge / 1.60))
        return surface - .003

    # Include precise step edges in the grid, with regular subdivisions for shoulders.
    nx = ceil(stair.run_x / .70)
    station_values = sorted({*[step / nx for step in range(nx + 1)],
                              *[position / stair.run for row in stair.parts for position in row[:2]]})
    # Make a uniform alternating grid containing both true stair edges.
    areas = []
    for fraction in station_values:
        x = mix(stair.x0, stair.x1, fraction)
        center = -stair.xyz(fraction * stair.run)[2]
        edges = [mix(south0, south1, fraction), center - stair.half_width,
                 center + stair.half_width, mix(north0, north1, fraction)]
        rows = [mix(edges[index], edges[index + 1], sample / count)
                for index, count in enumerate((12, 8, 12)) for sample in range(count)]
        ys = [*rows, edges[-1]]
        areas.append([(x, y, grade(x, y)) for y in ys])
    for row, next_row in zip(areas, areas[1:]):
        for i, (a, b) in enumerate(zip(row, next_row)):
            if i + 1 == len(row):
                break
            c, d = next_row[i + 1], row[i + 1]
            for tri in ((a, b, c), (a, c, d)):
                mesh.face(tri, "grass")


def build_stairs(stair, garden, planter, scene, physical, base_palette):
    stone = garden.Mesh()
    walls = garden.Mesh()
    beds = garden.Mesh()
    foliage = None if physical else garden.Mesh()
    rng = Random(2116)

    def slab(mesh, x0, x1, across0, across1, h0, h1, material, thickness):
        quad = [stair.point(x0, across1, h0), stair.point(x1, across1, h1),
                stair.point(x1, across0, h1), stair.point(x0, across0, h0)]
        heights = [point.z for point in quad]
        mesh.prism([point.to_2d() for point in quad], [y - thickness for y in heights], heights, material)

    def nosing(first, last, low, high):
        for sec in range(STEPS):
            a, b = sec / STEPS, (sec + 1) / STEPS
            level = mix(low, high, b)
            slab(stone, mix(first, last, a), mix(first, last, b),
                 -stair.half_width, stair.half_width, level, level, "stairs", .44)

    def add_narrow_bed(flight):
        outline = flight.outline(0)
        points = [flight.point(x, side) for x, side in outline]
        cap = planter.WALL_TOP
        beds.prism([point.to_2d() for point in points], [p.z - .20 for p in points],
                   [p.z + (cap if physical else .51) for p in points], "soil" if physical else "joints")
        if physical:
            return
        shell = [flight.point(x, side, cap) for x, side in outline]
        recess = [flight.point(x, side, cap) for x, side in flight.outline(.17)]
        planter.stonework(beds, shell, rng)
        planter.ring_faces(beds, recess, shell, "coping")
        for index, point in enumerate(shell):
            next_point = shell[(index + 1) % len(shell)]
            lift = Vector((0., 0., .105))
            beds.face((point - lift, next_point - lift, next_point, point), "coping")
        beds.face([point - Vector((0., 0., .04)) for point in recess], "soil")
        for j in range(6):
            for side in (-.54, .54):
                x = mix(.81, flight.run - .81, j / 5)
                center = flight.point(x + rng.uniform(-.13, .13), side + rng.uniform(-.11, .11), .58)
                planter.shrub(foliage, center, rng, size=rng.uniform(.58, .75))

    for number, (first, last, top, bottom, flat) in enumerate(stair.parts):
        if flat or physical:
            slab(stone, first, last, -stair.half_width, stair.half_width, top, bottom, "stairs", .44)
        else:
            nosing(first, last, top, bottom)
        for sign in (-1., 1.):
            lo, hi = sorted((sign * (stair.half_width - stair.wall), sign * stair.half_width))
            top_edge = .35
            slab(walls, first, last, lo, hi, top + top_edge, bottom + top_edge, "court", .63)
            if not physical:
                slab(walls, first, last, lo - .022, hi + .022, top + top_edge + .055, bottom + top_edge + .055,
                     "walk", .055)
        if flat:
            continue
        a = [stair.xyz(first, width) for width in (-stair.half_width, 0, stair.half_width)]
        b = [stair.xyz(last, width) for width in (-stair.half_width, 0, stair.half_width)]
        flight = planter.Flight(*a, *b, stair.bed, stair.bed)
        add_narrow_bed(flight)
        if number == 4 and foliage is not None:
            planter.add_tree(foliage, flight, garden, rng)

    exposed = [
        (stone, PAVING + ("碰撞" if physical else ""), base_palette),
        (walls, WALLS + ("碰撞" if physical else ""), base_palette),
    ]
    flower_palette = None if physical else planter.palette_for_blender(garden.linear)
    exposed.append((beds, "62 广场下行楼梯 · 六段中央花坛" + ("碰撞" if physical else ""), flower_palette))
    if foliage is not None:
        exposed.append((foliage, "62 广场下行楼梯 · 六段中央花坛灌木", flower_palette))
    for mesh, label, palette in exposed:
        stamp(mesh.object(scene, label, None if physical else palette), physical)


def metadata(meta, stair, roofs, approach):
    north = meta["road_rework_stage"]["north_terrace_and_stairs"]
    old = north["stairs"]
    access = [stair.route(offset) for offset in stair.cross_offsets()]
    down = access[2]
    upper = [down[0], [-385.4, stair.y0, down[0][2]], [-387.8, stair.y0, stair.z0],
             [-391.1, stair.y0, stair.z0], [-394.5, 25.2, stair.z0], [-398., 25.2, stair.z0]]
    plaza = next(item["walk_pos"] for item in meta["landmarks"] if item["id"] == "upper_plaza")
    upper.append(plaza)
    below = [down[-1]]
    for x, z in [(-318.00, down[-1][2]), (-315.20, -351.035), (-313.50, -350.99), (-312.60, -350.97)]:
        height = approach(x, -z)
        if height is None:
            raise ValueError(("Missing lower old road at", x, z))
        below.append([x, round(height, 5), z])
    lower_marker = next(item["walk_pos"] for item in meta["landmarks"] if item["id"] == "terrace_stairs_lower_entry")
    below.append(lower_marker)
    approaches = [polyline(xyz) for xyz in upper], [polyline(xyz) for xyz in below]
    corners = [stair.xyz(at, offset) for at, offset in ((0, stair.half_width), (stair.run, stair.half_width),
              (stair.run, -stair.half_width), (0, -stair.half_width), (0, stair.half_width))]
    platforms = []
    for first, last, top, _, flat in stair.parts:
        if not flat:
            continue
        midpoint = (first + last) / 2
        cross = [polyline(stair.xyz(midpoint, u, top)) for u in stair.cross_offsets()]
        platforms.append({"number": len(platforms) + 1, "depth_m": LANDING_DEPTH,
                          "start_xyz": polyline(stair.xyz(first)), "end_xyz": polyline(stair.xyz(last)),
                          "cross_route": cross})
    new = old | {
        "start": polyline(stair.xyz(0.)), "end": polyline(stair.xyz(stair.run)),
        "position": polyline(stair.xyz(stair.run / 2)), "rise_m": round(stair.rise, 3),
        "run_m": round(stair.run, 3), "risers": FLIGHTS * STEPS, "flight_count": FLIGHTS,
        "tread_depth_m": round(stair.tread, 4), "riser_m": round(stair.riser, 5),
        "intermediate_landings": FLIGHTS - 1, "landing_depth_m": LANDING_DEPTH, "side_clear_width_m": SIDE_CLEAR,
        "width_m": round(2 * stair.half_width * stair.a, 3), "clear_width_m": 2 * SIDE_CLEAR,
        "start_landing_y_m": round(stair.y0, 5), "end_landing_y_m": round(stair.y1, 5),
        "source": LAYOUT_SOURCE, "layout": "双侧直梯，各侧约 4.5 米，六跑五平台，中央分跑花坛",
        "route": down, "wide_access_routes": access, "landings": platforms,
        "footprint_xz": [[round(x, 5), round(z, 5)] for x, _, z in corners],
        "width_profile_m": [round(2 * stair.half_width * stair.a, 3)] * 2,
        "upper_approach_xz": [[x, z] for x, _, z in approaches[0]],
        "lower_approach_xz": [[x, z] for x, _, z in approaches[1]],
        "walk_connections": {"upper": approaches[0], "lower": approaches[1],
                             "full_route": [*reversed(approaches[1]), *reversed(down[:-1]), *approaches[0][1:]]},
        "center_planters": {"count": FLIGHTS, "top_width_m": BED_WIDTH, "foot_width_m": BED_WIDTH,
                            "side_min_clear_width_m": SIDE_CLEAR, "platform_clear_depth_m": LANDING_DEPTH},
    }
    north["stairs"] = new
    for entry_walk in meta["local_revision"].get("entry_walks_v23", []):
        if entry_walk["name"] == "理科楼侧宽梯下端":
            entry_walk["points_xyz_m"] = [*reversed(approaches[1]), down[-2]]
    north["five_landing_stair_revision"] = {
        "reference": LAYOUT_SOURCE, "top_above_science_ridge_m": round(stair.y0 - roofs, 3),
        "replaced_old_stairs_and_planting": True,
    }
    marker = next(item for item in meta["landmarks"] if item["id"] == "terrace_stairs")
    marker["position"] = new["position"]
    marker["blender_position"] = [new["position"][0], -new["position"][2], new["position"][1]]
    marker["camera_target"] = new["position"]
    marker["blender_camera_target"] = marker["blender_position"]
    marker["walk_pos"] = approaches[0][1]
    marker["blender_walk_pos"] = [marker["walk_pos"][0], -marker["walk_pos"][2], marker["walk_pos"][1]]
    marker["stair_route"] = new
    marker["description"] = "从第三饭堂和男三上层广场沿中央花坛两侧宽梯，经五处休息平台下到理科楼侧校道。"
    return new


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scripts", required=True, type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    args.output.mkdir()
    sys.path.insert(0, str(args.scripts.resolve()))
    codec, clip, garden, planter = (import_module(name) for name in
                                   ("compact-campus-glb", "clip-campus-boundary", "v50-garden", "add-north-stair-planters"))
    reader = import_module("rotate-heritage-halls")
    graft = import_module("connect-heritage-gate").graft
    palette = import_module("v50-senior-terrain").terrain_materials
    original = json.loads((args.source / "landmarks.json").read_text())
    old = original["road_rework_stage"]["north_terrace_and_stairs"]["stairs"]
    assert old["intermediate_landings"] == 7
    footprint = Polygon([(x, -z) for x, z in old["footprint_xz"]])
    baseline, approach = source_geometry(args.source, footprint)
    roof = original["local_revision"]["north_grade_calibration"]["science_roof_ridge_y_m"]
    stair = Stair(old, roof, approach)
    new = metadata(original, stair, roof, approach)
    (args.output / "宽梯六跑五平台.json").write_text(json.dumps(new, ensure_ascii=False, indent=2) + "\n")
    print({"top": stair.y0, "bottom": stair.y1, "run": stair.run, "tread": stair.tread, "rise": stair.riser}, flush=True)

    with TemporaryDirectory(dir=args.output) as temp:
        scratch = Path(temp)
        for relative in (PHYSICAL, VISIBLE):
            physical = relative == PHYSICAL
            base = trim_source(args.source / relative, physical, footprint, scratch, reader, clip, graft, codec)
            bpy.ops.wm.read_factory_settings(use_empty=True)
            scene = bpy.context.scene
            materials = None if physical else palette()
            ground = garden.Mesh()
            build_banks(stair, footprint, baseline, ground)
            stamp(ground.object(scene, SUPPORT, materials), physical)
            build_stairs(stair, garden, planter, scene, physical, materials)
            addition = export(scene, scratch / ("new-p.glb" if physical else "new-v.glb"), physical)
            combined = graft_with_materials(reader, graft, base, addition)
            doc, binary = reader.read_glb(combined)
            doc, binary = codec.compact(doc, binary[8:])
            result = codec.write_glb(doc, binary)
            path = args.output / relative
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(result)
            clip.update_stats(original["export_stats"], path.name, result, doc)
    (args.output / "landmarks.json").write_text(json.dumps(original, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
