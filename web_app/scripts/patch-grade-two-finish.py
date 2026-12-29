"""Refinish the three existing Grade Two rows in the live campus GLB.

Run under Blender, passing an existing academy asset and a new output path.
Only the main building and centered stair mesh primitives are edited.
"""

from argparse import ArgumentParser
from collections import defaultdict
from copy import deepcopy
from importlib import import_module
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import math
import re
import sys

import bpy
from mathutils import Vector
import numpy as np


BUILDING = "22 高二学堂 · v34"
STAIRS = "22 高二学堂 · 中排回字楼梯与护栏"
CONCRETE = "高二前翼 · 浅色混凝土"
FRONT_CONCRETE = "高一实拍材质 · 高二前翼 · 浅色混凝土 · 网页"
GLAZE = "高二前翼 · 绿瓦 · 网页"
GLASS = "高二前翼 · 深灰玻璃"
RAIL = "高二前翼 · 深色铁栏杆"
CLAY = "高二学堂 · 廊梁赤陶砖"
PAINT = "高二学堂 · 暖白檐廊板底"
GREY = "高二学堂 · 浅灰混凝土基座"
STONE = "高二学堂 · 走廊灰色方砖"
EAVES = "高二学堂 · 米白檐底"
FRAME = "高二学堂 · 深灰窗框"
BALUSTER = "高二学堂 · 廊栏细竖杆"
TILE_SURFACE = "高二学堂 · 青绿瓦"
BRICK = "高二学堂 · 赤陶清水砖"
UP = Vector((0, 0, 1))


def basename(name):
    return re.sub(r"\.\d{3}$", "", name)


