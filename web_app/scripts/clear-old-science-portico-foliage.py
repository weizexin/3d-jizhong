"""Prune branches that cross the relocated Old Science Hall portico and bridge."""
from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from mathutils import Vector

TREE_BATCH = '庆龄广场移出绿化 · Foliage_黄槐_-1_0_0'


def clearance(x0, x1, y0, y1, z0, z1):
    low, high = (x0, y0, z0), (x1, y1, z1)
    axes = (Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1)))
    planes = [(axis, value, sign) for axis, start, end in zip(axes, low, high)
              for value, sign in ((start, 1), (end, -1))]
    return (low, high), planes


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('foliage', type=Path)
    parser.add_argument('landmarks', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    io = import_module('rotate-heritage-halls')
    layout = import_module('relocate-qingling-square')
    clipper = import_module('clear-academy-foliage')
    codec = import_module('compact-campus-glb')
    graft = import_module('connect-heritage-gate').graft
    hall = json.loads(args.landmarks.read_text())['local_revision']['old_science_hall']
    east = hall['east_portico_connection']
    entrance = east['entrance_x_m']
    # Keep trunk and branches below the deck and outside the two doorway volumes.
    zones = [
        clearance(entrance - 2, east['fixed_yard_x_m'] + .08, 46.70, 51.38, 4.82, 7.30),
        clearance(entrance - 2, entrance + 3.20, 42.90, 55.22, 4.82, 7.30),
    ]
    doc, binary = io.read_glb(args.foliage.read_bytes())
    target, = [i for i in layout.nodes_in_scene(doc) if layout.source(doc, i) == TREE_BATCH]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as folder:
        scratch = Path(folder)
        scene, (obj,) = layout.embedded_meshes(io, doc, binary, {target}, scratch / 'foliage.glb')
        for material in obj.data.materials:
            if material.use_nodes and any(node.type == 'TEX_IMAGE' for node in material.node_tree.nodes):
                raise ValueError('The targeted foliage expects untextured materials')
        mesh, count = clipper.remove_overhang(obj, zones)
        if mesh is None:
            raise ValueError('No branches were found in the portico')
        obj.data = mesh
        obj.name += ' · 东门局部修枝'
        obj['source_object'] = TREE_BATCH
        supplement = layout.export_scene(scene, scratch / 'pruned.glb')
        layout.deactivate(doc, {target})
        merged = scratch / 'merged.glb'
        merged.write_bytes(graft(io, io.write_glb(doc, binary), supplement))
        with args.output.open('xb') as stream:
            stream.write(codec.write_glb(*codec.compact(*codec.read_glb(merged))))
        print('门廊净空修枝', count)


if __name__ == '__main__':
    main()
