"""Open the lakeside art hall door and join it to the original wooden decking."""

from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Vector


HALL = "湖畔 · 弧形场馆"
BASE = "萧友梅艺术馆 · 馆体临湖木栈道连接基座"
VISUAL_OVERLAYS = {
    "艺术馆 · 通高窄窗和分层腰线",
    "艺术馆 · 弧幕板缝与滨水栏杆",
    "艺术馆 · 分格玻璃与压顶收边",
}
NAME = "萧友梅艺术馆 · 临湖侧门和三级石阶"
VISUAL = Path("zones/zone_02_campus_modern.glb")
PHYSICAL = Path("colliders/campus_collider.glb")

ORIGIN = Vector((-157.05, -205.157, 0))
TANGENT = Vector((4.396, .773, 0)).normalized()
OUTWARD = Vector((TANGENT.y, -TANGENT.x, 0))
UP = Vector((0, 0, 1))
HALF_OPENING = 1.02
FLOOR = 1.01
CUT_BACK = -.72
CUT_FRONT = 1.11
LINTEL = 3.41

PALETTE = {
    "stone": "青石 · 收边",
    "rim": "艺术馆 · 浅米弧形石板",
    "frame": "艺术馆 · 深灰铝",
}


def point(side, run, height=0):
    return ORIGIN + TANGENT * side + OUTWARD * run + UP * height


def rect(left, right, near, far):
    return [point(s, r).to_2d() for s, r in ((left, near), (right, near), (right, far), (left, far))]


def aperture(mesh):
    axes = (
        (TANGENT, -HALF_OPENING, HALF_OPENING),
        (OUTWARD, CUT_BACK, CUT_FRONT),
        (UP, .456, LINTEL),
    )
    limits = [(axis, low + axis.dot(ORIGIN), high + axis.dot(ORIGIN)) for axis, low, high in axes]
    edit = bmesh.new()
    try:
        edit.from_mesh(mesh)

        def near_opening(face):
            for axis, low, high in limits:
                coords = [v.co.dot(axis) for v in face.verts]
                if max(coords) < low - 1e-5 or min(coords) > high + 1e-5:
                    return False
            return True

        if not any(near_opening(face) for face in edit.faces):
            return 0
        for axis, low, high in limits:
            for level in (low, high):
                faces = [face for face in edit.faces if near_opening(face)]
                geometry = set(faces)
                for face in faces:
                    geometry.update(face.verts)
                    geometry.update(face.edges)
                bmesh.ops.bisect_plane(edit, geom=list(geometry), dist=1e-5,
                                       plane_co=axis * level, plane_no=axis)
        cut = []
        for face in edit.faces:
            center = face.calc_center_median()
            if all(low + 1e-5 < center.dot(axis) < high - 1e-5 for axis, low, high in limits):
                cut.append(face)
        if cut:
            bmesh.ops.delete(edit, geom=cut, context="FACES")
            edit.to_mesh(mesh)
            mesh.update()
        return len(cut)
    finally:
        edit.free()


def add_portal(scene, geometry, palette, physical):
    mesh = geometry.Mesh()
    # The far edge is flush with the untouched hall floor. The forward edge
    # sits on the original .49 m deck without changing the promenade grade.
    treads = ((-.75, .49, FLOOR), (.49, .81, .837), (.81, 1.13, .664))
    for near, far, top in treads:
        width = 1.01 if near < .49 else 1.025
        mesh.prism(rect(-width, width, near, far), .446, top, "stone")
    for side in (-1, 1):
        # Reveal pieces line the drilled opening and hide the edge of the old
        # concrete plinth at the threshold. The center remains clear.
        left, right = sorted((side * .925, side * 1.035))
        mesh.prism(rect(left, right, -.40, .59), FLOOR, LINTEL, "rim")
    mesh.prism(rect(-1.035, 1.035, -.4, .57), 3.285, LINTEL + .004, "rim")
    if not physical:
        for side in (-1, 1):
            left, right = sorted((side * .895, side * .929))
            mesh.prism(rect(left, right, .14, .30), FLOOR, 3.291, "frame")
        mesh.prism(rect(-.925, .925, .14, .30), 3.249, 3.291, "frame")
    obj = mesh.object(scene, NAME + ("碰撞" if physical else ""), palette)
    obj["layout_source"] = "用户红框确认临湖侧门；净宽、净高及三级短阶按现模标高估建"
    if physical:
        obj["collider_kind"] = "walkable_surface"


