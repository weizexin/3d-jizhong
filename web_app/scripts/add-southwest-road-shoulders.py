"""Add short terrain shoulders along the two surveyed southwest road cut edges."""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


GROUND = "校园轮廓 · 近似边界"
MATERIAL = "校园 · 草木"
ASPHALT = "复核路网 · 沥青路面"
SPANS = (
    ("西门顺弯后段", (14, 15), -326.5, -287.0),
    ("学堂南侧后环路", (10, 11), -217.0, -184.8),
)


def station_points(ring, edge_indices, left, right):
    path = []
    for i in edge_indices:
        a, b = ring[i], ring[i + 1]
        if not a.x > b.x:
            raise ValueError("The selected southwest survey edge no longer runs west")
        start_x, end_x = min(a.x, right), max(b.x, left)
        if end_x >= start_x:
            continue
        segment = [a.lerp(b, (x - a.x) / (b.x - a.x)) for x in (start_x, end_x)]
        count = ceil((segment[0] - segment[1]).length / .65)
        path.extend(segment[0].lerp(segment[1], s / count) for s in range(count))
    if not path:
        raise ValueError("No part of the surveyed southwest span remains")
    path.append(segment[1])
    if abs(path[0].x - right) > .01 or abs(path[-1].x - left) > .01:
        raise ValueError("The selected survey edge no longer covers its pinned road span")
    return path


def geometry_surface(obj):
    return BVHTree.FromPolygons([v.co for v in obj.data.vertices],
                               [p.vertices[:] for p in obj.data.polygons])


def shoulder_mesh(scene, material, label, path, ground, roadway):
    vertices, faces = [], []
    for i, point in enumerate(path):
        a, b = path[max(0, i - 1)], path[min(len(path) - 1, i + 1)]
        tangent = (b - a).normalized()
        # Southwest outward is to the left of the westbound outline in Blender's XY.
        normal = Vector((-tangent.y, tangent.x))
        inner = point - normal * .30
        ray, down = Vector((*inner, 1.5)), Vector((0, 0, -1))
        turf = ground.ray_cast(ray, down, 3)[0]
        road = roadway.ray_cast(ray, down, 3)[0]
        if turf is None and road is None:
            raise ValueError(f"No existing ground to join at {label} {tuple(inner)}")
        grade = turf.z if turf is not None else road.z - .043
        weight = min(1, (path[0] - point).length / 6, (path[-1] - point).length / 6)
        # Overlap the last 0.30 m below the old turf. The outer 0.9 m
        # slopes down gently and the strip tapers into the existing cut at each end.
        for offset, delta in ((-.30, -.012), (.20 * weight, -.016),
                              (1.40 * weight, -.055), (2.30 * weight, -.23)):
            xy = point + normal * offset
            vertices.append((*xy, grade + delta))
        if i:
            for j in range(3):
                a = (i - 1) * 4 + j
                faces.append((a, a + 4, a + 5, a + 1))
    mesh = bpy.data.meshes.new(label)
    mesh.from_pydata(vertices, [], faces)
    if material is not None:
        mesh.materials.append(material)
    mesh.update()
    obj = bpy.data.objects.new(label, mesh)
    obj["source_object"] = label
    scene.collection.objects.link(obj)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.source.resolve() == args.output.resolve():
        raise ValueError("Use a new output directory")
    args.output.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    glb = import_module("rotate-heritage-halls")
    layout = import_module("relocate-qingling-square")
    codec = import_module("compact-campus-glb")
    graft = import_module("connect-heritage-gate").graft
    campus = json.loads((args.source / "landmarks.json").read_text())["world_bounds"]["campus_outline"]
    ring = [Vector((x, -z)) for x, z in campus]

    with TemporaryDirectory(dir=args.output) as tmp:
        scratch = Path(tmp)
        visual = "zones/zone_01_heritage_core.glb"
        collision = "colliders/campus_collider.glb"
        doc, data = glb.read_glb((args.source / visual).read_bytes())
        target, = [i for i in layout.nodes_in_scene(doc) if layout.source(doc, i) == GROUND]
        road_doc, road_data = glb.read_glb((args.source / "zones/zone_02_campus_modern.glb").read_bytes())
        road_index, = [i for i in layout.nodes_in_scene(road_doc) if layout.source(road_doc, i) == ASPHALT
                       and len(road_doc["meshes"][road_doc["nodes"][i]["mesh"]]["primitives"]) >= 2]
        _, (road,) = layout.embedded_meshes(glb, road_doc, road_data, {road_index}, scratch / "road.glb")
        roadway = geometry_surface(road)
        scene, (ground,) = layout.embedded_meshes(glb, doc, data, {target}, scratch / "outline.glb")
        material, = [item for item in ground.data.materials if item.name == MATERIAL]
        surface = geometry_surface(ground)
        bpy.data.objects.remove(ground, do_unlink=True)
        for label, indices, left, right in SPANS:
            path = station_points(ring, indices, left, right)
            shoulder_mesh(scene, material, label + " · 校道路肩接坡", path, surface, roadway)
        for relative in (visual, collision):
            base = (args.source / relative).read_bytes()
            patch = layout.export_scene(scene, scratch / "shoulders.glb", physical=relative == collision)
            merged = scratch / "merged.glb"
            merged.write_bytes(graft(glb, base, patch))
            output = args.output / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(codec.write_glb(*codec.compact(*codec.read_glb(merged))))


if __name__ == "__main__":
    main()
