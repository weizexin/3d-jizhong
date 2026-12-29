"""Rebuild the five walkable levels of the old science hall around the surveyed shell."""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector
from shapely import Polygon, box, constrained_delaunay_triangles, get_parts

sys.path.insert(0, str(Path(__file__).resolve().parent))

MODERN = Path('zones/zone_02_campus_modern.glb')
COLLISION = Path('colliders/campus_collider.glb')
FOOTPRINT = (
    (-183.6938,24.2092),(-140.5285,25.6664),(-140.6553,28.6051),
    (-131.6605,28.9050),(-132.4663,49.5376),(-145.9355,49.0801),
    (-145.6906,42.7161),(-150.7841,42.5391),(-150.6411,38.9400),
    (-173.2724,38.1827),(-173.6636,48.3131),(-184.6281,47.9478),
)
LEVELS = (2.73, 5.14, 8.69, 12.24, 15.79)
LOW = .04
ENTRY_FRONT = (-132.0634,39.2213)
ENTRY_NORMAL = (.99924,.03902)
WEST_APPROACH_Y = 42.7
ROOF = 19.34
PREVIOUS_ROOF = 16.385
STAIR_SLOT = box(-161.58,25.79,-150.15,32.50)
FIRST_STAIR_SLOT = box(-173.1,26.75,-164.85,29.45)
TOP_STAIRS = '旧科学馆 · 楼梯及楼层连通'
OLD_PARTS = {'旧科学馆','旧科学馆 · 四层电脑室','旧科学馆 · 四层电脑室碰撞','旧科学馆 · 四层电脑室楼板'}
LIFT = {'43 旧科学馆 · 屋顶天文台穹顶','旧科学馆 · 天文台小教室的砖墙与窗框','旧科学馆 · 天文台小教室课桌椅与讲台'}
MATERIALS = {
    '红砖': ((.485,.134,.094),.85,1),
    '红砖阴面': ((.329,.078,.051),.88,1),
    '门廊风化灰石': ((.42,.423,.39),.84,1),
    '浅色混凝土': ((.66,.618,.548),.8,1),
    '地砖': ((.508,.496,.449),.71,1),
    '室内浅墙': ((.744,.719,.656),.88,1),
    '玻璃': ((.26,.39,.42),.25,.38),
    '门窗金属': ((.15,.158,.151),.5,1),
    '白色防护窗格': ((.67,.704,.661),.59,1),
    '金属题字': ((.51,.369,.143),.43,1),
    '屋顶灰色防水层': ((.239,.230,.211),.91,1),
    '踏步防滑边': ((.228,.238,.224),.85,1),
    '桌柜雾蓝': ((.146,.332,.528),.65,1),
    '桌边深灰': ((.074,.094,.095),.66,1),
    '浅色桌面': ((.715,.678,.592),.65,1),
    '白色塑料包边': ((.83,.839,.796),.64,1),
    '显示器黑': ((.025,.032,.039),.56,1),
    '电脑屏幕': ((.113,.205,.29),.51,1),
    '绿窗帘': ((.035,.188,.128),.91,1),
    '室内木门': ((.37,.211,.098),.78,1),
    '风扇灰': ((.11,.14,.17),.63,1),
    '灯具白': ((.86,.872,.83),.4,1),
}
PREFIX = '旧科学馆 · 五层 · '


def rect(mesh, bounds, low, high, material):
    x0,y0,x1,y1=bounds
    if x1-x0 > .0001 and y1-y0 > .0001 and high-low > .0001:
        mesh.prism([Vector(p) for p in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))], low, high, material)


def slab(mesh, polygon, low, high, material):
    for triangle in get_parts(constrained_delaunay_triangles(polygon)):
        mesh.prism([Vector(p) for p in list(triangle.exterior.coords)[:-1]],low,high,material)


def band(mesh, frame, ends, heights, kind, setback=-.12, depth=.26):
    a,b=ends
    z0,z1=heights
    if b-a > .0001 and z1-z0 > .0001:
        mesh.prism(frame.rect((a+b)/2,setback,b-a,depth),z0,z1,kind)


def stairs(mesh, frame, width, length, floor, top, risers, physical):
    step=length/risers
    dz=(top-floor)/risers
    for i in range(risers):
        end=(i+1)*step
        h=floor+(i+1)*dz
        band(mesh,frame,(-width/2,width/2),(h-dz-.20,h),'地砖',end-step*.5,step+.007)
        if not physical:
            band(mesh,frame,(-width/2+.022,width/2-.022),(h,h+.007),
                 '踏步防滑边',end-step+.032,.027)


