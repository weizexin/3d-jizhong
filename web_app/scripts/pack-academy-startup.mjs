import assert from 'node:assert/strict';
import { MeshoptDecoder, MeshoptEncoder } from 'meshoptimizer';

export function packAcademyStartup({ gltf, bin }, decodePrimitive) {
  assert.deepEqual(gltf.buffers, [{ byteLength: bin.byteLength }]);
  const extension = 'EXT_meshopt_compression';

  const nodes = gltf.nodes.filter(node => node.extras?.source_object === '19 高一学堂 · v50');
  assert.equal(nodes.length, 1, 'Expected a single Grade One collider node');
  const { primitives } = gltf.meshes[nodes[0].mesh];
  assert.equal(primitives.length, 1);
  const [primitive] = primitives;
  assert.deepEqual(Object.keys(primitive.attributes), ['POSITION']);
  assert.equal(primitive.extensions, undefined, 'Expected raw position and index accessors');
  const positionInfo = gltf.accessors[primitive.attributes.POSITION];
  const indexInfo = gltf.accessors[primitive.indices];
  const positionView = gltf.bufferViews[positionInfo.bufferView];
  const indexView = gltf.bufferViews[indexInfo.bufferView];
  assert.equal(positionView.buffer, 0);
  assert.equal(indexView.buffer, 0);
  assert.equal(positionView.byteOffset + positionView.byteLength, indexView.byteOffset);
  const previousEnd = indexView.byteOffset + indexView.byteLength;
  assert(previousEnd <= bin.byteLength);
  const followingViews = [];
  for (const view of gltf.bufferViews) {
    if (view === positionView || view === indexView) continue;
    assert.equal(view.buffer, 0);
    const start = view.byteOffset ?? 0;
    if (start >= previousEnd) followingViews.push(view);
    else assert(start + view.byteLength <= positionView.byteOffset, 'Another view overlaps the target buffers');
  }
  for (const info of [positionInfo, indexInfo]) {
    assert.equal(gltf.accessors.filter(item => item.bufferView === info.bufferView).length, 1);
    assert.equal(gltf.meshes.flatMap(mesh => mesh.primitives)
      .some(item => item.extensions?.KHR_draco_mesh_compression?.bufferView === info.bufferView), false);
    assert.equal(gltf.images?.some(image => image.bufferView === info.bufferView) ?? false, false);
  }

  const { positions, indices } = decodePrimitive(null, gltf, bin, primitive);
  const shortIndices = Uint16Array.from(indices);
  assert(indices.every((value, index) => value === shortIndices[index]), 'Collider indices exceed Uint16 range');
  indexInfo.componentType = 5123;

  const bytes = data => Buffer.from(data.buffer, data.byteOffset, data.byteLength);
  const padding = size => Buffer.alloc((4 - size % 4) % 4);
  const chunks = [bin.subarray(0, positionView.byteOffset)];
  let streamOffset = positionView.byteOffset;
  let fallbackOffset = 0;

  function packView(view, accessor, values, stride, mode) {
    const raw = bytes(values);
    const stream = MeshoptEncoder.encodeGltfBuffer(raw, accessor.count, stride, mode);
    const decoded = new Uint8Array(raw.byteLength);
    MeshoptDecoder.decodeGltfBuffer(decoded, accessor.count, stride, stream, mode);
    assert(bytes(decoded).equals(raw), `Meshopt changed ${mode} data`);
    chunks.push(stream, padding(stream.byteLength));
    gltf.bufferViews[accessor.bufferView] = {
      buffer: 1, byteOffset: fallbackOffset, byteLength: raw.byteLength, target: view.target,
      ...(mode === 'ATTRIBUTES' ? { byteStride: stride } : {}),
      extensions: { [extension]: {
        buffer: 0, byteOffset: streamOffset, byteLength: stream.byteLength,
        byteStride: stride, count: accessor.count, mode,
      } },
    };
    streamOffset += stream.byteLength + padding(stream.byteLength).byteLength;
    fallbackOffset += raw.byteLength;
  }

  packView(positionView, positionInfo, positions, 12, 'ATTRIBUTES');
  packView(indexView, indexInfo, shortIndices, 2, 'INDICES');
  const offsetDelta = streamOffset - previousEnd;
  for (const view of followingViews) view.byteOffset += offsetDelta;
  chunks.push(bin.subarray(previousEnd));
  const payload = Buffer.concat(chunks);
  gltf.buffers[0].byteLength = payload.byteLength;
  gltf.buffers.push({ byteLength: fallbackOffset, extensions: { [extension]: { fallback: true } } });
  gltf.extensionsUsed.push(extension);
  gltf.extensionsRequired.push(extension);

  const json = Buffer.from(JSON.stringify(gltf));
  const metadata = Buffer.concat([json, Buffer.alloc(padding(json.byteLength).byteLength, 0x20)]);
  const header = Buffer.alloc(20);
  header.write('glTF', 0);
  header.writeUInt32LE(2, 4);
  header.writeUInt32LE(28 + metadata.byteLength + payload.byteLength, 8);
  header.writeUInt32LE(metadata.byteLength, 12);
  header.write('JSON', 16);
  const binaryHeader = Buffer.alloc(8);
  binaryHeader.writeUInt32LE(payload.byteLength, 0);
  binaryHeader.write('BIN\0', 4);
  const candidate = Buffer.concat([header, metadata, binaryHeader, payload]);
  return candidate;
}
