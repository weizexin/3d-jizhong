"""将已证实的 3+2 篮球场分组局部重铺，保留原 GLB 二进制和无关节点。"""
from argparse import ArgumentParser
from collections import Counter
from importlib import import_module
import json
from math import hypot
from pathlib import Path
from struct import pack
import sys

HERE = Path(__file__).resolve().parent
PLAN = json.loads((HERE / "data" / "planetarium-blue-courts.json").read_text())
VISUAL = Path("zones/zone_02_campus_modern.glb")
COLLISION = Path("colliders/campus_collider.glb")
REFERENCE = (-57.673, 0.120, 84.084)
HOOP = "篮球架 · 钢化玻璃、球网与包垫"
PLAY = "篮球场 · 弧线、罚球区与油漆区"
RETIRED = {
    "球场 · 红色缓冲带与围栏", "篮球 · 皮面与压纹",
    *(f"蓝场外侧铺面 · {i}" for i in range(1, 5)),
    PLAY, *(f"{PLAY}.{i:03d}" for i in range(1, 3)),
    HOOP, *(f"{HOOP}.{i:03d}" for i in range(1, 6)),
    "球场 · 菱形围网", *(f"球场 · 菱形围网.{i:03d}" for i in range(1, 40)),
}
CENTERS = PLAN["court_centers_xz_m"]
U = tuple(PLAN["long_axis_xz"])
V = (U[1], -U[0])
DETAIL = PLAN["platform_details"]
Y = DETAIL["concrete_y_m"]
L, W = PLAN["court_dimensions_m"]


def label(node):
    return node.get("extras", {}).get("source_object", node.get("name", ""))


def offset(center, cross, along):
    return tuple(center[i] + V[i] * cross + U[i] * along for i in range(2))


def xyz(xz, height):
    return [xz[0], height, xz[1]]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def platform(group):
    along = [dot(center, U) for center in group]
    across = [dot(center, V) for center in group]
    ends = [min(along) - L / 2 - DETAIL["end_runoff_m"], max(along) + L / 2 + DETAIL["end_runoff_m"]]
    sides = [min(across) - W / 2 - DETAIL["side_runoff_m"], max(across) + W / 2 + DETAIL["side_runoff_m"]]
    return [offset((0, 0), sides[i], ends[j]) for i, j in ((0, 0), (0, 1), (1, 1), (1, 0))]


def unit_cross(a, b, c):
    u = [b[i] - a[i] for i in range(3)]
    v = [c[i] - a[i] for i in range(3)]
    n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
    m = sum(x * x for x in n) ** .5
    if m < 1e-8:
        raise ValueError("无有效法向的三角面。")
    return [x / m for x in n]


class AppendMesh:
    def __init__(self, document, source_bin, visible):
        self.doc = document
        self.data = bytearray(source_bin)
        self.visible = visible
        self.roots = document["scenes"][document["scene"]]["nodes"]

    def accessor(self, raw, target, count, value_type, comp, limits=None):
        self.data.extend(bytes((-len(self.data)) % 4))
        view = len(self.doc["bufferViews"])
        self.doc["bufferViews"].append({"buffer": 0, "byteOffset": len(self.data), "byteLength": len(raw), "target": target})
        self.data.extend(raw)
        acc = {"bufferView": view, "componentType": comp, "count": count, "type": value_type}
        if limits is not None:
            acc["min"], acc["max"] = limits
        idx = len(self.doc["accessors"])
        self.doc["accessors"].append(acc)
        return idx

    def attach(self, name, mesh, transform=None, floor=False):
        node = {"name": name, "mesh": mesh, "extras": {"source_object": name}}
        if transform is not None:
            node["matrix"] = transform
        if floor:
            node["extras"]["collider_kind"] = "terrain"
        self.roots.append(len(self.doc["nodes"]))
        self.doc["nodes"].append(node)

    def add_triangles(self, name, triangles, material=None, floor=False):
        positions = [p for f in triangles for p in f]
        groups = list(zip(*positions, strict=True))
        count = len(positions)
        material_map = {m["name"]: i for i, m in enumerate(self.doc.get("materials", []))}
        prim = {"attributes": {
            "POSITION": self.accessor(pack(f"<{count * 3}f", *(v for p in positions for v in p)), 34962,
                                      count, "VEC3", 5126, [list(map(min, groups)), list(map(max, groups))]),
        }, "indices": self.accessor(pack(f"<{count}H", *range(count)), 34963, count, "SCALAR", 5123, [[0], [count - 1]])}
        if self.visible:
            normals = [unit_cross(*f) for f in triangles for _ in f]
            prim["attributes"]["NORMAL"] = self.accessor(
                pack(f"<{count * 3}f", *(v for n in normals for v in n)), 34962, count, "VEC3", 5126)
            prim["material"] = material_map[material]
        mesh = len(self.doc["meshes"])
        self.doc["meshes"].append({"name": name, "primitives": [prim]})
        self.attach(name, mesh, floor=floor)

    def material(self, name, color):
        self.doc["materials"].append({"name": name, "pbrMetallicRoughness": {
            "baseColorFactor": [*color, 1], "metallicFactor": 0, "roughnessFactor": .83},
            "doubleSided": True,
        })

    def finish(self):
        self.data.extend(bytes((-len(self.data)) % 4))
        self.doc["buffers"][0]["byteLength"] = len(self.data)
        return self.doc, bytes(self.data)


