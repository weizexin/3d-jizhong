"""在两份 GLB 中修补旧科学馆三篮与排球场的共同低坪。"""

from argparse import ArgumentParser
from copy import deepcopy
from importlib import import_module
from pathlib import Path
from struct import pack
import sys

from shapely import Polygon, constrained_delaunay_triangles, orient_polygons


VISUAL = Path("zones/zone_02_campus_modern.glb")
COLLISION = Path("colliders/campus_collider.glb")
BASKETBALL = "旧科学馆旁 · 三片篮球场"
VOLLEYBALL = "旧科学馆旁 · 长排球场"
APPROACH = "旧科学馆 · 球场低坪短接步道"
SLAB = "旧科学馆旁 · 三篮与长排球共用低坪"
CONCRETE = "旧科学馆球场 · 水泥底坪"
PAINT = "旧科学馆球场 · 青绿色缓冲区漆面"
OLD_PAVING = "O6 · 球场红"
TOP = -.006
BOTTOM = -.22
PAINT_INSET = .12
# Four existing apron outlines read back from the active v26 GLB. The
# boundary joins their outermost corners without expanding their XZ extents.
BOUNDARY = (
    (-125.030159, -21.469999),
    (-146.529999, -.349979),
    (-155.630005, 11.149803),
    (-128.556290, 39.083729),
    (-108.299683, 38.799995),
    (-86.510147, 18.279596),
    (-97.959930, 6.460112),
)
TARGETS = {
    BASKETBALL: ((-146.530, -.22, -21.470), (-86.510, -.006, 38.800), 36),
    VOLLEYBALL: ((-155.630, -.22, 4.456), (-121.650, -.006, 39.084), 12),
}


def node_name(node):
    return node.get("extras", {}).get("source_object", node.get("name", ""))


def faces(footprint, elevation):
    """Orient the top triangles toward positive world Y."""
    return [
        tuple((x, elevation, z) for x, z in list(triangle.exterior.coords)[:-1])
        for triangle in orient_polygons(
            constrained_delaunay_triangles(footprint), exterior_cw=True
        ).geoms
    ]


def side_faces(footprint, top):
    outline = list(orient_polygons(footprint, exterior_cw=True).exterior.coords)
    triangles = []
    for (x1, z1), (x2, z2) in zip(outline, outline[1:]):
        a, b = (x1, top, z1), (x2, top, z2)
        c, d = (x1, BOTTOM, z1), (x2, BOTTOM, z2)
        triangles.extend(((b, a, c), (b, c, d)))
    return triangles


def accessor(document, payload, rows, *, indices=False):
    columns = list(zip(*rows))
    data = [value for row in rows for value in row]
    content = pack(f"<{len(data)}{'H' if indices else 'f'}", *data)
    views = document["bufferViews"]
    offset = len(payload)
    payload.extend(content)
    payload.extend(b"\0" * (-len(payload) % 4))
    views.append({
        "buffer": 0, "byteOffset": offset, "byteLength": len(content),
        "target": 34963 if indices else 34962,
    })
    accessors = document["accessors"]
    accessors.append({
        "bufferView": len(views) - 1, "componentType": 5123 if indices else 5126,
        "count": len(rows), "type": "SCALAR" if indices else "VEC3",
        "min": [min(column) for column in columns], "max": [max(column) for column in columns],
    })
    return len(accessors) - 1


def piece(document, payload, triangles, material=None):
    vertices = [point for triangle in triangles for point in triangle]
    element = {
        "attributes": {"POSITION": accessor(document, payload, vertices)},
        "indices": accessor(document, payload, [(i,) for i in range(len(vertices))], indices=True),
        "mode": 4,
    }
    if material is not None:
        element["material"] = material
        normals = []
        for a, b, c in triangles:
            u = [value - start for start, value in zip(a, b)]
            v = [value - start for start, value in zip(a, c)]
            cross = [u[(i + 1) % 3] * v[(i + 2) % 3] - u[(i + 2) % 3] * v[(i + 1) % 3] for i in range(3)]
            length = sum(value * value for value in cross) ** .5
            normals.extend([tuple(value / length for value in cross)] * 3)
        element["attributes"]["NORMAL"] = accessor(document, payload, normals)
    return element


def material(document, name, factor, roughness):
    materials = document["materials"]
    if any(item.get("name") == name for item in materials):
        raise ValueError(f"作用范围已重铺（{name}）。")
    materials.append({
        "name": name,
        "pbrMetallicRoughness": {
            "baseColorFactor": [*factor, 1], "metallicFactor": 0, "roughnessFactor": roughness,
        },
    })
    return len(materials) - 1


