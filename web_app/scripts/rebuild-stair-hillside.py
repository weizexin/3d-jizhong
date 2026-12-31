"""Replace the legacy slope overlaps around the published six-flight campus stairs."""
from argparse import ArgumentParser
from copy import deepcopy
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from shapely.geometry import Polygon, box


VISIBLE = Path("zones/academies_v50.glb")
PHYSICAL = Path("colliders/academies_v50_collider.glb")
GROUND = "地形连续修补 · 三饭堂宽梯整坡"
LEGACY = "地形连续修补 · 广场宽梯收窄后坡面"
GRADING_LAYERS = (
    LEGACY, "62 广场下行楼梯 · 直梯及原折返坡面收口", "62 广场下行楼梯 · 扩宽台阶与坡脚基底",
    "男三上层广场与宿舍 · 等高线台地", "14–61 第三饭堂及男生三区 · 山坡",
    "16–14 文科楼至第三饭堂 · 渐进山坡", "西南校区 · 红线等高坡地",
    "西北校区 · 按图地形和心境湖岸", "西北校区 · 山坡道路和场地碰撞",
    "地形连续修补 · 广场宽梯南侧坡肩", "地形连续修补 · 校内过渡地表",
)


def center_north(stair, x):
    start, end = stair["start"], stair["end"]
    return -start[2] - (end[2]-start[2])*(x-start[0])/(end[0]-start[0])


def active_meshes(document, clip, helper):
    return {name: entry for name, entry in clip.scene_nodes(document).items()
            if "mesh" in document["nodes"][entry[0]] and helper.mesh_name(document["nodes"][entry[0]]).startswith(GRADING_LAYERS)}


def trim_base(file, physical, cut, scratch, reader, clip, helper, codec, graft):
    document,binary = reader.read_glb(file.read_bytes())
    clip.prune_inactive_nodes(document)
    target = active_meshes(document, clip, helper)
    inspection = deepcopy(document)
    for index, node in enumerate(inspection["nodes"]):
        if node.get("name") not in target or target[node["name"]][0] != index:
            node.pop("mesh",None)
    selection, compact = codec.compact(inspection,binary[8:])
    existing = scratch / f"inspection-{physical}.glb"
    existing.write_bytes(codec.write_glb(selection,compact))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(existing))
    bpy.context.view_layer.update()
    scene = bpy.context.scene
    outside = box(-2000,-2000,2000,2200).difference(cut)
    replaced, log = [], []
    for obj in tuple(scene.objects):
        if obj.type != "MESH":
            continue
        name = helper.node_label(obj)
        if name != LEGACY and clip.in_bounds(obj,outside):
            continue
        clip.drop_node(document,target[obj.name])
        if name == LEGACY:
            log.append((name,len(obj.data.polygons),0))
            continue
        mesh = clip.trim_surface(obj,outside)
        log.append((name,len(obj.data.polygons),len(mesh.polygons)))
        if not mesh.polygons:
            continue
        rec = bpy.data.objects.new(f"62 整坡外缘保留面 {len(replaced)+1}", mesh)
        for key in ("source_object", "source_collection", "layout_source", "collider_kind"):
            if key in obj:
                rec[key] = obj[key]
        if "source_object" not in rec:
            rec["source_object"] = name
        scene.collection.objects.link(rec)
        replaced.append(rec)
    if not any(name == LEGACY for name,_,_ in log):
        raise RuntimeError(f"找不到待替换的 v26 坡肩节点，检查输入 {file}")
    clip.prune_inactive_nodes(document)
    document,payload = codec.compact(document,binary[8:])
    base = codec.write_glb(document,payload)
    if replaced:
        for obj in scene.objects:
            obj.select_set(obj in replaced)
        updated = helper.export(scene,scratch/f"trim-{physical}.glb",physical,selected=True)
        base = helper.graft_with_materials(reader,graft,base,updated)
    print("裁切旧坡", physical, log, flush=True)
    return base


def material(palette):
    material = palette()["grass"]
    return material


