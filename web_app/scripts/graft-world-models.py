"""Append world-coordinate static GLB nodes to a campus asset, keeping embedded textures."""
from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path


def append_models(codec, source, assets):
    graph, binary = codec.read_glb(source)
    graph, compact = codec.compact(graph, binary)
    payload = bytearray(compact)
    main_scene = graph['scenes'][graph['scene']]
    names = {node['name'] for node in graph['nodes']}
    for asset in assets:
        addon, chunk = codec.read_glb(asset)
        addon, chunk = codec.compact(addon, chunk)
        new_names = {node['name'] for node in addon['nodes']}
        if duplicate := names.intersection(new_names):
            raise ValueError(f'Duplicate model nodes: {sorted(duplicate)}')
        names.update(new_names)
        offsets = {key: len(graph.get(key, [])) for key in codec.ARRAYS}
        payload.extend(b'\0' * (-len(payload) % 4))
        base = len(payload)
        for key in codec.ARRAYS:
            for entry in addon.get(key, []):
                for container, name, ref in codec.references(key, entry):
                    container[name] += offsets[ref]
                if key == 'bufferViews':
                    entry['byteOffset'] = base + entry.get('byteOffset', 0)
            if key in addon:
                graph.setdefault(key, []).extend(addon[key])
        main_scene['nodes'].extend(i + offsets['nodes'] for i in addon['scenes'][addon['scene']]['nodes'])
        payload.extend(chunk)
        for key in ('extensionsUsed', 'extensionsRequired'):
            if key in addon:
                graph[key] = sorted(set(graph.get(key, [])).union(addon[key]))
    graph['buffers'][0]['byteLength'] = len(payload)
    codec.validate_static(graph, payload)
    return codec.write_glb(graph, payload)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('assets', type=Path, nargs='+')
    args = parser.parse_args()
    codec = import_module('compact-campus-glb')
    payload = append_models(codec, args.source, args.assets)
    with args.output.open('xb') as out:
        out.write(payload)
