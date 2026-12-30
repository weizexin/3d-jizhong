import { readFileSync, writeFileSync } from 'node:fs';
import { Matrix4, Quaternion, Vector3 } from "three";
import { readGlb, decodePrimitive, loadDracoDecoder } from "./optimize-web-assets.mjs";
const [file, config, output] = process.argv.slice(2);
const { gltf, bin } = readGlb(file);
const draco = await loadDracoDecoder();
const selections = JSON.parse(readFileSync(config));
const meshPoints = [];
function visit(index, parent) {
  const node = gltf.nodes[index];
  const name = node.extras?.source_object ?? node.name;
  const mat = node.matrix
    ? new Matrix4().fromArray(node.matrix)
    : new Matrix4().compose(new Vector3(...(node.translation ?? [0,0,0])),
      new Quaternion(...(node.rotation ?? [0,0,0,1])), new Vector3(...(node.scale ?? [1,1,1])));
  mat.premultiply(parent);
  const allowed = selections[name];
  if (allowed && node.mesh !== undefined) {
    for (const primitive of gltf.meshes[node.mesh].primitives) {
      const material = gltf.materials[primitive.material]?.name;
      if (!allowed.includes(material) && !allowed.includes('*')) continue;
      const { positions, indices } = decodePrimitive(draco, gltf, bin, primitive);
      const point = new Vector3();
      const verts = [];
      for (let i = 0; i < positions.length; i += 3) {
        verts.push(point.fromArray(positions, i).applyMatrix4(mat).toArray().map(x => Number(x.toFixed(5))));
      }
      meshPoints.push({ name, material, verts, indices: [...indices] });
    }
  }
  for (const child of node.children ?? []) visit(child, mat);
}
for (const root of gltf.scenes[gltf.scene ?? 0].nodes) visit(root, new Matrix4());
writeFileSync(output, JSON.stringify(meshPoints));
for (const { name, material, verts, indices } of meshPoints) {
  const lows = [Infinity, Infinity, Infinity];
  const highs = [-Infinity, -Infinity, -Infinity];
  for (const p of verts) p.forEach((x,i) => {
    lows[i] = Math.min(lows[i], x);
    highs[i] = Math.max(highs[i], x);
  });
  console.log(JSON.stringify({ name, material, faces: indices.length/3, lows, highs }));
}