def quad(ring):
    a, b, c, d = ring
    return [(a, b, c), (a, c, d)]


def solid(top, lower):
    result = list(quad(top))
    for i in range(4):
        j = (i + 1) % 4
        result.extend(quad([top[j], top[i], lower[i], lower[j]]))
    result.extend(quad(lower[::-1]))
    return result


def concrete_apron(ring, centers):
    """Tile the shared concrete top around the coplanar paint quads."""
    cross_limits = sorted({dot(p, V) for p in ring})
    long_limits = sorted({dot(p, U) for p in ring})
    # Floating-point dot products make nominally identical apron coordinates differ slightly.
    columns = {cross_limits[0], cross_limits[-1]}
    rows = {long_limits[0], long_limits[-1]}
    paint = []
    for center in centers:
        cross, along = dot(center, V), dot(center, U)
        left, right, start, end = cross-W/2, cross+W/2, along-L/2, along+L/2
        columns.update((left, right))
        rows.update((start, end))
        paint.append((left, right, start, end))
    top_tris = []
    for left, right in zip(sorted(columns), sorted(columns)[1:]):
        for start, end in zip(sorted(rows), sorted(rows)[1:]):
            x, z = (left+right)/2, (start+end)/2
            if any(lo < x < hi and begin < z < finish for lo,hi,begin,finish in paint):
                continue
            top_tris.extend(quad([
                xyz(offset((0,0), u, v), Y) for u,v in ((left,start),(left,end),(right,end),(right,start))
            ]))
    # The visible painted surface completes the slab. The physical slab remains one solid.
    top_tris.extend(solid([xyz(p, Y) for p in ring], [xyz(p, -.19) for p in ring])[2:])
    return top_tris


def strip(start, end, width):
    x, z, y = start
    xx, zz, yy = end
    d = hypot(xx - x, zz - z)
    nx, nz = (zz - z) * width / (2 * d), -(xx - x) * width / (2 * d)
    return [[x - nx, y, z - nz], [xx - nx, yy, zz - nz], [xx + nx, yy, zz + nz], [x + nx, y, z + nz]]


def old_placement(center, scale_x=1.0, scale_z=1.0, along=0.0, elevation=0.0):
    dest = offset(center, 0.0, along)
    sx, sy, sz = REFERENCE
    local_x, local_z = sx / 1.078, sz / 1.078
    tx = dest[0] - V[0] * local_x * scale_x - U[0] * local_z * scale_z
    tz = dest[1] - V[1] * local_x * scale_x - U[1] * local_z * scale_z
    return [V[0] * scale_x, 0, V[1] * scale_x, 0, 0, 1, 0, 0,
            U[0] * scale_z, 0, U[1] * scale_z, 0, tx, Y + elevation - sy, tz, 1]


