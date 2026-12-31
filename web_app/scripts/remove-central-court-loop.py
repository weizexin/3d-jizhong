"""Remove the v22 arc that closed the loop beside the old science courts."""

from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path

codec = import_module('compact-campus-glb')
ASSETS = ('zones/zone_02_campus_modern.glb', 'colliders/campus_collider.glb')
LOOP_NODES = {'旧科学馆球场 · 沿场缓坡校道', '旧科学馆球场 · 入场缓坡'}


def remove_loop(source, target):
    document, binary = codec.read_glb(source)
    active = codec.collect_used(document)['nodes']
    by_name = {
        document['nodes'][index].get('extras', {}).get('source_object', document['nodes'][index].get('name')): index
        for index in active
    }
    removed = {by_name[name] for name in LOOP_NODES}
    for scene in document['scenes']:
        scene['nodes'] = [index for index in scene['nodes'] if index not in removed]
    for node in document['nodes']:
        if 'children' in node:
            node['children'] = [index for index in node['children'] if index not in removed]
    packed, payload = codec.compact(document, binary)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as output:
        output.write(codec.write_glb(packed, payload))
    print(f'{target.name}: 移除 {len(removed)} 个重复沿场路面节点')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        raise ValueError('Use a separate output directory')
    for path in ASSETS:
        remove_loop(args.source / path, args.output / path)


if __name__ == '__main__':
    main()
