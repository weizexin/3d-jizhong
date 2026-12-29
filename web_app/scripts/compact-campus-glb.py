"""Remove unreachable objects and bytes from static campus GLBs.

Usage: python3 compact-campus-glb.py <input-assets> <new-output-assets>
"""

from argparse import ArgumentParser
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from struct import pack, unpack_from


DRACO = 'KHR_draco_mesh_compression'
EMISSIVE_STRENGTH = 'KHR_materials_emissive_strength'
SUPPORTED_EXTENSIONS = {DRACO, EMISSIVE_STRENGTH}
ARRAYS = ('nodes', 'meshes', 'materials', 'textures', 'images', 'samplers', 'accessors', 'bufferViews')


def read_glb(path):
    raw = path.read_bytes()
    magic, version, length, json_size, chunk_type = unpack_from('<4sIII4s', raw)
    if (magic, version, length, chunk_type) != (b'glTF', 2, len(raw), b'JSON'):
        raise ValueError(f'Invalid GLB header: {path}')
    offset = 20 + json_size
    size, chunk_type = unpack_from('<I4s', raw, offset)
    if chunk_type != b'BIN\0' or size != len(raw) - offset - 8:
        raise ValueError(f'Expected one embedded BIN chunk: {path}')
    return json.loads(raw[20:offset]), memoryview(raw)[offset + 8:]


