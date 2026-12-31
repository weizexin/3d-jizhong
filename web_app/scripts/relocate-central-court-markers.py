"""Match the two roadside markers to the annotated aerial approach to the courts."""

from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path

codec = import_module('compact-campus-glb')
ASSETS = ('zones/zone_02_campus_modern.glb', 'colliders/campus_collider.glb')
LOCATIONS = {
    '旧科学馆球场 · 纪中人题字石': ((-103.0, -10.6), (-51.5, 18.0)),
    '旧科学馆校道 · 校训牌': ((-106.9, -40.2), (-59.0, 3.0)),
}


def relocate(source, target):
    document, binary = codec.read_glb(source)
    roots = set(document['scenes'][document.get('scene', 0)]['nodes'])
    moved = dict.fromkeys(LOCATIONS, 0)
    for index in roots:
        node = document['nodes'][index]
        label = node.get('extras', {}).get('source_object', node.get('name', ''))
        for name, (old, new) in LOCATIONS.items():
            if not (label == name or label.startswith(name + ' · ')):
                continue
            if 'matrix' in node:
                raise ValueError(f'Cannot shift a matrix-transformed marker: {label}')
            x, y, z = node.get('translation', [0, 0, 0])
            node['translation'] = [x + new[0] - old[0], y, z + new[1] - old[1]]
            moved[name] += 1
    if min(moved.values()) < 1:
        raise ValueError(f'Missing a marker on {source}: {moved}')
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as output:
        output.write(codec.write_glb(document, bytes(binary)))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    for f in ASSETS:
        relocate(args.source / f, args.output / f)


if __name__ == '__main__':
    main()