def guard(garden, mesh, a, b):
    a,b=Vector(a),Vector(b)
    count=ceil((b-a).length/.18)
    for i in range(count+1):
        p=a.lerp(b,i/count)
        garden.tube(mesh,p,p+Vector((0,0,1.04)),.012,'门窗金属',5)
    garden.tube(mesh,a+Vector((0,0,1.06)),b+Vector((0,0,1.06)),.032,'门窗金属',7)


def front_frame(a,b):
    a,b=Vector(a),Vector(b)
    edge=b-a
    return edge.length, Vector((edge.y,-edge.x)), (a+b)/2


def facet(garden, shell, detail, a, b, floors, front, side, physical):
    length, outward, center = front_frame(a,b)
    frame = garden.Frame(center,outward)
    for i, low in enumerate(floors):
        high = (*floors[1:],ROOF)[i]
        reference = front and i==1
        doorway = reference or side and i==0
        height=high-low
        door_center=WEST_APPROACH_Y-center.y if side else 0.
        door_half=2.02 if reference else 1.48
        count = max(1,round(length/(2.23 if front and i==4 else 3.34)))
        pitch = length/count
        windows = []
        for j in range(count):
            u=-length/2+(j+.5)*pitch
            if doorway and abs(u-door_center)<door_half+pitch*.40+.12:
                continue
            if pitch>1.6 and height>1.42:
                span=pitch*(.82 if front else .68)
                sill=low+(.76 if i else .56)
                top=min(high-.29,low+(2.56 if i else 1.21))
                windows.append((u-span/2,u+span/2,sill,top,False))
        if doorway:
            windows.append((door_center-door_half,door_center+door_half,low, min(low+2.74,high-.15),True))
        cursor=-length/2
        for left,right,sill,top,door in sorted(windows):
            band(shell,frame,(cursor,left),(low,high),'红砖')
            band(shell,frame,(left,right),(low,sill),'红砖')
            band(shell,frame,(left,right),(top,high),'红砖')
            cursor=right
            if door or physical:
                continue
            rise=top-sill
            for u in (left+.045,(left+right)/2,right-.045):
                band(detail,frame,(u-.032,u+.032),(sill,top),'门窗金属',.016,.036)
            for z in (sill,sill+rise*.70,top-.033):
                band(detail,frame,(left,right),(z,z+.031),'门窗金属',.018,.034)
            band(detail,frame,(left+.078,right-.078),(sill+.038,top-.027),'玻璃',-.016,.018)
            band(detail,frame,(left-.035,right+.035),(sill-.085,sill-.011),'浅色混凝土',.018,.13)
            if front and i==4:
                points=[frame.point(u,.03,z) for u,z in ((left,top-.20),(left+.16,top-.055),
                       (right-.16,top-.055),(right,top-.20),(right,top),(left,top))]
                detail.face(points,'门窗金属')
            if front and i==1:
                for n in range(1,7):
                    u=left+n*(right-left)/7
                    band(detail,frame,(u-.012,u+.012),(sill+.065,top-.04),'白色防护窗格',.087,.028)
        band(shell,frame,(cursor,length/2),(low,high),'红砖')
        if i>0 and not physical:
            band(detail,frame,(-length/2,length/2),(low-.18,low-.025),'浅色混凝土',.008,.10)
    band(shell,frame,(-length/2,length/2),(ROOF,ROOF+.85),'红砖阴面')
    if not physical:
        band(detail,frame,(-length/2,length/2),(ROOF+.80,ROOF+.89),'浅色混凝土',.004,.31)


