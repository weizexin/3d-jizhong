"""Add the photographed central planters to the measured straight north stairs."""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil, cos, pi, sin
from pathlib import Path
from random import Random
from struct import pack
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


VISUAL = Path("zones/academies_v50.glb")
COLLIDER = Path("colliders/academies_v50_collider.glb")
PLANTER = "62 广场下行楼梯 · 中央花坛"
TOP_WIDTH = 8.4
FOOT_WIDTH = 6.7
WALL_TOP = .63
PALETTE = {
    "joints": ("花坛 · 勾缝", "#67685D"),
    "stone_0": ("花坛 · 毛石灰", "#93948A"),
    "stone_1": ("花坛 · 毛石浅灰", "#A6A59A"),
    "stone_2": ("花坛 · 毛石深灰", "#808377"),
    "stone_3": ("花坛 · 毛石灰褐", "#969184"),
    "coping": ("花坛 · 浅灰压顶石", "#B9B7AC"),
    "soil": ("花坛 · 苗床", "#454327"),
    "leaf_0": ("花坛 · 灌木深叶", "#354726"),
    "leaf_1": ("花坛 · 灌木暗绿", "#496036"),
    "leaf_2": ("花坛 · 灌木叶", "#5A723B"),
    "leaf_3": ("花坛 · 灌木亮叶", "#658246"),
    "tree_bark": ("花坛 · 小乔木树皮", "#5A4C43"),
    "tree_0": ("花坛 · 小乔木深叶", "#443934"),
    "tree_1": ("花坛 · 小乔木红褐叶", "#4C3C43"),
    "tree_2": ("花坛 · 小乔木叶", "#53433F"),
    "tree_3": ("花坛 · 小乔木亮叶", "#5A4949"),
}


def blend(a, b, ratio):
    return a + (b - a) * ratio


def mixed_line(a, b, ratio):
    return [[round(blend(v, w, ratio), 5) for v, w in zip(first, second)]
            for first, second in zip(a, b)]


class Flight:
    def __init__(self, left, center, right, following_left, following_center, following_right, width_a, width_b):
        self.a = left, center, right
        self.b = following_left, following_center, following_right
        self.width_a = width_a
        self.width_b = width_b
        self.run = following_center[0] - center[0]
        if self.run < 4:
            raise ValueError("The full-size flight no longer fits a central planter")

    def half_width(self, x):
        return blend(self.width_a, self.width_b, x / self.run) / 2

    def point(self, x, offset, height=0):
        t = x / self.run
        px, center_y, center_z = map(lambda a, b: blend(a, b, t), self.a[1], self.b[1])
        side = 0 if offset < 0 else 2
        py = -center_z + offset
        lane_z = -blend(self.a[side][2], self.b[side][2], t)
        lane_y = blend(self.a[side][1], self.b[side][1], t)
        return Vector((px, py, blend(center_y, lane_y, offset / (lane_z + center_z)) + height))

    def outline(self, inset):
        a, b = .24 + inset, self.run - .24 - inset
        chamfer = .4
        wa, wb = self.half_width(a) - inset, self.half_width(b) - inset
        return [(a, -wa + chamfer), (a + chamfer, -wa), (b - chamfer, -wb), (b, -wb + chamfer),
                (b, wb - chamfer), (b - chamfer, wb), (a + chamfer, wa), (a, wa - chamfer)]


def ring_faces(mesh, inner, outer, material):
    for i, start in enumerate(outer):
        j = (i + 1) % len(outer)
        mesh.face((start, outer[j], inner[j], inner[i]), material)


def stonework(mesh, upper, rng):
    for i, start in enumerate(upper):
        j = (i + 1) % len(upper)
        end = upper[j]
        tangent = end - start
        outward = Vector((tangent.y, -tangent.x, 0)).normalized() * .003
        span = tangent.to_2d().length
        count = ceil(span / .53)
        for course in range(2):
            # Recessed mortar and staggered, uneven courses suggest the fieldstone in the photo.
            breaks = [0, *[(step - .35 * course + rng.uniform(-.12, .12)) / count
                           for step in range(1, count)], 1]
            for a, b in zip(breaks, breaks[1:]):
                begin, finish = a + .009 / span, b - .009 / span
                if finish <= begin:
                    continue
                tall, short = (.306 + rng.uniform(-.013, .013), .072) if not course else (.494, .327)
                top_a, top_b = start.lerp(end, begin), start.lerp(end, finish)
                down = Vector((0, 0, WALL_TOP))
                mesh.face((top_a - down + outward + Vector((0, 0, short)),
                           top_b - down + outward + Vector((0, 0, short)),
                           top_b - down + outward + Vector((0, 0, tall)),
                           top_a - down + outward + Vector((0, 0, tall))), f"stone_{rng.randrange(4)}")