def add_grade(points, physical, helper, palette):
    scene = bpy.context.scene
    visible = len(points[0])
    vertices = [point for row in points for point in row]
    faces = []
    for j in range(len(points)-1):
        for i in range(visible-1):
            a, b = j*visible+i, (j+1)*visible+i
            faces.extend(((a,a+1,b+1),(a,b+1,b)))
    mesh = bpy.data.meshes.new(GROUND)
    mesh.from_pydata(vertices,[],faces)
    mesh.update()
    obj = bpy.data.objects.new(GROUND,mesh)
    scene.collection.objects.link(obj)
    helper.stamp(obj,physical)
    obj["layout_source"] = "第31版5米等高线和v26两端校道、场坪与建筑边缘高程"
    if physical:
        obj["collider_kind"] = "terrain"
    else:
        mesh.materials.append(material(palette))
        for polygon in mesh.polygons:
            polygon.use_smooth = True
    return scene


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--scripts",required=True,type=Path)
    parser.add_argument("source",type=Path)
    parser.add_argument("plan",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    args.output.mkdir()
    sys.path.insert(0,str(args.scripts.resolve()))
    helper = import_module("rebuild-five-north-landings")
    reader = import_module("rotate-heritage-halls")
    clip = import_module("clip-campus-boundary")
    codec = import_module("compact-campus-glb")
    graft = import_module("connect-heritage-gate").graft
    palette = import_module("v50-senior-terrain").terrain_materials
    metadata = json.loads((args.source/"landmarks.json").read_text())
    structure = metadata["road_rework_stage"]["north_terrace_and_stairs"]
    stair = structure["stairs"]
    if stair["flight_count"] != 6 or stair["intermediate_landings"] != 5:
        raise ValueError("本脚本需要已有六跑五平台的 v26 资产。")
    plan = json.loads(args.plan.read_text())
    xyz = [[(x,center_north(stair,x)+offset,y) for x,y in row]
           for offset,row in zip(plan["offsets"],plan["rows"])]
    left = [row[0][:2] for row in xyz]
    right = [row[-1][:2] for row in xyz]
    polygon = Polygon(left+right[::-1])
    if not polygon.is_valid:
        raise ValueError("地形范围有相交边。")
    print(f"坡面面积 {polygon.area:.1f} m²，坡面顶点 {sum(map(len,xyz))}",flush=True)
    structure["hillside"] = {
        "source": "第31版区域等高线（5米等高距、约30米原始格网），局部坡面以v26校道、广场和相邻用地为约束",
        "source_dem_horizontal_step_m": [28.592,30.761],
        "contour_interval_m": 5,
        "axis_rise_m": stair["rise_m"],
        "axis_run_m": stair["run_m"],
        "axis_mean_grade_percent": round(stair["rise_m"]/stair["run_m"]*100,2),
        "terrain_node": GROUND,
        "area_m2": round(polygon.area,2),
        "bounds_xz": [round(polygon.bounds[0],3),round(-polygon.bounds[3],3),
                      round(polygon.bounds[2],3),round(-polygon.bounds[1],3)],
        "footprint_xz": [[round(x,4),round(-y,4)] for x,y in polygon.simplify(.045).exterior.coords],
    }
    with TemporaryDirectory(dir=args.output) as temp:
        scratch = Path(temp)
        for relative in (PHYSICAL,VISIBLE):
            physical = relative == PHYSICAL
            base = trim_base(args.source/relative,physical,polygon,scratch,reader,clip,helper,codec,graft)
            bpy.ops.wm.read_factory_settings(use_empty=True)
            scene = add_grade(xyz,physical,helper,palette)
            add = helper.export(scene,scratch/f"terrain-{physical}.glb",physical)
            combined = helper.graft_with_materials(reader,graft,base,add)
            doc,binary = reader.read_glb(combined)
            doc,payload = codec.compact(doc,binary[8:])
            result = codec.write_glb(doc,payload)
            path = args.output/relative
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(result)
            clip.update_stats(metadata["export_stats"],path.name,result,doc)
    (args.output/"landmarks.json").write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+"\n")


if __name__ == "__main__":
    main()
