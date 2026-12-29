"""Transplant the old science hall observatory dome into the current campus GLB.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python transplant-old-science-dome.py -- \
  CURRENT_GLTF UPSTREAM_GLTF OUTPUT_GLTF CENTER_X CENTER_BLENDER_Y BASE_Z
"""

from argparse import ArgumentParser
from copy import deepcopy
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

DOME = "43 旧科学馆 · 屋顶天文台穹顶"


def parse_args():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("current_gltf", type=Path)
    parser.add_argument("upstream_gltf", type=Path)
    parser.add_argument("output_gltf", type=Path)
    parser.add_argument("center_x", type=float)
    parser.add_argument("center_blender_y", type=float)
    parser.add_argument("base_z", type=float)
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    return parser.parse_args(argv)


def main():
    args = parse_args()
    scripts = Path(__file__).resolve().parent
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))

    from mathutils import Matrix, Vector

    helpers = import_module("rotate-heritage-halls")
    graft = import_module("connect-heritage-gate").graft
    relocate = import_module("relocate-qingling-square")
    compact = import_module("compact-campus-glb")

    current = args.current_gltf
    upstream = args.upstream_gltf
    output = args.output_gltf
    if output.resolve() in {current.resolve(), upstream.resolve()}:
        raise ValueError("Output GLB must not overwrite an input GLB")
    output.parent.mkdir(parents=True, exist_ok=True)

    current_bytes = current.read_bytes()
    upstream_bytes = upstream.read_bytes()
    document, binary = helpers.read_glb(upstream_bytes)
    dome_nodes = {
        index for index in relocate.nodes_in_scene(document)
        if relocate.source(document, index) == DOME
    }
    if len(dome_nodes) != 1:
        raise ValueError(f"Expected one upstream dome node, found {len(dome_nodes)}")

    with TemporaryDirectory(dir=output.parent) as work:
        temp = Path(work)
        scene, geometry = relocate.embedded_meshes(
            helpers, document, binary, dome_nodes, temp / "dome-in.glb"
        )
        if len(geometry) != 1:
            raise ValueError(f"Expected one imported dome mesh, found {len(geometry)}")
        dome, = geometry
        if dome.get("source_object") != DOME:
            raise ValueError("Imported mesh is not the old science hall dome")

        mesh = dome.data
        if not mesh.vertices:
            raise ValueError("The imported dome mesh has no vertices")
        xs = [vertex.co.x for vertex in mesh.vertices]
        ys = [vertex.co.y for vertex in mesh.vertices]
        zs = [vertex.co.z for vertex in mesh.vertices]
        center_x = (min(xs) + max(xs)) * 0.5
        center_y = (min(ys) + max(ys)) * 0.5
        min_z = min(zs)
        offset = Vector((
            args.center_x - center_x,
            args.center_blender_y - center_y,
            args.base_z - min_z,
        ))
        mesh.transform(Matrix.Translation(offset))
        for vertex in mesh.vertices:
            h = vertex.co.z - args.base_z
            if h <= 1.75:
                vertex.co.z = args.base_z + h * (2.67/1.75)
            elif h <= 2.0:
                vertex.co.z += .92
            elif h <= 4.15:
                vertex.co.z = args.base_z + 2.92 + (h-2.0) * 1.08
            else:
                vertex.co.z += 1.092
        mesh.update()
        dome.name = dome["source_object"] = DOME

        relocate.existing_palette(
            scene, {material["name"] for material in document.get("materials", [])}
        )
        supplement = relocate.export_scene(scene, temp / "dome-out.glb")

        base_document, base_binary = helpers.read_glb(current_bytes)
        previous = {
            index for index in relocate.nodes_in_scene(base_document)
            if relocate.source(base_document, index) == DOME
        }
        if previous:
            relocate.deactivate(base_document, previous)

        supplement_document, _ = helpers.read_glb(supplement)
        supplement_materials = supplement_document.get("materials", [])
        if supplement_materials:
            base_materials = base_document.setdefault("materials", [])
            known = {material.get("name") for material in base_materials}
            for material in supplement_materials:
                name = material.get("name")
                if name not in known:
                    base_materials.append(deepcopy(material))
                    known.add(name)

        blob = graft(
            helpers,
            helpers.write_glb(base_document, base_binary),
            supplement,
        )
        staged = temp / "dome-composite.glb"
        staged.write_bytes(blob)
        compact.read_glb(staged)
        output.write_bytes(staged.read_bytes())

    print(
        "DOME_TRANSPLANT",
        tuple(round(value, 4) for value in (center_x, center_y, min_z)),
        "->",
        (args.center_x, args.center_blender_y, args.base_z),
        flush=True,
    )


if __name__ == "__main__":
    main()
