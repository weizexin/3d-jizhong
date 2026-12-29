"""Refine the surveyed clock tower from the photograph taken by the roundabout.

blender -b --factory-startup --python-exit-code 1 --python patch-science-clock-tower.py -- \
    <academies-input.glb> <academies-output.glb> <地图形体.json> [--scripts PATH]
"""

from argparse import ArgumentParser
import importlib
import json
from math import cos, floor, pi, sin
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector


EXISTING_SHELL = '29 新科学馆 · 红砖绿瓦馆舍'
LABEL = '29 新科学馆 · 转盘侧科学馆匾额'
ROOT = '校园平面校准'
SOURCE = '第31版 -263 科学馆钟楼基址、-285 转盘及用户提供的正立面实拍'
ROUNDABOUT = -285
ADDITIONAL_MATERIALS = {
    'mortar': ('钟楼砖缝', '95665d', .91),
    'red1': ('钟楼红砖主色', 'a96a5c', .83),
    'red2': ('钟楼偏浅红砖', 'af7465', .85),
    'red3': ('钟楼深红砖', '985a50', .83),
    'red4': ('钟楼偏暖赤砖', 'a36151', .85),
    'granite': ('钟楼浅灰石材', 'b7b7ac', .82),
    'granite_seam': ('钟楼石材分缝', '8a8880', .85),
    'shade': ('钟楼窗洞暗面', '25282a', .88),
    'glazing': ('钟楼分格深灰玻璃', '414a4d', .36),
    'glazing_light': ('钟楼分格玻璃反光', '535f63', .31),
    'case': ('钟楼深灰窗框', '323132', .52),
    'clock_ring': ('钟楼浅灰钟盘框', '656459', .73),
    'clock_pale': ('钟楼浅色钟盘', 'e3ded0', .62),
    'clock_gold': ('钟楼钟盘金色中心', 'c4a268', .56),
    'clock_ink': ('钟楼罗马数字与钟针', '413b32', .74),
    'sign': ('钟楼深棕木匾', '663e2e', .63),
    'letter': ('钟楼匾额金字', 'd6b36b', .52),
    'entrance_glass': ('钟楼门扇玻璃', '555350', .30),
}


class Facade:
    def __init__(self, a, b):
        self.center = (a+b)*.5
        self.axis = (b-a).normalized()
        self.outward = Vector((self.axis.y, -self.axis.x))
        self.half = (b-a).length*.5

    def point(self, x, z, depth):
        xy = self.center + self.axis*x + self.outward*depth
        return Vector((xy.x, xy.y, z))

    def panel(self, mesh, x0, x1, low, high, depth, material):
        if x1-x0 < .005 or high-low < .005:
            return
        points = ((x0, low), (x1, low), (x1, high), (x0, high))
        mesh.face([self.point(x, z, depth) for x, z in points], material)

    def band(self, mesh, x0, x1, low, high, inset, out, material):
        if x1-x0 < .005 or high-low < .005:
            return
        ring = [(x0,inset), (x0,out), (x1,out), (x1,inset)]
        mesh.prism([self.point(x, 0, d).to_2d() for x, d in ring], low, high, material)


def divided_span(lo, hi, blocked):
    start = lo
    for a,b in sorted(blocked):
        if a > start:
            yield start, a
        start = max(start,b)
    if start < hi:
        yield start, hi


