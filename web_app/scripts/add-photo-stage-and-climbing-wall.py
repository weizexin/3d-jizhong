"""Add the photographed stone stage and the small-ball gym's southwest climbing wall."""

from argparse import ArgumentParser
from importlib import import_module
from math import cos, pi, sin
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector


MODERN = "zones/zone_02_campus_modern.glb"
COLLISION = "colliders/campus_collider.glb"
STAGE = "哲生广场 · 石砌舞台与双侧台阶"
SCREEN = "哲生广场 · 舞台显示屏与钢架"
WALL = "小球馆 · 西南外墙攀岩面"
GROUND = 1.62
DECK = GROUND + 1.20
STAGE_X = -233.15
STAGE_Y = 345.4
# The original columns project to X -321.423 m. Cover their façade faces
# without moving the hall or touching the path beyond its roof overhang.
WALL_FACE_X = -321.46
PALETTE = {
    "stage": ("哲生舞台 · 花岗石", "#a6a39a"),
    "edge": ("哲生舞台 · 灰石压边", "#bcbab1"),
    "joint": ("哲生舞台 · 石板阴缝", "#787970"),
    "frame": ("哲生舞台 · 墨绿钢架", "#365451"),
    "display": ("哲生舞台 · 玻璃屏", "#20292a"),
    "blue": ("攀岩墙 · 浅蓝板", "#64889f"),
    "red": ("攀岩墙 · 暖红板", "#ad5f61"),
    "grout": ("攀岩墙 · 板缝", "#414947"),
    "stone": ("攀岩墙 · 浅灰仿岩板", "#a4a49e"),
    "stone_light": ("攀岩墙 · 仿岩石脊", "#b3b2aa"),
    "stone_shadow": ("攀岩墙 · 仿岩侧面", "#868982"),
    "brick": ("攀岩墙 · 红砖边柱", "#9c5748"),
    "gold": ("攀岩墙 · 铜字及岩点", "#be9b4a"),
    "green": ("攀岩墙 · 绿色岩点", "#478963"),
    "pink": ("攀岩墙 · 红色岩点", "#bd6858"),
    "cyan": ("攀岩墙 · 蓝色岩点", "#4088a5"),
    "black": ("攀岩墙 · 深灰岩点", "#465058"),
    "white": ("攀岩墙 · 浅米岩点", "#c9bfaa"),
}


def palette(garden):
    result = {}
    for key, (name, color) in PALETTE.items():
        rgb = tuple(garden.linear(int(color[i:i + 2], 16) / 255) for i in (1, 3, 5))
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        material.diffuse_color = (*rgb, 1)
        shader = material.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = (*rgb, 1)
        shader.inputs["Roughness"].default_value = .43 if key == "display" else .86
        result[key] = material
    return result


