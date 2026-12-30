"""Detail the library's lake-facing metalwork against its photographed elevation."""
from argparse import ArgumentParser
from collections import defaultdict
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys

import bpy
from mathutils import Vector


TOWER_NAME = "06 图书馆 · 连续阅览楼与临水楼梯塔"
UP = Vector((0, 0, 1))


def mesh_components(primitive):
    """Recover individual bars from the triangle soup, including split normals."""
    graph = defaultdict(set)
    vertices = [tuple(point) for point in primitive["verts"]]
    indices = primitive["indices"]
    for i in range(0, len(indices), 3):
        triangle = [vertices[index] for index in indices[i:i + 3]]
        for a, b in zip(triangle, triangle[1:] + triangle[:1]):
            graph[a].add(b)
            graph[b].add(a)
    while graph:
        frontier = [next(iter(graph))]
        component = set()
        while frontier:
            point = frontier.pop()
            if point not in component:
                component.add(point)
                frontier.extend(graph.pop(point))
        yield [Vector((x, -z, y)) for x, y, z in sorted(component)]


def add_balcony_braces(geometry, mesh, components):
    runs = 0
    for points in components:
        lower = min(point.z for point in points)
        upper = max(point.z for point in points)
        if upper - lower > .07 or all(abs(lower + .021 - height) > .005 for height in (10.26, 13.46, 16.66)):
            continue
        distance, first, last = max(
            ((a - b).to_2d().length, i, j)
            for i, a in enumerate(points)
            for j, b in enumerate(points)
        )
        if distance < 2.6:
            continue
        axis = (points[last] - points[first]).to_2d().normalized()
        ordered = sorted(points, key=lambda point: point.to_2d().dot(axis))
        start = sum(ordered[:len(ordered) // 2], Vector()) / (len(ordered) // 2)
        end = sum(ordered[len(ordered) // 2:], Vector()) / (len(ordered) // 2)
        count = ceil((end - start).length / .42)
        for index in range(count):
            a = start.lerp(end, index / count)
            b = start.lerp(end, (index + 1) / count)
            geometry.tube(mesh, a, b + UP * .285, .013, "rail", 5)
            geometry.tube(mesh, a + UP * .285, b, .013, "rail", 5)
        geometry.tube(mesh, start + UP * .285, end + UP * .285, .014, "rail", 6)
        runs += 1
    if runs != 9:
        raise ValueError(f"Expected three outer rail runs on each of the upper balconies, found {runs}")
    return runs


def add_louver_casings(geometry, mesh, components):
    count = 0
    for points in components:
        top = max(point.z for point in points)
        if all(abs(top - (3.05 + floor * 3.82)) > .004 for floor in range(4)):
            continue
        top_corners = sorted({(point.x, point.y) for point in points if top - point.z < .001})
        if len(top_corners) != 4:
            raise ValueError(f"Unexpected shade-bar top at {top}")
        order = [Vector(point) for point in top_corners]
        anchor = order[0]
        neighbor = min(order[1:], key=lambda point: (point - anchor).length)
        other_side = [point for point in order if point not in (anchor, neighbor)]
        ends = ((anchor + neighbor) * .5, (other_side[0] + other_side[1]) * .5)
        for location, width in ((ends[0], .050), ((ends[0] + ends[1]) * .5, .064), (ends[1], .050)):
            axis = (ends[1] - ends[0]).normalized() * width * .5
            a = Vector((location.x - axis.x, location.y - axis.y, top + .015))
            b = Vector((location.x + axis.x, location.y + axis.y, top + .015))
            geometry.beam(mesh, a, b, .15, .83, "louver")
        count += 1
    if count != 76:
        raise ValueError(f"Expected 76 aligned shade assemblies, found {count}")
    return count


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("measured_geometry", type=Path)
    parser.add_argument("output", type=Path)
    arguments = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if arguments.output.exists():
        raise FileExistsError(arguments.output)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    geometry = import_module("v50-garden")
    library = import_module("v50-library")
    export = import_module("relocate-qingling-square").export_scene

    entries = json.loads(arguments.measured_geometry.read_text())
    materials = {entry["material"]: entry for entry in entries if entry["name"] == TOWER_NAME}
    rails = mesh_components(materials["图书馆 · 深色细密金属栏杆"])
    shades = mesh_components(materials["图书馆 · 浅灰水平遮阳百叶"])
    mesh = geometry.Mesh()
    runs = add_balcony_braces(geometry, mesh, rails)
    bays = add_louver_casings(geometry, mesh, shades)

    scene = bpy.data.scenes.new("Library lake-facing metalwork")
    palette = library.build_materials(geometry.linear)
    details = mesh.object(scene, "图书馆 · 临湖阳台斜撑与遮阳百叶边框", palette)
    details["source_object"] = details.name
    details["layout_source"] = "校友实拍临水塔与回忆录图书馆外景"
    export(scene, arguments.output)
    print(f"Library frontage: {runs} balcony rail runs and {bays} louver frames")


if __name__ == "__main__":
    main()