def brick_wall(mesh, face, base, top, penetrations, seed):
    rng = Random(seed)
    stone = (base, base+.88)
    belts = [stone, (base+4.10, base+4.40), (base+8.30, base+8.59),
             (base+11.98,base+12.28), (top-.59,top-.32)]
    openings = [(lo, hi, x) for x, lo, hi in penetrations]
    heights = sorted({base, top, *(z for pair in belts for z in pair),
                     *(z for lo,hi,_ in openings for z in (lo,hi))})
    for lo, hi in zip(heights, heights[1:]):
        z = (lo+hi)*.5
        hit = [( -half, half) for bottom, ceiling, half in openings if bottom < z < ceiling]
        for x0, x1 in divided_span(-face.half, face.half, hit):
            if any(bottom < z < ceiling for bottom, ceiling in belts):
                face.band(mesh,x0,x1,lo,hi,0,.05,'granite')
                for step in range(1,int((x1-x0)/.86)+1):
                    x = x0 + step*.86
                    face.panel(mesh,x-.008,x+.008,lo+.012,hi-.012,.053,'granite_seam')
                continue
            face.panel(mesh,x0,x1,lo,hi,0,'mortar')
            course = .20
            block = .43
            for i in range(floor((lo-base)/course),floor((hi-base)/course)+1):
                bottom = max(lo,base+i*course+.006)
                upper = min(hi,base+(i+1)*course-.006)
                shift = .5*block*(i%2)
                for j in range(floor((x0-shift)/block),floor((x1-shift)/block)+1):
                    a = max(x0,j*block+shift+.006)
                    b = min(x1,(j+1)*block+shift-.006)
                    shade = rng.choices(('red1','red2','red3','red4'),(6,2,2,1))[0]
                    face.panel(mesh,a,b,bottom,upper,.013,shade)


def round_plate(mesh, face, center, radius, depth, material):
    height = center
    mesh.face([face.point(radius*cos(angle),height+radius*sin(angle),depth)
               for angle in (2*pi*i/64 for i in range(64))], material)


def stick(geometry, mesh, face, a, b, depth, radius, material):
    return geometry.tube(mesh,face.point(*a,depth),face.point(*b,depth),radius,material,5)


def clock_panel(geometry, mesh, face, top):
    z = top-2.72
    radius = min(1.40,face.half*.56)
    frame = radius+.24
    face.band(mesh,-frame,frame,z-frame,z+frame,-.01,.081,'granite_seam')
    face.band(mesh,-frame+.09,frame-.09,z-frame+.09,z+frame-.09,.081,.116,'granite')
    round_plate(mesh,face,z,radius,.124,'clock_ring')
    round_plate(mesh,face,z,radius-.041,.141,'clock_pale')
    round_plate(mesh,face,z,radius*.455,.157,'clock_gold')
    patterns = {'I': (((.5,0),(.5,1)),),
                'V': (((.05,1),(.5,0),(.95,1)),),
                'X': (((.10,0),(.90,1)),((.10,1),(.90,0)))}
    labels = ('XII','I','II','III','IV','V','VI','VII','VIII','IX','X','XI')
    for i, roman in enumerate(labels):
        theta = pi*i/6
        u = radius*.73*sin(theta)
        h = z+radius*.73*cos(theta)
        size = radius*.123
        for j, char in enumerate(roman):
            for stroke in patterns[char]:
                digits = [(u+(j+x-len(roman)*.5)*size,h+(y-.5)*size*1.22) for x,y in stroke]
                for a,b in zip(digits,digits[1:]):
                    stick(geometry,mesh,face,a,b,.171,.012,'clock_ink')
        a,b = radius*.90, radius*.95
        stick(geometry,mesh,face,(a*sin(theta),z+a*cos(theta)),(b*sin(theta),z+b*cos(theta)),
              .154,.013,'clock_ink')
    for angle,length,weight in ((pi*.55,radius*.69,.031),(pi*.075,radius*.47,.038)):
        head = (length*sin(angle),z+length*cos(angle))
        tail = (-.12*sin(angle),z-.12*cos(angle))
        stick(geometry,mesh,face,tail,head,.192,weight,'clock_ink')
    round_plate(mesh,face,z,.079,.224,'clock_gold')


