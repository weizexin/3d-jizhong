import assert from 'node:assert/strict';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { loadModel } from '../普通教室走廊门窗/src/load-model.mjs';
import { Writer, loadFaces } from '../普通教室走廊门窗/src/mesh-patch.mjs';

const [app, assets, destination] = process.argv.slice(2).map(p => resolve(p));
assert(destination && assets !== destination, 'Usage: align-b-entry.mjs WEB INPUT_ASSETS OUTPUT_ASSETS');
const loader = await loadModel(app);
const three = await import(pathToFileURL(join(app,'node_modules/three/build/three.module.js')));
const slab = /^O6 · 男生宿舍三区B座(?: · 折翼)?\.001$/u;
const dorm = /^O6 · 男生宿舍三区B座(?! · 连廊)/u;
const oldDeck = /^O6 · 男生宿舍三区B座 · 连廊(?: · 细部)?\.001$/u;
const oldTerrain = '男三上层广场与宿舍 · 等高线台地';
const entrance = '男生宿舍三区B座 · 齐路入户平台';
const berth = '男生宿舍三区B座 · 托基内地面';
const shift = 31.844 - 38.12;
const lowerFloor = 37.57 + shift;
const roadY = 31.843;
const originalGroundY = 31.792;
const mainBase = [[-431.171, -442.909], [-419.414, -443.938], [-424.503, -502.116], [-436.260, -501.087]];
const centroid = mainBase.reduce((a,b) => a.map((v,i) => v+b[i]/4),[0,0]);
const clip = mainBase.map(p => {
  const normal = p.map((v,i) => v-centroid[i]);
  const d = Math.hypot(...normal);
  return p.map((v,i) => v+.045*normal[i]/d);
});
const ends = [-446.60, -444.00];
const thirdFloorOld = 37.55;
const baseBefore = 31.30;
const baseAfter = 30.56;
const round = v => +v.toFixed(6);
function roadEdge(z) { return -388.714+(z+396.714)*(-5.098/72.430)-3.00742; }
function wingFace(z) { return -395.602+(z+450.331)*(-1.029/11.756); }
function nodeName(node) { return node.extras?.source_object ?? node.name; }
function setTranslation(node, shiftY, parentMatrix) {
  const transform = new three.Matrix4().makeTranslation(0,shiftY,0);
  const current = node.matrix ? new three.Matrix4().fromArray(node.matrix) : new three.Matrix4().compose(
    new three.Vector3(...(node.translation ?? [0,0,0])), new three.Quaternion(...(node.rotation ?? [0,0,0,1])), new three.Vector3(...(node.scale ?? [1,1,1])));
  node.matrix = new three.Matrix4().multiplyMatrices(parentMatrix.clone().invert(),transform).multiply(parentMatrix).multiply(current).toArray();
  for (const key of ['translation','rotation','scale']) delete node[key];
}
function planeSide(point, a,b) {return (b[0]-a[0])*(point[2]-a[1])-(b[1]-a[1])*(point[0]-a[0]);}
function split(poly, a, b) {
  const inner = [], outer = [];
  for(let i=0;i<poly.length;i++) {
    const p=poly[i],q=poly[(i+1)%poly.length],s=planeSide(p.position,a,b),t=planeSide(q.position,a,b);
    (s<=0?inner:outer).push(p);
    if ((s<=0)===(t<=0)) continue;
    const f=s/(s-t);
    const interpolate = (one,two)=>one.map((v,k)=>v+f*(two[k]-v));
    const v = {position:interpolate(p.position,q.position), attributes:p.attributes.map((c,k)=>interpolate(c,q.attributes[k]))};
    inner.push(v);
    outer.push(v);
  }
  return [inner,outer];
}
function outsideFootprint(polygon) {
  if (clip.some((a,i)=>polygon.every(p=>planeSide(p.position,a,clip[(i+1)%clip.length])>0))) return [polygon];
  let remaining=polygon;
  const outside=[];
  for(let i=0;i<clip.length;i++) {
    const [inside,exterior]=split(remaining,clip[i],clip[(i+1)%clip.length]);
    if (inside.length<3) return [polygon];
    if (exterior.length>=3) outside.push(exterior);
    remaining=inside;
  }
  return outside;
}
function nondegenerate([a,b,c]) {
  const [u,v]=[b,c].map(p=>p.position.map((d,i)=>d-a.position[i]));
  return Math.hypot(u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0])>1e-7;
}
function trimGround(writer, document, payload, entry) {
  const mesh=document.meshes[entry.node.mesh];
  let cropped=0;
  mesh.primitives=mesh.primitives.flatMap(part=>{
    const {points,attributes,faces}=loadFaces(document,payload,part,loader,entry.matrix);
    const base=points.map((position,i)=>({position,attributes:attributes.map(([,values])=>values[i])}));
    const keep=[];
    let changed=0;
    for(let i=0;i<faces.length;i+=3) {
      const face=[base[faces[i]],base[faces[i+1]],base[faces[i+2]]];
      const cut=face.every(p=>p.position[1]<lowerFloor-.03)?[face]:outsideFootprint(face);
      if(cut.length!==1||cut[0]!==face) changed++;
      for(const p of cut)for(let k=2;k<p.length;k++) {
        const triangle=[p[0],p[k-1],p[k]];
        if(nondegenerate(triangle)) keep.push(...triangle.map(v=>v.attributes));
      }
    }
    cropped+=changed;
    return changed ? keep.length ? [writer.append(keep,attributes.map(([key])=>key),part.material)] : [] : [part];
  });
  assert(cropped>0,'B座主翼原场坪没有命中');
  return cropped;
}
function reshapeFoundation(writer, document, payload, entry) {
  const mesh=document.meshes[entry.node.mesh];
  const inverse=entry.matrix.clone().invert();
  const point=new three.Vector3();
  mesh.primitives=mesh.primitives.map(part=>{
    const {points,attributes,faces}=loadFaces(document,payload,part,loader,entry.matrix);
    const verts=points.map(([x,y,z],i)=>{
      const h=y>=thirdFloorOld?y+shift:baseAfter+(y-baseBefore)*(thirdFloorOld+shift-baseAfter)/(thirdFloorOld-baseBefore);
      const pos=point.set(x,h,z).applyMatrix4(inverse).toArray();
      return [pos,...attributes.slice(1).map(([,values])=>values[i])];
    });
    return writer.append(Array.from(faces,i=>verts[i]),attributes.map(([key])=>key),part.material);
  });
}
function geometry(writer, document, name, footprint, top, bottom, visual, color, closed=true) {
  const world=footprint.map(([x,z],i)=>[x,top[i],z]);
  const lower=footprint.map(([x,z],i)=>[x,bottom[i],z]);
  const faces=[[world[0],world[2],world[1]],[world[0],world[3],world[2]]];
  if (closed) for(let i=0;i<4;i++) {
    const j=(i+1)%4;
    faces.push([world[i],world[j],lower[j]],[world[i],lower[j],lower[i]]);
  }
  let mat;
  const access=['POSITION'];
  if(visual) {
    access.push('NORMAL');
    mat=document.materials.push({name, doubleSided:true,pbrMetallicRoughness:{baseColorFactor:[...color,1], metallicFactor:0,roughnessFactor:.85}})-1;
  }
  const rows=faces.flatMap(tri=>{
    const [a,b,c]=tri.map(p=>new three.Vector3(...p));
    const norm=b.sub(a).cross(c.sub(a)).normalize().toArray();
    if(tri===faces[0]||tri===faces[1]) if(norm[1]<0) {tri.reverse();norm.forEach((v,i)=>norm[i]=-v);}
    return tri.map(p=>visual?[p,norm]:[p]);
  });
  const primitive=writer.append(rows,access,mat);
  const index=document.meshes.push({name,primitives:[primitive]})-1;
  const mesh=document.nodes.push({name, mesh:index, extras:{source_object:name, coordinate_system:'Three.js world Y-up'}})-1;
  document.scenes[document.scene??0].nodes.push(mesh);
}
const apron = [[wingFace(ends[0])-.012,ends[0]],[roadEdge(ends[0])+.008,ends[0]],
  [roadEdge(ends[1])+.008,ends[1]],[wingFace(ends[1])-.012,ends[1]]];