def remove_old_aprons(codec, document, physical):
    reachable = codec.collect_used(document)["nodes"]
    shell_nodes = [i for i in sorted(reachable) if node_name(document["nodes"][i]) in TARGETS]
    if {node_name(document["nodes"][i]) for i in shell_nodes} != TARGETS.keys() or len(shell_nodes) != 2:
        raise ValueError("未找到唯一的两组旧科学馆球场。")
    if len([i for i in reachable if node_name(document["nodes"][i]) == APPROACH]) != 1:
        raise ValueError("原球场短接步道识别失败。")
    for i in shell_nodes:
        node = document["nodes"][i]
        label = node_name(node)
        mesh_index = node["mesh"]
        if (node.keys() & {"matrix", "translation", "scale", "rotation", "children"}
                or len([n for n in document["nodes"] if n.get("mesh") == mesh_index]) != 1
                or any(i in n.get("children", []) for n in document["nodes"])):
            raise ValueError(f"{label} 的来源节点结构不同。")
        mesh = document["meshes"][mesh_index]
        parts = mesh["primitives"]
        paving = parts if physical else [
            part for part in parts if document["materials"][part["material"]]["name"] == OLD_PAVING
        ]
        if len(paving) != 1:
            raise ValueError(f"{label} 的底坪图元识别失败。")
        [paving] = paving
        accessor_bounds = document["accessors"][paving["attributes"]["POSITION"]]
        low, high, expected_faces = TARGETS[label]
        bounds_error = max(abs(expected - actual) for expected, actual in zip(
            (*low, *high), (*accessor_bounds["min"], *accessor_bounds["max"])
        ))
        if bounds_error > .001 or document["accessors"][paving["indices"]]["count"] != 3 * expected_faces:
            raise ValueError(f"{label} 的底坪轮廓或面数与 v26 依据不一致。")
        if not physical:
            mesh["primitives"] = [part for part in parts if part is not paving]
    if physical:
        for scene in document["scenes"]:
            scene["nodes"] = [i for i in scene["nodes"] if i not in shell_nodes]


def patch(codec, input_file, physical):
    document, original = codec.read_glb(input_file)
    codec.validate_static(document, original)
    remove_old_aprons(codec, document, physical)
    without_old_aprons = codec.fingerprint(document, original)
    payload = bytearray(original)
    footprint = Polygon(BOUNDARY)
    if physical:
        primitives = [piece(document, payload, faces(footprint, TOP) + side_faces(footprint, TOP))]
    else:
        inside = footprint.buffer(-PAINT_INSET, join_style="mitre")
        concrete = material(document, CONCRETE, (.34, .32, .27), .92)
        painted = material(document, PAINT, (.045, .25, .172), .89)
        primitives = [
            piece(document, payload, faces(footprint.difference(inside), TOP) + side_faces(footprint, TOP), concrete),
            piece(document, payload, faces(inside, TOP), painted),
        ]
    document["buffers"][0]["byteLength"] = len(payload)
    scene = document["scenes"][document.get("scene", 0)]
    scene["nodes"].append(len(document["nodes"]))
    metadata = {
        "source_object": SLAB,
        "source_collection": "12  湖畔 · 教学区与场馆",
        "layout_source": "既有三篮与排球场外沿，0138、Esri 与用户航拍 13、14 验证同层硬坪",
    }
    if physical:
        metadata["collider_kind"] = "terrain"
    document["nodes"].append({"name": SLAB, "mesh": len(document["meshes"]), "extras": metadata})
    document["meshes"].append({"name": SLAB, "primitives": primitives})
    packed, data = codec.compact(document, payload)
    check = deepcopy(packed)
    [new] = [i for i, node in enumerate(check["nodes"]) if node_name(node) == SLAB]
    check_scene = check["scenes"][check.get("scene", 0)]
    check_scene["nodes"].remove(new)
    if codec.fingerprint(check, data) != without_old_aprons:
        raise ValueError("场坪以外节点或保留设施变化。")
    return codec.write_glb(packed, data)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("scripts_dir", type=Path, help="含 compact-campus-glb.py 的仓库脚本目录")
    parser.add_argument("source", type=Path, help="含 zones、colliders 的输入资产目录")
    parser.add_argument("output", type=Path, help="独立输出目录")
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve() or any((args.output / p).exists() for p in (VISUAL, COLLISION)):
        parser.error("请使用尚无球场输出的独立目录。")
    sys.path.insert(0, str(args.scripts_dir.resolve()))
    codec = import_module("compact-campus-glb")
    contents = {path: patch(codec, args.source / path, path == COLLISION) for path in (VISUAL, COLLISION)}
    for relative, content in contents.items():
        output = args.output / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as destination:
            destination.write(content)
    print(f"{SLAB}，面积 {Polygon(BOUNDARY).area:.2f} m² ，Y {TOP:.3f} m")


if __name__ == "__main__":
    main()
