"""Add the red-brown narrow coping ring around the main pool as a visual-only mesh.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
 --python finish-main-pool-coping.py -- SOURCE_ASSETS OUTPUT_ASSETS

The ring follows the actual main-pool water vertices already present in the
source GLB (oriented rectangle, including the slight survey rotation). It is
offset outward by about 1.0 m and sits slightly above DECK_TOP to avoid
z-fighting. Only zones/zone_02_campus_modern.glb is written.
"""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import atan2, degrees, hypot
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy

COPING = "57 主泳池 · 红褐窄铺面环带"
COPING_WIDTH = 1.0
COPING_RISE = 0.018
COPING_COLOR = (0.33, 0.12, 0.08, 1.0)
COPING_ROUGHNESS = 0.72


def convex_hull(points):
    pts = sorted({(round(x, 5), round(y, 5)) for x, y in points})

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for point in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 1e-9:
            lower.pop()
        lower.append(point)
    upper = []
    for point in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 1e-9:
            upper.pop()
        upper.append(point)
    return lower[:-1] + upper[:-1]


def fit_oriented_rectangle(points):
    """Minimum-area rectangle fitted to the actual water boundary vertices."""
    hull = convex_hull(points)
    if len(hull) < 4:
        raise ValueError(f"Main pool water outline is degenerate: {len(hull)} hull points")
    best = None
    for i in range(len(hull)):
        ax, ay = hull[i]
        bx, by = hull[(i + 1) % len(hull)]
        dx, dy = bx - ax, by - ay
        length = hypot(dx, dy)
        if length < 1e-6:
            continue
        u = (dx / length, dy / length)
        v = (-u[1], u[0])
        us = [x * u[0] + y * u[1] for x, y in hull]
        vs = [x * v[0] + y * v[1] for x, y in hull]
        area = (max(us) - min(us)) * (max(vs) - min(vs))
        if best is None or area < best[0]:
            best = (area, u, v, min(us), max(us), min(vs), max(vs))
    _, u, v, min_u, max_u, min_v, max_v = best
    center = (
        u[0] * (min_u + max_u) / 2 + v[0] * (min_v + max_v) / 2,
        u[1] * (min_u + max_u) / 2 + v[1] * (min_v + max_v) / 2,
    )
    half_u = (max_u - min_u) / 2
    half_v = (max_v - min_v) / 2
    return center, u, v, half_u, half_v, best[0]


def rectangle_corners(center, u, v, half_u, half_v):
    cx, cy = center
    return [
        (cx + u[0] * half_u + v[0] * half_v, cy + u[1] * half_u + v[1] * half_v),
        (cx - u[0] * half_u + v[0] * half_v, cy - u[1] * half_u + v[1] * half_v),
        (cx - u[0] * half_u - v[0] * half_v, cy - u[1] * half_u - v[1] * half_v),
        (cx + u[0] * half_u - v[0] * half_v, cy + u[1] * half_u - v[1] * half_v),
    ]


def oriented_ccw(ring):
    signed = sum(
        ring[i][0] * ring[(i + 1) % len(ring)][1]
        - ring[(i + 1) % len(ring)][0] * ring[i][1]
        for i in range(len(ring))
    )
    return ring if signed > 0 else ring[::-1]


def clip_polygon(subject, clip):
    """Sutherland-Hodgman clip of a convex polygon to a CCW convex boundary."""
    output = list(subject)
    for i in range(len(clip)):
        a, b = clip[i], clip[(i + 1) % len(clip)]
        ex, ey = b[0] - a[0], b[1] - a[1]

        def side(point):
            return ex * (point[1] - a[1]) - ey * (point[0] - a[0])

        source, output = output, []
        if not source:
            break
        for j in range(len(source)):
            p, q = source[j], source[(j + 1) % len(source)]
            sp, sq = side(p), side(q)
            p_in, q_in = sp >= -1e-9, sq >= -1e-9
            if p_in:
                output.append(p)
            if p_in != q_in:
                t = sp / (sp - sq)
                output.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return output


