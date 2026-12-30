/** Rebuild the two Grade One stair/toilet blocks and remove the temporary courtyard stairs. */
import assert from 'node:assert/strict';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { resolve, dirname } from 'node:path';
import { Vector3, Matrix4, Quaternion } from 'three';
import { decodePrimitive, loadDracoDecoder, readGlb } from './optimize-web-assets.mjs';

const OLD = '19 高一学堂 · 两院四处楼梯和接桥';
const CORE = '19 高一学堂 · v50';
const OLD_ROOF = '高一学堂 · 两处后侧梯厕实拍外观';
const BLOCK = '高一学堂 · 后侧梯厕和跨廊屋顶';
const GUARDS = '高一学堂 · 中庭临空栏杆收口';
const FLOOR = [0.73, 4.28, 7.83];
const WINGS = [-17.51, 17.27];
const COURTS = [
  { openings: [-3.086, 1.815], edges: [-27.579, -7.596] },
  { openings: [-2.913, 2.548], edges: [7.609, 26.947] },
];
const c = .999390304;
const s = .034913704;
const world = ([q, y, r]) => [-330 + c*q + s*r, y, 151 - s*q + c*r];
const local = ([x, y, z]) => [c*(x+330) - s*(z-151), y, s*(x+330) + c*(z-151)];
const files = ['zones/academies_v50.glb', 'colliders/academies_v50_collider.glb'];
const [input, output] = process.argv.slice(2).map(value => resolve(value));
assert(input && output && input !== output, 'Usage: node relocate-grade-one-stair-toilet.mjs CURRENT_ASSETS CANDIDATE_ASSETS');
const draco = await loadDracoDecoder();
const encoderPath = fileURLToPath(new URL('../node_modules/three/examples/jsm/libs/draco/gltf/draco_encoder.js', import.meta.url));
const encoderModule = { exports:{} };
const require = createRequire(import.meta.url);
new Function('module','exports','require','__filename','__dirname',readFileSync(encoderPath,'utf8'))(
  encoderModule,encoderModule.exports,require,encoderPath,dirname(encoderPath)
);
const { api:encoderAPI } = await new Promise(resolve => encoderModule.exports({ onModuleLoaded:api => resolve({ api }) }));

function findMeshes(doc, name) {
  const found = [];
  function descend(index, parent) {
    const node = doc.nodes[index];
    const transform = node.matrix ? new Matrix4().fromArray(node.matrix) : new Matrix4().compose(
      new Vector3(...(node.translation ?? [0,0,0])),
      new Quaternion(...(node.rotation ?? [0,0,0,1])),
      new Vector3(...(node.scale ?? [1,1,1])),
    );
    transform.premultiply(parent);
    if ((node.extras?.source_object ?? node.name) === name) found.push({ index, node, transform });
    for (const child of node.children ?? []) descend(child, transform);
  }
  for (const index of doc.scenes[doc.scene ?? 0].nodes) descend(index, new Matrix4());
  return found;
}

function exactlyOne(array, label) {
  assert.equal(array.length, 1, label);
  return array[0];
}

function split(poly, axis, edge, sign) {
  const keep = [], rest = [];
  for (let i = 0; i < poly.length; i += 1) {
    const a = poly[(i + poly.length - 1) % poly.length], b = poly[i];
    const p = (a.local[axis] - edge) * sign, q = (b.local[axis] - edge) * sign;
    if ((p >= 0) !== (q >= 0)) {
      const t = p / (p - q);
      const lerp = (left, right) => left?.map((x, j) => x + (right[j] - x) * t);
      const hit = { point: lerp(a.point, b.point), local: lerp(a.local, b.local),
        normal: lerp(a.normal, b.normal), uv:a.uv.map((channel, index) => lerp(channel,b.uv[index])) };
      keep.push(hit);
      rest.push(hit);
    }
    (q >= 0 ? keep : rest).push(b);
  }
  return [keep, rest];
}

function removeArea(triangle, qMin, qMax, rMin, rMax) {
  let core = triangle;
  const outside = [];
  for (const [axis, edge, sign] of [[0,qMin,1],[0,qMax,-1],[2,rMin,1],[2,rMax,-1]]) {
    const [keep, rest] = split(core, axis, edge, sign);
    if (keep.length < 3) return [triangle];
    if (rest.length >= 3) outside.push(rest);
    core = keep;
  }
  return outside;
}

