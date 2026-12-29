"""Fence the two pools and open a walk-through entrance in the north annex.

Blender with the campus geometry dependencies on PYTHONPATH:
--python-use-system-env --python enclose-swimming-complex.py -- SOURCE_ASSETS OUTPUT_ASSETS
"""
from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

FENCE = "57 主泳池 · 外围钢栏"
APPROACH = "57 主泳池 · 文科楼侧入口铺装"
FLOOR = .09
DOOR_X = -296.5
DOOR_WIDTH = 2.65
DOOR_HEIGHT = 2.42
ROAD_Y = 205.
RAIL = "泳池围栏 · 深绿钢"
BASE = "花岗岩 · 浅米"


def read_rings(data, annex_name):
    site = data["local_revision"]["swimming_complex"]
    wing = next(wing for wing in site["single_storey_wings"] if wing["name"] == annex_name)
    deck, annex = (
        [Vector((x, -z)) for x, z in ring[:-1]]
        for ring in (site["site_ring_xz"], wing["ring_xz"])
    )
    return deck, annex


def at_x(a, b, x):
    return a.lerp(b, (x - a.x) / (b.x - a.x))


def xyz(p, z):
    return Vector((p.x, p.y, z))


def apron(garden, north, south, full_width=False):
    mesh = garden.Mesh()
    # The south connection shares the annex floor elevation with the existing
    # poolside ramp. The north entrance extends to the outside campus path.
    garden.beam(mesh, xyz(north, FLOOR), (DOOR_X, ROAD_Y, -.026), 3.20, .18, BASE)
    if full_width:
        transition = south.y-.34
        garden.beam(mesh, (DOOR_X, south.y+1.35, FLOOR),
                    (DOOR_X, transition, .365), 3.35, .16, BASE)
        garden.beam(mesh, (DOOR_X, transition, .365),
                    (DOOR_X, south.y-3.1, .365), 3.35, .16, BASE)
    else:
        garden.beam(mesh, xyz(south, FLOOR), (DOOR_X, south.y - .65, FLOOR + .018), 3.35, .16, BASE)
    return mesh


def rebuild_annex(garden, footprint, physical):
    sw, se, ne, nw = footprint[3], footprint[2], footprint[1], footprint[0]
    mesh = garden.Mesh()
    wall, roof, glass = "新校 · 暖灰墙", "O11 · 剧场石墨灰铝板", "运动区 · 茶灰窗玻璃"
    roofline = FLOOR + 2.96
    mesh.prism([sw, se, ne, nw], -.19, FLOOR, BASE)
    for a, b in ((sw, nw), (se, ne)):
        garden.beam(mesh, xyz(a, roofline), xyz(b, roofline), .26, roofline + .19, wall)
    for a, b in ((sw, se), (nw, ne)):
        left = at_x(a, b, DOOR_X - DOOR_WIDTH / 2)
        right = at_x(a, b, DOOR_X + DOOR_WIDTH / 2)
        for start, end in ((a, left), (right, b)):
            garden.beam(mesh, xyz(start, roofline), xyz(end, roofline), .26, roofline + .19, wall)
        garden.beam(mesh, xyz(left, roofline), xyz(right, roofline), .26, roofline - FLOOR - DOOR_HEIGHT, wall)
        if physical:
            continue
        for p in (left, right):
            mesh.prism(garden.Frame(p, (0, 1)).rect(0, 0, .095, .36), FLOOR, FLOOR + DOOR_HEIGHT, RAIL)
        garden.beam(mesh, xyz(left, FLOOR + DOOR_HEIGHT + .045),
                    xyz(right, FLOOR + DOOR_HEIGHT + .045), .36, .095, RAIL)
        outward = Vector((0, -1 if a == sw else 1)) * .14
        for start, end in ((a, left), (right, b)):
            n = max(1, round((end - start).length / 4))
            axis = (end - start).normalized()
            for k in range(n):
                middle = start.lerp(end, (k + .5) / n) + outward
                p, q = middle - axis * .72, middle + axis * .72
                mesh.face((xyz(p, FLOOR + .95), xyz(q, FLOOR + .95),
                           xyz(q, FLOOR + 2.13), xyz(p, FLOOR + 2.13)), glass)
    center = sum(footprint, Vector((0, 0))) / 4
    corners = [p + .25 * (p - center).normalized() for p in (sw, se, ne, nw)]
    a, b, c, d = [xyz(p, roofline + .12) for p in corners]
    high_w = xyz((corners[0] + corners[3]) / 2, roofline + .46)
    high_e = xyz((corners[1] + corners[2]) / 2, roofline + .46)
    mesh.polygon(corners, roofline + .106, roof)
    for face in ((a, b, high_e, high_w), (high_w, high_e, c, d), (d, a, high_w), (b, c, high_e)):
        mesh.face(face, roof)
    return mesh


def fence(garden, deck, annex, physical):
    mesh = garden.Mesh()
    center = sum(deck, Vector((0, 0))) / 4
    sw, se, ne, nw = [p + (center - p).normalized() * .23 for p in deck]
    # The annex wall closes the north edge, making the doors the entrance.
    ring = (annex[2], ne, se, sw, nw, annex[3])
    levels = (0., .364, .364, .364, .364, 0.)
    for a, b, az, bz in zip(ring, ring[1:], levels, levels[1:]):
        top_a, top_b = az + 1.90, bz + 1.90
        if physical:
            garden.beam(mesh, xyz(a, top_a), xyz(b, top_b), .10, 2.38, RAIL)
            continue
        for h in (.16, 1.88):
            garden.beam(mesh, xyz(a, az + h), xyz(b, bz + h), .055, .055, RAIL)
        count = ceil((b - a).length / .19)
        for i in range(count + 1):
            t = i / count
            z = az + (bz - az) * t
            w = .075 if i % 12 == 0 or i == count else .027
            post = garden.Frame(a.lerp(b, t), (b - a).normalized()).rect(0, 0, w, w)
            mesh.prism(post, z - .04, z + 1.9, RAIL)
    return mesh


