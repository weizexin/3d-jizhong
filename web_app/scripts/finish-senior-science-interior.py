"""Create the four walkable stories of the U-shaped senior science building.

blender -b --factory-startup --python-exit-code 1 --python finish-senior-science-interior.py
    -- SOURCE_ASSETS DESTINATION_ASSETS MAP_JSON
Use the confirmed campus survey and preserve the neighbouring arts building.
"""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))

from senior_science_layout import ELEVATION, FLOOR_HEIGHT, FLOORS, FRAME_CENTER, FRONT, WINGS
from senior_science_stairs import build_stair


BUILDING = '12 高三理科楼 · 建筑'
PALETTE = {
    'brick': ('理科楼红砖护墙', (.332,.139,.091,1)),
    'mortar': ('理科楼分缝与柱基', (.255,.115,.088,1)),
    'plaster': ('理科楼室内米白墙面', (.73,.69,.61,1)),
    'stone': ('理科楼米灰防滑地砖', (.49,.46,.404,1)),
    'cream': ('理科楼浅石压顶与梁', (.68,.64,.55,1)),
    'roof': ('理科楼青绿屋顶', (.043,.112,.087,1)),
    'tile': ('理科楼青绿瓦陇', (.058,.145,.11,1)),
    'metal': ('理科楼深灰窗框和楼梯栏杆', (.09,.105,.103,1)),
    'glass': ('理科楼透明窗玻璃', (.29,.42,.48,.22)),
    'wood': ('理科楼办公室浅棕木', (.34,.217,.12,1)),
}


def surfaces():
    result = {}
    for key,(name,color) in PALETTE.items():
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = color
        mat.use_nodes = True
        shader = mat.node_tree.nodes['Principled BSDF']
        shader.inputs['Base Color'].default_value = (*color[:3],1)
        shader.inputs['Roughness'].default_value = .78 if key != 'glass' else .28
        if key == 'glass':
            mat.surface_render_method = 'BLENDED'
            shader.inputs['Alpha'].default_value = color[3]
        result[key] = mat
    return result


def prism(mesh, frame, x0, x1, y0, y1, low, high, material):
    if x1-x0>.002 and y1-y0>.002 and high-low>.002:
        mesh.prism(frame.rect((x0+x1)/2,(y0+y1)/2,x1-x0,y1-y0),low,high,material)


def outer_wall(geometry, visible, physical, a, b, floor, level, entry):
    axis=(b-a).normalized()
    depth=(b-a).length
    midpoint=depth/2
    def strip(lo,hi,bottom,top,width,mat, solid=True):
        if hi-lo<.005 or top-bottom<.005:
            return
        p,q=(a+axis*v for v in (lo,hi))
        ends=(Vector((p.x,p.y,top)),Vector((q.x,q.y,top)))
        geometry.beam(visible,*ends,width,top-bottom,mat)
        if solid:
            geometry.beam(physical,*ends,width,top-bottom,mat)
    low,high=floor,floor+FLOOR_HEIGHT
    strip(0,depth,high-.27,high,.27,'cream')
    if entry:
        lo,hi=(.27,1.94) if entry=='start' else (depth-1.94,depth-.27)
        for start,end in ((0,lo),(hi,depth)):
            strip(start,end,low,high-.27,.24,'brick')
        strip(lo,hi,low+2.43,high-.27,.24,'brick')
        return

    count=max(1,round(depth/3.62))
    for i in range(count):
        start,end=i*depth/count,(i+1)*depth/count
        middle=(start+end)/2
        half=min(1.14,(end-start)*.32)
        lo,hi=middle-half,middle+half
        for x,y in ((start,lo),(hi,end)):
            strip(x,y,low,high-.27,.24,'brick')
        strip(lo,hi,low,low+.94,.24,'brick')
        strip(lo,hi,low+2.67,high-.27,.24,'brick')
        strip(lo,hi,low+.89,low+.98,.32,'cream',False)
        strip(lo,hi,low+.99,low+2.65,.04,'glass',False)
        p,q=(a+axis*v for v in (lo,hi))
        geometry.beam(physical,Vector((p.x,p.y,low+2.67)),
                      Vector((q.x,q.y,low+2.67)),.085,1.73,'glass')
        for x in (lo+.018, middle, hi-.018):
            strip(x-.025,x+.025,low+.98,low+2.65,.115,'metal',False)
        strip(lo,hi,low+2.28,low+2.33,.115,'metal',False)
        strip(lo,hi,low+2.61,low+2.67,.115,'metal',False)