def read_water_outline(layout, helpers, graph, binary, temp):
    pool = import_module("complete-swimming-complex")
    index, = [i for i in layout.nodes_in_scene(graph) if layout.source(graph, i) == pool.POOL_MESH]
    scene, (pool_object,) = layout.embedded_meshes(helpers, graph, binary, {index}, temp / "main-pool-in.glb")
    mesh = pool_object.data
    water_slots = {
        i for i, material in enumerate(mesh.materials)
        if material is not None and material.name == pool.WATER
    }
    if not water_slots:
        raise ValueError("Main pool mesh has no water material faces")
    selected = set()
    for polygon in mesh.polygons:
        if polygon.material_index in water_slots:
            selected.update(polygon.vertices)
    if len(selected) < 4:
        raise ValueError(f"Unexpected main pool water vertex count: {len(selected)}")
    points = [(mesh.vertices[i].co.x, mesh.vertices[i].co.y) for i in selected]
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    # Sanity-check the Three x/z extents after Blender's Y-up to Z-up conversion.
    if not (-307.5 <= min(xs) <= -305.0 and -281.9 <= max(xs) <= -279.6
            and 110.0 <= min(ys) <= 112.5 and 160.0 <= max(ys) <= 162.5):
        raise ValueError(f"Unexpected main pool water extent: x {min(xs):.3f}..{max(xs):.3f}, "
                         f"y {min(ys):.3f}..{max(ys):.3f}")
    return points


def read_deck_boundary(metadata):
    ring = metadata["local_revision"]["swimming_complex"]["site_ring_xz"]
    points = [(x, -z) for x, z in ring[:-1]]
    if len(points) != 4:
        raise ValueError("Expected the four-corner surveyed pool deck ring")
    return oriented_ccw(points)


