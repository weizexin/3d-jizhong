"""Relocate Grade Two without moving the north bridge landing.

Blender: --python scripts/align-grade-two-toward-garden.py -- <input-assets> <new-assets>
"""

from argparse import ArgumentParser
from copy import deepcopy
import importlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


BUILDING = '22 高二学堂 · v34'
GRADE_TWO = ('22 高二学堂', '高二学堂')
DISTANCE = 3.5
DOORWAY_VECTOR = (0.046, 0.999)


def shift_point(point, dx, dz):
    return [round(point[0]+dx,5),point[1],round(point[2]+dz,5)]


def relocate_landmarks(landmarks, dx, dz):
    moving={'junior_academy','grade_two_classroom','grade_two_middle_stairs','grade_two_rear_gallery'}
    for item in landmarks['landmarks']:
        if item['id'] not in moving:
            continue
        for key in ('position','camera_pos','camera_target','walk_pos'):
            # The approach camera remains on the original bridge.
            if key in item and (item['id'],key)!=('junior_academy','camera_pos'):
                item[key]=shift_point(item[key],dx,dz)
            if key in item:
                x,y,z=item[key]
                item['blender_'+key]=[x,-z,y]
        if item['id']=='junior_academy':
            item['entrance']['position']=shift_point(item['entrance']['position'],dx,dz)
            item['lobby']['cross_gallery']=[shift_point(p,dx,dz) for p in item['lobby']['cross_gallery']]
        if 'stair_route' in item:
            route=item['stair_route']
            for key in ('entries','exits'):
                route[key]=[shift_point(p,dx,dz) for p in route[key]]
            for key in ('routes','level_crossing'):
                route[key]=[[shift_point(p,dx,dz) for p in section] for section in route[key]]
            for key,sections in route['door_alignment'].items():
                route['door_alignment'][key]=[[shift_point(p,dx,dz) for p in pair] for pair in sections]


def isolate(codec, doc, raw, primitive, target):
    subset=deepcopy(doc)
    subset['scenes']=[{'nodes':[0]}]
    subset['scene']=0
    subset['nodes']=[{'name':'固定桥端接道','mesh':0}]
    subset['meshes']=[{'primitives':[deepcopy(primitive)]}]
    subset,binary=codec.compact(subset,raw)
    target.write_bytes(codec.write_glb(subset,binary))


def reform_approach(document, binary, codec, export, movement, cutoff, temp, *, collision):
    building=next(node for node in document['nodes'] if node.get('extras',{}).get('source_object')==BUILDING)
    primitives=document['meshes'][building['mesh']]['primitives']
    approaches=[i for i,entry in enumerate(primitives)
                if document['accessors'][entry['attributes']['POSITION']]['min'][2] < cutoff]
    if len(approaches)!=(1 if collision else 2):
        raise ValueError(f'Expected the original bridge approach primitives, found {approaches}')
    for number,index in enumerate(approaches):
        input_file=temp/f'bridge-{number}.glb'
        output_file=temp/f'bridge-updated-{number}.glb'
        primitive=primitives[index]
        isolate(codec,document,binary,primitive,input_file)
        scene=bpy.data.scenes.new(f'高二接桥改线 {number}')
        bpy.context.window.scene=scene
        bpy.ops.import_scene.gltf(filepath=str(input_file),loglevel=4)
        mesh,=(obj for obj in scene.objects if obj.type=='MESH')
        inverse=mesh.matrix_world.inverted()
        moved=0
        for vertex in mesh.data.vertices:
            world=mesh.matrix_world @ vertex.co
            if -world.y<cutoff:
                # Hold the bridge-end corners of the original concrete quad.
                vertex.co=inverse @ (world-movement)
                moved+=1
        if moved<4 or moved>48:
            raise ValueError(f'Unexpected bridge-end geometry: {moved} vertices')
        export.export_scene(scene,output_file,collider=collision)
        addon,payload=codec.read_glb(output_file)
        new,=addon['meshes'][0]['primitives']
        if set(new['attributes'])!=set(primitive['attributes']):
            raise ValueError('The reformatted approach lost vertex attributes')
        offsets={key:len(document[key]) for key in ('accessors','bufferViews')}
        for accessor in addon['accessors']:
            if 'bufferView' in accessor:
                accessor['bufferView']+=offsets['bufferViews']
        for view in addon['bufferViews']:
            view['byteOffset']=len(binary)+view.get('byteOffset',0)
        for key,index_ in new['attributes'].items():
            new['attributes'][key]=index_+offsets['accessors']
        new['indices']+=offsets['accessors']
        new['extensions']['KHR_draco_mesh_compression']['bufferView']+=offsets['bufferViews']
        if 'material' in primitive:
            new['material']=primitive['material']
        for key in offsets:
            document[key].extend(addon[key])
        primitives[index]=new
        binary=bytearray(binary)
        binary.extend(payload)
        document["buffers"][0]["byteLength"]=len(binary)
        print(f'{moved} approach vertices held on the original bridge landing.',flush=True)
    document['buffers'][0]['byteLength']=len(binary)
    return binary


def relocate_bundle(codec, export, source, target, movement, cutoff, *, collision):
    doc,binary=codec.read_glb(source)
    with TemporaryDirectory() as directory:
        binary=reform_approach(doc,binary,codec,export,movement,cutoff,Path(directory),collision=collision)
    dx,dy,dz=movement
    for node in doc['nodes']:
        name=node.get('extras',{}).get('source_object',node['name'])
        if not name.startswith(GRADE_TWO):
            continue
        if 'matrix' in node:
            node['matrix'][12]+=dx
            node['matrix'][14]-=dy
        else:
            translation=node.get('translation',[0,0,0])
            node['translation']=[translation[0]+dx,translation[1]+dz,translation[2]-dy]
    compact,payload=codec.compact(doc,binary)
    target.parent.mkdir(parents=True,exist_ok=True)
    with target.open('xb') as stream:
        stream.write(codec.write_glb(compact,payload))


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('assets',type=Path)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    codec=importlib.import_module('compact-campus-glb')
    export=importlib.import_module('export-v50-academies')
    details=importlib.import_module('refine-academy-waterfront')
    data=json.loads((args.assets/'landmarks.json').read_text(encoding='utf-8'))
    scale=data['horizontal_scale']
    forward=Vector(DOORWAY_VECTOR).normalized()
    dx,dz=-DISTANCE*forward.y,-DISTANCE*forward.x
    movement=Vector((dx/scale,-dz/scale,0))
    for path, collision in ((details.ACADEMY,False),(details.ACADEMY_COLLIDER,True)):
        relocate_bundle(codec,export,args.assets/path,args.destination/path,movement,154/scale,collision=collision)
    relocate_landmarks(data,dx,dz)
    (args.destination/'landmarks.json').write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(f'Grade Two offset in metres: {dx:.4f}, {dz:.4f}',flush=True)


if __name__=='__main__':
    main()
