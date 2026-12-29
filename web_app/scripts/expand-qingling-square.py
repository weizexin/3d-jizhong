"""Pave the confirmed Qingling Square while retaining its fountain and roads.

Run under Blender:
  --python expand-qingling-square.py -- SOURCE_ASSETS OUTPUT_ASSETS SURVEY_MAP SCRIPTS
"""

import argparse
import hashlib
import importlib
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


PAVING = "庆龄广场 · 定位图铺地"
COLLISION = "庆龄广场 · 整场铺地碰撞"
# Stem centers measured from the original foliage batches. Planted openings
# in the perimeter paving keep the four trees grounded.
TREES = ((-232.68, 42.43), (-220.42, 42.55), (-213.15, 48.58), (-201.04, 46.36))
WELL_HALF_WIDTH = 1.15


class Square:
    def __init__(self, ring):
        nw, ne, se, sw = ring
        self.southwest = sw
        self.east = (se - sw).normalized()
        self.north = Vector((-self.east.y, self.east.x))
        self.width = (se - sw).length
        self.depth = (nw - sw).dot(self.north)
        # The confirmed corners form a nearly rectangular skew quadrilateral.
        # Interpolate them directly so the paving remains on all four survey edges.
        self.corners = sw, se, ne, nw
        self.wells = [self.project(Vector(point)) for point in TREES]

    def project(self, point):
        sw, se, _, nw = self.corners
        east = (se - sw) / self.width
        north = (nw - sw) / self.depth
        delta = point - sw
        determinant = east.x * north.y - east.y * north.x
        return ((delta.x * north.y - delta.y * north.x) / determinant,
                (east.x * delta.y - east.y * delta.x) / determinant)

    def point(self, u, v):
        sw, se, ne, nw = self.corners
        fraction = v / self.depth
        xy = sw.lerp(se, u / self.width).lerp(nw.lerp(ne, u / self.width), fraction)

        edge = min(u, v, self.width - u, self.depth - v)
        rim = min(max(edge / 1.4, 0.0), 1.0)
        # Along the surveyed road crossing, taper below its asphalt surface.
        road = min(max((xy.y - 74.0) / 3.1, 0.0), 1.0)
        height = -0.056 + rim * (0.100 - 0.093 * road)
        return Vector((xy.x, xy.y, height))

    def grids(self):
        def divisions(total, centers):
            count = math.ceil(total / 1.6)
            marks = {0.0, total, 0.45, total - 0.45}
            marks.update(0.45 + (total - 0.9) * k / count for k in range(1, count))
            for center in centers:
                lo, hi = center - WELL_HALF_WIDTH, center + WELL_HALF_WIDTH
                marks = {x for x in marks if min(abs(x - lo), abs(x - hi)) > 0.10 or x in (0, total)}
                marks.update(x for x in (lo, hi) if 0.10 <= x <= total - 0.10)
            return sorted(marks)

        return (divisions(self.width, [u for u, _ in self.wells]),
                divisions(self.depth, [v for _, v in self.wells]))

    def is_well(self, u, v):
        return any(abs(x - u) < WELL_HALF_WIDTH and abs(y - v) < WELL_HALF_WIDTH for x, y in self.wells)


def material(name, rgb):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1.0)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*rgb, 1.0)
    shader.inputs["Roughness"].default_value = 0.86
    return mat


