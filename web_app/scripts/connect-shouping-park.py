"""Join the side of Yixian Hall to the existing Shouping Hill stair axis."""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil, hypot
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


VISUAL = Path("zones/zone_02_campus_modern.glb")
COLLISION = Path("colliders/campus_collider.glb")
CENTER_X = 3.24
PAVING_Y = 8.84
PATH_WIDTH = 2.7
ENTRY = [CENTER_X, PAVING_Y, -104.4]
APPROACH = [(-9.25, -87.6), (-9.25, -91.5), (-8.95, -94.9),
            (-7.45, -97.0), (-4.15, -98.75), (0.8, -100.6),
            (2.9, -102.45), (CENTER_X, -104.4)]
# Retain the original uphill axis, blending new stair treads into the nearby hill
# elevations recovered from the visible and collision surfaces.
PROFILE = [(104.4, 8.84), (108.2, 8.84), (119.6, 8.9), (120.8, 9.70), (122.0, 10.57),
           (124.0, 12.01), (128.0, 14.64), (132.0, 17.20), (136.0, 19.39),
           (138.0, 19.91), (142.0, 21.05), (145.65, 21.89)]
WIDTHS = (1.40, 2.10, 3.10, 4.30, 6.60, 9.0, 11.4)
SOURCE = "校友确认在中轴尽头逸仙堂旁。以现模型侧边台地和原登山石阶轴线估建入口与接步。"


def mix(start, end, fraction):
    return start + (end - start) * fraction


def soft(value):
    value = min(1.0, max(0.0, value))
    return value * value * (3.0 - 2.0 * value)


def lerp_profile(depth):
    for (first, first_y), (last, last_y) in zip(PROFILE, PROFILE[1:]):
        if depth <= last:
            return mix(first_y, last_y, min(1.0, max(0.0, (depth - first) / (last - first))))
    return PROFILE[-1][1]


def read_old_ground(samples, x, z):
    i = int(round((x - samples["x0"]) / samples["step"]))
    j = int(round((z - samples["z0"]) / samples["step"]))
    for name, y in samples["samples"][i][j][0]:
        tag = samples["names"][0][name]
        if any(part in tag for part in ("寿屏山 ·", "校园轮廓 · 近似边界")):
            return y
    raise ValueError(f"缺少原坡脚标高 {x}, {z}")


def make_materials():
    materials = {}
    for key, name, rgb in (
        ("stone", "寿屏公园 · 浅灰石面", (.46, .449, .406)),
        ("edge", "寿屏公园 · 石阶立面", (.365, .36, .323)),
        ("grass", "寿屏公园 · 接坡草地", (.186, .246, .125)),
    ):
        material = bpy.data.materials.new(name)
        material.diffuse_color = (*rgb, 1.0)
        material.roughness = .93
        material.use_nodes = True
        shader = material.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = (*rgb, 1.0)
        shader.inputs["Roughness"].default_value = .93
        materials[key] = material
    return materials


def make_approach(mesh):
    edges = []
    for i, (x, z) in enumerate(APPROACH):
        before, after = APPROACH[max(0, i - 1)], APPROACH[min(i + 1, len(APPROACH) - 1)]
        dx, dy = after[0] - before[0], before[1] - after[1]
        length = hypot(dx, dy)
        half = PATH_WIDTH / 2
        across = Vector((-dy / length * half, dx / length * half))
        center = Vector((x, -z))
        edges.append((center - across, center + across))
    for (left, right), (next_left, next_right) in zip(edges, edges[1:]):
        mesh.prism([left, right, next_right, next_left], PAVING_Y - .10, PAVING_Y, "stone")


def make_access(mesh, samples, grass):
    left, right = CENTER_X - PATH_WIDTH / 2, CENTER_X + PATH_WIDTH / 2

    def span(first, last, y0, y1):
        mesh.prism([Vector((left, first)), Vector((right, first)),
                    Vector((right, last)), Vector((left, last))],
                   [y0 - .38, y0 - .38, y1 - .38, y1 - .38],
                   [y0, y0, y1, y1], "stone")

    span(104.39, 119.6, PAVING_Y, 8.90)
    # Narrow vegetated shoulder ties this short passage to the old hill. No
    # surface changes beyond the landing and transition section.
    depths = [108.05 + (21.95 * k / 77) for k in range(78)]
    heights = []
    for depth in depths:
        side = []
        for offset in (*(-w for w in WIDTHS[::-1]), *WIDTHS):
            x = CENTER_X + offset
            old_y = read_old_ground(samples, x, -depth)
            cutoff = max(lerp_profile(depth) - .14, old_y - .045)
            weight = (1.0 - soft((abs(offset) - 1.4) / 10.0)) * (1.0 - soft((depth - 119.5) / 5.5))
            y = mix(old_y - .045, cutoff, weight)
            side.append((x, depth, y))
        heights.append(side)
    for a, b in zip(heights, heights[1:]):
        for i in range(len(a) - 1):
            grass.face([a[i], a[i + 1], b[i + 1], b[i]], "grass")

    route = [[CENTER_X, 8.90, -119.6]]
    probes = [[CENTER_X, 8.851, -113.4]]
    count = 0
    previous_height = 8.90
    for (first, y0), (last, y1) in zip(PROFILE[2:], PROFILE[3:]):
        risers = ceil((y1 - y0) / .20)
        assert (last - first) / risers >= .23
        for step in range(risers):
            start = mix(first, last, step / risers)
            end = mix(first, last, (step + 1) / risers)
            height = mix(y0, y1, (step + 1) / risers)
            mesh.face([(left, start, height), (right, start, height),
                       (right, end, height), (left, end, height)], "stone")
            mesh.face([(left, start, previous_height), (right, start, previous_height),
                       (right, start, height), (left, start, height)], "edge")
            previous_height = height
            midpoint = (start + end) / 2
            if count % 4 == 0:
                route.append([CENTER_X, height, -midpoint])
                probes.append([CENTER_X, height, -midpoint])
            count += 1
    span(145.65, 146.30, 21.89, 21.98)
    route.append([CENTER_X, 21.94, -145.98])
    return route, probes, count


