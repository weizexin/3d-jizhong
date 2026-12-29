"""Recolour the Art Museum lakeside curtain wall into two masonry bands.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python refine-art-museum-lakeside-cladding.py -- SOURCE_GLB DESTINATION_GLB
Outputs only the changed GLB; the destination must not already exist.
"""

from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy

TARGET = "艺术馆 · 分格玻璃与压顶收边"
ARC_MATERIALS = {f"馆前弧幕 · {index}" for index in range(5)}
CUT_Z = 8.55
LOWER = ("艺术馆 · 浅米弧形石板", (0.65, 0.59, 0.48, 1.0), 0.78)
UPPER = ("艺术馆 · 暖红砖饰面", (0.43, 0.17, 0.105, 1.0), 0.84)


def principled(material, color, roughness):
    material.use_nodes = True
    material.diffuse_color = color
    tree = material.node_tree
    tree.nodes.clear()
    bsdf = tree.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Roughness"].default_value = roughness
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else None)
    if args.destination.exists():
        raise FileExistsError(f"Refusing to overwrite {args.destination}")
    if args.source.resolve() == args.destination.resolve():
        raise ValueError("Destination must differ from source")

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    helpers = import_module("rotate-heritage-halls")
    relocate = import_module("relocate-qingling-square")
    graft = import_module("connect-heritage-gate").graft
    compactor = import_module("compact-campus-glb")

    document, binary = helpers.read_glb(args.source.read_bytes())
    target, = [index for index in relocate.nodes_in_scene(document)
               if relocate.source(document, index) == TARGET]
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.destination.parent) as work:
        temp = Path(work)
        scene, meshes = relocate.embedded_meshes(
            helpers, document, binary, {target}, temp / "art-museum-in.glb")
        obj, = [item for item in meshes if item.get("source_object") == TARGET]
        mesh = obj.data
        names = {material["name"] for material in document.get("materials", [])}
        palette = relocate.existing_palette(scene, names, [LOWER[0], UPPER[0]])
        principled(palette[LOWER[0]], LOWER[1], LOWER[2])
        principled(palette[UPPER[0]], UPPER[1], UPPER[2])
        arc_slots = {index for index, material in enumerate(mesh.materials)
                     if material is not None and material.name in ARC_MATERIALS}
        if not arc_slots:
            raise ValueError("The arc-curtain materials were not found on the target mesh")
        mesh.materials.append(palette[LOWER[0]])
        lower_slot = len(mesh.materials) - 1
        mesh.materials.append(palette[UPPER[0]])
        upper_slot = len(mesh.materials) - 1
        work_mesh = bmesh.new()
        try:
            work_mesh.from_mesh(mesh)
            arc_faces = [face for face in work_mesh.faces if face.material_index in arc_slots]
            if not arc_faces:
                raise ValueError("The arc-curtain faces were not found on the target mesh")
            geometry = set(arc_faces)
            for face in arc_faces:
                geometry.update(face.verts)
                geometry.update(face.edges)
            bmesh.ops.bisect_plane(
                work_mesh, geom=list(geometry), dist=1e-5,
                plane_co=(0.0, 0.0, CUT_Z), plane_no=(0.0, 0.0, 1.0),
                clear_inner=False, clear_outer=False)
            for face in work_mesh.faces:
                if face.material_index in arc_slots:
                    face.material_index = (lower_slot if face.calc_center_median().z < CUT_Z
                                           else upper_slot)
            work_mesh.to_mesh(mesh)
            mesh.update()
        finally:
            work_mesh.free()
        supplement = relocate.export_scene(scene, temp / "art-museum-out.glb")
        relocate.deactivate(document, {target})
        added, _ = helpers.read_glb(supplement)
        materials = document["materials"]
        existing_names = {material["name"] for material in materials}
        materials.extend(material for material in added["materials"] if material["name"] not in existing_names)
        merged = graft(helpers, helpers.write_glb(document, binary), supplement)
        (temp / "art-merged.glb").write_bytes(merged)
        model, buffer = compactor.read_glb(temp / "art-merged.glb")
        model, buffer = compactor.compact(model, buffer)
        blob = compactor.write_glb(model, buffer)
        with args.destination.open("xb") as stream:
            stream.write(blob)
    print("ART_MUSEUM_CLADDING", TARGET, CUT_Z, flush=True)


if __name__ == "__main__":
    main()
