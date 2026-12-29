"""Transplant the upstream main-pool west stand onto the current campus.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python web_app/scripts/transplant-pool-west-stand.py -- \
  CURRENT_ASSETS UPSTREAM_ASSETS OUTPUT_ASSETS

The upstream visual and collision nodes mix several sides of the pool stands.
Bake their world transforms, clip to the west-side block, and graft only that
block onto the current visual and collision assets. The intersecting current
west annex is removed from both layers; pools, north annex, and perimeter
fence remain untouched.
"""

from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
from importlib import import_module
import json
from pathlib import Path
from struct import pack
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Vector

MODERN = Path("zones/zone_02_campus_modern.glb")
COLLIDER = Path("colliders/campus_collider.glb")
VISUAL_NODE = "57 主泳池 · 西侧看台明渠与围栏"
COLLISION_NODE = "57 主泳池 · 看台跨渠桥与池底平台碰撞"
WEST_ANNEX = "57 主泳池 · 西侧单层附房"
X_MAX = -307.0
Y_MIN = 106.0
Y_MAX = 166.0


def find_node(layout, document, name):
    matches = [
        index for index in layout.nodes_in_scene(document)
        if layout.source(document, index) == name
        or document["nodes"][index].get("name") == name
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected one upstream node named {name!r}, found {len(matches)}")
    return matches[0]


def active_matches(layout, document, names):
    return {
        index for index in layout.nodes_in_scene(document)
        if layout.source(document, index) in names
        or document["nodes"][index].get("name") in names
    }


def clip_west_stand(mesh, label):
    work = bmesh.new()
    try:
        work.from_mesh(mesh)
        original = len(work.faces)
        planes = (
            (Vector((X_MAX, 0.0, 0.0)), Vector((-1.0, 0.0, 0.0))),
            (Vector((0.0, Y_MIN, 0.0)), Vector((0.0, 1.0, 0.0))),
            (Vector((0.0, Y_MAX, 0.0)), Vector((0.0, -1.0, 0.0))),
        )
        for point, normal in planes:
            geometry = list(work.verts) + list(work.edges) + list(work.faces)
            if geometry:
                bmesh.ops.bisect_plane(
                    work, geom=geometry, dist=1e-5,
                    plane_co=point, plane_no=normal,
                )
            removed = [
                face for face in work.faces
                if any((vert.co - point).dot(normal) < -1e-4 for vert in face.verts)
            ]
            if removed:
                bmesh.ops.delete(work, geom=removed, context="FACES")
            loose_edges = [edge for edge in work.edges if not edge.link_faces]
            if loose_edges:
                bmesh.ops.delete(work, geom=loose_edges, context="EDGES")
            loose_verts = [vert for vert in work.verts if not vert.link_faces]
            if loose_verts:
                bmesh.ops.delete(work, geom=loose_verts, context="VERTS")
        kept = len(work.faces)
        if not kept:
            raise ValueError(f"No west-side geometry remained for {label}")
        work.normal_update()
        work.to_mesh(mesh)
        mesh.update()
        print("WEST_STAND_CLIP", label, original, "->", kept, "faces", flush=True)
    finally:
        work.free()


def used_material_names(document):
    names = set()
    for mesh in document.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            index = primitive.get("material")
            if index is not None:
                names.add(document["materials"][index]["name"])
    return names


def material_texture_slots(material):
    for key in ("normalTexture", "occlusionTexture", "emissiveTexture"):
        if key in material:
            yield material[key]
    pbr = material.get("pbrMetallicRoughness", {})
    for key in ("baseColorTexture", "metallicRoughnessTexture"):
        if key in pbr:
            yield pbr[key]


def merge_materials(base, base_binary, upstream, upstream_binary, names):
    """Map new visual materials by copying their upstream definitions first."""
    existing = {material["name"] for material in base.get("materials", [])}
    upstream_by_name = {material["name"]: material for material in upstream.get("materials", [])}
    missing = []
    for name in sorted(set(names) - existing):
        if name not in upstream_by_name:
            raise ValueError(f"Missing upstream material definition: {name!r}")
        missing.append(upstream_by_name[name])
    if not missing:
        return base_binary

    payload = bytearray(base_binary[8:])
    upstream_payload = upstream_binary[8:]
    base.setdefault("materials", [])
    view_map = {}
    image_map = {}
    sampler_map = {}
    texture_map = {}

    def copy_view(index):
        if index not in view_map:
            view = deepcopy(upstream["bufferViews"][index])
            begin = view.get("byteOffset", 0)
            data = upstream_payload[begin:begin + view["byteLength"]]
            if len(data) != view["byteLength"]:
                raise ValueError("Invalid upstream bufferView range")
            while len(payload) % 4:
                payload.append(0)
            base.setdefault("bufferViews", []).append({**view, "byteOffset": len(payload)})
            payload.extend(data)
            view_map[index] = len(base["bufferViews"]) - 1
        return view_map[index]

    def copy_image(index):
        if index not in image_map:
            image = deepcopy(upstream["images"][index])
            if "bufferView" in image:
                image["bufferView"] = copy_view(image["bufferView"])
            elif "uri" in image:
                raise ValueError("External image URIs are unsupported")
            base.setdefault("images", []).append(image)
            image_map[index] = len(base["images"]) - 1
        return image_map[index]

    def copy_sampler(index):
        if index not in sampler_map:
            base.setdefault("samplers", []).append(deepcopy(upstream["samplers"][index]))
            sampler_map[index] = len(base["samplers"]) - 1
        return sampler_map[index]

    def copy_texture(index):
        if index not in texture_map:
            texture = deepcopy(upstream["textures"][index])
            if "source" in texture:
                texture["source"] = copy_image(texture["source"])
            if "sampler" in texture:
                texture["sampler"] = copy_sampler(texture["sampler"])
            base.setdefault("textures", []).append(texture)
            texture_map[index] = len(base["textures"]) - 1
        return texture_map[index]

    for material in missing:
        material = deepcopy(material)
        for slot in material_texture_slots(material):
            slot["index"] = copy_texture(slot["index"])
        base["materials"].append(material)

    while len(payload) % 4:
        payload.append(0)
    base["buffers"][0]["byteLength"] = len(payload)
    return pack("<I4s", len(payload), b"BIN\0") + bytes(payload)


def transplant(layout, helpers, graft, codec, current_path, upstream_path,
               node_name, obsolete_names, temp, *, collision):
    base, base_binary = helpers.read_glb(current_path.read_bytes())
    upstream, upstream_binary = helpers.read_glb(upstream_path.read_bytes())
    index = find_node(layout, upstream, node_name)
    stem = "west-stand-collider" if collision else "west-stand-visual"
    scene, meshes = layout.embedded_meshes(
        helpers, upstream, upstream_binary, {index}, temp / f"{stem}-in.glb",
    )
    if len(meshes) != 1:
        raise ValueError(f"Expected one mesh for {node_name!r}, found {len(meshes)}")
    obj = meshes[0]
    clip_west_stand(obj.data, node_name)
    obj.name = node_name
    obj["source_object"] = node_name

    if not collision:
        names = (
            {material["name"] for material in base.get("materials", [])}
            | {material["name"] for material in upstream.get("materials", [])}
        )
        layout.existing_palette(scene, names)
    supplement = layout.export_scene(scene, temp / f"{stem}-out.glb", physical=collision)

    obsolete = active_matches(layout, base, set(obsolete_names))
    if obsolete:
        layout.deactivate(base, obsolete)
    if not collision:
        addon, _ = helpers.read_glb(supplement)
        base_binary = merge_materials(
            base, base_binary, upstream, upstream_binary, used_material_names(addon),
        )
    joined = graft(helpers, helpers.write_glb(base, base_binary), supplement)
    joined_path = temp / f"{stem}-joined.glb"
    joined_path.write_bytes(joined)
    document, payload = codec.read_glb(joined_path)
    document, payload = codec.compact(document, payload)
    return codec.write_glb(document, payload), document


def active_meshes(document):
    nodes = document["nodes"]
    queue = list(document["scenes"][document["scene"]]["nodes"])
    meshes = []
    while queue:
        node = nodes[queue.pop()]
        queue.extend(node.get("children", ()))
        if "mesh" in node:
            meshes.append(node["mesh"])
    return meshes


def update_stats(stats, name, data, document):
    if name not in stats:
        return
    meshes = active_meshes(document)
    faces = sum(
        document["accessors"][primitive["indices"]]["count"] // 3
        for index in meshes for primitive in document["meshes"][index]["primitives"]
        if primitive.get("mode", 4) == 4
    )
    stats[name].update(
        objects=len(meshes), faces=faces, bytes=len(data),
        size_mb=round(len(data) / 1048576, 3),
        size_mb_decimal=round(len(data) / 1000000, 3),
        sha256=sha256(data).hexdigest(),
    )


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("current", type=Path)
    parser.add_argument("upstream", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    layout = import_module("relocate-qingling-square")
    helpers = import_module("rotate-heritage-halls")
    graft = import_module("connect-heritage-gate").graft
    codec = import_module("compact-campus-glb")
    landmarks = args.current / "landmarks.json"
    metadata = json.loads(landmarks.read_text(encoding="utf-8")) if landmarks.is_file() else None

    args.output.mkdir(parents=True, exist_ok=True)
    for relative in (MODERN, COLLIDER):
        if (args.output / relative).exists() or (args.output / relative).is_symlink():
            raise FileExistsError(args.output / relative)
    if metadata is not None and (args.output / "landmarks.json").exists():
        raise FileExistsError(args.output / "landmarks.json")

    results = {}
    with TemporaryDirectory() as handle:
        temp = Path(handle)
        results[MODERN] = transplant(
            layout, helpers, graft, codec,
            args.current / MODERN, args.upstream / MODERN,
            VISUAL_NODE, (WEST_ANNEX, VISUAL_NODE), temp, collision=False,
        )
        results[COLLIDER] = transplant(
            layout, helpers, graft, codec,
            args.current / COLLIDER, args.upstream / COLLIDER,
            COLLISION_NODE, (WEST_ANNEX, COLLISION_NODE), temp, collision=True,
        )

    for relative, (data, document) in results.items():
        out = args.output / relative
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("xb") as stream:
            stream.write(data)
        if metadata is not None and "export_stats" in metadata:
            update_stats(metadata["export_stats"], relative.name, data, document)
    if metadata is not None:
        with (args.output / "landmarks.json").open("x", encoding="utf-8") as stream:
            json.dump(metadata, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    print("WEST_STAND_TRANSPLANTED", flush=True)


if __name__ == "__main__":
    main()
