"""Regrade the slope covering the west upper campus road in the v20 mesh."""

from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from shapely import Point, Polygon, STRtree, box, union_all
from shapely.ops import nearest_points


SLOPE = "16–14 文科楼至第三饭堂 · 渐进山坡"
BASE_SLOPE = "14–61 第三饭堂及男生三区 · 山坡"
ROAD = "复核路网 · 沥青路面"
# Blender Y is minus the browser's Z. Only the northern switchback is regraded.
FOCUS = box(-411.5, 284, -391, 315)
SHOULDER = 3.4


def make_road_surface(objects):
    vertices = [v.co.copy() for obj in objects for v in obj.data.vertices]
    triangles = []
    offset = 0
    for obj in objects:
        obj.data.calc_loop_triangles()
        for tri in obj.data.loop_triangles:
            indices = tuple(offset + i for i in tri.vertices)
            points = [vertices[i] for i in indices]
            if min(p.z for p in points) < 16 or max(p.z for p in points) > 26:
                continue
            plan = Polygon([p.xy for p in points])
            if plan.area > 1e-7 and FOCUS.intersects(plan):
                triangles.append((indices, plan))
        offset += len(obj.data.vertices)
    if not triangles:
        raise ValueError("No existing asphalt was found in the switchback")

    surfaces, plans = zip(*triangles)
    bvh = BVHTree.FromPolygons(vertices, surfaces, all_triangles=True)
    tree = STRtree(plans)
    footprint = union_all(plans)

    def height_at(x, y):
        hit, _normal, _index, _distance = bvh.ray_cast(Vector((x, y, 32)), Vector((0, 0, -1)), 18)
        if hit is not None:
            return hit.z
        point = Point(x, y)
        idx = tree.nearest(point)
        nearest, _ = nearest_points(plans[idx], point)
        a, b, c = [vertices[i] for i in surfaces[idx]]
        normal = (b - a).cross(c - a)
        return a.z - (normal.x * (nearest.x - a.x) + normal.y * (nearest.y - a.y)) / normal.z

    return footprint, height_at


def regrade(obj, footprint, road_height, clipper):
    levels = (0, .45, 1.05, 1.9, SHOULDER)
    zones = [footprint if width == 0 else footprint.buffer(width, quad_segs=3) for width in levels]
    zones = [zone.intersection(FOCUS) for zone in zones]
    bands = [zones[0], *(outer.difference(inner) for inner, outer in zip(zones, zones[1:]))]
    source = obj.data
    source.calc_loop_triangles()
    if source.uv_layers or source.color_attributes:
        raise ValueError("Unexpected textured slope")
    points = [v.co.copy() for v in source.vertices]
    vertices, faces, materials, indices = [], [], [], {}
    touched, reduction = 0, 0

    def save(triangle, material, adjust=False):
        nonlocal reduction
        face = []
        for vertex in triangle:
            x, y, z = vertex
            if adjust:
                point = Point(x, y)
                spread = max(0, 1 - footprint.distance(point) / SHOULDER)
                taper = min(1, point.distance(FOCUS.boundary) / 2.2)
                weight = spread * spread * (3 - 2 * spread) * taper
                lowered = weight * max(0, z - road_height(x, y) + .075)
                reduction = max(reduction, lowered)
                z -= lowered
            key = tuple(round(v, 6) for v in (x, y, z))
            if key not in indices:
                indices[key] = len(vertices)
                vertices.append(key)
            face.append(indices[key])
        if len(set(face)) == 3:
            faces.append(face)
            materials.append(material)

    for tri in source.loop_triangles:
        coords = [points[i] for i in tri.vertices]
        plan = Polygon([v.xy for v in coords])
        material = source.polygons[tri.polygon_index].material_index
        if not zones[-1].intersects(plan) or plan.area < 1e-7:
            save(coords, material)
            continue

        touched += 1
        surround = plan.difference(zones[-1])
        for piece in clipper.clip_triangle(coords, surround):
            save(piece, material)
        for band in bands:
            for piece in clipper.clip_triangle(coords, band):
                save(piece, material, adjust=True)

    if not touched or reduction < 2:
        raise ValueError(f"Expected the measured high slope overlap, got {touched} faces and {reduction:.2f} m")
    mesh = bpy.data.meshes.new(SLOPE + " · 西侧校道顺坡")
    mesh.from_pydata(vertices, [], faces)
    for material in source.materials:
        mesh.materials.append(material)
    for face, material in zip(mesh.polygons, materials):
        face.material_index = material
        face.use_smooth = True
    mesh.update()
    print(f"修整校道旁 {touched} 个坡面三角形，最大下调 {reduction:.2f} 米", flush=True)
    return mesh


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
    clipper = import_module("clip-campus-boundary")
    codec = import_module("compact-campus-glb")
    graft = import_module("connect-heritage-gate").graft

    with TemporaryDirectory(dir=args.output) as tmp:
        scratch = Path(tmp)
        # Use the original asphalt in both layers, so the repaired slope follows the same grade.
        road, road_bytes = glb.read_glb((args.source / "zones/zone_02_campus_modern.glb").read_bytes())
        road_nodes = {i for i in layout.nodes_in_scene(road) if layout.source(road, i) == ROAD}
        _, road_objects = layout.embedded_meshes(glb, road, road_bytes, road_nodes, scratch / "road.glb")
        footprint, height = make_road_surface(road_objects)

        for physical, path in ((False, "zones/academies_v50.glb"),
                               (True, "colliders/academies_v50_collider.glb")):
            doc, data = glb.read_glb((args.source / path).read_bytes())
            labels = {SLOPE, BASE_SLOPE + ("碰撞" if physical else "台地")}
            nodes = {i for i in layout.nodes_in_scene(doc) if layout.source(doc, i) in labels}
            if len(nodes) != len(labels):
                raise ValueError(f"Expected both overlapping terrain layers in {path}")
            scene, objects = layout.embedded_meshes(glb, doc, data, nodes, scratch / "slope.glb")
            for obj in objects:
                obj.data = regrade(obj, footprint, height, clipper)
            patch = layout.export_scene(scene, scratch / "graded.glb", physical=physical)
            layout.deactivate(doc, nodes)
            merged = scratch / "merged.glb"
            merged.write_bytes(graft(glb, glb.write_glb(doc, data), patch))
            target = args.output / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(codec.write_glb(*codec.compact(*codec.read_glb(merged))))


if __name__ == "__main__":
    main()
