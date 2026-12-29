"""Extend Qingling Square to the user's red outline and connect its stair.

Run in Blender:
  --python refit-qingling-plaza-and-stairs.py -- SOURCE_ASSETS OUTPUT_ASSETS SCRIPTS
"""

import argparse
from collections import Counter
from hashlib import sha256
from importlib import import_module
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Matrix, Vector


PLAZA = "庆龄广场 · 红框整场铺地"
PLAZA_BODY = "庆龄广场 · 红框整场基台碰撞"
STAIRS = "庆龄广场 · 校道上行石阶"
STAIR_BODY = "庆龄广场 · 上行石阶通行碰撞"
GUARDS = "庆龄广场 · 边缘护栏"
GUARD_BODY = "庆龄广场 · 边缘护栏碰撞"
FLAG = "庆龄广场 · 台阶上方三面旗"
COPING = "庆龄广场 · 台基地面和收边"
FLAG_PLINTH = "庆龄广场 · 三面旗石台"
FLAG_PLINTH_BODY = "庆龄广场 · 三面旗石台碰撞"
FLAG_BASE_HEIGHT = .22
# In the latest camera view this existing stem stands on the road in front
# of the stair. Clear it explicitly while retaining both flanking trees.
STAIR_CENTRE_TREE = (-128.888, 71.299)

# Rectified from the new screenshot against the old 39.84 x 41.76 m survey slab.
CORNERS = ((-236.2261, 90.35), (-143.8, 90.35), (-143.8, 42.4), (-235.0796, 42.4))
# Cut only the part abutting the latest confirmed old science hall (630760441).
# Between the two ends, the recessed building footprint allows a wider apron.
SOUTH_EDGE = (
    (-235.0796, 42.4), (-188.0, 42.4), (-186.6, 50.8), (-171.7, 50.8),
    (-169.95, 42.4), (-153.30, 42.4), (-152.45, 44.88), (-148.35, 45.3),
    (-147.8, 51.85), (-143.8, 51.95),
)
SCIENCE_APRON_CLEARANCE = 1.2
TOP, BOTTOM = -143.8, -132.6
LOWER, UPPER = -0.028, 2.156
STAIR_Y0, STAIR_Y1 = 59.4, 78.4
TREAD, FLIGHT, REST = .64, 7, 2.24
FRONT = TOP
ROOT_EXCLUSION = (-197.0, FRONT, 90.35)
LOWEST = -0.18

def ease(value):
    value = min(max(value, 0), 1)
    return value * value * (3 - 2 * value)


