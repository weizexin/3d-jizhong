"""Connect the west end of Zhuangyuan Bridge to the west gate asphalt junction."""

from argparse import ArgumentParser
from importlib import import_module
from math import ceil
from pathlib import Path
from random import Random
from struct import pack
import sys
from tempfile import TemporaryDirectory
from zlib import compress, crc32

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from shapely import Polygon, box


GROUND = "校园轮廓 · 近似边界"
ASPHALT = "复核路网 · 沥青路面"
BRIDGE = "v31 · 状元桥桥面与缓坡"
PAVING = "高一学堂 · 状元桥至西门红砖路"
SHOULDER = "高一学堂 · 红砖路桥头草肩"
MODERN = "zones/zone_02_campus_modern.glb"
ACADEMIES = "zones/academies_v50.glb"
HERITAGE = "zones/zone_01_heritage_core.glb"
COLLIDER = "colliders/campus_collider.glb"
WIDTH = 5.0
WEST_CENTER = (-362.77, 100.11)
EAST_CENTER = (-277.42, 96.78)


def read_scene(glb, layout, source, relative, label, temp):
    doc, data = glb.read_glb((source / relative).read_bytes())
    nodes = {i for i in layout.nodes_in_scene(doc) if layout.source(doc, i) == label}
    if not nodes:
        raise ValueError(f"Missing {label} in {relative}")
    scene, objects = layout.embedded_meshes(glb, doc, data, nodes, temp)
    return doc, data, nodes, scene, objects


def surface(objects):
    coords, faces = [], []
    for obj in objects:
        first = len(coords)
        coords.extend(v.co.copy() for v in obj.data.vertices)
        faces.extend([first + index for index in p.vertices] for p in obj.data.polygons)
    return BVHTree.FromPolygons(coords, faces)


def height(bvh, x, z):
    hit, *_ = bvh.ray_cast(Vector((x, -z, 1)), Vector((0, 0, -1)), 2)
    return hit.z if hit is not None else None


def approach_edges(asphalt, bridge, side):
    def find_edge(solid, empty, bvh, z):
        if height(bvh, solid, z) is None or height(bvh, empty, z) is not None:
            return None
        for _ in range(19):
            mid = (solid + empty) * .5
            if height(bvh, mid, z) is None:
                empty = mid
            else:
                solid = mid
        return solid

    west_z = WEST_CENTER[1] + side
    west_x = find_edge(-365., -359., asphalt, west_z)
    if west_x is None:
        raise ValueError(f"Existing asphalt edge not found at Z={west_z:.3f}")
    west_y = height(asphalt, west_x - .035, west_z)

    east_z = EAST_CENTER[1] + side
    east_x = find_edge(-276.8, -278.2, bridge, east_z)
    if east_x is None:
        # At the outside corners the brick apron is slightly wider than the existing bridge toe.
        east_x = EAST_CENTER[0] + .135 * side
        east_y = .244
    else:
        east_y = height(bridge, east_x + .018, east_z)
        east_x += .048
    return (west_x - .055, west_y - .003, west_z), (east_x, east_y - .004, east_z)


def smooth(t):
    t = min(1, max(0, t))
    return t * t * (3 - 2 * t)


def sample(west, east, t):
    distance = (east[0] - west[0]) * t
    west_transition = smooth(distance / 7.5)
    east_transition = smooth((distance - 73) / (east[0] - west[0] - 73))
    return (
        west[0] + (east[0] - west[0]) * t,
        -(west[2] + (east[2] - west[2]) * t),
        west[1] + (-.048 - west[1]) * west_transition + (east[1] + .048) * east_transition,
    )


def make_brick_material(path):
    # One small seamless baked stretcher-bond tile, scaled on the mesh in metres.
    width = height_px = 128
    random = Random(215)
    tones = [[random.randint(-10, 9) for _ in range(4)] for _ in range(4)]
    rows = []
    for y in range(height_px):
        row = bytearray([0])
        course, dy = divmod(y, 32)
        for x in range(width):
            brick, dx = divmod((x + 16 * (course % 2)) % width, 32)
            noise = random.randint(-3, 3)
            if dx < 1 or dy < 1:
                base = (138, 112, 98)
            else:
                shade = tones[course][brick] + (3 if dy < 3 else -4 if dy > 29 else 0)
                base = tuple(channel + shade for channel in (166, 96, 75))
            row.extend(channel + noise for channel in base)
        rows.append(row)

    def chunk(kind, payload):
        return pack(">I", len(payload)) + kind + payload + pack(">I", crc32(kind + payload))

    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", pack(">2I5B", width, height_px, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", compress(b"".join(rows))) + chunk(b"IEND", b""))
    image = bpy.data.images.load(str(path))
    image.pack()
    material = bpy.data.materials.new("高一学堂 · 红陶地砖")
    material.use_nodes = True
    material.diffuse_color = (.38, .14, .09, 1)
    shader = material.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Roughness"].default_value = .92
    tile = material.node_tree.nodes.new("ShaderNodeTexImage")
    tile.image = image
    material.node_tree.links.new(tile.outputs["Color"], shader.inputs["Base Color"])
    return material


def make_object(scene, name, coords, faces, material):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(coords, [], faces)
    if material is not None:
        mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    obj["source_object"] = name
    scene.collection.objects.link(obj)
    return obj