def make_palette(scene, document, layout):
    names = {item["name"] for item in document.get("materials", [])}
    missing = set(PALETTE.values()) - names
    if missing:
        raise ValueError(f"Missing art hall finishes: {missing}")
    used = {material for obj in scene.objects if obj.type == "MESH" for material in obj.data.materials}
    for material in bpy.data.materials:
        if material.name in PALETTE.values() and material not in used:
            material.name = "Unused " + material.name
    palette = layout.existing_palette(scene, names, PALETTE.values())
    return {role: palette[name] for role, name in PALETTE.items()}


def update_asset(source, target, *, modules, physical, scratch):
    source_glb, layout, geometry, codec, graft = modules
    document, binary = source_glb.read_glb(source.read_bytes())
    labels = {HALL, BASE}
    if not physical:
        labels |= VISUAL_OVERLAYS
    selected = {index for index in layout.nodes_in_scene(document) if layout.source(document, index) in labels}
    scene, objects = layout.embedded_meshes(source_glb, document, binary, selected, scratch / "original.glb")
    changed = set()
    for obj in objects:
        name = obj.get("source_object", obj.name)
        count = aperture(obj.data)
        if count:
            changed.add(name)
            obj.name = name
            print(f"{name}：切除侧门面 {count}", flush=True)
        else:
            bpy.data.objects.remove(obj, do_unlink=True)
    if HALL not in changed:
        raise ValueError("Side door no longer intersects the hall wall")
    palette = None if physical else make_palette(scene, document, layout)
    add_portal(scene, geometry, palette, physical)
    layout.deactivate(document, {index for index in selected if layout.source(document, index) in changed})
    patch = layout.export_scene(scene, scratch / "entrance.glb", physical=physical)
    combined = scratch / "combined.glb"
    combined.write_bytes(graft(source_glb, source_glb.write_glb(document, binary), patch))
    data, payload = codec.compact(*codec.read_glb(combined))
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as outfile:
        outfile.write(codec.write_glb(data, payload))


def coordinates(side, run, height):
    world = point(side, run, height)
    return [round(world.x, 5), height, round(-world.y, 5)]


def write_routes(source, output):
    metadata = json.loads((source / "landmarks.json").read_text())
    old_deck = metadata["road_rework_stage"]["local_pedestrian_links"]["lanxi_art_boardwalk"]["centerline_xyz"]
    side_door = [coordinates(0, run, height) for run, height in (
        (3.22, .46), (2.24, .47), (1.28, .48), (1.09, .664), (.68, .837),
        (.22, FLOOR), (-.36, FLOOR), (-1.14, FLOOR), (-2.28, FLOOR), (-3.9, FLOOR),
    )]
    floor_probes = [
        {
            "name": "艺术厅侧门石阶与门槛",
            "point": coordinates(0, run, height),
            "supportPrefix": NAME,
        }
        for run, height in ((1.01, .664), (.67, .837), (.27, FLOOR))
    ]
    spec = {
        "boardwalk": old_deck[::5] + [old_deck[-1]],
        "sideDoor": side_door,
        "floorProbes": floor_probes,
        "floorToleranceM": .22,
        "minimumHeadroomM": 2.04,
    }
    (output / "侧门走测路线.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("scripts", type=Path, nargs="?", default=Path(__file__).resolve().parent)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    args.output.mkdir(exist_ok=False)
    sys.path.insert(0, str(args.scripts.resolve()))
    modules = (
        import_module("rotate-heritage-halls"),
        import_module("relocate-qingling-square"),
        import_module("v50-garden"),
        import_module("compact-campus-glb"),
        import_module("connect-heritage-gate").graft,
    )
    for relative, physical in ((VISUAL, False), (PHYSICAL, True)):
        with TemporaryDirectory(dir=args.output) as directory:
            update_asset(args.source / relative, args.output / relative, modules=modules,
                         physical=physical, scratch=Path(directory))
    write_routes(args.source, args.output)


if __name__ == "__main__":
    main()
