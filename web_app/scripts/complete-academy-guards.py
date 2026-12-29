"""Restore unguarded edges on the surveyed teaching galleries and rear stairs.

blender -b --factory-startup --python-exit-code 1 --python scripts/complete-academy-guards.py -- INPUT_ASSETS OUTPUT_ASSETS
"""

from argparse import ArgumentParser
from collections import Counter
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


ACADEMY = '12  湖畔 · 教学区与场馆'
UP = Vector((0, 0, 1))
ACROSS = Vector((.99946976,-.03256080,0))
REAR = ACROSS.cross(UP)
GRADE_ONE = '19 高一学堂 · 补齐临空栏杆'
GRADE_TWO = '22 高二学堂 · 补齐临空栏杆'
ATLAS_SCALE = 1.078


def position(q, r, z):
    return ACROSS*q + REAR*r + UP*z


def rectangle(a, b, width):
    direction = (b-a).to_2d().normalized()
    offset = Vector((-direction.y, direction.x)) * (width/2)
    start,end=a.to_2d(),b.to_2d()
    return [start-offset,end-offset,end+offset,start+offset]


def bar(mesh, a, b, width, depth, material):
    bottom = [a.z-depth,b.z-depth,b.z-depth,a.z-depth]
    top = [a.z,b.z,b.z,a.z]
    mesh.prism(rectangle(a,b,width),bottom,top,material)


def guard(geometry, visual, colliders, a, b, stair):
    width = (b-a).to_2d().length
    if width < .15:
        raise ValueError(f'Guard endpoints too close: {a}, {b}')
    head = UP*1.06
    if stair:
        geometry.tube(visual,a+head,b+head,.032,'cap',12)
    else:
        bar(visual,a+head,b+head,.048,.046,'steel')
    bar(visual,a+UP*.11,b+UP*.11,.034,.035,'steel')
    count=ceil(width/.145)
    direction=(b-a).to_2d().normalized().to_3d()
    lateral=UP.cross(direction)
    for i in range(count+1):
        point=a.lerp(b,i/count)
        post=.034 if i in (0,count) else .014
        outline=[(point+direction*x+lateral*y).to_2d()
                 for x,y in ((-post,-post),(post,-post),(post,post),(-post,post))]
        visual.prism(outline,point.z-.012 if i in (0,count) else point.z+.082,point.z+1.04,'steel')
    # Continuous slim volume keeps the walking capsule behind the top and bottom rails.
    bar(colliders,a+head,b+head,.060,1.065,'steel')


def rear_stair_patch(geometry, visual, colliders):
    # Rise from foyer to the intermediate landing on the right. The left run
    # reaches the next storey. The surveyed slot between their inner edges is
    # 1.75 m wide and remains open through the stairwell.
    floors=(.59,4.14,7.69)
    before=244.490
    meets=245.423
    left=(-212.98,-209.43)
    right=(-207.66,-204.11)
    for story,z in enumerate(floors):
        paths=[]
        if story>0:
            paths.append(left)
        if story<2:
            paths.append(right)
        for bounds in paths:
            a,b=bounds
            outline=[position(x,y,z).to_2d()
                     for x,y in ((a,before),(b,before),(b,meets),(a,meets))]
            for mesh in (visual,colliders):
                mesh.prism(outline,z-.155,z,'tile')
        left_end = left[1]+.048
        right_end = right[0]-.048
        if story==2:
            right_end = -203.57
        guard(geometry,visual,colliders,position(left_end,244.43,z),
              position(right_end,244.43,z), False)
    flights=0
    for floor in floors[:2]:
        middle=floor+1.775
        top=floor+3.55
        # Cap positions align to the inner sides of the real treads. Outer
        # tread edges already meet the existing corridor masonry.
        q_in_right=right[0]+.058
        q_in_left=left[1]-.058
        a=position(q_in_right,244.50,floor)
        b=position(q_in_right,249.82,middle)
        c=position(q_in_left,250.13,middle)
        d=position(q_in_left,244.52,top)
        for start,end in ((a,b), (c,d)):
            guard(geometry,visual,colliders,start,end,True)
            flights+=1
        # Collision ramps pass just above the tread nosings. The rendering
        # keeps its masonry treads, while Rapier can climb without snagging
        # on the separate boxes in the original stairs.
        r=(right[0]+right[1])/2
        l=(left[0]+left[1])/2
        ramp=[
            (position(r,244.62,floor+.006),position(r,245.392,floor+.205)),
            (position(r,245.392,floor+.205),position(r,249.727,middle+.007)),
            (position(r,249.727,middle+.007),position(r,249.87,middle+.001)),
            (position(l,250.77,middle+.006),position(l,250.265,middle+.205)),
            (position(l,250.265,middle+.205),position(l,245.937,top+.008)),
            (position(l,245.937,top+.008),position(l,245.25,top+.001)),
        ]
        for start,end in ramp:
            bar(colliders,start,end,3.48,.15,'tile')
        guard(geometry,visual,colliders,position(q_in_right,249.83,middle),
              position(q_in_left,249.83,middle),False)
    return flights