def meshes(scene, garden, mats, physical):
    footprint = Polygon(FOOTPRINT)
    structural,detail,access,flight,lab = (garden.Mesh() for _ in range(5))
    slab(structural,footprint,LOW-.19,LEVELS[0]-.025,'门廊风化灰石')
    for i,floor in enumerate((*LEVELS,ROOF)):
        plate = footprint if i==0 else footprint.difference(STAIR_SLOT)
        if i==1:
            plate=plate.difference(FIRST_STAIR_SLOT)
        slab(structural,plate,floor-.21,floor,'屋顶灰色防水层' if floor==ROOF else '地砖')
    for i,(a,b) in enumerate(zip(FOOTPRINT,FOOTPRINT[1:]+FOOTPRINT[:1])):
        facet(garden,structural,detail,a,b,LEVELS,i==3,i==11,physical)
    # West walk arrives from the junior-school side. The upper portico is separate.
    side_frame=garden.Frame((-194.8,WEST_APPROACH_Y), (1,0,0))
    rect(access,(-198.2,40.53,-194.8,44.85),LOW-.19,LOW,'地砖')
    stairs(access,side_frame,4.30,8.20,LOW,LEVELS[0],15,physical)
    rect(access,(-186.61,40.55,-183.96,44.85),LEVELS[0]-.34,LEVELS[0],'地砖')
    rect(access,(-141.95,48.64,-136.00,64.10),LEVELS[1]-.32,LEVELS[1],'地砖')
    court_rim(garden,access,detail,physical)
    # The short first-to-second rise is directly after the first-floor entrance.
    stairs(flight,garden.Frame((-173.12,28.10),(1,0,0)),2.67,8.30,LEVELS[0],LEVELS[1],14,physical)
    if not physical:
        for y in (26.80,29.40):
            guard(garden,detail,(-173.08,y,LEVELS[0]),(-164.89,y,LEVELS[1]))
    for bottom,top in zip(LEVELS[1:],(*LEVELS[2:],ROOF)):
        rise=top-bottom
        split=bottom+rise*.5
        rect(flight,(-161.87,25.8,-159.69,32.50),split-.22,split,'地砖')
        rect(flight,(-152.20,25.8,-149.98,32.52),bottom-.22,bottom,'地砖')
        n=ceil(rise/2/.186)
        stairs(flight,garden.Frame((-152.20,30.93),(-1,0,0)),2.72,7.53,bottom,split,n,physical)
        stairs(flight,garden.Frame((-159.70,27.32),(1,0,0)),2.71,7.53,split,top,n,physical)
        rect(flight,(-152.18,25.81,-149.97,29.06),top-.23,top,'地砖')
        if not physical:
            for y,z0,z1 in ((29.74,bottom,split),(28.52,top,split)):
                guard(garden,detail,(-152.3,y,z0),(-159.6,y,z1))
    # The one-metre passage along the north side of the computer room stays clear.
    for i,floor in enumerate(LEVELS):
        partitions(lab, floor, (*LEVELS[1:],ROOF)[i], i, physical)
        if not physical:
            computer_room(garden,lab,floor,i)
    portico(garden,access if physical else detail,scene,mats,physical)
    if not physical:
        for y in (40.55,44.85):
            guard(garden,detail,(-194.72,y,LOW),(-186.62,y,LEVELS[0]))
    structural.object(scene,PREFIX+'红砖外壳、楼板和屋顶',mats)
    access.object(scene,PREFIX+'初中侧入口和校友楼连接',mats)
    flight.object(scene,TOP_STAIRS,mats)
    lab.object(scene,PREFIX+'机房和内隔墙',mats)
    if not physical:
        detail.object(scene,PREFIX+'门廊、窗框与楼梯栏杆',mats)


def court_rim(garden, access, detail, physical):
    # One shared yard joins the east entrance to Alumni Hall and the upper school road.
    # Its lower corner stays clear of the climbing road before it reaches the upper grade.
    terrace = Polygon(((-132.2,34.1),(-125.6,33.1),(-123.4,43.6),(-120.5,51.0),
                       (-115.9,57.9),(-104.2,62.6),(-95.2,69.2),(-91.3,82.8),
                       (-92.1,103.0),(-113.8,105.2),(-128.6,91.8),(-143.9,83.4),
                       (-145.0,62.7),(-142.4,51.4),(-132.6,49.85)))
    terrace = terrace.union(box(-131.87,22.50,-126.00,50.15))
    terrace = terrace.union(box(-137.80,20.02,-125.85,24.31))
    slab(access,terrace,LOW-.18,LEVELS[1],'门廊风化灰石')
    if not physical:
        slab(detail,terrace,LEVELS[1],LEVELS[1]+.012,'地砖')
    rect(access,(-138.66,8.60,-132.92,11.77),LOW-.20,LOW,'地砖')
    rect(access,(-138.32,11.60,-138.01,16.90),LOW-.20,LOW,'地砖')
    stairs(access,garden.Frame((-135.48,11.66),(0,1,0)),4.42,8.39,LOW,LEVELS[1],28,physical)
    if not physical:
        # A shallow masonry cheek follows the flight against the court-edge bank.
        wall=[Vector(p) for p in ((-137.95,11.66),(-137.69,11.66),(-137.69,20.12),(-137.95,20.12))]
        detail.prism(wall,LOW-.08,[LOW+.16,LOW+.16,LEVELS[1],LEVELS[1]],'门廊风化灰石')
        for x in (-137.68,-133.27):
            guard(garden,detail,(x,11.66,LOW),(x,20.02,LEVELS[1]))
        for a,b in (((-126.0,34.0),(-126.0,24.34)),((-125.87,20.03),(-133.22,20.03)),
                    ((-137.76,20.08),(-137.76,24.10))):
            guard(garden,detail,(*a,LEVELS[1]),(*b,LEVELS[1]))