def build_mesh(scene, square, name, visual):
    vertices, faces, styles = [], [], []
    corner_indices = {}
    us, vs = square.grids()

    def face(u0, u1, v0, v1, dz, style):
        if u1 <= u0 or v1 <= v0:
            return
        indices = []
        for u, v in ((u0, v0), (u1, v0), (u1, v1), (u0, v1)):
            key = (u, v, dz)
            if key not in corner_indices:
                point = square.point(u, v)
                corner_indices[key] = len(vertices)
                vertices.append((point.x, point.y, point.z + dz))
            indices.append(corner_indices[key])
        faces.append(indices)
        styles.append(style)

    for i, (u0, u1) in enumerate(zip(us, us[1:])):
        for j, (v0, v1) in enumerate(zip(vs, vs[1:])):
            if square.is_well((u0 + u1) * 0.5, (v0 + v1) * 0.5):
                continue
            face(u0, u1, v0, v1, -0.004 if visual else -0.007, 0)
            if visual:
                rim = i in (0, len(us) - 2) or j in (0, len(vs) - 2)
                rgb_index = 1 if rim else 2 + ((i * 23 + j * 11 + i * j * 5) % 7) % 3
                joint = min(0.0125, (u1 - u0) * 0.12, (v1 - v0) * 0.12)
                face(u0 + joint, u1 - joint, v0 + joint, v1 - joint, 0.0, rgb_index)

    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    if visual:
        palette = [
            ("灰泥缝", (0.262, 0.247, 0.216)),
            ("麻灰边带", (0.424, 0.405, 0.366)),
            ("暖灰石板", (0.542, 0.519, 0.468)),
            ("灰米石板", (0.566, 0.541, 0.483)),
            ("灰砂石板", (0.551, 0.532, 0.485)),
        ]
        for label, rgb in palette:
            mesh.materials.append(material("庆龄广场 · " + label, rgb))
        for polygon, style in zip(mesh.polygons, styles):
            polygon.material_index = style
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    obj["source_object"] = name
    obj["source_collection"] = "12  湖畔 · 教学区与场馆"
    obj["layout_source"] = "第31版确认定位图 · 32号庆龄广场"
    return len(mesh.polygons)


def graft_paving(helpers, graft, base, addon, name):
    doc, binary = helpers.read_glb(base)
    if any(node.get("extras", {}).get("source_object", node.get("name")) == name for node in doc["nodes"]):
        return base
    extra, _ = helpers.read_glb(addon)
    if "materials" in extra:
        existing = {mat["name"] for mat in doc.get("materials", [])}
        doc.setdefault("materials", []).extend(mat for mat in extra["materials"] if mat["name"] not in existing)
    return graft(helpers, helpers.write_glb(doc, binary), addon)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("source", "destination", "survey", "scripts"):
        parser.add_argument(option, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    args.destination.mkdir(exist_ok=False, parents=True)
    sys.path.insert(0, str(args.scripts.resolve()))
    helpers = importlib.import_module("rotate-heritage-halls")
    graft = importlib.import_module("connect-heritage-gate").graft
    original = importlib.import_module("relocate-qingling-square")
    metadata = json.loads((args.source / "landmarks.json").read_text(encoding="utf-8"))
    corners, _, _, _ = original.project_plaza(args.survey, metadata)
    square = Square(corners)

    with TemporaryDirectory(dir=args.destination) as work:
        for rel, name, visual in ((original.MODERN, PAVING, True), (original.COLLIDER, COLLISION, False)):
            scene = bpy.data.scenes.new(name)
            face_count = build_mesh(scene, square, name, visual)
            addon = original.export_scene(scene, Path(work) / f"{rel.stem}.glb", physical=not visual)
            output = args.destination / rel
            output.parent.mkdir(parents=True, exist_ok=True)
            before = (args.source / rel).read_bytes()
            result = graft_paving(helpers, graft, before, addon, name)
            output.write_bytes(result)
            if (stats := metadata["export_stats"].get(rel.name)) is not None:
                stats.update(bytes=len(result), size_mb=round(len(result) / 1048576, 3),
                             size_mb_decimal=round(len(result) / 1000000, 3), sha256=hashlib.sha256(result).hexdigest())
            print("PLAZA_MESH", name, face_count, "BYTES", len(result) - len(before), flush=True)

    plaza, = (point for point in metadata["landmarks"] if point["id"] == "qingling_square")
    plaza["description"] = "庆龄堂正门与初中教学楼之间的庆龄广场。浅灰石板铺至确认图范围，场地保留环形铺装、十字图案、喷泉和三面旗，北缘接逸仙湖畔校道。"
    metadata["local_revision"]["qingling_square"].update(
        paved_outline_blender=[[round(axis, 4) for axis in point] for point in corners],
        paved_dimensions_m=[round(square.width, 2), round(square.depth, 2)],
        retained_perimeter_trees=len(TREES),
    )
    (args.destination / "landmarks.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"PLAZA_FOOTPRINT {square.width:.2f} × {square.depth:.2f}m", flush=True)


if __name__ == "__main__":
    main()
