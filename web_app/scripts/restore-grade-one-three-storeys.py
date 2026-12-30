"""Replace Grade One's four-storey additions with the original three-storey core."""
from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path
from tempfile import TemporaryDirectory


CORE = {'19 高一学堂 · v50', '19 高一学堂 · 补齐临空栏杆'}
LATER = {
    '19 高一学堂 · 两院四处楼梯和接桥',
    '高一学堂 · 四间教室楼体',
    '高一学堂 · 四间教室楼体碰撞',
    '高一学堂 · 教室家具与灯具',
    '高一学堂 · 独立教室家具碰撞',
}
MODELS = ('zones/academies_v50.glb', 'colliders/academies_v50_collider.glb')
codec = import_module('compact-campus-glb')
graft = import_module('graft-world-models')


def projected_scene(source, keep_core):
    graph, data = codec.read_glb(source)
    found = set()

    def visit(index):
        node = graph['nodes'][index]
        name = node.get('extras', {}).get('source_object', node['name'])
        if 'children' in node:
            node['children'] = [i for i in node['children'] if visit(i)]
            if keep_core and node['children']:
                node['name'] += ' · 原高一三层坐标'
            return bool(node['children']) or ('mesh' in node and not keep_core)
        found.add(name)
        return name in CORE if keep_core else name not in CORE | LATER

    scene = graph['scenes'][graph['scene']]
    scene['nodes'] = [index for index in scene['nodes'] if visit(index)]
    if not CORE.issubset(found) or (not keep_core and len(found & LATER) != 3):
        raise ValueError(f'Unexpected Grade One nodes in {source}: {found & (CORE | LATER)}')
    return codec.compact(graph, data)


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ('current', 'trimmed_original', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(dir=args.output.parent) as directory:
        scratch = Path(directory)
        for name in MODELS:
            original = scratch/'grade-one-core.glb'
            remaining = scratch/'remaining-campus.glb'
            original.write_bytes(codec.write_glb(*projected_scene(args.trimmed_original/name, True)))
            remaining.write_bytes(codec.write_glb(*projected_scene(args.current/name, False)))
            target = args.output/name
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(graft.append_models(codec, remaining, [original]))
            print('Restored original three-storey core', target)
    (args.output/'landmarks.json').write_bytes((args.current/'landmarks.json').read_bytes())


if __name__ == '__main__':
    main()