def partitions(mesh, floor, ceiling, level, physical):
    # Two doors open into the long circulation strip at y=36.0–38.0.
    for a,b in ((-145.65,-144.8),(-143.28,-136.75),(-135.17,-132.57)):
        rect(mesh,(a,35.30,b,35.48),floor,ceiling-.22,'室内浅墙')
    for a,b in ((-144.8,-143.28),(-136.75,-135.17)):
        rect(mesh,(a,35.30,b,35.48),floor+min(2.22,(ceiling-floor)*.78),ceiling-.22,'室内浅墙')
    rect(mesh,(-145.65,28.78,-145.43,35.43),floor,ceiling-.22,'室内浅墙')
    rect(mesh,(-140.65,28.77,-132.7,28.91),floor,ceiling-.22,'室内浅墙')
    if not physical:
        for x0,x1 in ((-144.8,-143.28),(-136.75,-135.17)):
            rect(mesh,(x0,35.47,x0+.059,35.55),floor,floor+min(2.22,(ceiling-floor)*.78),'室内木门')
            rect(mesh,(x1-.059,35.47,x1,35.55),floor,floor+min(2.22,(ceiling-floor)*.78),'室内木门')
    if physical:
        # Furniture blockers use just the desk footprints and leave the cross aisles open.
        for x in (-144.12,-142.54,-140.96,-139.38,-137.80,-136.22,-134.64):
            for y in (30.27,32.43,34.52):
                rect(mesh,(x-.33,y-.65,x+.33,y+.65),floor,floor+.77,'桌柜雾蓝')


def part(mesh,x,y,z,w,d,h,material):
    rect(mesh,(x-w*.5,y-d*.5,x+w*.5,y+d*.5),z,z+h,material)


def computer_room(garden, mesh, floor, level):
    for x in (-144.12,-142.54,-140.96,-139.38,-137.80,-136.22,-134.64):
        for y in (30.27,32.43,34.52):
            part(mesh,x,y,floor+.04,.58,1.21,.62,'桌柜雾蓝')
            part(mesh,x,y,floor+.64,.72,1.32,.075,'桌边深灰')
            part(mesh,x,y,floor+.715,.66,1.27,.038,'浅色桌面')
            for yy in (y-.30,y+.30):
                part(mesh,x+.09,yy,floor+.768,.14,.30,.029,'桌边深灰')
                part(mesh,x-.16,yy,floor+.763,.045,.055,.17,'显示器黑')
                part(mesh,x-.17,yy,floor+.91,.061,.42,.265,'显示器黑')
                part(mesh,x-.135,yy,floor+.928,.008,.379,.194,'电脑屏幕')
                part(mesh,x+.47,yy,floor+.40,.39,.35,.059,'桌边深灰')
                part(mesh,x+.65,yy,floor+.46,.053,.36,.26,'桌边深灰')
                for dx in (.32,.60):
                    part(mesh,x+dx,yy,floor+.018,.028,.30,.388,'门窗金属')
            for yy in (y-.565,y,y+.565):
                part(mesh,x+.302,yy,floor+.048,.026,.035,.602,'白色塑料包边')
                part(mesh,x-.297,yy,floor+.048,.026,.035,.602,'白色塑料包边')
            part(mesh,x,y-.61,floor+.047,.58,.026,.040,'白色塑料包边')
            part(mesh,x,y+.61,floor+.047,.58,.026,.040,'白色塑料包边')
            part(mesh,x+.303,y,floor+.067,.021,1.19,.034,'白色塑料包边')
    hanging_height=min(2.15,(*LEVELS[1:],ROOF)[level]-floor-1.0)
    for a,b in ((-145.29,-142.32),(-141.71,-137.70),(-137.36,-133.20)):
        for k in range(ceil((b-a)/.128)):
            x=a+k*.128
            y=29.13+(k%3)*.085
            part(mesh,x,y,floor+.79,.137,.088,hanging_height,'绿窗帘')
        part(mesh,(a+b)/2,29.22,floor+.80+hanging_height,b-a+.12,.04,.037,'门窗金属')
    if level:
        for x in (-143.32,-139.61,-135.8):
            part(mesh,x,32.12,floor+2.95,.31,6.1,.24,'室内浅墙')
            for y in (30.18,33.10):
                part(mesh,x+.55,y,floor+2.75,1.13,.295,.078,'灯具白')
            center=Vector((x-.48,32.11,floor+2.64))
            garden.tube(mesh,center,center+Vector((0,0,.22)),.05,'风扇灰',8)
            for dx,dy in ((.32,.01),(-.14,.29),(-.17,-.28)):
                garden.tube(mesh,center,center+Vector((dx,dy,0)),.023,'风扇灰',6)


