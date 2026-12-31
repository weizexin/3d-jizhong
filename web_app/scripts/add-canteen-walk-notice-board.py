"""Add the photographed green-tiled notice board at a surveyed canteen walk site."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


BOARD = "男一至二饭 · 绿瓦宣传栏"
VISUAL = "zones/zone_02_campus_modern.glb"
COLLISION = "colliders/campus_collider.glb"
COLORS = {
    "brick": "#9f6152",
    "stone": "#d0c5aa",
    "frame": "#807567",
    "roof": "#3d6751",
    "ridge": "#315240",
    "poster": "#d6d9ce",
    "blue": "#52809a",
    "red": "#a96860",
    "paper": "#eceadf",
    "green": "#618371",
    "planting": "#667f48",
    "soil": "#7c775d",
}


def materials(garden):
    result = {}
    for key, color in COLORS.items():
        rgb = tuple(garden.linear(int(color[i:i + 2], 16) / 255) for i in (1, 3, 5))
        material = bpy.data.materials.new(BOARD + " · " + key)
        material.use_nodes = True
        material.diffuse_color = (*rgb, 1)
        bsdf = material.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = (*rgb, 1)
        bsdf.inputs["Roughness"].default_value = .85
        result[key] = material
    return result


def draw(mesh, garden, site, visual):
    front = Vector((site["front_xz"][0], -site["front_xz"][1])).normalized()
    mid = Vector((site["center_xz_m"][0], -site["center_xz_m"][1]))
    axis = Vector((front.y, -front.x))
    width = site["width_m"]
    low_base, high_base = site["base_y_m"]
    bays = 3
    span = width / bays
    rng = Random(24)

    def point(u, v, y):
        x, z = mid + axis * u + front * v
        return Vector((x, z, y + low_base + (high_base - low_base) * (u / width + .5)))

    def slab(u0, u1, v0, v1, low, high, surface):
        # The four top and bottom corners share the same measured longitudinal slope.
        corners = ((u0, v0), (u1, v0), (u1, v1), (u0, v1))
        lower, upper = [[point(u, v, elevation) for u, v in corners] for elevation in (low, high)]
        mesh.face(upper, surface)
        mesh.face(lower[::-1], surface)
        for i in range(4):
            j = (i + 1) % 4
            mesh.face((lower[i], lower[j], upper[j], upper[i]), surface)

    # Tie the high-lane verge into the lawn on the low side of the slope.
    profile = [(-width / 2 - 3.2, -.18), (-width / 2 - .95, low_base - .08),
               (width / 2 + .88, high_base - .08), (width / 2 + 3.25, -.18)]
    sections = []
    for u, y in profile:
        height = low_base + (high_base - low_base) * (u / width + .5)
        sections.append([point(u, offset, top - height) for offset, top in
                         ((1.78, y + .02), (.50, y), (-.78, y - .018), (-4.8, -.19))])
    for a, b in zip(sections, sections[1:]):
        for k, finish in enumerate(("stone", "planting", "soil")):
            mesh.face([a[k + 1], b[k + 1], b[k], a[k]], finish)

    for index in range(bays + 1):
        u = -width / 2 + span * index
        slab(u - .23, u + .23, -.27, .30, -.10, 2.34, "brick")
        slab(u - .28, u + .28, -.30, .36, -.11, .24, "stone")
    for index in range(bays):
        left = -width / 2 + span * index + .23
        right = left + span - .46
        slab(left, right, -.13, .16, .58, 2.13, "stone")
        if not visual:
            continue
        slab(left + .115, right - .115, .159, .188, .68, 2.03, "frame")
        slab(left + .18, right - .18, .186, .202, .74, 1.97, "poster")
        slab(left + .28, right - .28, .201, .212, 1.72, 1.90, "blue")
        for col in range(4):
            u0 = left + .30 + (right - left - .60) * col / 4
            u1 = left + .30 + (right - left - .60) * (col + 1) / 4 - .06
            slab(u0, u1, .201, .212, 1.17, 1.62, rng.choice(("blue", "red", "green")))
            for height in (.90, .97, 1.04, 1.11):
                slab(u0, u1, .201, .212, height - .026, height, "paper")

    if visual:
        left, right = -width / 2 - .46, width / 2 + .46
        slab(left, right, -.66, .70, 2.21, 2.31, "stone")
        for v, height in ((-.68, 2.32), (.70, 2.32)):
            surface = [point(left, 0, 2.78), point(right, 0, 2.78),
                       point(right, v, height), point(left, v, height)]
            mesh.face(surface[::-1] if v < 0 else surface, "roof")
        garden.tube(mesh, point(left, 0, 2.78), point(right, 0, 2.78), .065, "ridge", 9)
        for k in range(1 + round((right - left) / .19)):
            u = min(right, left + .19 * k)
            for v in (-.68, .70):
                garden.tube(mesh, point(u, 0, 2.77), point(u, v, 2.34), .041, "roof", 6)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("site", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scripts", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.source.resolve() == args.output.resolve():
        raise ValueError("Use separate inputs and outputs")
    sys.path.insert(0, str(args.scripts))
    codec = import_module("compact-campus-glb")
    graft = import_module("graft-world-models").append_models
    exporter = import_module("relocate-qingling-square")
    garden = import_module("v50-garden")
    site = json.loads(args.site.read_text())
    args.output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output) as folder:
        asset = Path(folder) / "board.glb"
        for relative in (VISUAL, COLLISION):
            visual = relative == VISUAL
            scene = bpy.data.scenes.new(BOARD)
            bpy.context.window.scene = scene
            mesh = garden.Mesh()
            draw(mesh, garden, site, visual)
            mesh.object(scene, BOARD, materials(garden) if visual else None)
            exporter.export_scene(scene, asset, physical=not visual)
            target = args.output / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(graft(codec, args.source / relative, [asset]))


if __name__ == "__main__":
    main()