def write_glb(document, payload):
    metadata = json.dumps(document, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    metadata += b' ' * (-len(metadata) % 4)
    length = 28 + len(metadata) + len(payload)
    return (pack('<4sIII4s', b'glTF', 2, length, len(metadata), b'JSON') +
            metadata + pack('<I4s', len(payload), b'BIN\0') + payload)


def texture_slots(material):
    for key in ('normalTexture', 'occlusionTexture', 'emissiveTexture'):
        if key in material:
            yield material[key]
    pbr = material.get('pbrMetallicRoughness', {})
    for key in ('baseColorTexture', 'metallicRoughnessTexture'):
        if key in pbr:
            yield pbr[key]


def references(table, entry):
    """Yield a mutable slot and the table referenced by its index."""
    if table in ('scenes', 'nodes'):
        key = 'nodes' if table == 'scenes' else 'children'
        children = entry.get(key, [])
        for index in range(len(children)):
            yield children, index, 'nodes'
        if 'mesh' in entry:
            yield entry, 'mesh', 'meshes'
    elif table == 'meshes':
        for primitive in entry['primitives']:
            for key in primitive['attributes']:
                yield primitive['attributes'], key, 'accessors'
            for key, target in (('indices', 'accessors'), ('material', 'materials')):
                if key in primitive:
                    yield primitive, key, target
            if draco := primitive.get('extensions', {}).get(DRACO):
                yield draco, 'bufferView', 'bufferViews'
    elif table == 'materials':
        for slot in texture_slots(entry):
            yield slot, 'index', 'textures'
    elif table == 'textures':
        yield entry, 'source', 'images'
        if 'sampler' in entry:
            yield entry, 'sampler', 'samplers'
    elif table in ('images', 'accessors') and 'bufferView' in entry:
        yield entry, 'bufferView', 'bufferViews'


def validate_static(document, payload):
    known = {*ARRAYS, 'asset', 'extensionsUsed', 'extensionsRequired', 'scenes', 'scene', 'buffers', 'extras'}
    unexpected = document.keys() - known
    if unexpected:
        raise ValueError(f'Unsupported GLB fields: {sorted(unexpected)}')
    if len(document['buffers']) != 1 or 'uri' in document['buffers'][0]:
        raise ValueError('Expected one embedded GLB buffer')
    if not 0 <= len(payload) - document['buffers'][0]['byteLength'] <= 3:
        raise ValueError('Embedded GLB buffer size disagrees with BIN chunk')
    unknown_extensions = set(document.get('extensionsUsed', [])) - SUPPORTED_EXTENSIONS
    if unknown_extensions:
        raise ValueError(f'Unsupported glTF extensions: {sorted(unknown_extensions)}')
    unsupported = {
        'nodes': {'skin', 'camera', 'weights'},
        'accessors': {'sparse'},
        'images': {'uri'},
    }
    for table, fields in unsupported.items():
        if any(fields & record.keys() for record in document.get(table, [])):
            raise ValueError(f'Unsupported {table} fields')
    if any('targets' in p for mesh in document['meshes'] for p in mesh['primitives']):
        raise ValueError('Morph targets are unsupported')
    if any(view['buffer'] != 0 for view in document['bufferViews']):
        raise ValueError('External bufferView is unsupported')


def view_bytes(payload, view):
    begin = view.get('byteOffset', 0)
    end = begin + view['byteLength']
    if not 0 <= begin < end <= len(payload):
        raise ValueError('Invalid bufferView range')
    return payload[begin:end]


def collect_used(source):
    used = {table: set() for table in ARRAYS}

    def visit(table, index):
        if index in used[table]:
            return
        used[table].add(index)
        for container, key, target in references(table, source[table][index]):
            visit(target, container[key])

    for scene in source['scenes']:
        for container, key, table in references('scenes', scene):
            visit(table, container[key])
    return used


def rewrite(table, record, mapping):
    record = deepcopy(record)
    for container, key, target in references(table, record):
        container[key] = mapping[target][container[key]]
    return record


def compact(source, payload):
    validate_static(source, payload)
    used = collect_used(source)
    mapping = {table: {old: index for index, old in enumerate(sorted(ids))} for table, ids in used.items()}
    target = {key: deepcopy(value) for key, value in source.items() if key not in ARRAYS}
    target['scenes'] = [rewrite('scenes', scene, mapping) for scene in source['scenes']]
    for table in ARRAYS:
        if used[table]:
            target[table] = [rewrite(table, source[table][index], mapping) for index in sorted(used[table])]
    binary = bytearray()
    packed = {}
    for index, view in zip(sorted(used['bufferViews']), target['bufferViews']):
        data = view_bytes(payload, source['bufferViews'][index])
        # Share identical payloads, including textures reused by later patches.
        digest = hashlib.sha256(data).digest()
        offset = packed.get(digest)
        if offset is None:
            offset = len(binary)
            binary.extend(data)
            binary.extend(b'\0' * (-len(binary) % 4))
            packed[digest] = offset
        elif binary[offset:offset+len(data)] != data:
            raise ValueError('Unexpected SHA-256 collision while packing GLB')
        view['byteOffset'] = offset
    target['buffers'][0]['byteLength'] = len(binary)
    return target, binary


def fingerprint(source, payload):
    """Hash the entire reachable document independent of table ordering/offsets."""
    digests = {}

    def entry_digest(table, record):
        record = deepcopy(record)
        if table == 'bufferViews':
            record['payload'] = hashlib.sha256(view_bytes(payload, record)).hexdigest()
            record.pop('byteOffset', None)
        for container, key, target in references(table, record):
            ref = target, container[key]
            if ref not in digests:
                digests[ref] = entry_digest(target, source[target][ref[1]])
            container[key] = digests[ref]
        return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    extras = {key: value for key, value in source.items() if key not in {*ARRAYS, 'scenes', 'buffers'}}
    return extras, [entry_digest('scenes', scene) for scene in source['scenes']]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    originals = sorted(path for path in args.input.rglob('*.glb') if path.is_file())
    if not originals:
        raise FileNotFoundError(f'No GLB files found in {args.input}')
    destinations = [args.output / path.relative_to(args.input) for path in originals]
    if any(path.exists() for path in destinations):
        raise FileExistsError('Use a new output folder to preserve the input GLBs')
    input_bytes = output_bytes = 0
    for original, destination in zip(originals, destinations):
        before, original_payload = read_glb(original)
        after, packed_payload = compact(before, original_payload)
        candidate = write_glb(after, packed_payload)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open('xb') as f:
            f.write(candidate)
        check, written_payload = read_glb(destination)
        if fingerprint(before, original_payload) != fingerprint(check, written_payload):
            raise ValueError(f'Compacted GLB changed reachable contents: {destination}')
        old_size = original.stat().st_size
        new_size = len(candidate)
        input_bytes += old_size
        output_bytes += new_size
        print(f'{original.relative_to(args.input)}: {old_size:,} -> {new_size:,} bytes ({1-new_size/old_size:.1%} reduced)')
    print(f'Total: {input_bytes:,} -> {output_bytes:,} bytes ({1-output_bytes/input_bytes:.1%} reduced)')


if __name__ == '__main__':
    main()