def room_wall(visible, physical, frame, bay, wing, floor):
    x0,x1,name=bay
    y0,y1=wing['room_y']
    front=wing['door_on_north']
    y=(y1 if front else y0)
    for mesh in (visible,physical):
        material='plaster'
        def block(a,b,y_start,y_end,lo,hi):
            prism(mesh,frame,a,b,y_start,y_end,lo,hi,material)
        block(x0,x0+.14,y0,y1,floor,floor+FLOOR_HEIGHT)
        if bay==wing['bays'][-1]:
            block(x1-.14,x1,y0,y1,floor,floor+FLOOR_HEIGHT)
        center=(x0+x1)/2 if name.startswith('楼梯') else x0+1.33
        half=.81 if name.startswith('楼梯') else .67
        a,b=center-half,center+half
        length=.075
        sill=floor+2.43
        block(x0,a,y-length,y+length,floor,floor+FLOOR_HEIGHT)
        block(b,x1,y-length,y+length,floor,floor+FLOOR_HEIGHT)
        block(a,b,y-length,y+length,sill,floor+FLOOR_HEIGHT)
    return (a,b,y)


def record(frame,x,y,z,scale):
    p=frame.point(x,y,z)
    return [round(p.x*scale,5),round(p.z,5),round(-p.y*scale,5)]