def portico(garden, mesh, scene, mats, physical):
    floor=LEVELS[1]
    frame = garden.Frame(ENTRY_FRONT,ENTRY_NORMAL)
    for u in (-5.55,5.55):
        band(mesh,frame,(u-.32,u+.32),(floor,floor+3.10),'门廊风化灰石',2.32,.67)
    if physical:
        return
    band(mesh,frame,(-6.09,6.09),(floor+2.83,floor+3.17),'门廊风化灰石',1.52,2.97)
    band(mesh,frame,(-6.18,6.18),(floor+2.92,floor+3.94),'门廊风化灰石',3.04,.23)
    for u in (-3.85,0,3.85):
        points=[frame.point(x,3.17,z) for x,z in ((u-1.96,floor+3.90),(u+1.96,floor+3.90),(u,floor+4.50))]
        mesh.face(points,'浅色混凝土')
        mesh.face(points[::-1],'浅色混凝土')
    normal=Vector((*ENTRY_NORMAL,0))
    vertical=Vector((0,0,1))
    right=vertical.cross(normal)
    transform=Matrix((right,vertical,normal)).transposed().to_4x4()
    font = Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
    if font.exists():
        text=bpy.data.curves.new(PREFIX+'科学馆门额','FONT')
        text.body='科学馆   SCIENCE BUILDING'
        text.font=bpy.data.fonts.load(str(font))
        text.size=.56
        text.extrude=.011
        text.align_x='CENTER'
        obj=bpy.data.objects.new(text.name,text)
        scene.collection.objects.link(obj)
        obj.matrix_world=Matrix.Translation(frame.point(0,3.17,floor+3.29))@transform
        text.materials.append(mats['金属题字'])
        bpy.context.view_layer.objects.active=obj
        obj.select_set(True)
        bpy.ops.object.convert(target='MESH')
        obj['source_object']=obj.name
        obj.select_set(False)


def palette():
    result={}
    for label,(rgb,roughness,alpha) in MATERIALS.items():
        material=bpy.data.materials.new(PREFIX+label)
        material.use_nodes=True
        material.diffuse_color=(*rgb,alpha)
        shader=material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value=(*rgb,1)
        shader.inputs['Roughness'].default_value=roughness
        shader.inputs['Alpha'].default_value=alpha
        if alpha < 1:
            material.surface_render_method='BLENDED'
        result[label]=material
    return result


def update_geometries(source, output, physical):
    layout=import_module('relocate-qingling-square')
    helper=import_module('rotate-heritage-halls')
    codec=import_module('compact-campus-glb')
    garden=import_module('v50-garden')
    graft=import_module('connect-heritage-gate').graft
    doc, binary = helper.read_glb(source.read_bytes())
    selected=set()
    for i in layout.nodes_in_scene(doc):
        node=doc['nodes'][i]
        name=layout.source(doc,i)
        if name in OLD_PARTS:
            selected.add(i)
        if name in LIFT:
            if 'matrix' in node:
                node['matrix'][13] += ROOF-PREVIOUS_ROOF
            else:
                offset=node.setdefault('translation',[0.,0.,0.])
                offset[1] += ROOF-PREVIOUS_ROOF
    if len(selected)!=(2 if physical else 3):
        raise ValueError(f'Expected the previous science shell and labs, got {selected}')
    layout.deactivate(doc,selected)
    output.parent.mkdir(parents=True,exist_ok=True)
    scene=bpy.data.scenes.new('Old science hall renewal')
    bpy.context.window.scene=scene
    mats=None if physical else palette()
    meshes(scene,garden,mats,physical)
    with TemporaryDirectory(dir=output.parent) as temp:
        path=Path(temp)
        extra=layout.export_scene(scene,path/'annex.glb',physical=physical)
        if not physical:
            addon,_=helper.read_glb(extra)
            known={m['name'] for m in doc['materials']}
            doc['materials'].extend(m for m in addon['materials'] if m['name'] not in known)
        combined=path/'combined.glb'
        combined.write_bytes(graft(helper,helper.write_glb(doc,binary),extra))
        merged,bits=codec.read_glb(combined)
        merged,bits=codec.compact(merged,bits)
        output.write_bytes(codec.write_glb(merged,bits))


