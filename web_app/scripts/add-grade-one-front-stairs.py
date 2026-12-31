"""Add the two confirmed Grade One stair rooms beside the front teaching gallery."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import bpy


FILES = ("zones/academies_v50.glb", "colliders/academies_v50_collider.glb")
STAIRS = "高一学堂 · 两处前侧楼梯间"
LEVELS = (.73, 4.28, 7.83)
CENTRES = (-17.51, 17.27)
HALL = 22.94
ENTRY = 25.19
TURN = 28.43
WALL = 30.13
HALF = 2.55
RISERS = 12


def section(mesh, site, q0, q1, r0, r1, bottom, top, material):
    footprint = [site.world(q, r, 0).xy
                 for q, r in ((q0, r0), (q1, r0), (q1, r1), (q0, r1))]
    mesh.prism(footprint, bottom, top, material)


def pair(geo, site, guards, scene, centre, sign, palette):
    visible, collision = geo.Mesh(), geo.Mesh()

    def shape(q0, q1, a, b, bottom, top, material):
        offsets = sorted((centre + sign * a, centre + sign * b))
        for mesh in (visible, collision):
            section(mesh, site, q0, q1, *offsets, bottom, top, material)

    def balustrade(q0, q1, r0, r1, low, high, stairs=False):
        a, b = site.world(q0, centre + sign * r0, low), site.world(q1, centre + sign * r1, high)
        guards.guard(geo, visible, collision, a, b, stairs)

    def flight(a, b, r0, r1, low, high):
        offsets = sorted((centre + sign * r0, centre + sign * r1))
        start, stop = sorted((a, b))
        h1, h2 = (low, high) if a < b else (high, low)
        section(collision, site, start, stop, *offsets,
                [h1 - .24, h2 - .24, h2 - .24, h1 - .24], [h1, h2, h2, h1], "stone")
        for i in range(RISERS):
            q0, q1 = sorted((a + (b-a)*i/RISERS, a + (b-a)*(i+1)/RISERS))
            step = low + (i+1)*(high-low)/RISERS
            section(visible, site, q0, q1, *offsets, step-.25, step, "stone")
            nose = q0 if a < b else q1 - .025
            section(visible, site, nose, nose+.025, *offsets, step-.011, step+.002, "nose")

    for floor, height in enumerate(LEVELS):
        shape(HALL, ENTRY+.009, -HALF, HALF, height-.19, height, "stone")
        if floor == 0:
            balustrade(ENTRY, ENTRY, .15, HALF-.19, height, height)
        if floor == len(LEVELS) - 1:
            balustrade(ENTRY, ENTRY, -HALF+.19, -.15, height, height)

    for low, high in zip(LEVELS, LEVELS[1:]):
        mid = (low+high)/2
        flight(ENTRY, TURN, -HALF+.18, -.15, low, mid)
        flight(TURN, ENTRY, .15, HALF-.18, mid, high)
        shape(TURN-.01, WALL, -HALF, HALF, mid-.21, mid, "stone")
        balustrade(ENTRY, TURN, -.125, -.125, low, mid, True)
        balustrade(TURN, ENTRY, .125, .125, mid, high, True)
        balustrade(ENTRY, TURN, -HALF+.26, -HALF+.26, low, mid, True)
        balustrade(TURN, ENTRY, HALF-.26, HALF-.26, mid, high, True)
        for side in (-1, 1):
            r = side * (HALF-.26)
            balustrade(TURN, WALL-.20, r, r, mid, mid)

    # A closed masonry gable faces the former forecourt, and the open side of
    # each landing joins its own teaching gallery. The wall bands stop above
    # the level-three headroom and stop below the green-tiled eaves.
    shape(WALL-.17, WALL+.14, -HALF, HALF, -.06, 11.24, "brick")
    for side in (-1, 1):
        lo, hi = sorted((side*(HALF-.19), side*(HALF+.095)))
        for start, end in ((HALL+.07, HALL+.49), (26.83, 27.23), (29.43, WALL+.12)):
            shape(start, end, lo, hi, -.06, 11.24, "brick")
        for height in LEVELS:
            shape(HALL+.46, WALL, lo, hi, height-.11, height+.87, "brick")
            shape(HALL+.46, WALL, lo-.022, hi+.022, height+.86, height+.94, "cream")
        shape(HALL+.1, WALL, lo, hi, 10.57, 11.24, "brick")

    for offset in (-2.19, 2.19):
        shape(WALL-.05, WALL+.235, offset-.24, offset+.24, -.06, 11.24, "brick_lit")
    for height in (4.18, 7.73, 10.72):
        shape(WALL+.131, WALL+.221, -HALF+.43, HALF-.43, height, height+.09, "brick_lit")
    for q0, q1, r0, r1 in ((HALL-.26, WALL+.46, -2.90, -2.63),
                           (HALL-.26, WALL+.46, 2.63, 2.90),
                           (WALL+.09, WALL+.62, -2.85, 2.85)):
        section(visible, site, q0, q1, centre+r0, centre+r1, 11.13, 11.32, "cream")
    roof_frame = geo.Frame(site.world((HALL+WALL)/2, centre, 0).xy, site.R.xy)
    geo.roof(visible, roof_frame, WALL-HALL+1.15, 6.18, 11.32, 1.34)
    label = STAIRS + (" · 西北" if sign < 0 else " · 东南")
    visible.object(scene[0], label, palette)
    collision.object(scene[1], label + "碰撞")


def walks(site):
    paths = []
    for centre, sign in zip(CENTRES, (-1, 1)):
        suffix = "西北" if sign < 0 else "东南"
        journeys = []
        def point(q, r, y):
            return site.runtime(q, centre + sign * r, y)
        for level, (low, high) in enumerate(zip(LEVELS, LEVELS[1:]), 1):
            mid = (low+high)/2
            path = [point(20.6, -1.28, low), point(24.33, -1.28, low),
                    point(ENTRY-.19, -1.28, low)]
            path += [point(ENTRY+(TURN-ENTRY)*i/8, -1.28, low+(mid-low)*i/8) for i in range(1, 9)]
            path += [point(29.22, -1.28, mid), point(29.22, 1.28, mid)]
            path += [point(TURN+(ENTRY-TURN)*i/8, 1.28, mid+(high-mid)*i/8) for i in range(1, 9)]
            path += [point(24.26, 1.28, high), point(20.6, 1.28, high)]
            journeys.append(path)
            paths.append({"name": f"{suffix}前梯 {level} 到 {level+1} 楼", "points_xyz_m": path, "tolerance": .22})
        paths.append({"name": f"{suffix}前梯一至三楼连续走测",
                      "points_xyz_m": journeys[0] + journeys[1], "tolerance": .22})
    return paths


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scripts", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    if args.source.resolve() == args.output.resolve():
        raise ValueError("Use a new output directory")
    args.output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(args.scripts))
    glb = import_module("rotate-heritage-halls")
    layout = import_module("relocate-qingling-square")
    codec = import_module("compact-campus-glb")
    graft = import_module("graft-world-models").append_models
    geo = import_module("v50-garden")
    lanxi = import_module("v50-lanxi")
    site = import_module("build-grade-one-courtyard-stairs")
    guards = import_module("complete-academy-guards")
    scene = (bpy.data.scenes.new("高一前梯可见"), bpy.data.scenes.new("高一前梯碰撞"))
    palette = {key: lanxi.material("高一前梯 · " + key, tuple(geo.linear(int(color[i:i+2], 16)/255)
                                 for i in (0, 2, 4)), .85) for key, color in {
        "brick": "a9694b", "brick_lit": "ad684c", "stone": "beb8a8", "nose": "7d786d", "cream": "ded1b7",
        "roof": "376e60", "tile": "4b7967", "ridge": "285448", "steel": "292c2c", "cap": "613b28",
    }.items()}
    for centre, sign in zip(CENTRES, (-1,1)):
        pair(geo, site, guards, scene, centre, sign, palette)
    with TemporaryDirectory(dir=args.output) as folder:
        for physical, relative in enumerate(FILES):
            source = args.source / relative
            doc, _ = glb.read_glb(source.read_bytes())
            if any(layout.source(doc, n).startswith(STAIRS) for n in layout.nodes_in_scene(doc)):
                raise ValueError("The two front stairs are already present")
            output = args.output / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            patch = Path(folder) / "front-stairs.glb"
            layout.export_scene(scene[physical], patch, physical=bool(physical))
            appended = Path(folder) / "appended.glb"
            appended.write_bytes(graft(codec, source, [patch]))
            opened = Path(folder) / "rail-openings.glb"
            cleaner = Path(__file__).resolve().with_name("open-grade-one-front-stairs.mjs")
            subprocess.run(["node", str(cleaner), str(args.scripts.resolve().parent),
                            str(appended), str(opened), "collision" if physical else "visible"], check=True)
            output.write_bytes(codec.write_glb(*codec.compact(*codec.read_glb(opened))))
    (args.output / "front-stair-walks.json").write_text(json.dumps(walks(site), ensure_ascii=False, indent=2)+"\n")


if __name__ == "__main__":
    main()