def matched_node(graph, name):
    matches = [
        node for node in graph["nodes"] if node.get("extras", {}).get("source_object") == name
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected one mesh for {name}, found {len(matches)}")
    return matches[0]


def isolate(helpers, graph, binary, path):
    subset = deepcopy(graph)
    # Vertex positions are already in the unscaled atlas axes. The original
    # campus root applies its survey calibration once after grafting.
    subset["nodes"] = [matched_node(subset, name) for name in (BUILDING, STAIRS)]
    for node in subset["nodes"]:
        if {"matrix", "rotation", "scale", "translation"} & node.keys():
            raise ValueError(f"Unexpected local transform on {node['name']}")
    subset["scenes"] = [{"nodes": [0, 1]}]
    subset["scene"] = 0
    path.write_bytes(helpers.write_glb(subset, binary))


def solid(name, color, roughness, metal=0.0):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    shader = material.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metal
    return material


def stone_tiles(material):
    # Four square tiles on a repeat, with lightly mottled slabs and thin joints.
    size = 256
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    x = (x + 0.5) / size
    y = (y + 0.5) / size
    rng = np.random.default_rng(121)
    tile_x, tile_y = (x * 2) % 1, (y * 2) % 1
    border = np.minimum(np.minimum(tile_x, 1 - tile_x), np.minimum(tile_y, 1 - tile_y))
    shade = 0.43 + rng.uniform(-0.018, 0.018, (2, 2))[(y * 2).astype(int), (x * 2).astype(int)]
    shade += rng.normal(0, 0.011, (size, size))
    shade += 0.012 * np.sin(x * math.tau * 2) * np.cos(y * math.tau * 2)
    joint = 1 - np.clip((border - 0.0015) / 0.006, 0, 1)
    value = shade * (1 - joint) + 0.63 * joint
    pixels = np.ones((size, size, 4), np.float32)
    pixels[:, :, :3] = value[:, :, None] + [-0.024, 0.005, 0.014]
    image = bpy.data.images.new(STONE, size, size, alpha=False)
    image.colorspace_settings.name = "sRGB"
    image.pixels.foreach_set(pixels.ravel())
    image.update()
    image.file_format = "PNG"
    image.pack()
    tree = material.node_tree
    texture = tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    tree.links.new(texture.outputs["Color"], tree.nodes["Principled BSDF"].inputs["Base Color"])


def finish_axis(obj, polys):
    slab = max(
        (poly for poly in polys if abs(poly.center.z - 4.14) < 0.03 and poly.normal.z > 0.98),
        key=lambda poly: poly.area,
    )
    verts = [obj.data.vertices[i].co for i in slab.vertices]
    long_edge = max(
        (b - a for a, b in zip(verts, verts[1:] + verts[:1]) if abs(b.x - a.x) > 2 * abs(b.y - a.y)),
        key=lambda edge: edge.length_squared,
    )
    long_edge.z = 0
    return long_edge.normalized() * (1 if long_edge.x > 0 else -1)


def source_color(obj, material_name):
    return next(material for material in obj.data.materials if basename(material.name) == material_name)


def materials_for(obj):
    old_glaze = source_color(obj, GLAZE)
    grade_one = source_color(obj, "新校 · 青瓷瓦 · 网页")
    glaze = old_glaze.copy()
    glaze.name = TILE_SURFACE
    glaze_image = next(node.image for node in grade_one.node_tree.nodes if node.type == "TEX_IMAGE")
    next(node for node in glaze.node_tree.nodes if node.type == "TEX_IMAGE").image = glaze_image
    clay = source_color(obj, "新校 · 赤陶砖 · 网页").copy()
    clay.name = CLAY
    # The selection carries one newly aligned UV layer.
    tree = clay.node_tree
    texture = next(node for node in tree.nodes if node.type == "TEX_IMAGE")
    for link in list(texture.inputs["Vector"].links):
        tree.links.remove(link)
    results = {
        CLAY: clay,
        PAINT: solid(PAINT, (0.76, 0.74, 0.68), 0.87),
        GREY: solid(GREY, (0.46, 0.45, 0.42), 0.86),
        STONE: solid(STONE, (0.21, 0.22, 0.23), 0.77),
        EAVES: solid(EAVES, (0.78, 0.63, 0.43), 0.77),
        FRAME: solid(FRAME, (0.023, 0.027, 0.029), 0.59, 0.18),
        BALUSTER: solid(BALUSTER, (0.027, 0.033, 0.040), 0.56, 0.23),
        TILE_SURFACE: glaze,
    }
    stone_tiles(results[STONE])
    return results


def concrete_finish(poly, points, stair):
    if poly.normal.z > 0.96 and 0.23 < poly.center.z < 8.0:
        return STONE
    if poly.normal.z < -0.96 and poly.center.z > 2.8:
        return PAINT
    if not stair and abs(poly.normal.z) < 0.06:
        heights = [point.z for point in points]
        if 0.10 < max(heights) - min(heights) < 0.29:
            if 3.70 < poly.center.z < 4.25 or 7.25 < poly.center.z < 7.76:
                return CLAY
    return GREY


def component_faces(obj, polys):
    linked = defaultdict(list)
    for poly in polys:
        for index in poly.vertices:
            key = tuple(round(value, 5) for value in obj.data.vertices[index].co)
            linked[key].append(poly.index)
    neighbors = defaultdict(set)
    for indices in linked.values():
        first = indices[0]
        neighbors[first].update(indices)
        for index in indices:
            neighbors[index].add(first)
    left = {poly.index for poly in polys}
    while left:
        stack = [min(left)]
        left.difference_update(stack)
        found = []
        while stack:
            current = stack.pop()
            found.append(obj.data.polygons[current])
            new = neighbors[current] & left
            left.difference_update(new)
            stack.extend(sorted(new))
        yield found


def window_boxes(obj, polys):
    for faces in component_faces(obj, polys):
        sides = [face for face in faces if abs(face.normal.z) < 0.1]
        if not sides:
            continue
        normal = max(sides, key=lambda face: face.area).normal.copy()
        normal.z = 0
        normal.normalize()
        along = Vector((-normal.y, normal.x, 0))
        points = [obj.data.vertices[index].co for face in faces for index in face.vertices]
        first, second = [(min(p.dot(axis) for p in points), max(p.dot(axis) for p in points))
                         for axis in (along, normal)]
        low, high = min(p.z for p in points), max(p.z for p in points)
        a, b = first
        depth_min, depth_max = second[0] - 0.021, second[1] + 0.021
        if abs((high - low) - 1.58) > 0.03 or b - a < 1.5 or depth_max - depth_min > 0.35:
            # The repurposed front offices and foyer already have their own frames.
            continue
        width = b - a
        dividers = max(2, round(width / 0.95))
        columns = [a + width * index / dividers for index in range(dividers + 1)]
        horizontal = [(a, b, z - 0.026, z + 0.026) for z in (low, high - 0.40, high)]
        vertical = [(x - 0.026, x + 0.026, low, high) for x in columns]
        for x0, x1, z0, z1 in horizontal + vertical:
            yield [
                along * x + normal * y + UP * z
                for z in (z0, z1)
                for x, y in ((x0, depth_min), (x0, depth_max), (x1, depth_max), (x1, depth_min))
            ]


def railing_boxes(obj, polys):
    original_posts = []
    rails = []
    for faces in component_faces(obj, polys):
        points = [obj.data.vertices[index].co for face in faces for index in face.vertices]
        low, high = min(point.z for point in points), max(point.z for point in points)
        if 0.70 < high - low < 1.25:
            center = sum(points, Vector((0, 0, 0))) / len(points)
            if max((point.xy - center.xy).length for point in points) < 0.15:
                original_posts.append((center, low, high))
        elif 0.03 < high - low < 0.11 and (5.12 < high < 5.32 or 8.66 < high < 8.76):
            sides = [face for face in faces if abs(face.normal.z) < 0.10]
            if not sides:
                continue
            normal = max(sides, key=lambda face: face.area).normal.copy()
            normal.z = 0
            normal.normalize()
            along = UP.cross(normal)
            a, b = min(p.dot(along) for p in points), max(p.dot(along) for p in points)
            first, last = min(p.dot(normal) for p in points), max(p.dot(normal) for p in points)
            if b - a > 1.0 and last - first < 0.17:
                rails.append((along, normal, a, b, (first + last) / 2, low))

    for along, normal, start, end, continued, cap_bottom in rails:
        posts = [
            (center.dot(along), low)
            for center, low, high in original_posts
            if start - 0.08 <= center.dot(along) <= end + 0.08
            and abs(center.dot(normal) - continued) < 0.07
            and abs(high - cap_bottom) < 0.13
        ]
        posts.sort()
        for (left, low_left), (right, low_right) in zip(posts, posts[1:]):
            if not 0.27 < right - left < 1.7 or abs(low_right - low_left) > 0.15:
                continue
            # Only infill spans with posts at both ends; door openings and
            # the dedicated middle stair assembly keep their prior geometry.
            divisions = math.ceil((right - left) / 0.165)
            for index in range(1, divisions):
                t = index / divisions
                position = left + (right - left) * t
                bottom = low_left + (low_right - low_left) * t
                p0, p1 = position - 0.012, position + 0.012
                q0, q1 = continued - 0.012, continued + 0.012
                yield [
                    along * x + normal * y + UP * z
                    for z in (bottom, cap_bottom + 0.012)
                    for x, y in ((p0, q0), (p0, q1), (p1, q1), (p1, q0))
                ]


def add_surfaces(obj, finish_materials, axis):
    stair = obj["source_object"] == STAIRS
    mesh = obj.data
    positions, faces, assignments, uv = [], [], [], []
    sources = [basename(material.name) for material in mesh.materials]
    stone_v = UP.cross(axis)
    glaze_uv = mesh.uv_layers.get("UVMap.001")

    def add(points, material, coordinates=()):
        offset = len(positions)
        positions.extend(points)
        faces.append(tuple(range(offset, offset + len(points))))
        assignments.append(material)
        uv.extend(coordinates or [(0, 0)] * len(points))

    for poly in mesh.polygons:
        source = sources[poly.material_index]
        points = [mesh.vertices[index].co.copy() for index in poly.vertices]
        if source in (CONCRETE, FRONT_CONCRETE):
            material = concrete_finish(poly, points, stair)
            if material == STONE:
                coords = [(p.dot(axis) / 1.12, p.dot(stone_v) / 1.12) for p in points]
            elif material == CLAY:
                tangent = UP.cross(poly.normal).normalized()
                coords = [(p.dot(tangent) / 1.92, p.z / 0.60) for p in points]
            else:
                coords = []
        elif source == GLAZE:
            material = EAVES if poly.normal.z < -0.92 else TILE_SURFACE
            coords = [glaze_uv.uv[i].vector.copy() for i in poly.loop_indices]
        else:
            continue
        add(points, material, coords)

    def add_boxes(boxes, material):
        count = 0
        for box in boxes:
            count += 1
            for indices in ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4),
                            (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
                add([box[i] for i in indices], material)
        return count

    window_count = balusters = 0
    if not stair:
        glazing = [poly for poly in mesh.polygons if sources[poly.material_index] == GLASS]
        rails = [poly for poly in mesh.polygons if sources[poly.material_index] == RAIL]
        window_count = add_boxes(window_boxes(obj, glazing), FRAME)
        balusters = add_boxes(railing_boxes(obj, rails), BALUSTER)

    shell = bpy.data.meshes.new(obj["source_object"])
    shell.from_pydata(positions, [], faces)
    slots = {material: index for index, material in enumerate(dict.fromkeys(assignments))}
    for name in slots:
        shell.materials.append(finish_materials[name])
    for poly, name in zip(shell.polygons, assignments):
        poly.material_index = slots[name]
    layer = shell.uv_layers.new(name="UVMap.001")
    for index, coords in enumerate(uv):
        layer.uv[index].vector = coords
    shell.update()
    output = bpy.data.objects.new(obj["source_object"] + " · 表面", shell)
    output["source_object"] = obj["source_object"]
    print(f"{obj['source_object']} · {len(faces)} 面 · {window_count} 根窗框构件 · {balusters} 根栏杆", flush=True)
    return output


def export_surfaces(helpers, graph, binary, directory):
    isolated = directory / "source.glb"
    isolate(helpers, graph, binary, isolated)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    bpy.ops.import_scene.gltf(filepath=str(isolated), loglevel=4)
    source = {obj.get("source_object"): obj for obj in bpy.context.scene.objects}
    building = source[BUILDING]
    concrete = [poly for poly in building.data.polygons
                if basename(building.data.materials[poly.material_index].name) == CONCRETE]
    axis = finish_axis(building, concrete)
    finishes = materials_for(building)
    scene = bpy.data.scenes.new("Grade Two surface patches")
    for name in (BUILDING, STAIRS):
        scene.collection.objects.link(add_surfaces(source[name], finishes, axis))
    bpy.context.window.scene = scene
    addon = directory / "surfaces.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(addon), export_format="GLB", use_active_scene=True,
        export_extras=True, export_animations=False, export_yup=True,
        export_draco_mesh_compression_enable=True, export_draco_position_quantization=18,
        export_draco_texcoord_quantization=16,
    )
    return helpers.read_glb(addon.read_bytes())


