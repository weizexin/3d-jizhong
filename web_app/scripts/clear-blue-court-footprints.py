"""清除天象馆新铺面、接地步道和东门中间车道内的树干及同行树冠。"""
from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("scripts", type=Path)
    parser.add_argument("geometry", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.output.exists() or args.source.resolve() == args.output.resolve():
        parser.error("选择新的独立植被输出路径。")
    sys.path[:0] = [str(args.scripts.resolve()), str(args.geometry.resolve()), str(HERE)]
    from shapely.geometry import Polygon, box
    from shapely import union_all

    source_layout = import_module("rebuild-blue-court-groups")
    glb = import_module("rotate-heritage-halls")
    local = import_module("clip-campus-boundary")
    graft = import_module("connect-heritage-gate").graft
    centers = source_layout.CENTERS
    polygons = [
        Polygon([(x, -z) for x, z in source_layout.platform(items)]).buffer(.32)
        for items in (centers[:3], centers[3:])
    ]
    for route in source_layout.PLAN["routes"]:
        shape = source_layout.strip(*route["xzy"], route["width"])
        polygons.append(Polygon([(x, -z) for x, _, z in shape]).buffer(.2))
    x0, z0, x1, z1 = source_layout.PLAN["gate_clearance_xz"]
    polygons.append(box(x0, -z1, x1, -z0))
    clear = union_all(polygons)
    keep = box(-2000, -2000, 2000, 2000).difference(clear)
    doc, binary = glb.read_glb(args.source.read_bytes())
    paths = local.scene_nodes(doc)
    bpy.context.window.scene = bpy.data.scenes.new("蓝场植被源")
    bpy.ops.import_scene.gltf(filepath=str(args.source), loglevel=4)
    bpy.context.view_layer.update()
    originals = tuple(bpy.context.scene.objects)
    edited = bpy.data.scenes.new("蓝场局部净空")
    edits = []
    removed_faces = 0
    for obj in originals:
        if obj.type != "MESH" or "Foliage_" not in local.mesh_name(obj):
            continue
        corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
        xlow, ylow = [min(point[i] for point in corners) for i in range(2)]
        xhigh, yhigh = [max(point[i] for point in corners) for i in range(2)]
        if not clear.intersects(box(xlow, ylow, xhigh, yhigh)):
            continue
        if obj.data.uv_layers or obj.data.color_attributes:
            raise ValueError(f"植被节点存在需保留的附加属性 {obj.name}")
        mesh, trunks, fragments = local.trim_tree_batch(obj, keep)
        if mesh is None:
            continue
        label = local.mesh_name(obj)
        if obj.name not in paths:
            raise ValueError(f"未找到植被场景节点 {obj.name}")
        source_faces = len(obj.data.polygons)
        left_faces = len(mesh.polygons)
        if left_faces >= source_faces:
            raise ValueError(f"植被面数未按预期减少 {obj.name}")
        local.drop_node(doc, paths[obj.name])
        if left_faces:
            replacement = bpy.data.objects.new(f"天象馆蓝场净空 · {obj.name}", mesh)
            for key, value in obj.items():
                replacement[key] = value
            replacement["source_object"] = label
            if "merged_from" in replacement:
                replacement["merged_from"] = max(1, replacement["merged_from"] - trunks)
            edited.collection.objects.link(replacement)
        edits.append((label, trunks, fragments, source_faces - left_faces))
        removed_faces += source_faces - left_faces
    if not edits or not 1 <= len(edits) <= 25 or removed_faces > 3000:
        raise ValueError(f"局部净空范围超出预期。{edits}")
    with TemporaryDirectory(dir=args.output.parent) as working:
        base = glb.write_glb(doc, binary)
        if edited.objects:
            bpy.context.window.scene = edited
            addon = Path(working) / "blue-court-clearance.glb"
            bpy.ops.export_scene.gltf(filepath=str(addon), export_format="GLB", use_active_scene=True,
                                      export_extras=True, export_animations=False)
            report = graft(glb, base, addon.read_bytes())
        else:
            report = base
        with args.output.open("xb") as f:
            f.write(report)
    print("树干、散枝与三角面按批列出")
    for edit in edits:
        print(edit)
    print(f"受影响批次 {len(edits)}，清理 {removed_faces} 个三角面")


if __name__ == "__main__":
    main()