function trianglesOf(polygon) {
  const [a] = polygon;
  const origin = new Vector3(...a.point);
  const triangles = [];
  for (let i = 2; i < polygon.length; i += 1) {
    const b = polygon[i - 1], c = polygon[i];
    const side = new Vector3(...b.point).sub(origin);
    if (side.cross(new Vector3(...c.point).sub(origin)).lengthSq() > 1e-13) triangles.push([a,b,c]);
  }
  return triangles;
}

function convert(file, collision) {
  const { gltf: doc, bin } = readGlb(resolve(input, file));
  const bytes = [bin];
  let offset = bin.length;
  const points = new Vector3();

  function bufferView(chunk, target) {
    assert.equal(offset%4,0);
    const view = doc.bufferViews.push({ buffer:0, byteOffset:offset, byteLength:chunk.length,
      ...(target ? { target } : {}) })-1;
    const padded = Buffer.alloc(chunk.length + (4-chunk.length%4)%4);
    chunk.copy(padded);
    bytes.push(padded);
    offset += padded.length;
    return view;
  }

  function accessor(data, count, type, target, limits = {}) {
    const chunk = Buffer.from(data.buffer, data.byteOffset, data.byteLength);
    const view = bufferView(chunk, target);
    const componentType = data instanceof Uint32Array ? 5125 : 5126;
    return doc.accessors.push({ bufferView:view, componentType, count, type, ...limits }) - 1;
  }

  function encodeCollision(p, order, min, max) {
    assert(doc.extensionsUsed.includes('KHR_draco_mesh_compression'));
    const output = new encoderAPI.DracoInt8Array();
    const geometry = new encoderAPI.Mesh();
    const builder = new encoderAPI.MeshBuilder();
    const encoder = new encoderAPI.Encoder();
    try {
      builder.AddFacesToMesh(geometry,order.length/3,order);
      const position = builder.AddFloatAttributeToMesh(geometry,encoderAPI.POSITION,p.length/3,3,p);
      encoder.SetSpeedOptions(7,5);
      encoder.SetAttributeQuantization(encoderAPI.POSITION,22);
      const size = encoder.EncodeMeshToDracoBuffer(geometry,output);
      assert(size > 0,'Collision Draco encoding failed');
      const encoded = Buffer.alloc(size);
      for (let i=0; i<size; i+=1) encoded[i]=output.GetValue(i);
      const indices = doc.accessors.push({ componentType:5125, count:order.length, type:'SCALAR' })-1;
      const positionAccessor = doc.accessors.push({ componentType:5126, count:p.length/3, type:'VEC3', min,max })-1;
      return { attributes:{ POSITION:positionAccessor },indices,
        extensions:{ KHR_draco_mesh_compression:{ bufferView:bufferView(encoded), attributes:{ POSITION:position } } } };
    } finally {
      for (const object of [encoder,builder,geometry,output]) encoderAPI.destroy(object);
    }
  }

  function primitive(tris, material, dracoCollision = false) {
    const records = [];
    const byVertex = new Map();
    const order = new Uint32Array(tris.length * 3);
    let cursor=0;
    for (const triangle of tris) for (const vertex of triangle) {
      const key = [...vertex.point,...(vertex.normal ?? []),...(vertex.uv ?? []).flat()].map(Math.fround).join(',');
      let index = byVertex.get(key);
      if (index === undefined) {
        index = records.length;
        records.push(vertex);
        byVertex.set(key,index);
      }
      order[cursor++] = index;
    }
    const p = Float32Array.from(records.flatMap(record => record.point));
    const min = [Infinity,Infinity,Infinity], max = [-Infinity,-Infinity,-Infinity];
    for (let i = 0; i < p.length; i += 1) {
      min[i%3] = Math.min(min[i%3], p[i]);
      max[i%3] = Math.max(max[i%3], p[i]);
    }
    if (dracoCollision) return encodeCollision(p,order,min,max);
    const attributes = { POSITION: accessor(p, records.length, 'VEC3', 34962, { min, max }) };
    if (records[0].normal) {
      const normals = records.flatMap(record => points.fromArray(record.normal).normalize().toArray());
      attributes.NORMAL = accessor(Float32Array.from(normals), records.length, 'VEC3', 34962);
    }
    for (const [index, channel] of (records[0].uv ?? []).entries()) {
      assert.equal(channel.length,2);
      attributes[`TEXCOORD_${index}`] = accessor(Float32Array.from(records.flatMap(record => record.uv[index])),
        records.length, 'VEC2', 34962);
    }
    const indices = accessor(order, order.length, 'SCALAR', 34963);
    return { attributes, indices, ...(Number.isInteger(material) ? { material } : {}) };
  }

  function records(part, transform) {
    const { positions, normals, uvs, indices } = decodePrimitive(draco, doc, bin, part, 'TEXCOORD_0');
    const channels = uvs ? [uvs] : [];
    for (let index=1; part.attributes[`TEXCOORD_${index}`] !== undefined; index+=1) {
      channels.push(decodePrimitive(draco,doc,bin,part,`TEXCOORD_${index}`).uvs);
    }
    const vertices = Array.from({ length:positions.length / 3 }, (_, index) => {
      const point = Array.from(positions.subarray(index * 3, index * 3 + 3));
      return { point, local:local(points.fromArray(point).applyMatrix4(transform).toArray()),
        normal:normals && Array.from(normals.subarray(index * 3, index * 3 + 3)),
        uv:channels.map(channel => Array.from(channel.subarray(index * 2, index * 2 + 2))) };
    });
    return { vertices, indices };
  }

  function detach(name) {
    const { index } = exactlyOne(findMeshes(doc,name), name);
    for (const parent of [...doc.nodes, ...doc.scenes]) {
      for (const key of ['children','nodes']) if (parent[key]) parent[key] = parent[key].filter(id => id !== index);
    }
  }
  detach(OLD);

  const { node, transform } = exactlyOne(findMeshes(doc,CORE), CORE);
  const floorChanges = [0, 0];
  const shell = doc.meshes[node.mesh];
  shell.primitives = shell.primitives.flatMap(part => {
    const { vertices, indices } = records(part, transform);
    let changed = false;
    const kept = [];
    for (let i = 0; i < indices.length; i += 3) {
      const verticesOfFace = [vertices[indices[i]],vertices[indices[i+1]],vertices[indices[i+2]]];
      const levels = verticesOfFace.map(vertex => vertex.local[1]);
      const minLevel = Math.min(...levels), maxLevel = Math.max(...levels);
      // Clip the flat top and underside of the upper storey slabs within each
      // stairwell. Other floors, walls and the existing outer annex remain intact.
      const floor = FLOOR.slice(1).find(y => minLevel >= y-.25 && maxLevel <= y+.018 && maxLevel-minLevel < .028);
      let polys = [verticesOfFace];
      if (floor && Math.max(...verticesOfFace.map(vertex => vertex.local[0])) >= -24.08 &&
        Math.min(...verticesOfFace.map(vertex => vertex.local[0])) <= -19.93) {
        for (const [wing, r] of WINGS.entries()) {
          const next = removeArea(verticesOfFace, -24.08, -19.93, r-1.41, r+1.41);
          if (next.length !== 1 || next[0] !== verticesOfFace) {
            floorChanges[wing] += 1;
            changed = true;
            polys = next;
            break;
          }
        }
      }
      if (!floor || polys.length === 1 && polys[0] === verticesOfFace) kept.push(verticesOfFace);
      else for (const poly of polys) kept.push(...trianglesOf(poly));
    }
    if (!changed) return [part];
    assert(Object.keys(part.attributes).every(key => ['POSITION','NORMAL'].includes(key) || /^TEXCOORD_\d+$/.test(key)), JSON.stringify(part.attributes));
    return kept.length ? [primitive(kept,part.material,collision)] : [];
  });
  assert(floorChanges.every(n => n >= 4), JSON.stringify(floorChanges));

  if (!collision) {
    const { node, transform } = exactlyOne(findMeshes(doc,OLD_ROOF), OLD_ROOF);
    const inverse = transform.clone().invert();
    const mesh = doc.meshes[node.mesh];
    mesh.primitives = mesh.primitives.map(part => {
      const { vertices, indices } = records(part,transform);
      if (Math.max(...vertices.map(vertex => vertex.local[1])) < 11.30) return part;
      for (const vertex of vertices) {
        if (vertex.local[1] < 11.30) continue;
        const [q,y,r] = vertex.local;
        const delta = Math.max(0, q + 24.90) / 7.18 * 6.94;
        vertex.point = points.fromArray(world([q+delta,y,r])).applyMatrix4(inverse).toArray();
      }
      const tris = [];
      for (let i=0; i<indices.length; i+=3) {
        const tri = [vertices[indices[i]],vertices[indices[i+1]],vertices[indices[i+2]]];
        const [a,b,c] = tri.map(vertex => new Vector3(...vertex.point));
        const normal = b.sub(a).cross(c.sub(a)).normalize().toArray();
        tris.push(tri.map(vertex => ({ ...vertex, normal })));
      }
      return primitive(tris,part.material);
    });
  }

  function tone(name, color, roughness) {
    if (collision) return name;
    doc.materials ??= [];
    return doc.materials.push({ name, pbrMetallicRoughness: { baseColorFactor:[...color,1],
      metallicFactor:0, roughnessFactor:roughness } })-1;
  }
  const brick = tone('高一梯厕 · 红砖',[.35,.112,.078],.94);
  const tile = tone('高一梯厕 · 灰石阶面',[.48,.45,.39],.82);
  const walls = tone('高一梯厕 · 暖灰瓷砖',[.57,.54,.46],.80);
  const steel = tone('高一梯厕 · 深灰扶栏',[.072,.078,.072],.54);
  const cobalt = tone('高一梯厕 · 蓝灰隔板',[.13,.19,.21],.71);

  function meshBuilder() {
    const faces = new Map();
    function face(points, material) {
      const corners = points.map(p => new Vector3(...world(p)));
      const [a,b,c] = corners;
      const normal = b.clone().sub(a).cross(c.clone().sub(a)).normalize().toArray();
      const records = corners.map(point => ({ point:point.toArray(), ...(collision ? {} : { normal }) }));
      if (!faces.has(material)) faces.set(material,[]);
      for (let i=2; i<records.length; i+=1) faces.get(material).push([records[0],records[i-1],records[i]]);
    }
    function prism(q0,q1,r0,r1,y0,top0,material,top1=top0,bottom1=y0) {
      assert(q1>q0 && r1>r0);
      const a=[q0,y0,r0], b=[q1,bottom1,r0], c=[q1,bottom1,r1], d=[q0,y0,r1];
      const e=[q0,top0,r0], f=[q1,top1,r0], g=[q1,top1,r1], h=[q0,top0,r1];
      for (const side of [[a,b,c,d],[e,h,g,f],[a,e,f,b],[b,f,g,c],[c,g,h,d],[d,h,e,a]]) face(side,material);
    }
    function attach(name) {
      const primitives=Array.from(faces, ([material,tris])=>primitive(tris,material));
      const mesh=doc.meshes.push({ name, primitives })-1;
      const index=doc.nodes.push({ name,mesh,extras:{ source_object:name, source_collection:'12  湖畔 · 教学区与场馆' } })-1;
      doc.scenes[doc.scene ?? 0].nodes.push(index);
    }
    return { prism, attach };
  }

  const guardMesh = meshBuilder();
  for (const { openings,edges } of COURTS) for (const y of FLOOR.slice(1)) {
    for (const [index,r] of edges.entries()) for (const q of openings) {
      const centre = r + (index === 0 ? -.075 : .075);
      const start=q-1.10, end=q+1.10;
      if (collision) guardMesh.prism(start,end,centre-.03,centre+.03,y-.01,y+1.08,steel);
      else {
        for (const h of [.10,1.06]) guardMesh.prism(start,end,centre-.023,centre+.023,y+h-.024,y+h+.024,steel);
        for (let i=0; i<=16; i+=1) {
          const post = start + (end-start)*i/16;
          guardMesh.prism(post-.014,post+.014,centre-.016,centre+.016,y+.07,y+1.06,steel);
        }
      }
    }
  }
  guardMesh.attach(GUARDS);

  const annex = meshBuilder();
  const prism = annex.prism;
  function stair(q0,q1,r0,r1,lo,hi) {
    if (collision) prism(q0,q1,r0,r1,lo-.17,lo,tile,hi,hi-.17);
    else for (let i=0; i<10; i+=1) {
      const a=q0+(q1-q0)*i/10, b=q0+(q1-q0)*(i+1)/10;
      const y=lo+(hi-lo)*(hi > lo ? i+1 : i)/10;
      prism(a,b,r0,r1,y-.23,y,tile);
    }
  }

  for (const r of WINGS) {
    for (const [i,y] of FLOOR.entries()) {
      const wallTop = i===2 ? 11.26 : FLOOR[i+1]-.19;
      const door0=r-.68, door1=r+.68;
      // Independent toilet on the courtyard side of the transverse hallway.
      prism(-15.55,-15.37,r-2.47,door0,y,wallTop,brick);
      prism(-15.55,-15.37,door1,r+2.47,y,wallTop,brick);
      prism(-15.55,-15.37,door0,door1,y+2.25,wallTop,brick);
      prism(-11.58,-11.40,r-2.47,r+2.47,y,wallTop,brick);
      for (const edge of [r-2.47,r+2.29]) prism(-15.37,-11.58,edge,edge+.18,y,wallTop,brick);
      // Keep doors and hallway clear. The rear partition offsets the cubicle entries.
      prism(-12.74,-12.65,r-2.25,r+.86,y+.12,y+1.96,cobalt);
      for (const side of [r-1.33,r-.44,r+.46]) prism(-12.65,-11.60,side,side+.08,y+.12,y+1.96,cobalt);
      if (!collision) {
        for (const side of [r-1.78,r-.89,r+.02]) prism(-12.06,-11.67,side-.17,side+.17,y+.14,y+.23,walls);
        prism(-15.53,-11.44,r-2.43,r+2.43,y+.001,y+.008,walls);
      }
      // At the top storey only the returning flight opens into the level.
      if (i===FLOOR.length-1) prism(-19.96,-19.89,r-1.40,r-.075,y,y+1.06,steel);
    }
    for (const [i,lo] of FLOOR.slice(0,-1).entries()) {
      const hi=FLOOR[i+1], mid=(lo+hi)/2;
      stair(-22.67,-19.93,r-1.39,r-.095,mid,lo);
      stair(-22.67,-19.93,r+.095,r+1.39,mid,hi);
      prism(-24.09,-22.67,r-1.41,r+1.41,mid-.19,mid,tile);
      prism(-22.67,-19.93,r-.07,r+.07,lo-.07,hi-.06,brick);
    }
    for (const edge of [r-1.46,r+1.39]) prism(-24.09,-19.93,edge,edge+.07,FLOOR[0]-.06,FLOOR.at(-1)+.98,brick);
    prism(-15.55,-11.4,r-2.48,r+2.48,11.26,11.32,walls);
  }
  annex.attach(BLOCK);

  const binary = Buffer.concat(bytes);
  doc.buffers[0].byteLength = binary.length;
  const json = Buffer.from(JSON.stringify(doc));
  const pad = Buffer.alloc((4-json.length%4)%4,0x20);
  const header = Buffer.alloc(20);
  header.write('glTF');
  header.writeUInt32LE(2,4);
  header.writeUInt32LE(28+json.length+pad.length+binary.length,8);
  header.writeUInt32LE(json.length+pad.length,12);
  header.write('JSON',16);
  const binHeader = Buffer.alloc(8);
  binHeader.writeUInt32LE(binary.length);
  binHeader.write('BIN\0',4);
  const out = resolve(output,file);
  mkdirSync(dirname(out),{recursive:true});
  writeFileSync(out,Buffer.concat([header,json,pad,binHeader,binary]),{flag:'wx'});
  console.log(file,'旧院梯移除，梯井楼板处理',floorChanges);
}

for (const [index,file] of files.entries()) convert(file,index===1);
const data = JSON.parse(readFileSync(resolve(input,'landmarks.json'),'utf8'));
delete data.local_revision.grade_one_four_courtyard_stairs;
data.local_revision.grade_one_rear_stair_toilet = {
  floor_levels_m:FLOOR,
  layout:'两处均为屋顶横跨后廊，厕所靠院，楼梯靠外',
  stair_configuration:'依据附楼净空估建两跑',
  entrances:WINGS.map(r => FLOOR.map(y => world([-17.35,y,r]))),
};
writeFileSync(resolve(output,'landmarks.json'),JSON.stringify(data,null,2)+'\n',{flag:'wx'});