def front_openings(geometry, main, glass, face, base, top):
    half = min(1.81,face.half*.59)
    door = half-.08
    entrance_top = base+2.94
    lo,hi = base+4.46,top-4.46
    face.panel(main,-door,door,base,entrance_top,-.60,'shade')
    for side in (-1,1):
        x = side*door
        face.band(main,x-.13,x+.13,base,entrance_top+.14,-.58,.094,'granite')
    face.band(main,-door-.13,door+.13,entrance_top-.06,entrance_top+.17,-.46,.094,'granite')
    face.band(main,-door-.17,door+.17,base+.015,base+.088,-.60,.13,'granite')
    face.band(main,-half-.23,half+.23,base+3.25,base+4.02,.01,.13,'sign')
    face.band(main,-half-.265,half+.265,base+3.23,base+3.30,.04,.15,'brick_dark')

    # Short stair silhouette seen through the recessed closed entrance glazing.
    for step in range(6):
        x0= -.75+step*.14
        face.band(main,x0, .92,base+.08+step*.18,base+.24+step*.18,-.53,-.42,'granite_seam')
    stick(geometry,main,face,(-.94,base+.54),(.36,base+1.73),-.40,.047,'case')
    for j in range(4):
        x = -.94+j*.37
        stick(geometry,main,face,(x,base+.10+j*.12),(x,base+.54+j*.34),-.41,.025,'case')
    face.band(main,-.035,.035,base+.09,entrance_top-.05,-.075,.034,'case')
    face.band(main,-door,door,base+2.29,base+2.37,-.075,.035,'case')
    for x in (-.073,.073):
        face.band(main,x-.011,x+.011,base+.89,base+1.28,.034,.065,'clock_gold')
    face.panel(glass,-door,door,base+.086,entrance_top-.05,-.036,'entrance_glass')

    face.panel(main,-half,half,lo,hi,-.14,'case')
    for side in (-1,1):
        x=side*half
        face.band(main,x-.15,x+.15,base+.12,hi+.07,-.20,.075,'granite')
    for z in (lo,hi):
        face.band(main,-half-.17,half+.17,z-.095,z+.095,-.20,.075,'granite')
    rows, columns = 11, 5
    row_height=(hi-lo)/rows
    col_width=2*half/columns
    for row in range(rows):
        for col in range(columns):
            z=lo+row*row_height
            x=-half+col*col_width
            face.panel(main,x+.037,x+col_width-.038,z+.034,z+row_height-.040,-.110,
                       'glazing_light' if (col*3+row*7)%11<3 else 'glazing')
    return (door,base,entrance_top), (half,lo,hi)


def curved_roof(geometry, mesh, frame, top):
    u,v=frame.length*.5+.71,frame.depth*.5+.68
    steps=(0,.14,.31,.48,.68,.85,1)
    subdivisions=22

    def vertices(t):
        x=u*(1-t)+u*.23*t
        y=v*(1-t)+.10*t
        return [Vector((a*x,b*y)) for a,b in ((-1,-1),(1,-1),(1,1),(-1,1))]

    def section(side, s, t):
        corners = vertices(t)
        point = frame.point(*corners[side].lerp(corners[(side+1)%4],s))
        curl=(abs(s-.5)*2)**6*.52*(1-t)**2
        z=top+.09+1.73*t**1.32+curl
        return Vector((point.x,point.y,z))

    mesh.prism(frame.rect(frame.length+1.20,frame.depth+1.12),top-.30,top-.04,'cream')
    for side in range(4):
        for a,b in zip(steps,steps[1:]):
            for index in range(subdivisions):
                s0,s1=index/subdivisions,(index+1)/subdivisions
                mesh.face((section(side,s0,a),section(side,s1,a),
                           section(side,s1,b),section(side,s0,b)),'roof')
        for index in range(1,subdivisions):
            t=index/subdivisions
            for a,b in zip(steps,steps[1:]):
                start=section(side,t,a)+Vector((0,0,.025))
                end=section(side,t,b)+Vector((0,0,.025))
                if (end-start).length>.028:
                    geometry.tube(mesh,start,end,.039,'rib',5)
            edge=section(side,t,0)
            under=section(side,t,.12)
            edge.z-=.15
            under.z=top-.25
            geometry.tube(mesh,edge,under,.072,'timber',5)
        for index in range(subdivisions):
            a=section(side,index/subdivisions,0)
            b=section(side,(index+1)/subdivisions,0)
            geometry.tube(mesh,a,b,.064,'ridge',6)
        previous=section(side,0,0)
        for t in steps[1:]:
            upper=section(side,0,t)
            geometry.tube(mesh,previous,upper,.080,'ridge',6)
            previous=upper
    a=section(0,0,1)
    b=section(0,1,1)
    geometry.tube(mesh,a,b,.14,'ridge',8)


