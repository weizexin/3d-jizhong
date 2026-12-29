"""Reset the installed Yunding Road terraces to about 5 m below the canteen."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union


COURT_WIDTH = 15.65
COURT_LENGTH = 28.25
AISLE = 1.3
APRON = .9
PLATFORM_ORIGIN = (-444.1, 232.9)


def court_layout():
    x, y = PLATFORM_ORIGIN
    courts = []
    for row in range(2):
        for column in range(3):
            left = x + APRON + column * (COURT_WIDTH + AISLE)
            bottom = y + APRON + row * (COURT_LENGTH + AISLE)
            courts.append(box(left, bottom, left + COURT_WIDTH, bottom + COURT_LENGTH))
    platform = unary_union(courts).envelope.buffer(APRON, join_style="mitre")
    return platform, courts


class Hillside:
    def __init__(self, campus, sites, walks, levels, ground, main_road, contours):
        self.site_heights = levels
        self.ground = ground
        self.contours = contours
        self.main_road = main_road
        self.pads = {key: site.buffer(.20, join_style="mitre") for key, site in sites.items()}
        self.portal = unary_union([walk.area.buffer(.30) for walk in walks])
        self.paved = unary_union([*self.pads.values(), *(walk.area for walk in walks)])
        self.inside = campus.buffer(-.20)
        self.walks = walks
        self.extent = 32.
        self.upper_shoulder = box(-435., 292.5, -396., 312.)
        grading = self.paved.buffer(self.extent).union(self.upper_shoulder.buffer(10.))
        self.earthworks = (grading.intersection(self.inside)
                           .difference(self.paved).difference(self.main_road))
        self.heights = {}

    def grade(self, xy):
        key = tuple(round(float(v), 5) for v in xy)
        if key not in self.heights:
            self.heights[key] = self.elevation(key)
        return self.heights[key]

    def elevation(self, xy):
        point = Point(xy)
        old = self.ground(*xy)
        if not self.inside.covers(point):
            return old
        # Use the uncut hillside under the existing flights as a continuous base.
        base = max(old, self.contours(*xy))
        value = base
        for key, pad in self.pads.items():
            distance = pad.distance(point)
            target = self.site_heights[key] - 1.2 - .58 * distance
            blend = smooth(1. - distance / self.extent)
            value = max(value, base + max(0., target - base) * blend)

        # Fill the shallow gully between the court's uphill edge and the
        # canteen slope, following the existing drop towards the west.
        x, y = xy
        shoulder = min(31.4, 26.0 + (y - 292.5) * .32) - max(0., -419. - x) * .36
        blend = smooth(1. - self.upper_shoulder.distance(point) / 10.) * smooth((y - 292.5) / 4.)
        value = max(value, base + max(0., shoulder - base) * blend)

        # Pin the ground at the approach edges to each ramp or flight. This
        # keeps the fill below the walk instead of letting it bury a landing.
        route = min(self.walks, key=lambda walk: walk.area.distance(point))
        distance = route.area.distance(point)
        if distance < 6.:
            station = route.line.project(point)
            shoulder = route.level(station) - .16
            toe = max(value, shoulder - .7 * distance)
            value = shoulder + (toe - shoulder) * smooth(distance / 6.)
        road_taper = smooth(self.main_road.distance(point) / 3.)
        # Keep the soil shoulder high at the terrace lip, even where the
        # surveyed campus edge is close. Fade towards the elevation at the toe.
        rim = self.inside.boundary.distance(point)
        toe_distance = min(self.paved.distance(point), self.upper_shoulder.distance(point) + 3.)
        rim_taper = smooth(rim / (toe_distance + .35))
        return max(old, old + (value - old) * road_taper * rim_taper)


def smooth(value):
    t = max(0., min(1., value))
    return t * t * (3. - 2. * t)


def replace(path, output, temporary, hillside, platform, courts, stats, collision):
    source = import_module("regrade-yunding-courts")
    bank = import_module("bed-yunding-courts-into-hillside")
    garden = import_module("v50-garden")
    codec = import_module("compact-campus-glb")
    relocate = import_module("relocate-qingling-square")
    helpers = import_module("rotate-heritage-halls")
    graft = import_module("connect-heritage-gate").graft
    clip = import_module("clip-campus-boundary")
    northwest = import_module("v50-northwest-terrain")

    document, binary = codec.read_glb(path)
    names = (source.LABEL, bank.BANK, bank.RETAIN, bank.STAIR_COLLIDER)
    old = {i for i in relocate.nodes_in_scene(document)
           if relocate.source(document, i).startswith(names)}
    if len(old) not in ((3, 4) if collision else (3,)):
        raise ValueError(f"Unexpected installed court geometry in {path}: {len(old)} nodes")
    relocate.deactivate(document, old)

    scene = bpy.data.scenes.new("Yunding Road terrace grades")
    bpy.context.window.scene = scene
    materials = {entry["name"]: entry for entry in document.get("materials", [])}
    palette = None
    if not collision:
        palette = {}
        for key, name in source.PALETTE.items():
            # The graft reuses the established material by name.
            if name not in materials:
                raise ValueError(f"Missing court material {name}")
            palette[key] = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    surface = source.floor_mesh(garden, northwest, {"matrix": platform}, hillside.walks,
                                hillside.paved, lambda x, y: hillside.grade((x, y)), collision,
                                levels=hillside.site_heights, mark_courts=False)
    if not collision:
        for court in courts:
            points = [Vector(p) for p in list(court.exterior.coords)[:-1]]
            frame, length, width = northwest.sports_frame(
                garden, SimpleNamespace(points=points, center=Vector(court.centroid.coords[0])))
            northwest.basketball(garden, surface, frame, length, width, hillside.site_heights["matrix"])
    surface_name = source.LABEL + ("碰撞" if collision else "")
    source.mark(surface.object(scene, surface_name, palette), surface_name)
    terrain, walls = garden.Mesh(), garden.Mesh()
    bank.terrain(terrain, hillside, collision)
    bank.edge_geometry(walls, hillside, garden, collision)
    palette = None if collision else {key: bank.material(key) for key in bank.COLORS}
    for name, mesh in ((bank.BANK, terrain), (bank.RETAIN, walls)):
        bank.tagged(mesh, scene, name + ("碰撞" if collision else ""), palette, source, collision)
    for obj in scene.objects:
        obj["layout_source"] = "校友补充的六场矩阵，按第三饭堂门前标高减5米及第31版校界收坡"

    addition = temporary / "local.glb"
    bpy.ops.export_scene.gltf(filepath=str(addition), use_active_scene=True, export_extras=True,
        export_animations=False, export_cameras=False, export_lights=False,
        export_materials="NONE" if collision else "EXPORT",
        export_draco_mesh_compression_enable=True, export_draco_position_quantization=18)
    supplement, _ = codec.read_glb(addition)
    for material in supplement.get("materials", []):
        if material["name"] not in materials:
            document.setdefault("materials", []).append(material)
    raw = graft(helpers, codec.write_glb(document, binary), addition.read_bytes())
    addition.write_bytes(raw)
    document, binary = codec.read_glb(addition)
    document, binary = codec.compact(document, binary)
    raw = codec.write_glb(document, binary)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(raw)
    clip.update_stats(stats, output.name, raw, document)


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ("assets", "original_terrain", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    source = import_module("regrade-yunding-courts")
    meta = source.load(args.assets / "landmarks.json")
    canteen = next(record for record in meta["landmarks"] if record["id"] == "third_canteen")
    dining_level = canteen["walk_pos"][1]
    grade = round(dining_level - 5., 2)
    platform, courts = court_layout()

    # Sample the current road and the terrain before its old court openings
    # were cut. Blend the new common terrace into those existing contours.
    ground = source.read_ground(args.assets, exclude=("15 云顶路篮球场",))
    contours = source.read_ground(args.original_terrain, exclude=("10/11/13/15 西北球场",))
    link = ((-384.4, 291.15), (-388.9, 291.05), (-394.4, 290.95))
    walks = [source.Walk("饭堂弯坡至球场台地", link, ground(*link[0]), grade, 1.0, 1.6)]
    campus = Polygon([(x, -z) for x, z in meta["world_bounds"]["campus_outline"]])
    alignment = next(record for record in meta["landmarks"] if record["id"] == "arts_canteen_slope")
    road = alignment["slope_route"]
    main_road = LineString([(x, -z) for x, _, z in road["route"]]).buffer(road["width_m"] / 2)
    hillside = Hillside(campus, {"matrix": platform}, walks, {"matrix": grade}, ground, main_road, contours)
    if not hillside.inside.covers(hillside.paved) or hillside.paved.geom_type != "Polygon":
        raise ValueError("The new court matrix and its approach must join inside the campus")
    if hillside.pads["matrix"].intersects(main_road):
        raise ValueError("The court platform overlaps the road to the third canteen")
    print("PLATFORM", platform.bounds, "COURTS", len(courts), "GRADE", grade, "CANTEEN", dining_level)
    for walk in walks:
        print("APPROACH", walk.label, round(walk.base, 3), round(walk.destination, 3), walk.steps)

    args.output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(dir=args.output) as scratch:
        for relative, collision in ((source.VIS, False), (source.PHYS, True)):
            replace(args.assets / relative, args.output / relative, Path(scratch), hillside,
                    platform, courts, meta["export_stats"], collision)
    marker = next(record for record in meta["landmarks"] if record["id"] == "yunding_basketball")
    cx, cy = platform.centroid.coords[0]
    for key, pos in {
        "position": (cx, grade, -cy),
        "walk_pos": (cx, grade, -cy),
        "camera_pos": (cx - 52., grade + 53., -(cy - 49.)),
        "camera_target": (cx, grade + 1., -cy),
    }.items():
        x, height, z = map(lambda value: round(value, 3), pos)
        marker[key] = [x, height, z]
        marker["blender_" + key] = [x, -z, height]
    marker["description"] = "云顶路半山腰的六块篮球场，三列两排。平台沿第三饭堂长边排布，场坪比饭堂门前低约5米，经弯坡支路连通。"
    marker["survey"]["match"] = "第31版确认图校界及校友补充的六场矩阵"
    marker["survey"].pop("map_dimensions_m", None)
    marker["survey"]["reference_footprints"] = marker["survey"].pop("footprints",
        marker["survey"].get("reference_footprints", []))
    meta["local_revision"]["yunding_terraces"] = {
        "grade_m": grade, "canteen_grade_m": dining_level, "columns": 3, "rows": 2,
        "court_dimensions_m": [COURT_WIDTH, COURT_LENGTH],
        "platform_bounds_blender_xy": [round(v, 2) for v in platform.bounds],
        "court_centres_blender_xy": [list(map(lambda v: round(v, 3), c.centroid.coords[0])) for c in courts],
        "orientation_reference": "third_canteen",
        "boundary_finish": "共同台地接校界坡面及饭堂弯坡支路，临空侧设挡墙压顶和护栏",
    }
    (args.output / "landmarks.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