def build_coping_mesh(points, deck, top):
    center, u, v, half_u, half_v, area = fit_oriented_rectangle(points)
    angle = degrees(atan2(u[1], u[0]))
    print("POOL_COPING_WATER", len(points), "verts", len(convex_hull(points)), "hull",
          "center", (round(center[0], 3), round(center[1], 3)),
          "size", (round(half_u * 2, 3), round(half_v * 2, 3)),
          "angle_deg", round(angle, 3), flush=True)

    inner = rectangle_corners(center, u, v, half_u, half_v)
    outer = rectangle_corners(center, u, v, half_u + COPING_WIDTH, half_v + COPING_WIDTH)
    if all(
        all(
            (deck[(j + 1) % len(deck)][0] - deck[j][0]) * (p[1] - deck[j][1])
            - (deck[(j + 1) % len(deck)][1] - deck[j][1]) * (p[0] - deck[j][0]) >= -1e-6
            for j in range(len(deck))
        )
        for p in outer
    ):
        clipped = False
        strips = []
        for i in range(4):
            j = (i + 1) % 4
            strips.append([inner[i], outer[i], outer[j], inner[j]])
    else:
        clipped = True
        strips = []
        for i in range(4):
            j = (i + 1) % 4
            strip = clip_polygon([inner[i], outer[i], outer[j], inner[j]], deck)
            if len(strip) >= 3:
                strips.append(strip)
        print("POOL_COPING_CLIPPED_TO_DECK", len(strips), "strips", flush=True)

    verts, faces = [], []

    def add_polygon(poly, z):
        start = len(verts)
        for x, y in poly:
            verts.append((x, y, z))
        for k in range(1, len(poly) - 1):
            faces.append((start, start + k, start + k + 1))

    for strip in strips:
        add_polygon(strip, top)

    bottom = top - COPING_RISE
    if not clipped:
        for i in range(4):
            j = (i + 1) % 4
            # Inner skirt faces the water.
            a, b = inner[i], inner[j]
            start = len(verts)
            verts.extend([(a[0], a[1], bottom), (a[0], a[1], top),
                          (b[0], b[1], top), (b[0], b[1], bottom)])
            faces.append((start, start + 1, start + 2, start + 3))
            # Outer skirt faces the deck.
            a, b = outer[i], outer[j]
            start = len(verts)
            verts.extend([(a[0], a[1], bottom), (b[0], b[1], bottom),
                          (b[0], b[1], top), (a[0], a[1], top)])
            faces.append((start, start + 1, start + 2, start + 3))
    else:
        # A clipped band terminates at the surveyed deck boundary; add a thin
        # vertical cap along clip edges that differ from the original ring.
        ring_edges = set()
        for ring in (inner, outer):
            for i in range(4):
                ring_edges.add(tuple(sorted((ring[i], ring[(i + 1) % 4]))))
        for strip in strips:
            for i in range(len(strip)):
                a, b = strip[i], strip[(i + 1) % len(strip)]
                if tuple(sorted((a, b))) in ring_edges:
                    continue
                start = len(verts)
                verts.extend([(a[0], a[1], bottom), (b[0], b[1], bottom),
                              (b[0], b[1], top), (a[0], a[1], top)])
                faces.append((start, start + 1, start + 2, start + 3))

    print("POOL_COPING_MESH", len(verts), "verts", len(faces), "faces",
          "width", COPING_WIDTH, "top", round(top, 3),
          "water_area", round(area, 2), flush=True)
    return verts, faces


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Source assets directory")
    parser.add_argument("destination", type=Path, help="Output assets directory")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.source.resolve() == args.destination.resolve():
        parser.error("Choose a separate output assets directory")

    tool_path = Path(__file__).resolve().parent
    if str(tool_path) not in sys.path:
        sys.path.insert(0, str(tool_path))
    pool = import_module("complete-swimming-complex")
    helpers = import_module("rotate-heritage-halls")
    layout = import_module("relocate-qingling-square")
    codec = import_module("compact-campus-glb")
    graft = import_module("connect-heritage-gate").graft

    metadata = json.loads((args.source / "landmarks.json").read_text(encoding="utf-8"))
    deck = read_deck_boundary(metadata)
    top = pool.DECK_TOP + COPING_RISE
    args.destination.mkdir(parents=True, exist_ok=True)
    output = args.destination / pool.MODERN
    if output.exists() or output.is_symlink():
        raise FileExistsError(output)

    with TemporaryDirectory(dir=args.destination) as handle:
        temp = Path(handle)
        graph, binary = helpers.read_glb((args.source / pool.MODERN).read_bytes())
        if any(layout.source(graph, i) == COPING for i in layout.nodes_in_scene(graph)):
            raise ValueError("Source already contains the main-pool coping mesh")
        water_points = read_water_outline(layout, helpers, graph, binary, temp)
        verts, faces = build_coping_mesh(water_points, deck, top)

        bpy.ops.wm.read_factory_settings(use_empty=True)
        scene = bpy.context.scene
        palette = layout.existing_palette(
            scene, {material["name"] for material in graph["materials"]}, (COPING,)
        )
        material = palette[COPING]
        material.diffuse_color = COPING_COLOR
        material.use_nodes = True
        shader = material.node_tree.nodes["Principled BSDF"]
        shader.inputs["Base Color"].default_value = COPING_COLOR
        shader.inputs["Roughness"].default_value = COPING_ROUGHNESS
        shader.inputs["Metallic"].default_value = 0.0

        mesh = bpy.data.meshes.new(COPING)
        mesh.from_pydata(verts, [], faces)
        mesh.materials.append(material)
        mesh.update()
        obj = layout.new_object(scene, COPING, mesh)
        obj["layout_source"] = "222.jpg 主池红褐色窄铺面环带，按现GLB主池水面线形外扩约1.0m"

        addition_path = temp / "pool-coping.glb"
        addition = layout.export_scene(scene, addition_path, physical=False)
        if COPING not in {entry["name"] for entry in graph["materials"]}:
            added, _ = helpers.read_glb(addition)
            graph["materials"].append(next(
                entry for entry in added["materials"] if entry["name"] == COPING
            ))

        joined = temp / "pool-coping-joined.glb"
        joined.write_bytes(graft(helpers, helpers.write_glb(graph, binary), addition))
        document, payload = codec.read_glb(joined)
        document, payload = codec.compact(document, payload)
        raw = codec.write_glb(document, payload)

        # Verify that the only new active source object is the coping ring.
        active_sources = [layout.source(document, i) for i in layout.nodes_in_scene(document)]
        if active_sources.count(COPING) != 1:
            raise ValueError("Coping mesh is missing from the output scene")
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("xb") as stream:
            stream.write(raw)
        print("POOL_COPING_OUTPUT", output, len(raw), "bytes", flush=True)


if __name__ == "__main__":
    main()