def place_overlays(builder):
    doc = builder.doc
    root_matches = [n for n in doc["nodes"] if n.get("name") == "校园平面校准" and "children" in n]
    if len(root_matches) != 1:
        raise ValueError("校园比例父节点不唯一。")
    root, = root_matches
    if root.get("scale") != [1.078, 1, 1.078] or root.get("translation") != [0, 0, 0]:
        raise ValueError("既有蓝场的横向比例基准发生变化。")
    local = doc["nodes"]
    retired = Counter(label(local[i]) for i in root["children"] if label(local[i]) in RETIRED)
    if set(retired) != RETIRED or any(n != 1 for n in retired.values()):
        raise ValueError("未找到预期的 v27 蓝场、无标线旧坪和围网。")
    sources = {label(local[i]): local[i] for i in root["children"] if label(local[i]) in {PLAY, HOOP, f"{HOOP}.001"}}
    if any({"matrix", "rotation", "scale", "translation"} & node.keys() for node in sources.values()):
        raise ValueError("原有球场网格不再以原始坐标存储。")
    root["children"] = [i for i in root["children"] if label(local[i]) not in RETIRED]
    palette = {m["name"]: i for i, m in enumerate(doc["materials"])}
    play_prims = doc["meshes"][sources[PLAY]["mesh"]]["primitives"]
    expected = ("天象馆旁篮球场 · 深蓝铺面", "场地 · 赤陶红硅胶", "运动区 · 球场白线")
    if tuple(doc["materials"][p["material"]]["name"] for p in play_prims) != expected:
        raise ValueError("球场漆层源材质顺序已变。")
    builder.material("天象馆蓝场 · 灰蓝面漆", (.083, .251, .324))
    builder.material("天象馆蓝场 · 赤陶标色", (.353, .142, .112))
    paint_layers = []
    for name, primitive, material, lift in (
        ("赤陶标色", play_prims[1], len(doc["materials"]) - 1, -.012),
        ("白色标线", play_prims[2], palette[expected[2]], -.006),
    ):
        mesh = len(doc["meshes"])
        doc["meshes"].append({"name": f"天象馆蓝场 · {name}", "primitives": [{**primitive, "material": material}]})
        paint_layers.append((name, mesh, lift))
    for court, center in enumerate(CENTERS, 1):
        corners = [
            xyz(offset(center, cross * W, along * L), Y)
            for cross, along in ((-.5, -.5), (-.5, .5), (.5, .5), (.5, -.5))
        ]
        builder.add_triangles(f"天象馆蓝场 · {court} 号灰蓝面漆", quad(corners), "天象馆蓝场 · 灰蓝面漆")
        orig_scale = 1.078
        for name, mesh, lift in paint_layers:
            builder.attach(f"天象馆蓝场 · {court} 号{name}", mesh,
                           old_placement(center, orig_scale * W / 16.23, orig_scale * L / 29.81, elevation=lift))
        for side, key in ((-1, HOOP), (1, f"{HOOP}.001")):
            builder.attach(f"天象馆蓝场 · {court} 号篮架 {'A' if side < 0 else 'B'}",
                           sources[key]["mesh"], old_placement(center, orig_scale, orig_scale, -side * .63))
    print(f"原蓝场独立节点退场 {len(retired)} 个，复用有效篮球面漆、标线和两种篮架网格。")


def add_physical_poles(builder):
    shape = PLAN["physical_supports"]
    for i, center in enumerate(CENTERS, 1):
        for side in (-1, 1):
            p = offset(center, 0, side * 15.13)
            ring = [offset(p, x * shape["width"], z * shape["depth"]) for x, z in ((-.5, -.5), (-.5, .5), (.5, .5), (.5, -.5))]
            builder.add_triangles(f"天象馆蓝场 · {i} 号篮架 {'A' if side < 0 else 'B'} 碰撞",
                                  solid([xyz(q, Y + shape["height"]) for q in ring], [xyz(q, Y) for q in ring]))


def update(codec, source, visual):
    document, original = codec.read_glb(source)
    doc_before = json.dumps(document.get("materials", []), ensure_ascii=False)
    builder = AppendMesh(document, original, visual)
    if visual:
        builder.material("天象馆蓝场 · 水泥共用底坪", (.315, .321, .302))
        builder.material("天象馆蓝场 · 水泥接地步道", (.353, .342, .297))
        place_overlays(builder)
    else:
        add_physical_poles(builder)
    for name, centers in (("三篮组", CENTERS[:3]), ("两篮组", CENTERS[3:])):
        ring = platform(centers)
        if visual:
            triangles = concrete_apron(ring, centers)
        else:
            triangles = solid([xyz(p, Y) for p in ring], [xyz(p, -.19) for p in ring])
        builder.add_triangles(f"天象馆蓝场 · {name}共用水泥底坪",
                              triangles, "天象馆蓝场 · 水泥共用底坪", floor=not visual)
    for route in PLAN["routes"]:
        top = strip(*route["xzy"], route["width"])
        ground = [[x, y - .13, z] for x, y, z in top]
        builder.add_triangles("天象馆蓝场 · " + route["name"], solid(top, ground),
                              "天象馆蓝场 · 水泥接地步道", floor=not visual)
    output, binary = builder.finish()
    assert binary.startswith(original)
    if not visual:
        assert doc_before == json.dumps(output.get("materials", []), ensure_ascii=False)
    return codec.write_glb(output, binary)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("scripts_dir", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.source.resolve() == args.output.resolve():
        parser.error("选择独立输出目录。")
    if any((args.output / name).exists() for name in (VISUAL, COLLISION)):
        parser.error("候选资产已存在。")
    sys.path.insert(0, str(args.scripts_dir.resolve()))
    codec = import_module("compact-campus-glb")
    parsed = [(file, update(codec, args.source / file, file == VISUAL)) for file in (VISUAL, COLLISION)]
    for file, data in parsed:
        output = args.output / file
        output.parent.mkdir(exist_ok=True)
        with output.open("xb") as f:
            f.write(data)
    print("五片球场、十副篮架和两块连续水泥底坪，三处低坡接地步道。")


if __name__ == "__main__":
    main()
