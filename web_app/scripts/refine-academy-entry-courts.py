"""Fit stone forecourts and paired pilasters to the surveyed academy doorways."""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil, floor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from shapely import Point, Polygon, box, constrained_delaunay_triangles, get_parts
from shapely.affinity import scale


ASSETS = ("zones/academies_v50.glb", "colliders/academies_v50_collider.glb")
COLLECTION = "12  湖畔 · 教学区与场馆"


def polygons(shape):
    return [part for part in get_parts(shape) if part.geom_type == "Polygon" and part.area > 1e-8]


def emit(mesh, frame, area, level, finish):
    for polygon in polygons(area):
        for triangle in get_parts(constrained_delaunay_triangles(polygon)):
            ring = list(triangle.exterior.coords)[:-1]
            pts = [frame.point(u, d, level(u, d)) for u, d in ring]
            if (pts[1] - pts[0]).cross(pts[2] - pts[0]).z < 0:
                pts.reverse()
            mesh.face(pts, finish)


def paving(geometry, frame, settings, scene, physical, mats):
    label, width, toe, end, first, last, tile_w, tile_d = settings
    half = width / 2
    chamfer = .72
    pad = Polygon([
        (-half, toe), (half, toe), (half, end - chamfer),
        (half - chamfer, end), (-half + chamfer, end), (-half, end - chamfer),
    ])
    planting = None
    if label == "高二学堂":
        planting = scale(Point(5.63, 6.72).buffer(1, quad_segs=16), 2.63, 1.91)
    footprint = pad if planting is None else pad.difference(planting)

    def height(_u, d):
        travel = min(1, max(0, (d - toe) / (end - toe)))
        return first + travel * (last - first)

    mesh = geometry.Mesh()
    emit(mesh, frame, footprint, height, "joint")
    if not physical:
        grout = .010
        tones = ("stone", "stone", "stone", "shade", "light")
        for row in range(floor(toe / tile_d), ceil(end / tile_d)):
            for col in range(floor(-half / tile_w), ceil(half / tile_w)):
                u, d = col * tile_w, row * tile_d
                tile = box(u + grout, d + grout, u + tile_w - grout, d + tile_d - grout)
                tone = tones[(col * 17 + row * 11) % len(tones)]
                emit(mesh, frame, tile.intersection(footprint),
                     lambda a, b: height(a, b) + .006, tone)

    # The side and outer grass seams descend to the site's pre-existing
    # low model grade. No transition is placed over the three original risers.
    shoulder_width = 1.90
    outside = pad.buffer(shoulder_width, quad_segs=2).intersection(
        box(-half - 2, toe, half + 2, end + 2)
    )
    shoulder = outside.difference(pad)

    def turf_level(u, d):
        # Set the outer end just under the visual ground in both export layers.
        feather = min(1, pad.distance(Point(u, d)) / shoulder_width)
        datum = -.18 if physical else -.09
        return height(u, d) * (1 - feather) + datum * feather - .013

    for u in range(floor(-half - 2), ceil(half + 2)):
        for d in range(floor(toe), ceil(end + 2)):
            emit(mesh, frame, shoulder.intersection(box(u, d, u + 1, d + 1)), turf_level, "turf")
    obj = mesh.object(scene, f"{label} · 正门灰石板前场", None if physical else mats)
    obj["source_collection"] = COLLECTION
    obj["layout_source"] = "正门实拍、已发布台阶与前场断面"


def pilasters(geometry, facade, frame, second_year, scene, mats):
    mesh = geometry.Mesh()
    floor_y, cap, face = (.59, 7.15, -.02) if second_year else (.61, 7.89, -.60)
    inner, outer = (3.14, 8.12) if second_year else (3.68, 6.08)
    for side in (-1, 1):
        for station in (inner + .64, outer + .62):
            x = side * station
            facade.exposed_stone(mesh, frame, x, face + .025, floor_y + .16, cap - .15, .37, .25)
            mesh.prism(frame.rect(x, face + .055, .52, .35), floor_y, floor_y + .17, "stone_cool")
            mesh.prism(frame.rect(x, face + .055, .52, .35), cap - .17, cap, "stone_cool")
    label = "高二学堂" if second_year else "高一学堂"
    obj = mesh.object(scene, f"{label} · 正门成对灰石柱", mats)
    obj["source_collection"] = COLLECTION
    obj["layout_source"] = "实拍灰石立柱、柱帽及基座"


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scripts", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.source.resolve() == args.output.resolve():
        raise ValueError("Use a new output directory")
    args.output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(args.scripts))
    glb = import_module("rotate-heritage-halls")
    layout = import_module("relocate-qingling-square")
    codec = import_module("compact-campus-glb")
    graft = import_module("graft-world-models").append_models
    geometry = import_module("v50-garden")
    lanxi = import_module("v50-lanxi")
    facade = import_module("refine-academy-waterfront")
    landmarks = json.loads((args.source / "landmarks.json").read_text())
    gates = {entry["id"]: entry for entry in landmarks["landmarks"] if entry["id"] in ("grade_one", "junior_academy")}
    if len(gates) != 2:
        raise ValueError("Expected both academy door landmarks")

    mats = {key: lanxi.material("两座学堂前场 · " + title,
                              tuple(geometry.linear(int(color[i:i + 2], 16) / 255) for i in (0, 2, 4)),
                              .90) for key, (title, color) in {
        "stone": ("浅灰花岗岩铺板", "b5b8b2"), "shade": ("灰青铺板", "a9afaa"),
        "light": ("米灰铺板", "c2c1b8"), "joint": ("灰石拼缝", "858c87"),
        "stone_cool": ("灰石柱脚与柱帽", "aeb4b1"),
    }.items()}
    # Match the model's adjacent grass, independent of the photo exposure.
    heritage, _ = glb.read_glb((args.source / "zones/zone_01_heritage_core.glb").read_bytes())
    grass = next(item["pbrMetallicRoughness"] for item in heritage["materials"] if item["name"] == "校园 · 草木")
    mats["turf"] = lanxi.material("两座学堂前场 · 门前草地接坡",
                                    grass["baseColorFactor"][:3], grass["roughnessFactor"])
    settings = {
        "grade_one": ("高一学堂", 25.2, 2.35, 8.80, .253, .201, .96, .96),
        "junior_academy": ("高二学堂", 23.0, 1.88, 8.60, .261, .259, 1.05, .74),
    }
    with TemporaryDirectory(dir=args.output) as tmp:
        for physical, relative in zip((False, True), ASSETS):
            scene = bpy.data.scenes.new("学堂前场碰撞" if physical else "学堂实拍前场")
            bpy.context.window.scene = scene
            target = args.source / relative
            doc, _ = glb.read_glb(target.read_bytes())
            if any("正门灰石板前场" in layout.source(doc, i) for i in layout.nodes_in_scene(doc)):
                raise ValueError("The stone forecourts are already present")
            for key, definition in settings.items():
                frame = facade.entrance_frame(geometry, gates[key], 1)
                paving(geometry, frame, definition, scene, physical, mats)
                if not physical:
                    pilasters(geometry, facade, frame, key == "junior_academy", scene, mats)
            addon = Path(tmp) / "entry-courts.glb"
            layout.export_scene(scene, addon, physical=physical)
            out = args.output / relative
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(graft(codec, target, [addon]))
            print(f"Updated {relative}", flush=True)


if __name__ == "__main__":
    main()
