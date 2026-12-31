"""Match the second canteen's photographed end wall and connect its existing steps."""

import argparse
import importlib
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


VISUAL = Path("zones/academies_v50.glb")
PHYSICAL = Path("colliders/academies_v50_collider.glb")
FACADE = "55 学生第二餐厅 · 外立面"
BUILDING = "55 学生第二餐厅 · 建筑与步行碰撞"
ROAD = "复核路网 · 沥青路面碰撞"
STEPS_Y = 276.20
DOOR_X = -163.92
END_BAY_X = -159.1
SILL = .28
PAVING = "55 学生第二餐厅 · 三阶门前缓接步道"


def color_material(name, color, linear):
    rgba = (*[linear(int(color[i:i + 2], 16) / 255) for i in (0, 2, 4)], 1)
    material = bpy.data.materials.new("二饭实拍 · " + name)
    material.diffuse_color = rgba
    material.use_nodes = True
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = rgba
    shader.inputs["Roughness"].default_value = .78
    return material


def south_wall(x):
    return 246.1155 + .0579 * (x + 161)


def cut_entrance(obj):
    # Keep the recessed porch and its columns. Only open the innermost wall at the stair axis.
    planes = (
        (Vector((1, -.06325, 0)), DOOR_X - .20 - .06325 * STEPS_Y, 1),
        (Vector((1, -.06325, 0)), DOOR_X + .60 - .06325 * STEPS_Y, -1),
        (Vector((0, 1, 0)), STEPS_Y - 1.30, 1),
        (Vector((0, 1, 0)), STEPS_Y + 1.30, -1),
        (Vector((0, 0, 1)), SILL + .006, 1),
        (Vector((0, 0, 1)), 3.13, -1),
    )
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    for normal, coord, _ in planes:
        bmesh.ops.bisect_plane(bm, geom=[*bm.verts, *bm.edges, *bm.faces],
                               dist=1e-6, plane_co=normal * (coord / normal.length_squared),
                               plane_no=normal)
    faces = [face for face in bm.faces if all(
        sign * (face.calc_center_median().dot(normal) - coord) >= -1e-5
        for normal, coord, sign in planes)]
    bmesh.ops.delete(bm, geom=faces, context="FACES")
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return len(faces)


def replace_rectangular_trim(obj):
    # The existing windows are overlays on a solid wall; remove only the
    # two fittings on the photographed bay so the original masonry stays visible.
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    materials = obj.data.materials
    faces = []
    for face in bm.faces:
        name = materials[face.material_index].name
        point = face.calc_center_median()
        if (("玻璃" in name or "窗框" in name) and -161.55 < point.x < -156.65
                and .8 < point.z < 7.15 and abs(point.y - south_wall(point.x)) < .32):
            faces.append(face)
    bmesh.ops.delete(bm, geom=faces, context="FACES")
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return len(faces)


def round_bay(mesh, ceiling):
    # The circular reveal and frame sit proud of the original red brick.
    radius = .80 if ceiling < 4 else .86
    angles = [2 * math.pi * i / 48 for i in range(48)]
    curve = lambda r: [Vector((END_BAY_X + r * math.cos(a), ceiling + r * math.sin(a))) for a in angles]

    def place(point, off):
        return (point.x, south_wall(point.x) - off, point.y)

    coping = curve(radius + .13)
    jamb = curve(radius)
    glass = curve(radius - .062)
    for i in range(len(angles)):
        j = (i + 1) % len(angles)
        mesh.face((place(coping[i], .089), place(coping[j], .089),
                   place(jamb[j], .145), place(jamb[i], .145)), "trim")
        mesh.face((place(jamb[i], .145), place(jamb[j], .145),
                   place(glass[j], .098), place(glass[i], .098)), "frame")
        mesh.face((place(Vector((END_BAY_X, ceiling)), .096),
                   place(glass[i], .096), place(glass[j], .096)), "glass")
    for x in (END_BAY_X - .33, END_BAY_X + .33):
        span = math.sqrt((radius - .06) ** 2 - (x - END_BAY_X)**2)
        mesh.face((place(Vector((x - .022, ceiling - span)), .112),
                   place(Vector((x + .022, ceiling - span)), .112),
                   place(Vector((x + .022, ceiling + span)), .112),
                   place(Vector((x - .022, ceiling + span)), .112)), "frame")


def surface(objects):
    vertices, faces = [], []
    for obj in objects:
        offset = len(vertices)
        vertices.extend(obj.matrix_world @ vert.co for vert in obj.data.vertices)
        obj.data.calc_loop_triangles()
        faces.extend(tuple(offset + i for i in tri.vertices) for tri in obj.data.loop_triangles)
    terrain = BVHTree.FromPolygons(vertices, faces, all_triangles=True)

    def height(x, y):
        hit = terrain.ray_cast((x, y, 9), (0, 0, -1), 16)[0]
        return hit.z if hit is not None else None

    return height


def ramp_rows(height):
    rows = []
    for n in range(48):
        y = 252.5 + .5 * n
        high = -162.
        low = -167.2 - (y - 252.5) * .19
        if height(high, y) is not None or height(low, y) is None:
            raise ValueError(f"Missing the known road edge at {y}")
        for _ in range(18):
            x = (high + low) / 2
            if height(x, y) is None:
                high = x
            else:
                low = x
        z = height(low, y)
        travel = min(1, max(0, (y - 253.25) / 22.75))
        eased = travel * travel * (3 - 2 * travel)
        drop = 2.03 * travel + .76 * eased
        elevation = max(-.18, z - drop + .018)
        left = high + (.018 if n >= 3 else -.12)
        width = 1.14 + .16 * min(1, travel * 4)
        rows.append((left, left + width, y, elevation))
    return rows


