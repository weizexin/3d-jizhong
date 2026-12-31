"""Add basketball paint to the continuous concrete at the flag sports terrace."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
flag = import_module("align-flag-sports-terrace")
LABEL = "升旗台体育区 · 水泥面球场漆"
PAINT = {
    "court_paint": ("升旗台 · 灰绿色球场漆", (.142, .236, .211), .87),
    "key_paint": ("升旗台 · 赭红色罚球区漆", (.341, .176, .137), .88),
}


def paint_areas(scene, centers, level):
    mesh = flag.geometry.Mesh()
    orientation = flag.layout()[0].front
    limit, span = flag.LENGTH * .457, flag.WIDTH * .445
    lane_depth, lane_width = flag.WIDTH * .32, flag.WIDTH * .34
    for x, _, z in centers:
        frame = flag.geometry.Frame(Vector((x, -z)), orientation)
        mesh.polygon(frame.rect(0, 0, limit * 2, span * 2), level + .006, "court_paint")
        for sign in (-1, 1):
            mesh.polygon(frame.rect(sign * (limit - lane_depth / 2), 0, lane_depth, lane_width),
                         level + .011, "key_paint")

    flag.original.TINTS.update(PAINT)
    mesh.object(scene, LABEL, flag.original.materials())


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    metadata = json.loads((args.source / "landmarks.json").read_text(encoding="utf-8"))
    terrace = metadata["local_revision"]["flag_sports_terrace_v26"]
    raw, payload = flag.glb.read_glb((args.source / flag.VISUAL).read_bytes())
    if any(flag.root_name(node) == LABEL for node in raw["nodes"]):
        raise ValueError("The court paint is already present")
    args.output.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=args.output) as temporary:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        paint_areas(scene, terrace["court_centers_xyz"], terrace["floor_y_m"])
        supplement = Path(temporary) / "court-paint.glb"
        flag.exporter.export_scene(scene, supplement)
        paint_asset = supplement.read_bytes()
        paint_data, _ = flag.glb.read_glb(paint_asset)
        raw["materials"].extend(paint_data["materials"])
        result = flag.graft(flag.glb, flag.glb.write_glb(raw, payload), paint_asset)

    destination = args.output / flag.VISUAL
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("xb") as stream:
        stream.write(result)
    terrace["surface"] = "连续水泥底坪上刷灰绿球场漆和赭红罚球区"
    flag.clip.update_stats(metadata["export_stats"], flag.VISUAL.name, result, flag.glb.read_glb(result)[0])
    flag.clip.write_json(args.output / "landmarks.json", metadata)


if __name__ == "__main__":
    main()