def shrub(mesh, center, rng, *, size=1, palette="leaf"):
    radius = rng.uniform(.62, .92) * size
    height = rng.uniform(.52, .90) * size
    sides = 8
    layers = []
    for depth, scale in ((0, .58), (.32, 1), (.73, .72)):
        layers.append([
            center + Vector((cos(angle) * radius * scale, sin(angle) * radius * scale,
                             depth * height * rng.uniform(.84, 1.12)))
            for angle in [i * 2 * pi / sides for i in range(sides)]
        ])
    for layer, (below, above) in enumerate(zip(layers, layers[1:])):
        for i in range(sides):
            j = (i + 1) % sides
            mesh.face((below[i], below[j], above[j]), f"{palette}_{rng.randrange(layer, 3)}")
            mesh.face((below[i], above[j], above[i]), f"{palette}_{rng.randrange(layer, 3)}")
    summit = center + Vector((.08, -.07, height))
    for i in range(sides):
        mesh.face((layers[-1][i], layers[-1][(i + 1) % sides], summit), f"{palette}_{rng.randrange(1, 4)}")


def add_bed(mesh, foliage, flight, rng):
    outline = flight.outline(0)
    points = [flight.point(x, side) for x, side in outline]
    bottom = [p.z - .26 for p in points]
    top = [p.z + (WALL_TOP if foliage is None else .52) for p in points]
    mesh.prism([point.to_2d() for point in points], bottom, top, "joints" if foliage is not None else "soil")
    if foliage is None:
        return
    upper = [flight.point(x, side, WALL_TOP) for x, side in outline]
    inner = [flight.point(x, side, WALL_TOP) for x, side in flight.outline(.23)]
    stonework(mesh, upper, rng)
    ring_faces(mesh, inner, upper, "coping")
    for i, point in enumerate(upper):
        j = (i + 1) % len(upper)
        lift = Vector((0, 0, .111))
        mesh.face((point - lift, upper[j] - lift, upper[j], point), "coping")
    # The bed top sits just below the coping.
    mesh.face([p - Vector((0, 0, .035)) for p in inner], "soil")
    for row in range(5):
        x = 1.0 + row * (flight.run - 2) / 4
        clear_half = flight.half_width(x) - 1.19
        columns = ceil(clear_half * 2 / .97) - row % 2
        for column in range(columns + 1):
            side = blend(-clear_half, clear_half, column / columns) + rng.uniform(-.22, .22)
            shrub(foliage, flight.point(x + rng.uniform(-.24, .24), side, .61), rng)


def add_tree(mesh, flight, geometry, rng):
    root = flight.point(flight.run * .57, .16, .53)
    fork = root + Vector((.04, -.02, 1.74))
    geometry.tube(mesh, root, fork, .095, "tree_bark", sides=7)
    for dx, dy, dz, size in ((.11, .05, 2.99, 1.42), (-.63, .20, 2.52, 1.21),
                            (.53, .51, 2.33, 1.38), (.33, -.63, 2.52, 1.25),
                            (-.55, -.59, 2.15, 1.1)):
        leaf_base = root + Vector((dx, dy, dz))
        geometry.tube(mesh, fork, leaf_base, .04, "tree_bark", sides=6)
        shrub(mesh, leaf_base, rng, size=size, palette="tree")


def palette_for_blender(linear):
    result = {}
    for key, (name, color) in PALETTE.items():
        rgb = tuple(linear(int(color[i:i + 2], 16) / 255) for i in (1, 3, 5))
        material = bpy.data.materials.new("北区宽梯 · " + name)
        material.diffuse_color = (*rgb, 1.)
        material.use_nodes = True
        shader = material.node_tree.nodes["Principled BSDF"]
        shader.inputs["Base Color"].default_value = (*rgb, 1.)
        shader.inputs["Roughness"].default_value = .96
        result[key] = material
    return result