def approach(mesh, rows, physical):
    for a, b in zip(rows, rows[1:]):
        x0, x1, y0, h0 = a
        x2, x3, y1, h1 = b
        mesh.prism([Vector(p) for p in ((x0, y0), (x1, y0), (x3, y1), (x2, y1))],
                   [h0 - .23, h0 - .23, h1 - .23, h1 - .23], [h0, h0, h1, h1], "paving")
    # The existing run of three risers is retained and meets a single short foot landing.
    left, right, y, h = rows[-1]
    mesh.prism([Vector(p) for p in ((left, y - .35), (-167.04, y - .35),
                                  (-167.13, y + 1.20), (left - .22, y + 1.20))],
               h - .12, h + .001, "stone")
    if not physical:
        for x in (DOOR_X - .27,):
            for y0 in (STEPS_Y - 1.33, STEPS_Y + 1.25):
                pts = [Vector((x + dx, y0 + dy)) for dx, dy in ((0, 0), (.13, 0), (.13, .08), (0, .08))]
                mesh.prism(pts, SILL, 3.18, "frame")


def main():
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument("source", type=Path)
    arguments.add_argument("output", type=Path)
    arguments.add_argument("--scripts", type=Path, default=Path(__file__).resolve().parent)
    args = arguments.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.source.resolve() == args.output.resolve():
        raise ValueError("Use a separate output directory")
    args.output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(args.scripts))
    glb = importlib.import_module("rotate-heritage-halls")
    layout = importlib.import_module("relocate-qingling-square")
    codec = importlib.import_module("compact-campus-glb")
    graft = importlib.import_module("graft-world-models").append_models
    garden = importlib.import_module("v50-garden")
    with TemporaryDirectory(dir=args.output) as folder:
        temp = Path(folder)
        doc, binary = glb.read_glb((args.source / "colliders/campus_collider.glb").read_bytes())
        nodes = {i for i in layout.nodes_in_scene(doc) if layout.source(doc, i) == ROAD}
        _, roads = layout.embedded_meshes(glb, doc, binary, nodes, temp / "roads.glb")
        rows = ramp_rows(surface(roads))
        for path, physical in ((VISUAL, False), (PHYSICAL, True)):
            doc, binary = glb.read_glb((args.source / path).read_bytes())
            label = BUILDING if physical else FACADE
            nodes = {i for i in layout.nodes_in_scene(doc)
                     if layout.source(doc, i) in (label, label + " · 北区原面材质细化")}
            if not nodes:
                raise ValueError("The surveyed canteen envelope is missing")
            scene, objects = layout.embedded_meshes(glb, doc, binary, nodes, temp / "canteen.glb")
            trimmed = sum(cut_entrance(obj) for obj in objects)
            if not trimmed:
                raise ValueError("The recessed wall no longer needs its surveyed opening")
            if not physical and not sum(replace_rectangular_trim(obj) for obj in objects):
                raise ValueError("The existing window fittings no longer match the south end bay")
            palette = None if physical else {
                key: color_material(name, color, garden.linear)
                for key, name, color in (("trim", "圆窗浅灰石", "ABA9A1"),
                                         ("frame", "银灰门窗框", "9A9F9D"), ("glass", "圆窗玻璃", "436065"),
                                         ("paving", "素灰步道", "828175"), ("stone", "浅灰石坪", "97968F"))
            }
            geometry = garden.Mesh()
            approach(geometry, rows, physical)
            obj = geometry.object(scene, PAVING + ("碰撞" if physical else ""), palette)
            obj["layout_source"] = "二饭实拍与既有门前三阶、沥青路沿实测"
            if not physical:
                round_windows = garden.Mesh()
                for ceiling in (2.25, 5.7):
                    round_bay(round_windows, ceiling)
                round_windows.object(scene, "55 学生第二餐厅 · 实拍叠列圆窗", palette)
            layout.deactivate(doc, nodes)
            base = temp / "base.glb"
            supplement = temp / "entrance.glb"
            base.write_bytes(glb.write_glb(doc, binary))
            layout.export_scene(scene, supplement, physical)
            target = args.output / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(graft(codec, base, [supplement]))
            print(path, "门洞移除面", trimmed, flush=True)
    metadata = json.loads((args.source / "landmarks.json").read_text())
    entry = next(item for item in metadata["landmarks"] if item["id"] == "student_canteen_two")
    entry["description"] = "生活区两层红砖饭堂，朝男生一区的端墙带上下两扇圆窗。一楼从西侧门前三阶进入。"
    camera = [-156.2, 5.2, -230.8]
    target = [-160.0, 3.6, -247.2]
    for key, point in (("camera_pos", camera), ("camera_target", target)):
        entry[key] = point
        entry["blender_" + key] = [point[0], -point[2], point[1]]
    approach_route = [[round((a + b) / 2, 4), round(h, 4), -y] for a, b, y, h in rows]
    x, y, z = approach_route[0]
    walk = [[x - 1.9, y - .022, z + .4], [x - 1.45, y - .021, z],
            *approach_route, [-167.80, -.18, -276.75], [-167.20, -.18, -277.02],
            [-166.68, .12, -277.02], [-166.20, .28, -277.02], [-165.65, .28, -277.02],
            [-164.0, .28, -277.02], [-162.95, .28, -277.02]]
    metadata.setdefault("local_revision", {})["photo_second_canteen"] = {
        "entry_xz_m": [-167.131, -276.202], "steps": 3, "upper_window_y_m": 5.7,
        "walks": [{"name": "主校道贴边缓接至三阶入门", "points_xyz_m": walk, "tolerance": .23}],
    }
    (args.output / "landmarks.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
