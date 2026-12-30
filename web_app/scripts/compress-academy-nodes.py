"""Encode newly edited classroom mesh primitives with the installed Blender Draco bridge."""
from argparse import ArgumentParser
from ctypes import CDLL, c_bool, c_char_p, c_size_t, c_uint8, c_uint32, c_uint64, c_void_p, create_string_buffer
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


EXTENSION = 'KHR_draco_mesh_compression'


def encoder_for(path):
    library = CDLL(str(path.resolve()))
    signatures = {
        'encoderCreate': (c_void_p, [c_uint32]),
        'encoderRelease': (None, [c_void_p]),
        'encoderSetCompressionLevel': (None, [c_void_p, c_uint32]),
        'encoderSetQuantizationBits': (None, [c_void_p, *([c_uint32] * 5)]),
        'encoderSetIndices': (None, [c_void_p, c_size_t, c_uint32, c_void_p]),
        'encoderSetAttribute': (c_uint32, [c_void_p, c_char_p, c_size_t, c_char_p, c_void_p, c_bool]),
        'encoderEncode': (c_bool, [c_void_p, c_uint8]),
        'encoderGetEncodedVertexCount': (c_uint32, [c_void_p]),
        'encoderGetEncodedIndexCount': (c_uint32, [c_void_p]),
        'encoderGetByteLength': (c_uint64, [c_void_p]),
        'encoderCopy': (None, [c_void_p, c_void_p]),
    }
    for name, (returns, arguments) in signatures.items():
        method = getattr(library, name)
        method.restype = returns
        method.argtypes = arguments
    return library


def encode(library, document, binary, primitive):
    accessors = document['accessors']
    attributes = {name: accessors[index] for name, index in primitive['attributes'].items()}
    indices = accessors[primitive['indices']]

    def buffer(accessor):
        view = document['bufferViews'][accessor['bufferView']]
        if view.get('byteStride') or accessor.get('byteOffset'):
            raise ValueError('Expected standalone packed classroom accessor')
        start = view.get('byteOffset', 0)
        return create_string_buffer(bytes(binary[start:start + view['byteLength']]))

    encoder = library.encoderCreate(attributes['POSITION']['count'])
    try:
        ids = {}
        buffers = []
        for name, attribute in attributes.items():
            payload = buffer(attribute)
            buffers.append(payload)
            ids[name] = library.encoderSetAttribute(encoder, name.encode(), attribute['componentType'],
                                                    attribute['type'].encode(), payload,
                                                    attribute.get('normalized', False))
        index_data = buffer(indices)
        library.encoderSetIndices(encoder, indices['componentType'], indices['count'], index_data)
        library.encoderSetCompressionLevel(encoder, 6)
        library.encoderSetQuantizationBits(encoder, 22, 16, 17, 12, 16)
        if not library.encoderEncode(encoder, 0):
            raise RuntimeError('Draco encoding failed for a classroom mesh')
        payload = create_string_buffer(library.encoderGetByteLength(encoder))
        library.encoderCopy(encoder, payload)
        indices['count'] = library.encoderGetEncodedIndexCount(encoder)
        vertices = library.encoderGetEncodedVertexCount(encoder)
        for attribute in attributes.values():
            attribute['count'] = vertices
        for accessor in (indices, *attributes.values()):
            del accessor['bufferView']
        return ids, payload.raw
    finally:
        library.encoderRelease(encoder)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('web', type=Path)
    parser.add_argument('bridge', type=Path)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--node', action='append', required=True, help='Source node name to encode')
    args = parser.parse_args()
    if args.source.resolve() == args.output.resolve():
        raise ValueError('Use a separate output directory')
    library = encoder_for(args.bridge)
    codec_spec = spec_from_file_location('campus_compact', args.web / 'scripts' / 'compact-campus-glb.py')
    codec = module_from_spec(codec_spec)
    codec_spec.loader.exec_module(codec)
    for relative in ('zones/academies_v50.glb', 'colliders/academies_v50_collider.glb'):
        document, binary = codec.read_glb(args.source / relative)
        additional = bytearray()
        meshes = {node['mesh'] for node in document['nodes']
                  if 'mesh' in node and node.get('extras', {}).get('source_object', node.get('name')) in args.node}
        encoded = 0
        for index in meshes:
            for primitive in document['meshes'][index]['primitives']:
                if EXTENSION in primitive.get('extensions', {}):
                    continue
                ids, payload = encode(library, document, binary, primitive)
                additional.extend(b'\0' * (-len(additional) % 4))
                start = len(binary) + len(additional)
                document['bufferViews'].append({'buffer': 0, 'byteOffset': start, 'byteLength': len(payload)})
                primitive.setdefault('extensions', {})[EXTENSION] = {
                    'bufferView': len(document['bufferViews']) - 1, 'attributes': ids}
                additional.extend(payload)
                encoded += 1
        additional.extend(b'\0' * (-len(additional) % 4))
        whole = bytes(binary) + bytes(additional)
        document['buffers'][0]['byteLength'] = len(whole)
        document, compact = codec.compact(document, whole)
        destination = args.output / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        contents = codec.write_glb(document, compact)
        destination.write_bytes(contents)
        print(relative, encoded, len(contents), flush=True)


if __name__ == '__main__':
    main()
