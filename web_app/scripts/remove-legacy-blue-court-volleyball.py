"""移除天象馆蓝场附近误放的排球线、球网及标志杆，保留场坪。"""

from argparse import ArgumentParser
from collections import Counter
from importlib import import_module
import json
from pathlib import Path
import sys


VISUAL = Path("zones/zone_02_campus_modern.glb")
COLLISION = Path("colliders/campus_collider.glb")
COURTS = {f"排球场 · {number}": f"蓝场外侧铺面 · {number}" for number in range(1, 5)}
BASE_POST = "排球场 · 标志杆与护套"
POSTS = {BASE_POST, *(f"{BASE_POST}.{number:03}" for number in range(1, 4))}
PAVING = "运动区 · 豆青球场"
LINES = "运动区 · 球场白线"
NET = "运动区 · 深青钢构"
EXPECTED = {PAVING: 12, LINES: 26, NET: 496}
SIX_HOOPS = "篮球架 · 钢化玻璃、球网与包垫"
BLUE_COURTS = "篮球场 · 弧线、罚球区与油漆区"
SHARED_APRON = "球场 · 红色缓冲带与围栏"
SCIENCE_VOLLEY = "旧科学馆旁 · 长排球场"
SCIENCE_BASKETBALL = "旧科学馆旁 · 三片篮球场"


def node_label(node):
    return node.get("extras", {}).get("source_object", node.get("name", ""))


def active_labels(codec, document):
    return [(index, node_label(document["nodes"][index])) for index in codec.collect_used(document)["nodes"]]


def material_name(document, primitive):
    return document["materials"][primitive["material"]]["name"]


def triangle_count(document, primitive):
    return document["accessors"][primitive["indices"]]["count"] // 3


def remove_structures(codec, source, payload):
    original_labels = Counter(name for _, name in active_labels(codec, source))
    active = dict((name, index) for index, name in active_labels(codec, source) if name in COURTS.keys() | POSTS)
    if active.keys() != COURTS.keys() | POSTS or any(original_labels[name] != 1 for name in active):
        raise ValueError("未找到唯一的一组四处旧排球场及设施。")
    mesh_users = Counter(node["mesh"] for node in source["nodes"] if "mesh" in node)
    counts = {"white_line_faces": 0, "net_faces": 0, "post_faces": 0}
    for old_label, new_label in COURTS.items():
        node = source["nodes"][active[old_label]]
        mesh = source["meshes"][node["mesh"]]
        faces = mesh["primitives"]
        by_material = {material_name(source, primitive): triangle_count(source, primitive) for primitive in faces}
        if mesh_users[node["mesh"]] != 1 or len(faces) != 3 or by_material != EXPECTED:
            raise ValueError(f"{old_label} 的源网格结构已变。")
        mesh["primitives"] = [primitive for primitive in faces if material_name(source, primitive) == PAVING]
        counts["white_line_faces"] += by_material[LINES]
        counts["net_faces"] += by_material[NET]
        node["name"] = new_label
        node.setdefault("extras", {})["source_object"] = new_label
        mesh["name"] = new_label

    removed = set()
    for label in POSTS:
        index = active[label]
        node = source["nodes"][index]
        if node.get("children") or "mesh" not in node:
            raise ValueError(f"{label} 的源网格结构已变。")
        for primitive in source["meshes"][node["mesh"]]["primitives"]:
            counts["post_faces"] += triangle_count(source, primitive)
        removed.add(index)

    for scene in source["scenes"]:
        scene["nodes"] = [index for index in scene["nodes"] if index not in removed]
    for node in source["nodes"]:
        if "children" in node:
            node["children"] = [index for index in node["children"] if index not in removed]

    cleaned, data = codec.compact(source, payload)
    after = Counter(name for _, name in active_labels(codec, cleaned))
    expected_after = original_labels.copy()
    expected_after.subtract(COURTS.keys() | POSTS)
    expected_after.update(COURTS.values())
    assert after == +expected_after
    assert sum(n for name, n in after.items() if name.startswith(SIX_HOOPS)) == 6
    assert sum(n for name, n in after.items() if name.startswith(BLUE_COURTS)) == 3
    assert all(after[name] == original_labels[name] == 1 for name in
               (SHARED_APRON, SCIENCE_VOLLEY, SCIENCE_BASKETBALL))
    assert codec.fingerprint(cleaned, data) == codec.fingerprint(source, payload)
    return cleaned, data, counts


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("scripts_dir", type=Path, help="含 compact-campus-glb.py 的仓库脚本目录")
    parser.add_argument("source", type=Path, help="含 zones 和 colliders 的输入资产目录")
    parser.add_argument("output", type=Path, help="独立输出目录")
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        parser.error("请使用独立输出目录。")
    for relative in (VISUAL, COLLISION):
        if (args.output / relative).exists():
            parser.error(f"输出已存在（{relative}）。")
    sys.path.insert(0, str(args.scripts_dir.resolve()))
    codec = import_module("compact-campus-glb")
    physics, _ = codec.read_glb(args.source / COLLISION)
    if any(name in COURTS.keys() | POSTS for _, name in active_labels(codec, physics)):
        raise ValueError("存在旧排球的独立碰撞，需单独检查。")
    visual, binary = codec.read_glb(args.source / VISUAL)
    clean, content, counts = remove_structures(codec, visual, binary)
    for relative, content in ((VISUAL, codec.write_glb(clean, content)), (COLLISION, (args.source / COLLISION).read_bytes())):
        output = args.output / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as target:
            target.write(content)
    print(json.dumps({**counts, "posts_removed": len(POSTS), "courts": 3, "hoops": 6}, ensure_ascii=False))


if __name__ == "__main__":
    main()