def complete_layout(metadata):
    stairs = metadata["road_rework_stage"]["north_terrace_and_stairs"]["stairs"]
    if "center_planters" in stairs:
        raise ValueError("The input north stairs already contain a planter layout")
    original = stairs["wide_access_routes"]
    center = original[2]
    if (len(original) != 5 or not all(len(line) == 16 for line in original)
            or stairs["flight_count"] != 8 or stairs["intermediate_landings"] != 7):
        raise ValueError("Expected the eight existing north-stair flights and routes")
    if center != stairs["route"]:
        raise ValueError("The original route no longer follows the center of the north stairs")
    lower_width = stairs["width_profile_m"][-1]
    total = center[-1][0] - center[0][0]
    flights = []
    for index in range(0, len(center), 2):
        positions = [line[index] for line in (original[0], center, original[-1])]
        following = [line[index + 1] for line in (original[0], center, original[-1])]
        spread = [blend(TOP_WIDTH, FOOT_WIDTH, (p[0] - center[0][0]) / total)
                  for p in (center[index], center[index + 1])]
        flights.append(Flight(*positions, *following, *spread))
    stairs["wide_access_routes"] = [
        original[0],
        original[1],
        mixed_line(original[1], center, .32),
        mixed_line(center, original[3], .68),
        original[-1],
    ]
    stairs["route"] = stairs["wide_access_routes"][2]
    stairs["layout"] = "双列宽直梯、分跑花坛与横通平台"
    stairs["clear_width_m"] = round(lower_width - .45 - FOOT_WIDTH, 3)
    stairs["center_planters"] = {
        "count": len(flights), "top_width_m": TOP_WIDTH, "foot_width_m": FOOT_WIDTH,
        "side_min_clear_width_m": round((lower_width - .45 - FOOT_WIDTH) / 2, 3),
        "platform_clear_depth_m": stairs["landing_depth_m"],
    }
    marker = next(entry for entry in metadata["landmarks"] if entry["id"] == "terrace_stairs")
    # Keep the existing upper-landing start, with room for the player's capsule at the curb.
    x, y, z = marker["walk_pos"]
    x = round(x - .55, 5)
    marker["walk_pos"] = [x, y, z]
    marker["blender_walk_pos"] = [x, -z, y]
    marker["stair_route"] = stairs
    marker["description"] = "从第三饭堂和男生三区上层广场沿中央花坛两侧的宽直梯，经各段休息平台下到理科楼侧校道。"
    return flights


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scripts", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.source.resolve() == args.output.resolve():
        raise ValueError("Use a separate output directory")
    args.output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(args.scripts))
    helpers = import_module("rotate-heritage-halls")
    garden = import_module("v50-garden")
    exporter = import_module("relocate-qingling-square").export_scene
    graft = import_module("connect-heritage-gate").graft
    meta = json.loads((args.source / "landmarks.json").read_text())
    flights = complete_layout(meta)

    with TemporaryDirectory(dir=args.output) as temporary:
        for physical, relative in ((False, VISUAL), (True, COLLIDER)):
            scene = bpy.data.scenes.new(PLANTER)
            material = None if physical else palette_for_blender(garden.linear)
            mesh = garden.Mesh()
            foliage = None if physical else garden.Mesh()
            rng = Random(2116)
            for flight in flights:
                add_bed(mesh, foliage, flight, rng)
            mesh.object(scene, PLANTER + ("碰撞" if physical else ""), material)
            if foliage is not None:
                add_tree(foliage, flights[5], garden, rng)
                foliage.object(scene, PLANTER + " · 层叠灌木", material)
            for obj in scene.objects:
                obj["layout_source"] = "用户实拍与已确认直梯八跑边界"
            supplement = exporter(scene, Path(temporary) / "beds.glb", physical)
            raw = (args.source / relative).read_bytes()
            base, binary = helpers.read_glb(raw)
            addon, _ = helpers.read_glb(supplement)
            if not physical:
                known = {item["name"] for item in base["materials"]}
                if known.intersection(item["name"] for item in addon["materials"]):
                    raise ValueError("The current model already uses this dedicated palette")
                base["materials"].extend(addon["materials"])
                raw = helpers.write_glb(base, binary)
            target = args.output / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(graft(helpers, raw, supplement))
    (args.output / "landmarks.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    print("宽梯中央花坛", meta["road_rework_stage"]["north_terrace_and_stairs"]["stairs"]["center_planters"])


if __name__ == "__main__":
    main()