def materials(science):
    result=science.materials()
    for key,(label,color,roughness) in ADDITIONAL_MATERIALS.items():
        mat=bpy.data.materials.new('新科学馆 · '+label)
        rgb=(*science.linear_rgb('#'+color),1)
        mat.use_nodes=True
        mat.diffuse_color=rgb
        shader=mat.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value=rgb
        shader.inputs['Roughness'].default_value=roughness
        if key=='entrance_glass':
            shader.inputs['Alpha'].default_value=.47
            mat.surface_render_method='BLENDED'
        result[key]=mat
    return result


def add_sign(scene, transform, face, base, palette):
    names=['/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc',
           '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf']
    font=next((name for name in names if Path(name).is_file()),None)
    if font is None:
        raise FileNotFoundError('The science hall plaque requires a CJK font.')
    text=bpy.data.curves.new('新科学馆 · 匾字','FONT')
    text.body='科学馆'
    text.font=bpy.data.fonts.load(font,check_existing=True)
    text.align_x=text.align_y='CENTER'
    text.size=1.02
    text.space_character=1.13
    text.extrude=.013
    text.materials.append(palette['letter'])
    obj=bpy.data.objects.new(LABEL,text)
    scene.collection.objects.link(obj)
    orientation=Matrix((face.axis.to_3d(),Vector((0,0,1)),face.outward.to_3d())).transposed().to_4x4()
    obj.matrix_world=transform @ Matrix.Translation(face.point(0,base+3.64,.146)) @ orientation
    obj['source_object']=LABEL
    obj['source_collection']='12  湖畔 · 教学区与场馆'
    obj['layout_source']=SOURCE


def assemble(scene, science, geometry, map_path, transform, scale):
    frames,_,bridge_end,*_=science.survey(map_path,transform)
    outline=frames[-263].rect(frames[-263].length,frames[-263].depth)
    sides=[Facade(a,b) for a,b in zip(outline,outline[1:]+outline[:1])]
    polygons=json.loads(map_path.read_text(encoding='utf-8-sig'))
    outline_ring=next(points for key,_,points in polygons if key==ROUNDABOUT)
    roundabout=sum((Vector(p) for p in outline_ring[:-1]),Vector((0,0)))/(len(outline_ring)-1)
    near=max(sides,key=lambda face:(roundabout-face.center).normalized().dot(face.outward))
    second=min((face for face in sides if abs(face.outward.dot(near.outward))<.01),
               key=lambda face:(transform @ face.center.to_3d()).x)
    base=science.PLATFORM
    top=base+science.MAIN_LEVELS*science.STOREY+1.55

    original_wings, discard_collision = science.Mesh(), science.Mesh()
    west=frames[-261]
    door_u=max(-west.length*.27,min(west.length*.27,west.local(bridge_end)[0]))
    science.wing(original_wings,discard_collision,frames[-259],science.MAIN_LEVELS)
    science.wing(original_wings,discard_collision,frames[-260],science.MAIN_LEVELS)
    science.wing(original_wings,discard_collision,west,3,entrance=(door_u,3.7))
    science.wing(original_wings,discard_collision,frames[-262],3)
    palette=materials(science)
    original_wings.object(scene,'红砖绿瓦馆舍',transform,palette)

    tower,glass=geometry.Mesh(),geometry.Mesh()
    tower.prism(outline,-.36,base,'stone')
    openings=front_openings(geometry,tower,glass,near,base,top)
    for index,face in enumerate(sides):
        brick_wall(tower,face,base,top,openings if face is near else (),437+index)
    for face in (near,second):
        clock_panel(geometry,tower,face,top)
    curved_roof(geometry,tower,frames[-263],top)
    for mesh,label in ((tower,'29 新科学馆 · 实拍钟楼'),(glass,'29 新科学馆 · 钟楼门扇玻璃')):
        mesh.vertices=[transform @ Vector(v) for v in mesh.vertices]
        ob=mesh.object(scene,label,palette)
        ob['source_collection']='12  湖畔 · 教学区与场馆'
        ob['layout_source']=SOURCE
    add_sign(scene,transform,near,base,palette)

    def world(point):
        x,y,z=transform @ point
        return [round(x*scale,4),round(z,4),round(-y*scale,4)]

    dx,dy,_=(transform.to_3x3() @ near.outward.to_3d()).normalized()
    return {
        'position':world(near.point(0,base,0)),
        'camera_target':world(near.point(0,base+7.9,0)),
        'face_normal_three':[round(dx,5),0,round(-dy,5)],
        'roundabout':world(roundabout.to_3d()),
        'tower_width':round(near.half*2,3),
        'turntable_alignment_dot':round((roundabout-near.center).normalized().dot(near.outward),4),
        'reference':SOURCE,
    }