def publish(source, output, temporary, deck, annex, physical, data, full_width=False):
    pool = import_module("complete-swimming-complex")
    helpers = import_module("rotate-heritage-halls")
    layout = import_module("relocate-qingling-square")
    garden = import_module("v50-garden")
    codec = import_module("compact-campus-glb")
    graft = import_module("connect-heritage-gate").graft
    stats = import_module("clip-campus-boundary").update_stats

    graph, binary = helpers.read_glb(source.read_bytes())
    active = layout.nodes_in_scene(graph)
    old = {pool.NORTH_NAME, FENCE, APPROACH}
    if full_width:
        old.add(pool.LINK)
    obsolete = {i for i in active if layout.source(graph, i) in old}
    if pool.NORTH_NAME not in {layout.source(graph, i) for i in obsolete}:
        raise ValueError(f"The north annex node is absent in {source}")
    layout.deactivate(graph, obsolete)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    palette = None
    if not physical:
        palette = layout.existing_palette(scene, {m["name"] for m in graph["materials"]},
                                           (*pool.WING_MATERIALS, BASE, RAIL))
        rail = palette[RAIL]
        rail.diffuse_color = (.063, .122, .089, 1)
        rail.use_nodes = True
        shader = rail.node_tree.nodes["Principled BSDF"]
        shader.inputs["Base Color"].default_value = rail.diffuse_color
        shader.inputs["Roughness"].default_value = .64
    north = at_x(annex[0], annex[1], DOOR_X)
    south = at_x(annex[3], annex[2], DOOR_X)
    for name, mesh in (
        (pool.NORTH_NAME, rebuild_annex(garden, annex, physical)),
        (FENCE, fence(garden, deck, annex, physical)),
        (APPROACH, apron(garden, north, south, full_width)),
    ):
        obj = mesh.object(scene, name, palette)
        obj["source_object"] = name
        obj["layout_source"] = "用户确认从文科楼侧附房进泳池，第31版泳池地块"
    addition_path = temporary / "pool-fence.glb"
    addition = layout.export_scene(scene, addition_path, physical=physical)
    if not physical and RAIL not in {m["name"] for m in graph["materials"]}:
        added, _ = helpers.read_glb(addition)
        graph["materials"].append(next(m for m in added["materials"] if m["name"] == RAIL))

    joined = temporary / "pool-joined.glb"
    joined.write_bytes(graft(helpers, helpers.write_glb(graph, binary), addition))
    document, payload = codec.read_glb(joined)
    document, payload = codec.compact(document, payload)
    raw = codec.write_glb(document, payload)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(raw)
    stats(data["export_stats"], output.name, raw, document)
    print(output.name, len(raw), flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("assets", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--full-width-annex", action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    pool = import_module("complete-swimming-complex")
    data = json.loads((args.assets / "landmarks.json").read_text())
    deck, annex = read_rings(data, pool.NORTH_NAME)
    if args.full_width_annex:
        ne, nw = deck[2], deck[3]
        wing_axis = (ne-nw).normalized()
        outward = Vector((-wing_axis.y, wing_axis.x))
        west, east = nw+outward*.48, ne+outward*.48
        annex = [west+outward*12.1, east+outward*12.1, east, west]
        existing = data["local_revision"]["swimming_complex"]["single_storey_wings"]
        wing = next(item for item in existing if item["name"] == pool.NORTH_NAME)
        wing["ring_xz"] = [[round(p.x,4),round(-p.y,4)] for p in (*annex,annex[0])]
        existing[:] = [wing]
    north = at_x(annex[0], annex[1], DOOR_X)
    south = at_x(annex[3], annex[2], DOOR_X)
    point = next(record for record in data["landmarks"] if record["id"] == "main_swimming_pool")
    def pose(key, x, height, y):
        point[key] = [round(x, 3), height, round(-y, 3)]
        point["blender_" + key] = [round(x, 3), round(y, 3), height]
    pose("walk_pos", DOOR_X, .067, north.y + 3)
    pose("camera_pos", -242, 45, 211)
    pose("camera_target", -289, 1.2, 149)
    point["description"] = "主泳池和小泳池共用围栏。沿文科楼方向的校道到北端单层附房，穿过前后门便可走上池岸。"
    data["local_revision"]["swimming_complex"]["entrance"] = {
        "north_door_xz": [DOOR_X, round(-north.y, 4)],
        "south_door_xz": [DOOR_X, round(-south.y, 4)],
        "clear_width_m": DOOR_WIDTH,
        "walk_route_xz": [[DOOR_X, -ROAD_Y], [DOOR_X, round(-north.y, 4)],
                          [DOOR_X, round(-south.y, 4)], [DOOR_X, round(-south.y+3.1,4) if args.full_width_annex else -163.8]],
        "fence_height_m": 1.90,
        "north_annex_full_width": args.full_width_annex,
    }
    args.output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(dir=args.output) as temporary:
        for relative, physical in ((pool.MODERN, False), (pool.COLLIDER, True)):
            publish(args.assets / relative, args.output / relative, Path(temporary), deck, annex, physical, data, args.full_width_annex)
    (args.output / "landmarks.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