const statistics=[];
const rels=['zones/academies_v50.glb','colliders/academies_v50_collider.glb','landmarks.json'];
assert(rels.every(p=>!existsSync(join(destination,p))),'Refusing to replace a candidate output');
for(const rel of rels.slice(0,2)) {
  const visual=rel.startsWith('zones');
  const input=join(assets,rel),outputFile=join(destination,rel);
  const {gltf:document,bin:payload}=loader.readGlb(input);
  const writer=new Writer(document,payload.subarray(0,document.buffers[0].byteLength));
  const entries=new Map(loader.entries(document).map(e=>[e.node,e]));
  const removed=new Set();
  const lowered=[];
  let groundTriangles=0;
  function visit(i,parent) {
    const n=document.nodes[i];
    const label=nodeName(n);
    if(oldDeck.test(label)) {removed.add(i);return;}
    const local=n.matrix?new three.Matrix4().fromArray(n.matrix):new three.Matrix4().compose(
      new three.Vector3(...(n.translation??[0,0,0])),new three.Quaternion(...(n.rotation??[0,0,0,1])),new three.Vector3(...(n.scale??[1,1,1])));
    if(slab.test(label)) {reshapeFoundation(writer,document,payload,entries.get(n));lowered.push(label);}
    else if(dorm.test(label)&&'mesh' in n) {setTranslation(n,shift,parent);lowered.push(label);}
    if(label===oldTerrain) groundTriangles+=trimGround(writer,document,payload,entries.get(n));
    const matrix=parent.clone().multiply(local);
    for (const child of n.children??[]) visit(child,matrix);
  }
  for(const i of document.scenes[document.scene??0].nodes) visit(i,new three.Matrix4());
  assert.equal(removed.size,visual?2:1);
  assert(lowered.length >= (visual?4:2));
  assert(groundTriangles>0);
  for(const s of document.scenes) s.nodes=s.nodes.filter(i=>!removed.has(i));
  for(const n of document.nodes) if(n.children)n.children=n.children.filter(i=>!removed.has(i));
  geometry(writer,document,entrance,apron,[31.849,roadY,roadY,31.849],[31.70,31.70,31.70,31.70],visual,[.48,.465,.395]);
  geometry(writer,document,berth,clip,Array(4).fill(lowerFloor-.040),Array(4).fill(originalGroundY),visual,[.24,.24,.21]);
  mkdirSync(dirname(outputFile),{recursive:true});
  writer.write(outputFile);
  statistics.push({rel,lowered,removed:[...removed].map(i=>nodeName(document.nodes[i])),groundTriangles});
}
const data=JSON.parse(readFileSync(join(assets,'landmarks.json')));
const landmark=data.landmarks.find(x=>x.id==='boys_three_b');
landmark.position[1]=round(lowerFloor);
landmark.camera_pos[1]=round(landmark.camera_pos[1]+shift);
landmark.camera_target[1]=round(landmark.camera_target[1]+shift);
const z=(ends[0]+ends[1])/2;
landmark.placement_entrance_xz_m=[round(wingFace(z)),z];
landmark.walk_pos=[round(wingFace(z)+1.8),31.85,z];
landmark.entrance={position:[round(wingFace(z)),31.844,z],forward:[1,0,0]};
for(const key of ['position','camera_pos','camera_target','walk_pos']) {
  const [x,y,z]=landmark[key];landmark['blender_'+key]=[x,-z,y];
}
landmark.description='男生宿舍三区B座保留主翼和折翼原有布局，从篮球场对侧校道步行进入折翼首层开敞空间。';
const metrics={shift_y_m:round(shift), original_open_floor_y_m:38.12, grade_y_m:roadY, open_floor_y_m:31.844,
  main_floor_y_m:round(lowerFloor), main_footprint_xz_m:mainBase, entry_outline_xz_m:apron, resources:statistics};
data.local_revision??={};
data.local_revision.boys_three_b_level_entry=metrics;
writeFileSync(join(destination,'landmarks.json'),JSON.stringify(data,null,2)+'\n',{flag:'wx'});
writeFileSync(join(destination,'B座齐路入户构建.json'),JSON.stringify(metrics,null,2)+'\n',{flag:'wx'});
console.log(JSON.stringify(metrics));