def box(mesh, x0, x1, y0, y1, low, high, material):
    plan = [Vector(p) for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    mesh.prism(plan, low, high, material)


def build_stage(scene, garden, materials, physical):
    mesh = garden.Mesh()
    half = 5.9
    # From the first canteen the stone front has a shallow curved bow.
    outline = [Vector((STAGE_X, STAGE_Y - half))]
    outline.extend(Vector((STAGE_X + 3.8 + 2.6 * sin(pi * t / 28), STAGE_Y - half + 2 * half * t / 28))
                   for t in range(29))
    outline.append(Vector((STAGE_X, STAGE_Y + half)))
    mesh.prism(outline, GROUND - .035, DECK, "stage")
    for side in (-1, 1):
        edge = STAGE_Y + side * half
        for step in range(4):
            outer = edge + side * ((4 - step) * .54)
            inner = outer - side * .56
            top = GROUND + .30 * (step + 1)
            box(mesh, STAGE_X + 2.15, STAGE_X + 3.91, min(inner, outer), max(inner, outer),
                GROUND - .035, top, "edge")

    if not physical:
        for a, b in zip(outline[1:-2], outline[2:-1]):
            # Fine vertical joints and continuous coping on the curved fascia.
            delta = b - a
            outward = Vector((delta.y, -delta.x)).normalized()
            edge_a, edge_b = a + outward * .016, b + outward * .016
            mesh.face([(*edge_a, DECK - .16), (*edge_b, DECK - .16),
                       (*edge_b, DECK), (*edge_a, DECK)], "edge")
            q = edge_a + outward * .005
            r = q + delta.normalized() * .011
            mesh.face([(*q, GROUND + .04), (*r, GROUND + .04),
                       (*r, DECK - .17), (*q, DECK - .17)], "joint")
    mesh.object(scene, STAGE, materials)

    rack = garden.Mesh()
    back = STAGE_X + .52
    for side in (-1, 1):
        y = STAGE_Y + side * 5.02
        box(rack, back - .16, back + .36, y - .41, y + .41, DECK, DECK + .42, "stage")
        box(rack, back + .05, back + .30, y - .16, y + .16, DECK, DECK + 4.82, "frame")
        if not physical:
            for height in (.82, 1.51, 2.2, 2.89, 3.58, 4.27):
                box(rack, back + .055, back + .36, y - .24, y + .24,
                    DECK + height, DECK + height + .05, "frame")
    box(rack, back, back + .26, STAGE_Y - 4.91, STAGE_Y + 4.91, DECK + .45, DECK + 4.55, "frame")
    if not physical:
        box(rack, back + .26, back + .285, STAGE_Y - 4.75, STAGE_Y + 4.75,
            DECK + .58, DECK + 4.44, "display")
    rack.object(scene, SCREEN, materials)


def wall_face(mesh, depth, low, high, z0, z1, material):
    mesh.face(((depth, low, z0), (depth, low, z1),
               (depth, high, z1), (depth, high, z0)), material)


def rock(mesh, rng, x, y, z, size, depth, material):
    count = rng.choice((4, 5, 6, 7))
    spin = rng.random() * 2 * pi
    rim = [(x, y + size * rng.uniform(.75, 1.2) * cos(spin + i * 2 * pi / count),
               z + size * rng.uniform(.63, 1.16) * sin(spin + i * 2 * pi / count))
           for i in range(count)]
    tip = (x - depth, y + rng.uniform(-.3, .3) * size, z + rng.uniform(-.35, .35) * size)
    for i, a in enumerate(rim):
        mesh.face((a, rim[(i + 1) % count], tip), material)


def lettering(scene, material):
    font_file = Path("/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc")
    font = bpy.data.fonts.load(str(font_file), check_existing=True)
    basis = Matrix(((0, 0, -1), (-1, 0, 0), (0, 1, 0)))
    for i, glyph in enumerate("攀岩运动"):
        text = bpy.data.curves.new(f"攀岩墙字样 {glyph}", "FONT")
        text.font = font
        text.body = glyph
        text.size = .91
        text.align_x = "CENTER"
        text.align_y = "CENTER"
        text.extrude = .019
        obj = bpy.data.objects.new(text.name, text)
        scene.collection.objects.link(obj)
        obj.matrix_world = Matrix.Translation((WALL_FACE_X - .035, -37.6, 8.72 - i * 1.40)) @ basis.to_4x4()
        obj["source_object"] = "小球馆 · 攀岩运动铜字"
        obj.data.materials.append(material)
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.convert(target="MESH")
        obj.select_set(False)


def build_climbing_wall(scene, garden, materials, physical):
    mesh = garden.Mesh()
    left, right = -39.5, -16.9
    low, high = .18, 10.67
    box(mesh, WALL_FACE_X + .017, -318.27, left, right, low, high, "grout")
    if physical:
        mesh.object(scene, WALL, None)
        return

    # Panel coordinates increase toward screen-left when viewed from outside.
    # Put the red-brick inscription pier at the end nearest positive Three.js Z.
    box(mesh, WALL_FACE_X - .027, WALL_FACE_X + .025, left, -36.1, low, high, "brick")
    strips = [(-36.1, -28.85, "blue"), (-28.85, -21.7, "stone"),
              (-21.7, -20.18, "stripe"), (-20.18, right, "blue")]
    rng = Random(1199)
    for a, b, scheme in strips:
        columns = max(1, round((b - a) / .82))
        for column in range(columns):
            y0, y1 = a + (b - a) * column / columns + .009, a + (b - a) * (column + 1) / columns - .009
            for row in range(13):
                z0, z1 = low + (high - low) * row / 13 + .01, low + (high - low) * (row + 1) / 13 - .01
                color = scheme
                if scheme == "stripe":
                    color = "red" if row % 2 else "blue"
                elif scheme == "blue" and a < -30 and 3 <= row <= 9 and 1 <= column <= 5:
                    color = "red"
                elif scheme == "stone":
                    color = rng.choice(("stone", "stone", "stone_light", "stone_shadow"))
                wall_face(mesh, WALL_FACE_X, y0, y1, z0, z1, color)
                if scheme == "stone":
                    for _ in range(3):
                        rock(mesh, rng, WALL_FACE_X - .012, rng.uniform(y0 + .14, y1 - .14),
                             rng.uniform(z0 + .14, z1 - .14), rng.uniform(.12, .24),
                             rng.uniform(.026, .09), rng.choice(("stone", "stone_light", "stone_shadow")))
                for _ in range(rng.randrange(1, 4)):
                    rock(mesh, rng, WALL_FACE_X - .014, rng.uniform(y0 + .07, y1 - .07),
                         rng.uniform(z0 + .06, z1 - .06), rng.uniform(.035, .10), rng.uniform(.030, .075),
                         rng.choice(("gold", "pink", "green", "blue", "black", "cyan", "white")))
    for y, z, size, material in ((-32.8, 7.8, .50, "white"), (-34, 4.7, .39, "cyan"),
                                 (-31.4, 6.2, .36, "black"), (-30.4, 8.7, .49, "pink"),
                                 (-34.9, 6.65, .48, "green"), (-32.3, 3.6, .43, "gold")):
        rock(mesh, rng, WALL_FACE_X - .017, y, z, size, .15, material)
    mesh.object(scene, WALL, materials)
    lettering(scene, materials["gold"])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.source.resolve() == args.output.resolve():
        raise ValueError("Patch output must be separate from input")
    args.output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    glb = import_module("rotate-heritage-halls")
    layout = import_module("relocate-qingling-square")
    garden = import_module("v50-garden")
    codec = import_module("compact-campus-glb")
    graft = import_module("graft-world-models").append_models
    with TemporaryDirectory(dir=args.output) as folder:
        scratch = Path(folder)
        for physical, relative in ((False, MODERN), (True, COLLISION)):
            base = args.source / relative
            metadata, _ = glb.read_glb(base.read_bytes())
            names = {layout.source(metadata, i) for i in layout.nodes_in_scene(metadata)}
            if {STAGE, SCREEN, WALL} & names:
                raise ValueError(f"Photo features already exist in {relative}")
            scene = bpy.data.scenes.new("实拍构件碰撞" if physical else "实拍构件")
            bpy.context.window.scene = scene
            materials = None if physical else palette(garden)
            build_stage(scene, garden, materials, physical)
            build_climbing_wall(scene, garden, materials, physical)
            addon = scratch / "features.glb"
            layout.export_scene(scene, addon, physical=physical)
            target = args.output / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(graft(codec, base, [addon]))


if __name__ == "__main__":
    main()