def append_array(graph, addon, key, rewrite):
    offset = len(graph.get(key, []))
    if addon.get(key):
        graph.setdefault(key, []).extend(rewrite(deepcopy(item)) for item in addon[key])
    return offset


def append_surfaces(graph, addon, binary, payload):
    material_offset = len(graph["materials"])
    view_offset = append_array(
        graph, addon, "bufferViews",
        lambda item: {**item, "byteOffset": len(binary) + item.get("byteOffset", 0)},
    )
    accessor_offset = append_array(
        graph, addon, "accessors",
        lambda item: {**item, "bufferView": item["bufferView"] + view_offset}
        if "bufferView" in item else item,
    )
    texture_offset = len(graph["textures"])
    image_offset = len(graph["images"])
    appended_textures = []
    for texture in addon["textures"]:
        image = addon["images"][texture["source"]]
        if image["name"] == "新校 · 青瓷瓦 · 网页表面":
            appended_textures.append(
                next(index for index, existing in enumerate(graph["textures"])
                     if graph["images"][existing["source"]]["name"] == image["name"])
            )
            continue
        view = image["bufferView"] + view_offset
        graph["images"].append({**image, "bufferView": view})
        graph["textures"].append({"sampler": 0, "source": image_offset})
        appended_textures.append(texture_offset)
        texture_offset += 1
        image_offset += 1
    for material in addon["materials"]:
        texture = material["pbrMetallicRoughness"].get("baseColorTexture")
        if texture is not None:
            texture["index"] = appended_textures[texture["index"]]
        graph["materials"].append(material)
    output = {}
    for name in (BUILDING, STAIRS):
        mesh = addon["meshes"][matched_node(addon, name)["mesh"]]
        for primitive in mesh["primitives"]:
            primitive["material"] += material_offset
            primitive["indices"] += accessor_offset
            primitive["attributes"] = {
                key: value + accessor_offset for key, value in primitive["attributes"].items()
            }
            primitive["extensions"]["KHR_draco_mesh_compression"]["bufferView"] += view_offset
        output[name] = mesh["primitives"]
    data = binary + payload
    graph["buffers"][0]["byteLength"] = len(data)
    return output, pack("<I4s", len(data), b"BIN\0") + data


