import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

const [app, source, candidate=source, output] = process.argv.slice(2);
const require = createRequire(resolve(app, 'package.json'));
const Rapier = require('@dimforge/rapier3d-compat');
const { Box3, Matrix4, Quaternion, Vector3 } = require('three');
const { readGlb, decodePrimitive, loadDracoDecoder } = await import(
  pathToFileURL(resolve(app, 'scripts/optimize-web-assets.mjs'))
);
await Rapier.init();
const decoder = await loadDracoDecoder();
const area = new Box3(new Vector3(-425, -5, -505), new Vector3(-302, 60, -315));
const legacy = /^O6 · (?:初中学堂|高一学堂|高二学堂（新综合楼）|新综合楼 · (?:西翼\d+|入口转盘)|兰溪湖|兰溪石岸|状元桥|状元桥北岸广场|桥头圆形树坛广场|滨水大道与桥头广场)(?:$| · )/u;
const worlds = [new Rapier.World({ x: 0, y: 0, z: 0 }), new Rapier.World({ x: 0, y: 0, z: 0 })];
const names = [new Map(), new Map()];
const bounds = [new Map(), new Map()];
for (const [index, relative] of [
  [0, 'colliders/campus_collider.glb'], [0, 'colliders/academies_v50_collider.glb'],
  [1, 'zones/zone_01_heritage_core.glb'], [1, 'zones/zone_02_campus_modern.glb'],
  [1, 'zones/academies_v50.glb'],
]) {
  const file = resolve(candidate, relative);
  const { gltf, bin } = readGlb(existsSync(file) ? file : resolve(source, relative));
  function read(indexNode, parent) {
    const node = gltf.nodes[indexNode];
    const name = node.extras?.source_object ?? node.name ?? '';
    if (legacy.test(name)) return;
    const transform = (node.matrix ? new Matrix4().fromArray(node.matrix) : new Matrix4().compose(
      new Vector3(...(node.translation ?? [0, 0, 0])),
      new Quaternion(...(node.rotation ?? [0, 0, 0, 1])),
      new Vector3(...(node.scale ?? [1, 1, 1])),
    )).premultiply(parent);
    for (const primitive of gltf.meshes?.[node.mesh]?.primitives ?? []) {
      const { min, max } = gltf.accessors[primitive.attributes.POSITION];
      if (min && max && !area.intersectsBox(new Box3(new Vector3(...min), new Vector3(...max)).applyMatrix4(transform))) continue;
      const { positions, indices } = decodePrimitive(decoder, gltf, bin, primitive);
      const p = new Vector3();
      for (let i = 0; i < positions.length; i += 3) {
        p.fromArray(positions, i).applyMatrix4(transform).toArray(positions, i);
      }
      const key = relative + ' ' + name;
      let bbox = bounds[index].get(key);
      if (!bbox) {
        bbox = new Box3();
        bounds[index].set(key, bbox);
      }
      const probe = new Box3().setFromArray(positions);
      bbox.union(probe);
      const collider = worlds[index].createCollider(Rapier.ColliderDesc.trimesh(positions, indices));
      names[index].set(collider.handle, key);
    }
    for (const child of node.children ?? []) read(child, transform);
  }
  for (const node of gltf.scenes[gltf.scene ?? 0].nodes) read(node, new Matrix4());
}
worlds.forEach(world => world.step());

const metadata = JSON.parse(readFileSync(resolve(candidate, 'landmarks.json')));
const stair = metadata.road_rework_stage.north_terrace_and_stairs.stairs;
const center = x => stair.start[2] + (stair.end[2] - stair.start[2]) * (x-stair.start[0]) / (stair.end[0]-stair.start[0]);
const summary = [];
const compactName = [[],[]];
const round = y=>Math.round(y*1000)/1000;
for (let x=-405; x<=-304; x+=.5) {
  const row=[];
  for (let offset=-66; offset<=105; offset+=.5) {
    const z=center(x)-offset;
    const ray = new Rapier.Ray({x,y:43,z},{x:0,y:-1,z:0});
    const hits = worlds.map((world, mode) => {
      const result = new Map();
      world.intersectionsWithRay(ray, 48, true, hit => {
        const name = names[mode].get(hit.collider.handle);
        const id = compactName[mode].indexOf(name);
        if(id<0) compactName[mode].push(name);
        const code = id<0 ? compactName[mode].length-1 : id;
        const value = round(43-hit.timeOfImpact);
        if(value>(result.get(code)??-50))result.set(code, value);
        return true;
      });
      return Array.from(result).sort((a,b)=>b[1]-a[1]);
    });
    row.push(hits);
  }
  summary.push(row);
}

const data = { regions: bounds.map(b=>Array.from(b,([k,v])=>[k,v.min.toArray(),v.max.toArray()])),
  names:compactName, x0:-405, offset0:-66, step:.5, center:[stair.start,stair.end], samples:summary };
writeFileSync(output, JSON.stringify(data));