def build(geometry, furniture, senior, outline, scene, physical_scene, scale):
    frame=geometry.Frame(FRAME_CENTER,FRONT)
    shell=geometry.Mesh()
    blockers=geometry.Mesh()
    furniture_mesh=furniture.ClassroomMesh()
    surface=import_module('complete-swimming-complex').surface
    stair_holes=[]
    stairs=[]
    views=[]

    for wing in WINGS:
        y0,y1=wing['room_y']
        for x0,x1,name in wing['bays']:
            if not name.startswith('楼梯'):
                continue
            # Narrow the stair shafts by the bounding room partitions.
            xa,xb=x0+.14,x1-.14
            stair_holes.append(frame.rect((xa+xb)/2,(y0+y1)/2,xb-xa,y1-y0))
            spans=build_stair(geometry,shell,blockers,frame,(xa,xb,y0,y1),
                              ELEVATION,FLOOR_HEIGHT,FLOORS,door_on_north=wing['door_on_north'])
            stairs.append(dict(name=name,
                flights=[[[round(p.x*scale,5),round(p.z,5),round(-p.y*scale,5)] for p in route]
                         for pair in spans for route in pair]))

    for level in range(FLOORS):
        floor=ELEVATION+level*FLOOR_HEIGHT
        vertices,triangles=surface(outline,stair_holes if level else [])
        for face in triangles:
            for mesh in (shell,blockers):
                mesh.prism([vertices[i] for i in face],floor-.23,floor,'stone')
        for index,(a,b) in enumerate(geometry.edges(outline)):
            if index in (10,11,12):
                axis=(b-a).normalized()
                start,end=a+axis*.016,b-axis*.016
                if level:
                    for mesh in (shell,blockers):
                        geometry.beam(mesh,Vector((start.x,start.y,floor+.93)),
                                      Vector((end.x,end.y,floor+.93)),.22,.93,'brick')
                    geometry.beam(shell,Vector((start.x,start.y,floor+1.02)),
                                  Vector((end.x,end.y,floor+1.02)),.31,.09,'cream')
                count=max(1,ceil((b-a).length/4.95))
                for n in range(count+1):
                    p=a.lerp(b,n/count)
                    start=Vector((p.x-.14,p.y,floor+FLOOR_HEIGHT))
                    end=Vector((p.x+.14,p.y,floor+FLOOR_HEIGHT))
                    for mesh in (shell,blockers):
                        geometry.beam(mesh,start,end,.32,FLOOR_HEIGHT,'brick')
                continue
            entry={9:'end',13:'start'}.get(index) if level==0 else None
            outer_wall(geometry,shell,blockers,a,b,floor,level,entry)

        for wing in WINGS:
            y0,y1=wing['room_y']
            south=wing['door_on_north']
            for i,bay in enumerate(wing['bays']):
                x0,x1,name=bay
                door=room_wall(shell,blockers,frame,bay,wing,floor)
                if name.startswith('楼梯'):
                    continue
                if name=='山边办公室':
                    for xa in (x0+.52,x0+2.18):
                        prism(shell,frame,xa,xa+1.17,y0+1.45,y0+2.14,floor+.70,floor+.76,'wood')
                        prism(blockers,frame,xa,xa+1.17,y0+1.45,y0+2.14,floor,floor+.76,'wood')
                    continue

                width=y1-y0-.34
                depth=x1-x0-.28
                center=(y0+y1)/2
                across=Vector((-frame.front.x,-frame.front.y,0))
                along=Vector((frame.right.x,frame.right.y,0))
                matrix=Matrix((across,along,Vector((0,0,1)))).transposed().to_4x4()
                matrix.translation=frame.point(x0+.15,center,floor+.015)
                tables,colliders=furniture.build_classroom(width,depth,FLOOR_HEIGHT-.26,
                                                           seed=level*20+i,variant='classic',details=False)
                furniture_mesh.append_transformed(tables,matrix)
                for x,y,z,w,d,h in colliders:
                    center_point=matrix @ Vector((x,y,z))
                    outline_box=[(matrix @ Vector((x+dx*w/2,y+dy*d/2,0))).to_2d()
                                 for dx,dy in ((-1,-1),(1,-1),(1,1),(-1,1))]
                    blockers.prism(outline_box,center_point.z-h/2,center_point.z+h/2,'wood')
                classroom=f'{level+1}楼{name}'
                views.append(dict(name=classroom,
                    eye=record(frame,x1-.79,center,floor+1.67,scale),
                    target=record(frame,x0+.20,center,floor+1.39,scale),
                    door_room=record(frame,(door[0]+door[1])/2,door[2]+(-.4 if south else .4),floor,scale),
                    door_hall=record(frame,(door[0]+door[1])/2,door[2]+(.4 if south else -.4),floor,scale),
                    seat_count=56))
    top=ELEVATION+FLOORS*FLOOR_HEIGHT
    shell.polygon(senior.perimeter_roof(geometry,shell,outline if geometry.signed_area(outline)>0 else outline[::-1],top+.13),top+.93,'roof')
    a=shell.object(scene,BUILDING,surfaces())
    b=blockers.object(physical_scene,BUILDING+'碰撞')
    for obj in (a,b):
        obj['layout_source']='第31版校址与用户确认的四层理科楼房间排布'
        obj['source_collection']='13  北区 · 教学与生活区'
    furniture_collection=bpy.data.collections.new('理科楼课程家具')
    scene.collection.children.link(furniture_collection)
    desks=furniture_mesh.emit('12 高三理科楼 · 教室桌椅与讲台',Matrix.Identity(4),furniture_collection)
    desks['source_object']=desks.name
    return dict(classrooms=views,stairs=stairs,storeys=FLOORS,rooms_each_storey=5,office_each_storey=1)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('destination',type=Path)
    parser.add_argument('survey',type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    geometry=import_module('v50-garden')
    senior=import_module('v50-senior-halls')
    furniture=import_module('classroom_furniture')
    exporter=import_module('export-v50-academies')
    helpers=import_module('rotate-heritage-halls')
    codec=import_module('compact-campus-glb')
    layout=import_module('relocate-qingling-square')
    classrooms=import_module('finish-academy-classrooms')
    landmarks=json.loads((args.source/'landmarks.json').read_text())
    scale=landmarks['horizontal_scale']
    data=json.loads(args.survey.read_text(encoding='utf-8-sig'))
    points,=[shape for osm_id,_,shape in data if osm_id==senior.SCIENCE_ID]
    transform=exporter.survey_transform()
    outline=[(transform @ Vector((x,y,0))).to_2d() for x,y in points[:-1]]
    out=args.destination
    out.mkdir(parents=True,exist_ok=False)
    visual=bpy.data.scenes.new('Senior Science interior')
    collider=bpy.data.scenes.new('Senior Science walkable interior')
    features=build(geometry,furniture,senior,outline,visual,collider,scale)
    assert len(features['classrooms'])==20
    with TemporaryDirectory(dir=out) as work:
        for scene,rel,collision in ((visual,classrooms.RENDER,False),(collider,classrooms.COLLISION,True)):
            path=out/rel
            path.parent.mkdir(exist_ok=True)
            source=BUILDING+('碰撞' if collision else '')
            doc,bin_=helpers.read_glb((args.source/rel).read_bytes())
            node,=[i for i in layout.nodes_in_scene(doc) if layout.source(doc,i)==source]
            layout.deactivate(doc,{node})
            addon=Path(work)/rel.name
            exporter.export_scene(scene,addon,collider=collision)
            merged=classrooms.graft(helpers.write_glb(doc,bin_),addon.read_bytes(),helpers,
                                    collision=collision,update_daylight=False)
            path.write_bytes(merged)
            final,buffer=codec.read_glb(path)
            final,buffer=codec.compact(final,buffer)
            path.write_bytes(codec.write_glb(final,buffer))
    (out/'senior-science-layout.json').write_text(json.dumps(features,ensure_ascii=False,indent=2)+'\n')
    print('SCIENCE_OK',len(features['classrooms']),'classrooms',len(features['stairs']),'stairs',flush=True)


if __name__=='__main__':
    main()