def add_paving(scene, approach, brick, grass, turf):
    strips = ceil(WIDTH / .50)
    stations = ceil((EAST_CENTER[0] - WEST_CENTER[0]) / .65)
    edges = [approach(WIDTH * (i / strips - .5)) for i in range(strips + 1)]
    rows = [[sample(*pair, station / stations) for pair in edges] for station in range(stations + 1)]
    count = strips + 1
    faces = []
    for station in range(stations):
        start = station * count
        for side in range(strips):
            a, b = start + side, start + side + 1
            faces.append((a, b, b + count, a + count))
    obj = make_object(scene, PAVING, [point for row in rows for point in row], faces, brick)
    if brick is not None:
        uvs = obj.data.uv_layers.new(name="Brick UV")
        for loop in obj.data.loops:
            x, y, _ = obj.data.vertices[loop.vertex_index].co
            uvs.data[loop.index].uv = ((x - WEST_CENTER[0]) / .94, (y + WEST_CENTER[1]) / .46)

    # Tie the sloped bridge apron into the surface immediately beside the five-metre walk.
    for side in (0, strips):
        outward = 1 if side == 0 else -1
        support = []
        for row in rows[-23:]:
            x, y, z = row[side]
            step = max(.001, min(1.35, (x - (EAST_CENTER[0] - 14)) * .28))
            other_y = y + outward * step
            terrain = height(turf, x, -other_y)
            base = terrain if terrain is not None else -.070
            support.extend(((x, y, z - .006), (x, other_y, base - .006)))
        faces = [(i, i+2, i+3, i+1) for i in range(0, len(support)-2, 2)]
        if side:
            faces = [face[::-1] for face in faces]
        make_object(scene, SHOULDER + (" · 北侧" if side == 0 else " · 南侧"), support, faces, grass)
    return Polygon([point[:2] for point in (*rows[0], *(row[-1] for row in rows[1:]),
                                            *rows[-1][-2::-1], *(row[0] for row in rows[-2:0:-1]))])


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
    clipper = import_module("clip-campus-boundary")
    codec = import_module("compact-campus-glb")
    graft = import_module("graft-world-models").append_models

    with TemporaryDirectory(dir=args.output) as tmp:
        scratch = Path(tmp)
        _, _, _, _, roads = read_scene(glb, layout, args.source, MODERN, ASPHALT, scratch / "asphalt.glb")
        _, _, _, _, decks = read_scene(glb, layout, args.source, ACADEMIES, BRIDGE, scratch / "bridge.glb")
        asphalt, bridge = surface(roads), surface(decks)
        approach = lambda side: approach_edges(asphalt, bridge, side)
        doc, data, nodes, scene, (ground,) = read_scene(glb, layout, args.source, HERITAGE, GROUND, scratch / "ground.glb")
        turf = surface([ground])
        grass, = [item for item in ground.data.materials if item.name == "校园 · 草木"]
        brick = make_brick_material(scratch / "red-brick.png")
        footprint = add_paving(scene, approach, brick, grass, turf)
        if not 413 < footprint.area < 440:
            raise ValueError(f"Unreasonable five-metre brick path area: {footprint.area:.1f}")
        # Remove the grass face directly under the new paving, including the low asphalt tie-in.
        # Outside this band the terrain and any other materials retain their positions.
        region = box(-2000, -2000, 2000, 2000).difference(footprint)
        replacement = ground.data.copy()
        edit = bmesh.new()
        edit.from_mesh(replacement)
        grass_index, = [i for i, item in enumerate(ground.data.materials) if item == grass]
        target_faces = [face for face in edit.faces
                        if face.material_index == grass_index and len(face.verts) == 3
                        and all(v.co.z > -.12 for v in face.verts)
                        and footprint.intersects(Polygon([v.co.xy for v in face.verts]))]
        if not target_faces:
            raise ValueError("No existing grass surface in the brick paving strip")
        original = [(tuple(v.co.copy() for v in face.verts), face.material_index, face.smooth)
                    for face in target_faces]
        bmesh.ops.delete(edit, geom=target_faces, context="FACES_ONLY")
        known = {tuple(round(c, 6) for c in v.co): v for v in edit.verts}
        for points, material, smooth_face in original:
            for cut in clipper.clip_triangle(list(points), region):
                if len(cut) != 3 or (cut[1] - cut[0]).cross(cut[2] - cut[0]).length < 1e-8:
                    continue
                corners = []
                for point in cut:
                    key = tuple(round(c, 6) for c in point)
                    if key not in known:
                        known[key] = edit.verts.new(point)
                    corners.append(known[key])
                if len(set(corners)) != 3 or edit.faces.get(corners):
                    continue
                face = edit.faces.new(corners)
                face.material_index = material
                face.smooth = smooth_face
        bmesh.ops.delete(edit, geom=[e for e in edit.edges if not e.link_faces], context="EDGES")
        edit.to_mesh(replacement)
        edit.free()
        ground.data = replacement
        layout.deactivate(doc, nodes)
        blend = scratch / "merged.glb"
        for relative, base in ((HERITAGE, glb.write_glb(doc, data)),
                               (COLLIDER, (args.source / COLLIDER).read_bytes())):
            if relative == COLLIDER:
                bpy.data.objects.remove(ground, do_unlink=True)
            addon = scratch / "brick-strip.glb"
            layout.export_scene(scene, addon, physical=relative == COLLIDER)
            blend.write_bytes(base)
            output = args.output / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(graft(codec, blend, [addon]))
        print("红砖路总面积", round(footprint.area, 2), "㎡，有效宽度 5 米，中心两端", approach(0), flush=True)


if __name__ == "__main__":
    main()
