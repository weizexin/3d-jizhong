"""Export two independent reference desks and chairs at each surveyed desk-pair placement."""

from argparse import ArgumentParser
import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
from classroom_furniture import ClassroomMesh, single_desk_pair


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('placements', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    if args.output.exists():
        raise FileExistsError(args.output)
    scene = bpy.context.scene
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    kit = ClassroomMesh()
    single_desk_pair(kit, 0, 0, 1.20, .43)
    pair_faces = len(kit.faces)
    pairs = json.loads(args.placements.read_text())
    for name, locations in pairs.items():
        batch = ClassroomMesh()
        for location in locations:
            x, y, z, ux, uz = location
            # Transform the classroom's Blender convention through the source glTF node's Y-up local frame.
            transform = Matrix(((-uz, ux, 0, x), (-ux, -uz, 0, -z), (0, 0, 1, y), (0, 0, 0, 1)))
            batch.append_transformed(kit, transform)
        batch.emit(name, collection=scene.collection)
        print(f'{name}: {len(locations)} 组 / {len(locations) * 2} 套 / 每组 {pair_faces} 面', flush=True)
    bpy.ops.export_scene.gltf(
        filepath=str(args.output), export_format='GLB',
        export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=6,
        export_draco_position_quantization=18, export_draco_normal_quantization=10,
        export_draco_texcoord_quantization=12, export_all_influences=False,
    )


if __name__ == '__main__':
    main()