def connection_data(route, probes, count):
    lower = [[x, PAVING_Y, z] for x, z in APPROACH] + [[CENTER_X, 8.86, -112.6]]
    points = lower + route
    return {
        "source": SOURCE, "approach_width_m": PATH_WIDTH, "estimated_stair_risers": count,
        "park_outline_source": "OpenStreetMap way 1179675838",
        "visual_height_probes": probes,
        "route_xyz_m": points, "entry_stop_index": len(APPROACH) - 1,
        "walks": [
            {"name": "逸仙堂侧边至寿屏公园入口和登山石阶", "points_xyz_m": points, "tolerance": .37},
            {"name": "寿屏公园入口至坡脚", "points_xyz_m": points[len(APPROACH) - 1:len(APPROACH) + 1], "tolerance": .21},
        ],
    }


def add_landmark(meta, data):
    marker = {
        "id": "shouping_park_entrance", "name": "寿屏公园入口", "category": "gate",
        "zone": "zone_02_campus_modern", "zone_asset": "assets/zones/zone_02_campus_modern.glb",
        "position": ENTRY, "walk_pos": ENTRY, "camera_pos": [-12.4, 13.65, -94.2],
        "camera_target": [2.9, 9.44, -109.0],
        "search_aliases": ["寿平公园", "寿屏山入口", "逸仙堂后山入口"],
        "description": "沿牌坊中轴走到尽头的逸仙堂，从侧边绕到后山入口，接寿屏山登山石阶。步道和台阶尺寸按原模型与校友提供的位置估建。",
    }
    for key in ("position", "walk_pos", "camera_pos", "camera_target"):
        x, y, z = marker[key]
        marker["blender_" + key] = [x, -z, y]
    assert not any(place["id"] == marker["id"] for place in meta["landmarks"])
    index = next(i for i, place in enumerate(meta["landmarks"]) if place["id"] == "yixiantang")
    meta["landmarks"].insert(index + 1, marker)
    deck = next(place for place in meta["landmarks"] if place["id"] == "shouping_deck")
    deck["description"] = "山顶亭旁的观景平台。寿屏公园入口在逸仙堂旁，模型另保留北坡盘山游径。"
    meta["local_revision"]["shouping_park_access_v28"] = data


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("scripts", "input", "samples", "park_osm", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    args.output.mkdir()
    sys.path.insert(0, str(args.scripts.resolve()))
    garden = import_module("v50-garden")
    base_tools = import_module("rebuild-five-north-landings")
    reader = import_module("rotate-heritage-halls")
    graft = import_module("connect-heritage-gate").graft
    codec = import_module("compact-campus-glb")
    clip = import_module("clip-campus-boundary")

    meta = json.loads((args.input / "landmarks.json").read_text())
    samples = json.loads(args.samples.read_text())
    polygon = next(item for item in json.loads(args.park_osm.read_text()) if item["id"] == 1179675838)
    with TemporaryDirectory(dir=args.output) as directory:
        for relative in (VISUAL, COLLISION):
            physical = relative == COLLISION
            bpy.ops.wm.read_factory_settings(use_empty=True)
            scene = bpy.context.scene
            path, grass = garden.Mesh(), garden.Mesh()
            make_approach(path)
            route, probes, count = make_access(path, samples, grass)
            palette = None if physical else make_materials()
            for name, mesh, kind in (("寿屏公园 · 逸仙堂侧边接道与登山石阶", path, "static"),
                                     ("寿屏公园 · 入口草坡承托", grass, "terrain")):
                obj = mesh.object(scene, name, palette)
                obj["source_object"] = name
                obj["source_collection"] = "17  山径"
                obj["layout_source"] = SOURCE
                if physical:
                    obj["collider_kind"] = kind
            addon = base_tools.export(scene, Path(directory) / "park.glb", physical)
            original, binary = reader.read_glb((args.input / relative).read_bytes())
            paths = clip.scene_nodes(original)
            replaced = [(index, parent) for index, parent in paths.values() if
                        (original["nodes"][index].get("extras", {}).get("source_object")
                         or original["nodes"][index].get("name")) == "登山路 · 石阶"]
            if len(replaced) != 1:
                raise ValueError(f"原登山石阶应为单一节点。{relative}: {replaced}")
            clip.drop_node(original, replaced[0])
            combined = base_tools.graft_with_materials(reader, graft, reader.write_glb(original, binary), addon)
            doc, bin_chunk = reader.read_glb(combined)
            compact, content = codec.compact(doc, bin_chunk[8:])
            result = codec.write_glb(compact, content)
            output = args.output / relative
            output.parent.mkdir(exist_ok=True)
            output.write_bytes(result)
            clip.update_stats(meta["export_stats"], output.name, result, compact)
    data = connection_data(route, probes, count)
    data["park_outline_xz_m"] = polygon["points_xz_m"]
    add_landmark(meta, data)
    (args.output / "landmarks.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")
    print(f"寿屏公园入口 {ENTRY}，侧边接道净宽 {PATH_WIDTH} 米，登山石阶 {count} 级")


if __name__ == "__main__":
    main()