def update_landmarks(source, output):
    metadata=json.loads(source.read_text())
    geometry=metadata['local_revision']['qingling_square']
    geometry['old_science_floor_elevations_m']=list(LEVELS)
    metadata['local_revision']['old_science_hall']={
        'classroom_storeys': len(LEVELS),'raised_first_storey': LEVELS[0],'roof_access_m':ROOF,
        'east_portico_elevation_m': LEVELS[1],'survey_outline_blender':FOOTPRINT,
        'court_stair_blender':[[-135.48,11.66,LOW],[-135.48,20.05,LEVELS[1]]],
        'continuous_alumni_yard':True,
    }
    all_marks=metadata['landmarks']
    hall=next(item for item in all_marks if item['id']=='old_science_hall')
    hall['position']=[-158.1,LEVELS[0],-35.267]
    hall['walk_pos']=[-196.1,LOW,-WEST_APPROACH_Y]
    hall['blender_position']=[-158.1,35.267,LEVELS[0]]
    hall['blender_walk_pos']=[-196.1,WEST_APPROACH_Y,LOW]
    hall['description']='靠初中教学楼侧从低坪登上一楼，向上半层到二楼。科学馆门廊从二楼平接校友楼方向的上广场。五层之上为屋顶平台和天文台。'
    old=next(item for item in all_marks if item['id']=='old_science_lab_1')
    all_marks[:]=[item for item in all_marks if not item['id'].startswith('old_science_lab_')]
    for i,floor in enumerate(LEVELS,1):
        all_marks.append({**old,'id':f'old_science_lab_{i}','name':f'旧科学馆{i}楼电脑室',
                          'position':[-138.2,floor,-33.5],'walk_pos':[-136.06,floor,-35.8],
                          'camera_pos':[-133.5,floor+min(1.62,(*LEVELS[1:],ROOF)[i-1]-floor-.24),-33.68],
                          'camera_target':[-143.12,floor+1.02,-31.55],
                          'description':'科学馆机房实拍外观，蓝色电脑桌、白色塑料包边、绿窗帘、吊灯与壁扇。'})
    for suffix,name,point,eye,aim,description in (
        ('upper_landing','旧科学馆二楼校友楼侧入口',[-127.65,5.14,-39.23],
         [-114,7.65,-39],[-132.05,11,-39.25],'正门带浅灰三角门廊，朝向校友楼和牌坊，同标高接庆龄广场上层。'),
        ('court_stairs','旧科学馆崖边篮球场楼梯',[-135.48,5.14,-21.1],
         [-115,15,-10.7],[-140,2.16,-18.5],'沿旧科学馆外侧平台到球场边缘，28级楼梯下至球场低坪。'),
        ('roof','旧科学馆屋顶天文台',[-147.8,ROOF,-40.7],
         [-133,25,-43],[-142.3,22.3,-38.6],'第五层上面的屋顶平台，方形小教室和圆顶天文台在屋顶上。'),
    ):
        marker={**hall,'id':'old_science_'+suffix,'name':name,'position':point,'walk_pos':point,
                'camera_pos':eye,'camera_target':aim,'description':description}
        for field in ('position','walk_pos','camera_pos','camera_target'):
            x,y,z=marker[field]
            marker['blender_'+field]=[x,-z,y]
        all_marks.append(marker)
    output.write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n')


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    args.output.mkdir()
    for path,physical in ((MODERN,False),(COLLISION,True)):
        update_geometries(args.source/path,args.output/path,physical)
    update_landmarks(args.source/'landmarks.json',args.output/'landmarks.json')
    print('OLD_SCIENCE_LEVELS',LEVELS,ROOF,flush=True)


if __name__=='__main__':
    main()
