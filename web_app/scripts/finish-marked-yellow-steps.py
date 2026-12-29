"""Connect the annotated pedestrian stair route around the current surveyed buildings.

Run with Blender and the Shapely dependency:
  blender ... --python finish-marked-yellow-steps.py -- SOURCE OUTPUT SCRIPTS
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


MODERN = Path("zones/zone_02_campus_modern.glb")
COLLIDER = Path("colliders/campus_collider.glb")
ROUTE_NAME = "定向图黄线 · 转盘至初中教学楼步梯"
SURFACE = "定向图黄线 · 石砖步道"
NOSING = "定向图黄线 · 浅石阶鼻"
WALK_WIDTH = 2.08
FLIGHT_START = (-139.1, -60.0, .36)
FLIGHT_END = (-145.1, -55.8, -.015)
FIRST = ((-133.2, -64.5, .36), FLIGHT_START)
MAIN = (
    FLIGHT_END,
    (-149.4, -52.9, -.010), (-152.6, -45.5, -.010), (-155.3, -33.5, -.005),
    (-157.4, -23.1, -.006), (-157.1, -19.35, -.006), (-160.1, -15.4, -.006),
    (-165.2, -13.45, -.009), (-181.5, -12.85, -.010), (-190.6, -7.9, .006),
    (-191.4, -2.0, .006), (-190.5, 4.8, .006), (-189.9, 15.8, .009),
    (-189.9, 32.7, .020), (-189.65, 36.4, .023), (-187.35, 38.4, .022),
    (-186.31, 39.7, .023), (-186.33, 45.8, .039), (-189.1, 46.2, .046),
    (-194.1, 48.3, .052), (-199.0, 53.4, .060), (-201.0, 60.7, .160),
    (-202.30, 66.8, .23), (-201.5, 72.0, .074), (-201.3, 76.2, .057),
)
BRANCH = (
    (-190.6, -7.9, .006), (-199.9, -8.25, .009), (-210.3, -9.68, .009),
    (-225.4, -10.42, .016), (-234.2, -10.38, .048), (-240.3, -8.12, .135),
    (-247.0, -7.72, .105),
)


def profile(start, end, t):
    return (1 - t) * start[2] + t * end[2]


def point_part(point, lateral, offset, height):
    return (*tuple(point + offset * lateral), height)


def longitudinal_rows(points):
    for i, p in enumerate(points):
        prev = Vector(points[max(0, i - 1)][:2])
        current = Vector(p[:2])
        after = Vector(points[min(len(points) - 1, i + 1)][:2])
        direction = (after - prev).normalized()
        # Give the roofed passage at the end of the straight east corridor a
        # slightly narrower stone section, keeping clear of the stair nosing.
        half = .88 if -188.6 < p[0] < -185 and 36 < p[1] < 46.5 else WALK_WIDTH / 2
        lateral = Vector((-direction.y, direction.x))
        yield (point_part(current, lateral, -half, p[2]), point_part(current, lateral, half, p[2]))


def floor_ribbon(mesh, points, physical):
    rows = list(longitudinal_rows(points))
    for left, right in zip(rows, rows[1:]):
        mesh.face((left[0], right[0], right[1]), SURFACE)
        mesh.face((left[0], right[1], left[1]), SURFACE)
        if not physical:
            for i in range(2):
                a, b = left[i], right[i]
                h = .12
                mesh.face((a, b, (b[0], b[1], b[2] - h), (a[0], a[1], a[2] - h)), NOSING)


def stairs(garden, mesh, physical):
    start, finish = Vector(FLIGHT_START[:2]), Vector(FLIGHT_END[:2])
    direction = (finish - start).normalized()
    distance = (finish - start).length
    rise = FLIGHT_START[2] - FLIGHT_END[2]
    step_count = ceil(rise / .16)
    pitch = .38
    inset = (distance - pitch * step_count) * .5
    landings = [(0, inset, FLIGHT_START[2])]
    for i in range(step_count):
        landings.append((inset + pitch * i, inset + pitch * (i + 1), FLIGHT_START[2] - rise * (i + 1) / step_count))
    landings.append((inset + pitch * step_count, distance, FLIGHT_END[2]))
    frame = garden.Frame(start, direction)
    for n, (a, b, height) in enumerate(landings):
        mesh.prism(frame.rect(0, (a+b)/2, WALK_WIDTH, b-a+.007), height-.14, height, SURFACE)
        if not physical and 0 < n < len(landings) - 1:
            mesh.polygon(frame.rect(0, a+.035, WALK_WIDTH-.03, .07), height+.004, NOSING)
    return landings


def style():
    output = {}
    for label,rgb in ((SURFACE,(.45,.412,.348)),(NOSING,(.57,.529,.447))):
        m = bpy.data.materials.new(label)
        m.use_nodes = True
        sh = m.node_tree.nodes.get("Principled BSDF")
        sh.inputs["Base Color"].default_value = (*rgb,1)
        sh.inputs["Roughness"].default_value = .86
        output[label] = m
    return output


def combine(source,target,modules,stage,relative,physical):
    doc,raw = modules.helpers.read_glb((source/relative).read_bytes())
    if any(modules.layout.source(doc,i).startswith(ROUTE_NAME) for i in modules.layout.nodes_in_scene(doc)):
        raise ValueError(f"Yellow pedestrian route already present in {relative}")
    scene=bpy.data.scenes.new("Surveyed pedestrian stair route")
    bpy.context.window.scene=scene
    path_mesh=modules.garden.Mesh()
    for points in (FIRST, MAIN, BRANCH):
        floor_ribbon(path_mesh,points,physical)
    flight=stairs(modules.garden,path_mesh,physical)
    mat=None if physical else style()
    ob=path_mesh.object(scene,ROUTE_NAME+("碰撞" if physical else ""),mat)
    ob["layout_source"]="用户标注定向图黄线；对照第31版现有科学馆与初中教学楼碰撞"
    addition=modules.layout.export_scene(scene,stage/("route-col.glb" if physical else "route.glb"),physical=physical)
    if not physical:
        overlay,_=modules.helpers.read_glb(addition)
        doc["materials"].extend(overlay["materials"])
    new_asset=target/relative
    new_asset.parent.mkdir(parents=True,exist_ok=True)
    new_asset.write_bytes(modules.graft(modules.helpers,modules.helpers.write_glb(doc,raw),addition))
    return flight


def generate(source,target,scripts):
    sys.path.insert(0,str(scripts.resolve()))
    from types import SimpleNamespace
    mods=SimpleNamespace(helpers=import_module("rotate-heritage-halls"),layout=import_module("relocate-qingling-square"),
                         garden=import_module("v50-garden"),graft=import_module("connect-heritage-gate").graft)
    target.mkdir(parents=True,exist_ok=False)
    with TemporaryDirectory(dir=target) as d:
        for relative,is_collision in ((MODERN,False),(COLLIDER,True)):
            flight=combine(source,target,mods,Path(d),relative,is_collision)
    metadata=json.loads((source/"landmarks.json").read_text())
    metadata["local_revision"]["annotated_yellow_steps"]={
        "source":"最新定向图的黄线和实测可步行净空",
        "flat_or_graded_pedestrian_centerline":[*FIRST,*MAIN],
        "west_walk_branch":BRANCH, "single_flight_risers":len(flight)-2,
        "top_world":[FLIGHT_START[0],FLIGHT_START[2],-FLIGHT_START[1]],
        "bottom_world":[FLIGHT_END[0],FLIGHT_END[2],-FLIGHT_END[1]],
        "note":"历史投影经过现模型建筑，贴新科学馆东侧与初中教学楼东侧可走空间，标高按既有模型接地拟合",
    }
    (target/"landmarks.json").write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+"\n")
    print("YELLOW_ROUTE",json.dumps(metadata["local_revision"]["annotated_yellow_steps"],ensure_ascii=False),flush=True)


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    for name in ("source","target","scripts"):
        p.add_argument(name,type=Path)
    args=p.parse_args(sys.argv[sys.argv.index("--")+1:])
    generate(args.source,args.target,args.scripts)