def south_at(x):
    for (x0, y0), (x1, y1) in zip(SOUTH_EDGE, SOUTH_EDGE[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * min(max((x - x0) / (x1 - x0), 0.0), 1.0)
    return SOUTH_EDGE[-1][1]


def outer_outline():
    return (CORNERS[0], CORNERS[1], *SOUTH_EDGE[::-1])


def height(x, y):
    # The existing mapped square is on the lower, nearly level terrain.
    # Carry its paving through to the newly shown terrace and keep the
    # historic X=-193 through route low at its crossing.
    rim = min(max(min(y - south_at(x), CORNERS[0][1] - y) / 1.4, 0.0), 1.0)
    east = ease((x + 188.5) / 34.5)
    near_roads = (1 - ease((x + 195.5) / 4.3)) * ease((y - 74.0) / 3.1)
    low = -.056 + rim * (.10 - .095 * near_roads)
    return (1 - east) * low + east * UPPER


def segments(lo, hi, size):
    divisions = math.ceil((hi - lo) / size)
    return [lo + (hi - lo) * i / divisions for i in range(divisions + 1)]


class Faces:
    def __init__(self):
        self.vertices = []
        self.indices = {}
        self.polygons = []
        self.styles = []

    def quad(self, points, style=0):
        face = []
        for point in points:
            key = tuple(round(axis, 6) for axis in point)
            if key not in self.indices:
                self.indices[key] = len(self.vertices)
                self.vertices.append(point)
            face.append(self.indices[key])
        self.polygons.append(face)
        self.styles.append(style)

    def box(self, x0, x1, y0, y1, z0, z1, style=0):
        low = ((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0))
        high = ((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))
        self.quad(high, style)
        self.quad(low[::-1], style)
        for i in range(4):
            j = (i + 1) % 4
            self.quad((low[i], low[j], high[j], high[i]), style)

    def emit(self, original, scene, name, palette=()):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.vertices, [], self.polygons)
        mesh.update()
        for mat in palette:
            mesh.materials.append(mat)
        if palette:
            for face, style in zip(mesh.polygons, self.styles):
                face.material_index = style
        return original.new_object(scene, name, mesh)


def plaza_deck(old_expansion, original, scene, is_visual, palette):
    class EntireSquare(old_expansion.Square):
        def point(self, u, v):
            point = super().point(u, v)
            depth_fraction = v / self.depth
            point.y = south_at(point.x) + (CORNERS[0][1] - south_at(point.x)) * depth_fraction
            point.z = height(point.x, point.y)
            return point

        def grids(self):
            us, vs = super().grids()
            narrow_x = [(x - CORNERS[3][0]) / (CORNERS[2][0] - CORNERS[3][0]) * self.width
                        for x, _ in SOUTH_EDGE[1:-1]]
            us = [u for u in us if all(abs(u - anchor) > .09 for anchor in narrow_x)]
            return sorted(us + narrow_x), vs

    square = EntireSquare([Vector(corner) for corner in CORNERS])
    count = old_expansion.build_mesh(scene, square, PLAZA if is_visual else PLAZA_BODY, is_visual)
    # Keep the perimeter slab beneath its paved surface, joining the earlier
    # path in the west and forming an actual raised terrace in the east.
    skirt = Faces()
    outline = outer_outline()
    for low, high in zip(outline, outline[1:] + outline[:1]):
        start, end = Vector(low), Vector(high)
        fractions = segments(0, 1, 1.0 / max((end - start).length, 1))
        if start.x == end.x == FRONT:
            fractions += [(y - start.y) / (end.y - start.y) for y in (STAIR_Y0, STAIR_Y1)]
            fractions.sort()
        for a, b in zip(fractions, fractions[1:]):
            p, q = start.lerp(end, a), start.lerp(end, b)
            if p.x == q.x == FRONT and STAIR_Y0 < (p.y + q.y) / 2 < STAIR_Y1:
                continue
            view_height = -.004 if is_visual else -.007
            zp, zq = height(*p) + view_height, height(*q) + view_height
            skirt.quad(((q.x, q.y, LOWEST), (p.x, p.y, LOWEST),
                        (p.x, p.y, zp), (q.x, q.y, zq)), 0)
    skirt.emit(original, scene, COPING if is_visual else "庆龄广场 · 台地挡墙碰撞", palette)
    return count


def landing_surfaces(faces, x0, x1, z0, z1, is_visual, style):
    # Slope surfaces are used by collision and two short approach aprons.
    offset = 0.0 if is_visual else -0.007
    faces.quad(((x0, STAIR_Y0, z0 + offset), (x1, STAIR_Y0, z1 + offset),
                (x1, STAIR_Y1, z1 + offset), (x0, STAIR_Y1, z0 + offset)), style)


def stairs(original, scene, is_visual, palette):
    meshes = Faces()
    step_z = (UPPER - LOWER) / (2 * FLIGHT)
    first_end = BOTTOM - TREAD * FLIGHT
    rest_end = first_end - REST
    if abs(rest_end - TREAD * FLIGHT - TOP) > .0001:
        raise ValueError("Stair dimensions must meet the terrace")
    landing_surfaces(meshes, BOTTOM, -129.2, LOWER, -0.023, is_visual, 1)
    for index, flight_start in enumerate((BOTTOM, rest_end)):
        zbase = LOWER + index * FLIGHT * step_z
        if is_visual:
            for step in range(FLIGHT):
                x1 = flight_start - TREAD * step
                x0 = x1 - TREAD
                z = zbase + (step + 1) * step_z
                landing_surfaces(meshes, x0, x1, z, z, True, 1)
                # Riser and 45 mm dark nosing strip at every tread edge.
                meshes.quad(((x1, STAIR_Y0, z - step_z), (x1, STAIR_Y1, z - step_z),
                             (x1, STAIR_Y1, z), (x1, STAIR_Y0, z)), 0)
                meshes.quad(((x1 - .045, STAIR_Y0, z + .0015), (x1, STAIR_Y0, z + .0015),
                             (x1, STAIR_Y1, z + .0015), (x1 - .045, STAIR_Y1, z + .0015)), 2)
                for y in (STAIR_Y0, STAIR_Y1):
                    face = ((x1, y, LOWEST), (x0, y, LOWEST), (x0, y, z), (x1, y, z))
                    meshes.quad(face if y == STAIR_Y1 else face[::-1], 0)
        else:
            landing_surfaces(meshes, flight_start - TREAD * FLIGHT, flight_start,
                             zbase + FLIGHT * step_z, zbase, False, 0)
    landing_height = LOWER + FLIGHT * step_z
    landing_surfaces(meshes, rest_end, first_end, landing_height, landing_height, is_visual, 1)
    if is_visual:
        for y in (STAIR_Y0, STAIR_Y1):
            face = ((first_end, y, LOWEST), (rest_end, y, LOWEST),
                    (rest_end, y, landing_height), (first_end, y, landing_height))
            meshes.quad(face if y == STAIR_Y1 else face[::-1], 0)
    meshes.emit(original, scene, STAIRS if is_visual else STAIR_BODY, palette)


def guards(original, scene, is_visual, palette):
    out = Faces()

    def band(start, end, inset, upper, width, thick):
        p, q = Vector(start), Vector(end)
        perp = Vector(inset).normalized() * width * 0.5
        bottom = [p + perp, q + perp, q - perp, p - perp]
        top = [(v.x, v.y, v.z + upper) for v in bottom]
        base = [(v.x, v.y, v.z + upper - thick) for v in bottom]
        out.quad(top)
        out.quad(base[::-1])
        for i in range(4):
            j = (i + 1) % 4
            out.quad((base[i], base[j], top[j], top[i]))

    def rail(p, q, inward):
        if is_visual:
            band(p, q, inward, 1.07, .073, .060)
            band(p, q, inward, .14, .048, .046)
            amount = math.ceil((Vector(q) - Vector(p)).length / .29)
            for i in range(amount + 1):
                base = Vector(p).lerp(Vector(q), i / amount)
                size = .038 if i in (0, amount) else .018
                out.box(base.x - size, base.x + size, base.y - size, base.y + size, base.z, base.z + 1.03)
        else:
            band(p, q, inward, 1.08, .085, 1.08)

    north = CORNERS[0][1] - .09
    xs = segments(-175.5, FRONT - .09, 2.25)
    for a, b in zip(xs, xs[1:]):
        rail((a, north, height(a, north)), (b, north, height(b, north)), (0, -1, 0))
    xs = sorted({*xs, *(x for x, _ in SOUTH_EDGE if xs[0] < x < xs[-1])})
    for a, b in zip(xs, xs[1:]):
        sy0, sy1 = south_at(a) + .09, south_at(b) + .09
        rail((a, sy0, height(a, sy0)), (b, sy1, height(b, sy1)), (sy0-sy1, b-a, 0))
    x = FRONT - .09
    for a, b in ((south_at(x) + .09, STAIR_Y0), (STAIR_Y1, north)):
        ends = segments(a, b, 2.6)
        for p, q in zip(ends, ends[1:]):
            rail((x, p, UPPER), (x, q, UPPER), (-1, 0, 0))
    step_height = (UPPER - LOWER) / (2 * FLIGHT)
    first_end = BOTTOM - TREAD * FLIGHT
    rest_end = first_end - REST
    first_rail_x = BOTTOM - 4 * TREAD
    for y, shift in ((STAIR_Y0 + .08, 1), (STAIR_Y1 - .08, -1)):
        points = ((first_rail_x, LOWER + 4 * step_height),
                  (first_end, LOWER + FLIGHT * step_height),
                  (rest_end, LOWER + FLIGHT * step_height),
                  (TOP, UPPER))
        for (a, za), (b, zb) in zip(points, points[1:]):
            rail((a, y, za), (b, y, zb), (0, shift, 0))
    out.emit(original, scene, GUARDS if is_visual else GUARD_BODY, palette)


def export_geometry(helpers, original, old_expansion, graft, base, rel, physical, temp):
    doc, binary = helpers.read_glb(base)
    active = original.nodes_in_scene(doc)
    if any(original.source(doc, i) == (PLAZA_BODY if physical else PLAZA) for i in active):
        return base
    obsolete = {i for i in active if original.source(doc, i) == (old_expansion.COLLISION if physical else old_expansion.PAVING)}
    if physical:
        scene = bpy.data.scenes.new("Qingling large plaza physics")
    else:
        flags, = (i for i in active if original.source(doc, i) == original.FLAGS)
        scene, (obj,) = original.embedded_meshes(helpers, doc, binary, {flags}, temp / "original-flags.glb")
        palette_names = {mat["name"] for mat in doc["materials"]}
        original.existing_palette(scene, palette_names)
        points = [v.co for v in obj.data.vertices]
        center = Vector(tuple((min(p[i] for p in points) + max(p[i] for p in points))*0.5 for i in (0,1))
                        + (min(p.z for p in points),))
        floor = Vector((-148.1, 74.4, UPPER + FLAG_BASE_HEIGHT))
        obj.data.transform(Matrix.Translation(floor) @ Matrix.Rotation(math.pi/2, 4, "Z") @ Matrix.Translation(-center))
        obj.name = obj["source_object"] = FLAG
        obj["layout_source"] = "现场标注 · 台阶上方旗台"
        obsolete.add(flags)
    original.deactivate(doc, obsolete)
    stone = [old_expansion.material("庆龄广场 · 台基麻灰石", (.420, .414, .389)),
             old_expansion.material("庆龄广场 · 台阶磨面石", (.552, .529, .480)),
             old_expansion.material("庆龄广场 · 台阶防滑条", (.285, .276, .255))] if not physical else []
    metal = [old_expansion.material("庆龄广场 · 护栏深灰金属", (.104, .114, .115))] if not physical else []
    count = plaza_deck(old_expansion, original, scene, not physical, stone)
    stairs(original, scene, not physical, stone)
    plinth = Faces()
    plinth.box(-149.05, -147.15, 71.22, 77.58, UPPER - .02,
               UPPER + FLAG_BASE_HEIGHT - .007 if physical else UPPER + FLAG_BASE_HEIGHT, 0)
    plinth.emit(original, scene, FLAG_PLINTH_BODY if physical else FLAG_PLINTH, stone)
    guards(original, scene, not physical, metal)
    addon = original.export_scene(scene, temp / f"{rel.stem}-new.glb", physical=physical)
    print("PLAZA", rel, count, "paving faces", flush=True)
    return old_expansion.graft_paving(helpers, graft, helpers.write_glb(doc, binary), addon,
                                      PLAZA_BODY if physical else PLAZA)


def inside_new_surface(seed):
    x, y = seed
    x0, x1, y1 = ROOT_EXCLUSION
    plaza_tree = x0 < x < x1 and south_at(x) < y < y1
    stair_tree = FRONT <= x < -129.0 and STAIR_Y0 < y < STAIR_Y1
    return plaza_tree or stair_tree or math.dist(seed, STAIR_CENTRE_TREE) < .55


def roots(world):
    # At this field the roots of the forest meshes are at ground height.
    # Collapse each small cluster of low vertices to one stem center.
    points = set((round(v.x, 3), round(v.y, 3)) for v in world
                 if -207 < v.x < -122 and 36 < v.y < 98 and -.4 < v.z < .3)
    stems = []
    while points:
        group = [points.pop()]
        for point in group:
            linked = [q for q in points if math.dist(point, q) < 1.0]
            points.difference_update(linked)
            group.extend(linked)
        if len(group) >= 3:
            stems.append(tuple(sum(v[i] for v in group)/len(group) for i in (0, 1)))
    return stems


def clear_foliage(helpers, original, graft, base, temp):
    doc, binary = helpers.read_glb(base)
    if doc.get("extras", {}).get("qingling_large_plaza_foliage"):
        return base
    chosen = {i for i in original.nodes_in_scene(doc)
              if doc["nodes"][i].get("extras", {}).get("col_key") == "forest"
              and original.source(doc, i).endswith(("-1_0_0","-2_0_0"))}
    scene, batch = original.embedded_meshes(helpers, doc, binary, chosen, temp / "woods.glb")
    by_name = {original.source(doc, i): i for i in chosen}
    changed = set()
    for obj in batch:
        name = obj.get("source_object", obj.name)
        trees = roots([v.co for v in obj.data.vertices])
        cut = {seed for seed in trees if inside_new_surface(seed)}
        if not cut:
            bpy.data.objects.remove(obj, do_unlink=True)
            continue
        work = bmesh.new()
        work.from_mesh(obj.data)
        counts = Counter()
        discard = []
        for face in work.faces:
            location = face.calc_center_median()
            pos = (location.x, location.y)
            nearest = min(trees, key=lambda center: math.dist(center, pos))
            if nearest in cut and math.dist(nearest, pos) < 6.4:
                counts[nearest] += 1
                discard.append(face)
        if discard:
            bmesh.ops.delete(work, geom=discard, context="FACES")
            work.to_mesh(obj.data)
            obj.data.update()
            obj.name = "庆龄广场移出绿化 · " + name
            changed.add(by_name[name])
        else:
            bpy.data.objects.remove(obj, do_unlink=True)
        work.free()
        print("TREES", name, [(tuple(round(v, 2) for v in center), faces) for center, faces in counts.items()], flush=True)
    doc.setdefault("extras", {})["qingling_large_plaza_foliage"] = True
    original.deactivate(doc, changed)
    main = helpers.write_glb(doc, binary)
    if not changed:
        return main
    original.existing_palette(scene, {m["name"] for m in doc["materials"]})
    addon = original.export_scene(scene, temp / "woods-reduced.glb")
    joined = graft(helpers, main, addon)
    compact = import_module("compact-campus-glb")
    target = temp / "woods-joined.glb"
    target.write_bytes(joined)
    definition, payload = compact.read_glb(target)
    compact_doc, compact_payload = compact.compact(definition, payload)
    return compact.write_glb(compact_doc, compact_payload)


def update_metadata(metadata):
    point, = (entry for entry in metadata["landmarks"] if entry["id"] == "qingling_square")
    positions = {
        "position": (-186.8, 0.08, -66.3),
        "walk_pos": (-148.1, UPPER - .007, -67.9),
        "camera_pos": (-113.8, 47.0, -67.0),
        "camera_target": (-190.0, 1.1, -65.4),
    }
    for key, pos in positions.items():
        point[key] = list(pos)
        point["blender_" + key] = [pos[0], -pos[2], pos[1]]
    point["description"] = "庆龄堂与初中教学楼之间的大广场。庆龄堂侧保留喷泉和环形铺装，旧科学馆一侧由两段宽石阶登上旗杆平台。"
    revision = metadata["local_revision"]["qingling_square"]
    revision.update(paved_outline_blender=list(outer_outline()), paved_dimensions_m=[91.86, 47.95],
                    old_science_footprint=630760441, old_science_buffer_m=SCIENCE_APRON_CLEARANCE,
                    steps={"tread_run_m": round(BOTTOM-TOP, 2), "width_m": STAIR_Y1-STAIR_Y0,
                           "rise_m": round(UPPER-LOWER, 3), "risers": FLIGHT*2,
                           "extent_blender": [[TOP, STAIR_Y0], [BOTTOM, STAIR_Y1]],
                           "flag_top_landing_world": [-148.1, round(UPPER+FLAG_BASE_HEIGHT,3), -74.4]},
                    outline_source="现场标注截图红框，按原39.84×41.76米铺地四角校准")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "destination", "scripts"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    sys.path.insert(0, str(args.scripts.resolve()))
    original = import_module("relocate-qingling-square")
    old_expansion = import_module("expand-qingling-square")
    helpers = import_module("rotate-heritage-halls")
    graft = import_module("connect-heritage-gate").graft
    metadata = json.loads((args.source / "landmarks.json").read_text(encoding="utf-8"))
    args.destination.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(dir=args.destination) as work:
        temp = Path(work)
        for rel in (original.MODERN, original.COLLIDER, original.TREES):
            base = (args.source / rel).read_bytes()
            if rel == original.TREES:
                blob = clear_foliage(helpers, original, graft, base, temp)
            else:
                blob = export_geometry(helpers, original, old_expansion, graft, base, rel, rel == original.COLLIDER, temp)
            dest = args.destination / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(blob)
            if stats := metadata["export_stats"].get(rel.name):
                stats.update(bytes=len(blob), size_mb=round(len(blob)/1048576,3),
                             size_mb_decimal=round(len(blob)/1e6,3), sha256=sha256(blob).hexdigest())
    update_metadata(metadata)
    (args.destination / "landmarks.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2)+"\n",encoding="utf-8")
    print("PLAZA_STAIRS", "run", BOTTOM-TOP, "width", STAIR_Y1-STAIR_Y0, "rise", UPPER-LOWER, flush=True)

if __name__ == "__main__":
    main()