def retint(graph, source, *, name, textured=None, color=None, roughness=None, metal=None, clear=False):
    material = deepcopy(source)
    material["name"] = name
    pbr = material["pbrMetallicRoughness"]
    if textured is not None:
        pbr["baseColorTexture"]["index"] = textured
    for key, value in (("baseColorFactor", color), ("roughnessFactor", roughness), ("metallicFactor", metal)):
        if value is not None:
            pbr[key] = value
    if clear:
        material["alphaMode"] = "BLEND"
        material["doubleSided"] = False
    graph["materials"].append(material)
    return len(graph["materials"]) - 1


def retint_building(graph, patches):
    brick_texture = next(
        item["pbrMetallicRoughness"]["baseColorTexture"]["index"]
        for item in graph["materials"] if item["name"] == "新校 · 赤陶砖 · 网页"
    )
    tint_brick = {}
    for name in (BUILDING, STAIRS):
        mesh = graph["meshes"][matched_node(graph, name)["mesh"]]
        kept = []
        for primitive in mesh["primitives"]:
            material = graph["materials"][primitive["material"]]
            original = material["name"]
            if original in (CONCRETE, FRONT_CONCRETE, GLAZE):
                continue
            if original in (
                "高二前翼 · 红砖 · 网页", "高一实拍材质 · 高二前翼 · 红砖 · 网页",
                "新校 · 赤陶砖 · 网页",
            ):
                if original not in tint_brick:
                    tint_brick[original] = retint(
                        graph, material, name=BRICK + (" · 檐廊" if "实拍" in original else ""),
                        textured=brick_texture, color=[0.90, 0.98, 1.0, 1], roughness=0.84,
                    )
                primitive["material"] = tint_brick[original]
            elif original == RAIL:
                if original not in tint_brick:
                    tint_brick[original] = retint(
                        graph, material, name="高二学堂 · 深灰钢栏杆",
                        color=[0.027, 0.033, 0.040, 1], roughness=0.56, metal=0.23,
                    )
                primitive["material"] = tint_brick[original]
            elif original == GLASS:
                primitive["material"] = retint(
                    graph, material, name="高二学堂 · 灰蓝透光窗玻璃",
                    color=[0.16, 0.21, 0.23, 0.31], roughness=0.30, metal=0, clear=True,
                )
            kept.append(primitive)
        mesh["primitives"] = kept + patches[name]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    helpers = import_module("rotate-heritage-halls")
    if args.output.exists() or args.output.is_symlink():
        raise FileExistsError(args.output)
    graph, binary = helpers.read_glb(args.source.read_bytes())
    with TemporaryDirectory(prefix="grade-two-surface-") as directory:
        addon, payload = export_surfaces(helpers, graph, binary, Path(directory))
    patches, data = append_surfaces(graph, addon, binary[8:], payload[8:])
    retint_building(graph, patches)
    args.output.write_bytes(helpers.write_glb(graph, data))


if __name__ == "__main__":
    main()