def merge(helpers, compactor, before, addition):
    graph,binary=helpers.read_glb(before)
    append,payload=helpers.read_glb(addition)
    parent=next(node for node in graph['nodes'] if node['name']==ROOT)
    original=next(i for i in parent['children'] if graph['nodes'][i]['name']==EXISTING_SHELL)
    if any(node['name']==LABEL for node in graph['nodes']):
        raise ValueError('The input already contains the photo-based clock tower.')
    roots=append['scenes'][append['scene']]['nodes']
    if len(roots)!=len(append['nodes']) or append.get('images'):
        raise ValueError('Expected a closed mesh-only supplement with solid materials.')
    keys=('bufferViews','accessors','materials','meshes','nodes')
    offsets={key:len(graph.get(key,[])) for key in keys}
    for view in append['bufferViews']:
        view['byteOffset']=view.get('byteOffset',0)+len(binary)-8
    for accessor in append['accessors']:
        if 'bufferView' in accessor:
            accessor['bufferView']+=offsets['bufferViews']
    for mesh in append['meshes']:
        for primitive in mesh['primitives']:
            for attribute,value in primitive['attributes'].items():
                primitive['attributes'][attribute]=value+offsets['accessors']
            primitive['indices']+=offsets['accessors']
            primitive['material']+=offsets['materials']
            draco=primitive.get('extensions',{}).get('KHR_draco_mesh_compression')
            if draco:
                draco['bufferView']+=offsets['bufferViews']
    for node in append['nodes']:
        node['mesh']+=offsets['meshes']
    for key in keys:
        graph.setdefault(key,[]).extend(append[key])
    parent['children'].remove(original)
    parent['children'].extend(offsets['nodes']+i for i in roots)
    data=binary[8:]+payload[8:]
    graph['buffers'][0]['byteLength']=len(data)
    for key in ('extensionsUsed','extensionsRequired'):
        if append.get(key):
            graph[key]=sorted(set(graph.get(key,[]))|set(append[key]))
    original_graph,original_data=graph,data
    graph,data=compactor.compact(graph,data)
    if compactor.fingerprint(graph,data)!=compactor.fingerprint(original_graph,original_data):
        raise ValueError('Compaction altered reachable components.')
    return compactor.write_glb(graph,data)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('input',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('survey',type=Path)
    parser.add_argument('--scripts',type=Path,default=Path(__file__).parent)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    if args.output.exists():
        raise FileExistsError(args.output)
    sys.path.insert(0,str(args.scripts.resolve()))
    science,geometry,exporter,helpers,compactor=[importlib.import_module(name) for name in (
        'v50-science','v50-garden','export-v50-academies','rotate-heritage-halls','compact-campus-glb')]
    before=args.input.read_bytes()
    document,_=helpers.read_glb(before)
    scale=next(node['scale'][0] for node in document['nodes'] if node['name']==ROOT)
    scene=bpy.data.scenes.new('Clock tower photograph refinement')
    report=assemble(scene,science,geometry,args.survey,exporter.survey_transform(),scale)
    with TemporaryDirectory() as directory:
        addon=Path(directory)/'clock.glb'
        exporter.export_scene(scene,addon)
        result=merge(helpers,compactor,before,addon.read_bytes())
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open('xb') as stream:
        stream.write(result)
    print('CLOCK_TOWER',json.dumps(report,ensure_ascii=False),flush=True)


if __name__=='__main__':
    main()