def palettes(finish):
    steel=finish.solid('学堂 · 临空栏杆深灰钢漆',(.030,.039,.045),.55,.23)
    cap=finish.solid('学堂 · 后楼梯红棕扶手',(.29,.065,.043),.36,.04)
    tile=finish.solid('学堂 · 后楼梯接板米灰砖',(.62,.54,.40),.66)
    return {'steel':steel,'cap':cap,'tile':tile}


def patch_scene(definitions, geometry, physical, finish):
    scene=bpy.data.scenes.new('学院栏杆碰撞' if physical else '学堂补齐栏杆')
    bpy.context.window.scene=scene
    palette=None if physical else palettes(finish)
    for grade,title in (('1',GRADE_ONE),('2',GRADE_TWO)):
        visual=geometry.Mesh()
        colliders=geometry.Mesh()
        for p,q in definitions[grade]:
            a,b=Vector(p),Vector(q)
            walk=UP.cross((b-a).normalized())*.07
            guard(geometry,visual,colliders,a+walk,b+walk,False)
        if grade=='2':
            flights=rear_stair_patch(geometry,visual,colliders)
            print('REAR flights',flights,'floor connections',4,flush=True)
        obj=(colliders if physical else visual).object(scene,title,palette)
        obj['layout_source']='校园校对模型的二三层连续临空边和后楼梯踏步'
        obj['source_collection']=ACADEMY
        print(title,'open gallery spans',len(definitions[grade]),'physical',physical,flush=True)
    return scene


def append(base, binary, extra, payload, compact):
    target_root,=tuple(n for n in base['nodes'] if n['name']=='校园平面校准')
    if abs(target_root['scale'][0]-ATLAS_SCALE)>.0001:
        raise ValueError('Guard coordinates are tied to the measured academy scale')
    if any(n.get('extras',{}).get('source_object') in (GRADE_ONE,GRADE_TWO) for n in base['nodes']):
        raise ValueError('The missing academy guards are already present')
    offsets={k:len(base.get(k,[])) for k in compact.ARRAYS}
    mapping={k:{i:offsets[k]+i for i in range(len(extra.get(k,[])))} for k in offsets}
    for table in offsets:
        if table not in extra:
            continue
        for entry in extra[table]:
            item=compact.rewrite(table,entry,mapping)
            if table=='bufferViews':
                item['byteOffset']=item.get('byteOffset',0)+len(binary)
            base.setdefault(table,[]).append(item)
    for extension in ('extensionsUsed','extensionsRequired'):
        if extension in extra:
            base[extension]=sorted(set(base.get(extension,()))|set(extra[extension]))
    target_root['children'].extend(mapping['nodes'][i] for i in extra['scenes'][extra['scene']]['nodes'])
    data=bytes(binary)+bytes(payload)
    base['buffers'][0]['byteLength']=len(data)
    doc, packed=compact.compact(base,data)
    if compact.fingerprint(doc,packed)!=compact.fingerprint(base,data):
        raise ValueError('Asset byte compaction changed an active scene')
    return compact.write_glb(doc,bytes(packed))


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--scripts',type=Path,default=Path(__file__).parent)
    parser.add_argument('--spans',type=Path,default=Path(__file__).parent/'data'/'academy-guard-spans.json')
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0,str(args.scripts.resolve()))
    geometry=import_module('v50-garden')
    finish=import_module('patch-grade-two-finish')
    compact=import_module('compact-campus-glb')
    definitions=json.loads(args.spans.read_text())
    args.output.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as tmp:
        for path,physical in (('zones/academies_v50.glb',False),('colliders/academies_v50_collider.glb',True)):
            original,binary=compact.read_glb(args.source/path)
            patch_scene(definitions,geometry,physical,finish)
            supplemental=Path(tmp)/Path(path).name
            bpy.ops.export_scene.gltf(filepath=str(supplemental),export_format='GLB',use_active_scene=True,
                                     export_extras=True,export_animations=False,export_yup=True,
                                     export_draco_mesh_compression_enable=True,export_draco_position_quantization=18)
            extra,payload=compact.read_glb(supplemental)
            result=append(original,binary,extra,payload,compact)
            target=args.output/path
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:
                stream.write(result)
            print('OUTPUT',target,len(result),flush=True)


if __name__=='__main__':
    main()
