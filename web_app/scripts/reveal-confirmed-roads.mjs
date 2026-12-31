import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
const [direction, webApp, assets, exchange, output] = process.argv.slice(2);
assert(['decode','encode'].includes(direction) && webApp && assets && exchange);
const {readGlb,decodePrimitive,loadDracoDecoder}=await import(pathToFileURL(join(webApp,'scripts/optimize-web-assets.mjs')));
const {Matrix4,Quaternion,Vector3}=await import(pathToFileURL(join(webApp,'node_modules/three/build/three.module.js')));
const coverName='校园轮廓 · 近似边界';
const target='zones/zone_01_heritage_core.glb';
const road='zones/zone_02_campus_modern.glb';
const targetPath=join(assets,target);
const {gltf,bin}=readGlb(targetPath);
const [terrainIndex,...duplicates]=gltf.nodes.flatMap((n,i)=>n.extras?.source_object===coverName?[i]:[]);
assert(Number.isInteger(terrainIndex)&&!duplicates.length);
const cover=gltf.meshes[gltf.nodes[terrainIndex].mesh];
const checksum=createHash('sha256').update(bin).digest('hex');
if(direction==='decode'){
  const decoder=await loadDracoDecoder();
  function decode(source,selector) {
    const file=readGlb(join(assets,source));
    const result=[];
    function walk(index,parent){
      const node=file.gltf.nodes[index];
      const m=node.matrix?new Matrix4().fromArray(node.matrix):new Matrix4().compose(new Vector3(...node.translation??[0,0,0]),
        new Quaternion(...node.rotation??[0,0,0,1]),new Vector3(...node.scale??[1,1,1]));
      m.premultiply(parent);
      if(selector(node,index)){
        assert(m.equals(new Matrix4()),'Expected these source meshes in untransformed world coordinates');
        for(const prim of file.gltf.meshes[node.mesh].primitives){
          assert.deepEqual(Object.keys(prim.attributes).sort(),['NORMAL','POSITION']);
          const {positions,normals,indices}=decodePrimitive(decoder,file.gltf,file.bin,prim);
          const material=file.gltf.materials[prim.material]?.name??'';
          result.push({positions:Array.from(positions),normals:Array.from(normals),indices:Array.from(indices),material});
        }
      }
      for(const child of node.children??[]) walk(child,m);
    }
    for(const root of file.gltf.scenes[file.gltf.scene??0].nodes)walk(root,new Matrix4());
    return result;
  }
  const terrain=decode(target,(_,index)=>index===terrainIndex);
  const roads=decode(road,node=>/^复核路网 · 沥青路面(?:$| · )/u.test(node.extras?.source_object??''));
  assert.equal(terrain.length,cover.primitives.length);
  assert(roads.length>=2);
  writeFileSync(exchange,JSON.stringify({checksum,terrain,roads}));
} else {
  const revised=JSON.parse(readFileSync(exchange));
  assert(output && output!==targetPath);
  assert.equal(checksum,revised.checksum);
  assert.equal(revised.parts.length,cover.primitives.length);
  const appended=[];
  let offset=bin.length;
  function accessor(array,componentType,count,type,target,bounds={}){
    const bytes=Buffer.from(array.buffer,array.byteOffset,array.byteLength);
    const bufferView=gltf.bufferViews.push({buffer:0,byteOffset:offset,byteLength:bytes.length,target})-1;
    offset+=bytes.length;
    appended.push(bytes);
    return gltf.accessors.push({bufferView,componentType,count,type,...bounds})-1;
  }
  cover.primitives=cover.primitives.map((original,index)=>{
    const patch=revised.parts[index];
    if(!patch) return original;
    const min=[Infinity,Infinity,Infinity],max=[-Infinity,-Infinity,-Infinity];
    patch.positions.forEach((value,i)=>{
      min[i%3]=Math.min(min[i%3],value);
      max[i%3]=Math.max(max[i%3],value);
    });
    const positions=accessor(Float32Array.from(patch.positions),5126,patch.positions.length/3,'VEC3',34962,{min,max});
    const normals=accessor(Float32Array.from(patch.normals),5126,patch.normals.length/3,'VEC3',34962);
    const indices=accessor(Uint32Array.from(patch.indices),5125,patch.indices.length,'SCALAR',34963);
    return {material:original.material,mode:4,attributes:{POSITION:positions,NORMAL:normals},indices};
  });
  gltf.buffers[0].byteLength=offset;
  const graph=Buffer.from(JSON.stringify(gltf));
  const json=Buffer.concat([graph,Buffer.alloc((4-graph.length%4)%4,0x20)]);
  assert.equal(offset%4,0);
  const header=Buffer.alloc(12);
  header.writeUInt32LE(0x46546c67,0);header.writeUInt32LE(2,4);header.writeUInt32LE(12+8+json.length+8+offset,8);
  function chunk(length,tag){const data=Buffer.alloc(8);data.writeUInt32LE(length,0);data.writeUInt32LE(tag,4);return data;}
  writeFileSync(output,Buffer.concat([header,chunk(json.length,0x4e4f534a),json,chunk(offset,0x004e4942),bin,...appended]),{flag:'wx'});
  console.log('修改地表图元',revised.parts.filter(Boolean).length,'新增几何字节',offset-bin.length);
}
