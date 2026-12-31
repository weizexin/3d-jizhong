import assert from 'node:assert/strict';
import { Matrix4, Quaternion, Vector3 } from 'three';

const SHELL = '19 高一学堂 · v50';
const ANNEX = '高一学堂 · 后侧梯厕和跨廊屋顶';

function wallPlanes(file, decode, alignment, levels) {
  const { gltf } = file;
  const position = new Vector3();
  const [originX, originZ] = alignment.axis_origin_xz_m;
  const [dx, dz] = alignment.q_direction_xz;
  const result = Object.fromEntries([SHELL, ANNEX].map((label) => [
    label, alignment.section_centres_r_m.map(() => levels.map(() => [])),
  ]));

  function visit(index, parent) {
    const node = gltf.nodes[index];
    const matrix = node.matrix ? new Matrix4().fromArray(node.matrix) : new Matrix4().compose(
      new Vector3(...(node.translation ?? [0, 0, 0])),
      new Quaternion(...(node.rotation ?? [0, 0, 0, 1])),
      new Vector3(...(node.scale ?? [1, 1, 1])),
    );
    matrix.premultiply(parent);
    const label = node.extras?.source_object ?? node.name;
    if (result[label]) {
      const parts = gltf.meshes[node.mesh].primitives;
      for (const primitive of label === ANNEX ? parts.slice(0, 1) : parts) {
        const { positions, indices } = decode(file, primitive);
        const points = Array.from({ length: positions.length / 3 }, (_, i) => {
          position.fromArray(positions, 3 * i).applyMatrix4(matrix);
          const x = position.x - originX;
          const z = position.z - originZ;
          return [x * dx + z * dz, position.y, -x * dz + z * dx];
        });
        for (let i = 0; i < indices.length; i += 3) {
          const face = [0, 1, 2].map((k) => points[indices[i + k]]);
          const qs = face.map(([q]) => q);
          const minQ = Math.min(...qs);
          const maxQ = Math.max(...qs);
          if (maxQ - minQ > .013 || minQ < -25.05 || maxQ > -10.4) continue;
          const ys = face.map((point) => point[1]);
          const rs = face.map((point) => point[2]);
          alignment.section_centres_r_m.forEach((centre, group) => {
            if (Math.min(...rs) < centre - 5.10 || Math.max(...rs) > centre + 5.10) return;
            levels.forEach((level, floor) => {
              const sample = level + .62;
              if (Math.min(...ys) <= sample && Math.max(...ys) >= sample) {
                result[label][group][floor].push((minQ + maxQ) / 2);
              }
            });
          });
        }
      }
    }
    for (const child of node.children ?? []) visit(child, matrix);
  }

  for (const root of gltf.scenes[gltf.scene ?? 0].nodes) visit(root, new Matrix4());
  return result;
}

export function verifyRearAnnexWallAlignment(file, decode, alignment, levels, label) {
  const profiles = wallPlanes(file, decode, alignment, levels);
  const row = [];
  for (let group = 0; group < profiles[ANNEX].length; group += 1) {
    for (let floor = 0; floor < levels.length; floor += 1) {
      const inner = profiles[ANNEX][group][floor];
      const shell = profiles[SHELL][group][floor];
      const expected = alignment.hallway_doors_q_m;
      const stairsSide = inner.filter((q) => q < alignment.corridor_axis_q_m);
      const toiletSide = inner.filter((q) => q > alignment.corridor_axis_q_m);
      assert(stairsSide.length && toiletSide.length, `${label} 后厅 ${group + 1} 第 ${floor + 1} 层缺少一侧梯厕墙`);
      const doors = [Math.max(...stairsSide), Math.min(...toiletSide)];
      assert(doors.every((q, i) => Math.abs(q - expected[i]) <= .04),
        `${label} 后厅 ${group + 1} 第 ${floor + 1} 层通廊范围 ${doors}`);
      const outside = [...shell, ...inner];
      for (const q of alignment.end_walls_q_m) {
        assert(outside.some((wall) => Math.abs(wall - q) <= .035),
          `${label} 后厅 ${group + 1} 第 ${floor + 1} 层缺少外端墙 q=${q}`);
      }
      row.push({ group: group + 1, floor: floor + 1, xz_local_r_m: alignment.section_centres_r_m[group],
        doors_q_m: doors.map((q) => +q.toFixed(3)) });
    }
  }
  return row;
}
