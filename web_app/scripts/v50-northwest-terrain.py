"""Extend the northwest campus to the v31 boundary and build its surveyed grounds."""

import importlib.util
import json
from math import ceil, cos, pi, sin
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.geometry import delaunay_2d_cdt


BOUNDARY = 628857219
LAKE = 1178251462
LAKE_LEVEL = .16
SPORTS = {
    10: (630760459, 630760460, 630760462, 630760463, 630760464, 630760465),
    11: (-903,),
    13: (630760471, 630760472, 630760473, 630760474),
    15: (630760501, 630760506),
}
SIDE_COURTS = {
    10: (630760466, 630760467, 630760468),
    13: (630760475, 630760476),
    15: (630760507,),
}
DWELLINGS = {
    630760516,630760514,630760513,630760478,630760483,630760452,
    630760454,630760455,630760456,630760457,630760458,630760482,
    630760547,
}
ROADS = {628947521: 4.4, 628947538: 3.6, 1315522576: 3.1, 1315522578: 3.2,
         1315522581: 3.1, 1178251463: 2.8, 1178251464: 2.8, 1312371949: 3.1,
         1178251465: 3.1}
TINTS = {
    'ground': ('西北地形草地', (.165,.244,.106),.93),
    'scrub': ('高岸坡面', (.135,.194,.084),.94),
    'soil': ('山坡灰褐土', (.225,.205,.146),.92),
    'stone': ('心境湖浅灰驳岸', (.331,.322,.263),.89),
    'water': ('心境湖水面', (.088,.168,.124),.31),
    'road': ('西北校道铺面', (.318,.306,.275),.86),
    'court_inner': ('篮球场墨绿', (.105,.227,.178),.85),
    'court_outer': ('篮球场砖红缓冲区', (.339,.167,.127),.83),
    'pitch': ('草地足球场', (.141,.265,.115),.90),
    'pitch_light': ('草地足球场纹理', (.167,.296,.131),.90),
    'lines': ('球场白色标线', (.757,.750,.695),.92),
    'hoop': ('篮架蓝灰色支柱', (.139,.202,.238),.69),
    'rim': ('篮圈砖红', (.462,.156,.080),.72),
}


def survey_shapes(map_path, projected):
    needed = {BOUNDARY, LAKE, *ROADS, *DWELLINGS}
    for groups in (SPORTS, SIDE_COURTS):
        needed.update(key for ids in groups.values() for key in ids)
    shapes = {key: [(projected @ Vector((x,y,0))).to_2d() for x,y in points]
              for key, _, points in json.loads(Path(map_path).read_text(encoding='utf-8-sig'))
              if key in needed}
    if shapes.keys() != needed:
        raise ValueError(f'Unmatched northwest survey outlines: {sorted(needed-shapes.keys())}')
    return shapes


def upper_terrain_tools():
    path=Path(__file__).with_name('v50-upper-terrain.py')
    spec=importlib.util.spec_from_file_location('v50_upper_terrain_for_northwest',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ring(points):
    if len(points) < 4 or (points[0]-points[-1]).length>.02:
        raise ValueError('Expected a closed campus footprint or site ring')
    return points[:-1]


def smooth(value):
    t = max(0,min(1,value))
    return t*t*(3-2*t)


class Outline:
    def __init__(self, points):
        self.points = points
        self.xy = [tuple(p) for p in points]
        self.edges = list(zip(self.xy,self.xy[1:]+self.xy[:1]))
        self.x0,self.y0 = map(min,zip(*self.xy))
        self.x1,self.y1 = map(max,zip(*self.xy))
        self.center = sum(points,Vector((0,0)))/len(points)

    def contains(self,x,y):
        if not self.x0 <= x <= self.x1 or not self.y0 <= y <= self.y1:
            return False
        return sum(1 for (ax,ay),(bx,by) in self.edges
                   if (ay>y)!=(by>y) and x < ax+(bx-ax)*(y-ay)/(by-ay))%2 == 1

    def distance(self,x,y):
        value = float('inf')
        for (ax,ay),(bx,by) in self.edges:
            dx,dy = bx-ax,by-ay
            scale = dx*dx+dy*dy
            if scale <= .000001:
                continue
            t = max(0,min(1,((x-ax)*dx+(y-ay)*dy)/scale))
            value = min(value,(x-ax-t*dx)**2+(y-ay-t*dy)**2)
        return value**.5

    def near(self,x,y,reach):
        return self.x0-reach <= x <= self.x1+reach and self.y0-reach <= y <= self.y1+reach


class NorthwestGrade:
    def __init__(self, map_path, projected):
        self.shapes = survey_shapes(map_path,projected)
        upper = upper_terrain_tools()
        self.grid = upper.HeightGrid(Path(map_path).parent.parent/'地形'/'XYZ.csv',projected.inverted())
        self.boundary = Outline(ring(self.shapes[BOUNDARY]))
        self.water = Outline(ring(self.shapes[LAKE]))
        self.footprints = {key: Outline(ring(self.shapes[key])) for key in DWELLINGS}
        self.courts = {key: Outline(ring(self.shapes[key])) for groups in (SPORTS,SIDE_COURTS)
                       for ids in groups.values() for key in ids}
        self.building_grades = {key: round(self.plain(*area.center)+.035,3)
                                for key,area in self.footprints.items()}
        self.building_grades.update({630760454:1.62,630760455:1.62,630760482:.26,630760483:.26})
        self.court_grades = {key: round(max(.55,self.plain(*area.center))+.03,3)
                             for key,area in self.courts.items()}
        self.court_grades.update(dict(zip(SPORTS[13],(31.82,33.10,34.25,34.00))))
        self.court_grades.update({630760475:31.50,630760476:32.55,
                                 630760501:2.1,630760506:.8,630760507:1.0})
        self.platforms = [(a,self.building_grades[key]-.016,6.5) for key,a in self.footprints.items()]
        self.platforms += [(a,self.court_grades[key]-.025,5.5) for key,a in self.courts.items()]

    def plain(self,x,y):
        absolute = self.grid.atlas_elevation(Vector((x,y)))
        height = max(.26,(absolute-16.0)*.69+.26)
        if x < -270 and y < 500:
            # The v50 upper hillside and its protected staircase occupy this seam.
            height = -.16+(height+.16)*max(smooth((x+285)/15),smooth((y-478)/22))
        return -.16+(height+.16)*smooth((y-332)/25)

    def __call__(self,x,y):
        source = self.plain(x,y)
        if self.water.near(x,y,6):
            if self.water.contains(x,y):
                return LAKE_LEVEL-.52
            distance = self.water.distance(x,y)
            source = .32+(source-.32)*smooth(distance/6)
        nearest, target = 0, source
        for outline,height,reach in self.platforms:
            if not outline.near(x,y,reach):
                continue
            if outline.contains(x,y):
                return height
            weight = 1-smooth(outline.distance(x,y)/reach)
            if weight>nearest:
                nearest,target = weight,height
        return source+(target-source)*nearest


def load_northwest_grade(map_path, projected):
    """Return the shared terrain sampler and its deterministic building grades."""
    return NorthwestGrade(map_path,projected)


def materials():
    result = {}
    for key,(name,color,roughness) in TINTS.items():
        material = bpy.data.materials.new(name)
        material.diffuse_color = (*color,1)
        material.use_nodes = True
        shader = material.node_tree.nodes['Principled BSDF']
        shader.inputs['Base Color'].default_value = (*color,1)
        shader.inputs['Roughness'].default_value = roughness
        result[key] = material
    return result


def at(point,z):
    return Vector((point.x,point.y,z))


def north_clip(points, y):
    points = list(points)
    out=[]
    for a,b in zip(points,points[1:]+points[:1]):
        if a.y >= y:
            out.append(a)
        if (a.y>=y)!=(b.y>=y):
            out.append(a.lerp(b,(y-a.y)/(b.y-a.y)))
    return out


def evenly_spaced(points, spacing, *, closed=False):
    starts,ends = (points,points[1:]+points[:1]) if closed else (points[:-1],points[1:])
    result=[]
    for a,b in zip(starts,ends):
        count = max(1,ceil((a-b).length/spacing))
        result.extend(a.lerp(b,index/count) for index in range(count))
    if not closed:
        result.append(points[-1])
    return result


def add_site_aprons(geometry, render, physics, grade):
    # Below the north extension this pad wraps just the two verified residence
    # footprints. It meets the original paths instead of lifting the old sector.
    for key in (630760482,630760483):
        site=grade.footprints[key]
        thickness = grade.building_grades[key]-.017
        for mesh in (render,physics):
            mesh.prism(site.points,-.43,thickness,'ground')


def clear_covered_courts(scenes,grade):
    # The older 14–61 hillside intersects the newly surveyed southeast corner
    # of the first hill court and the northern Yunding site. Limit the cut to
    # those footprints and their immediate side slopes.
    existing = {'14–61 第三饭堂及男生三区 · 山坡台地','14–61 第三饭堂及男生三区 · 山坡碰撞'}
    cuts = [(grade.courts[key],grade.court_grades[key]-.12) for key in (630760471,630760501,630760507)]
    for scene in scenes:
        for obj in scene.objects:
            if obj.get('source_object') not in existing:
                continue
            inverse=obj.matrix_world.inverted()
            for vertex in obj.data.vertices:
                position=obj.matrix_world @ vertex.co
                for site,target in cuts:
                    if position.z<=target or not site.near(position.x,position.y,7.2):
                        continue
                    distance=0 if site.contains(position.x,position.y) else site.distance(position.x,position.y)
                    position.z=target+(position.z-target)*smooth((distance-2.8)/4.4)
                vertex.co=inverse @ position
            obj.data.update()


def add_north_ground(geometry, render, physics, grade):
    outline = Outline(north_clip(grade.boundary.points,332))
    border = evenly_spaced(outline.points,5,closed=True)
    vertices = border.copy()
    edges = [(i,(i+1)%len(border)) for i in range(len(border))]
    for patch in (*grade.footprints.values(),*grade.courts.values(),grade.water):
        # Keep the original limits and resolve plateaus/lake banks independently.
        if all(outline.contains(*v) for v in patch.points):
            row=evenly_spaced(patch.points,3.7,closed=True)
            start=len(vertices)
            vertices.extend(row)
            edges.extend((start+i,start+(i+1)%len(row)) for i in range(len(row)))
    for y in range(334,ceil(outline.y1),5):
        for x in range(int(outline.x0),ceil(outline.x1),5):
            if outline.contains(x,y):
                vertices.append(Vector((x,y)))
    result=delaunay_2d_cdt(vertices,edges,[list(range(len(border)))],1,.00015,False)
    points,_,faces,*_=result
    heights=[at(p,grade(p.x,p.y)) for p in points]
    for a,b,c in faces:
        p,q,r=heights[a],heights[b],heights[c]
        center=(p+q+r)/3
        if not outline.contains(center.x,center.y):
            continue
        normal=(q-p).cross(r-p).normalized()
        key='soil' if abs(normal.z)<.47 else 'scrub' if abs(normal.z)<.77 else 'ground'
        face=(p,q,r) if normal.z>=0 else (p,r,q)
        render.face(face,key)
        physics.face(face,key)


def add_lake(geometry, bank, water, physics, grade):
    outline=grade.water.points
    if geometry.signed_area(outline)<0:
        outline=outline[::-1]
    water.polygon(outline,LAKE_LEVEL,'water')
    for a,b in geometry.edges(outline):
        direction=(b-a).normalized()
        normal=Vector((direction.y,-direction.x))
        outer_a,outer_b=a+normal*.38,b+normal*.38
        bank.face((at(a,.045),at(b,.045),at(outer_b,.28),at(outer_a,.28)),'stone')
        geometry.beam(physics,at(a,.57),at(b,.57),.14,.79,'stone')


def road_segment(geometry, render, physics, grade, a, b, width):
    axis=(b-a).normalized()
    offset=Vector((axis.y,-axis.x))*width/2
    if grade.water.contains((a.x+b.x)/2,(a.y+b.y)/2):
        return
    corners=(a-offset,a+offset,b+offset,b-offset)
    z0=max(.015,grade(*a)+.13)
    z1=max(.015,grade(*b)+.13)
    for mesh in (render,physics):
        mesh.face((at(corners[0],z0),at(corners[1],z0),at(corners[2],z1),at(corners[3],z1)),'road')
        # Short ground shoulders prevent narrow floating edge gaps at the bends.
        for sign in (-1,1):
            p,q=a+sign*offset,b+sign*offset
            s,t=a+1.20*sign*offset,b+1.20*sign*offset
            flank=(at(p,z0),at(q,z1),at(t,grade(*t)-.012),at(s,grade(*s)-.012))
            mesh.face(flank if sign<0 else flank[::-1],'road')


def add_roads(geometry, render, physics, grade):
    for key,width in ROADS.items():
        line=evenly_spaced(grade.shapes[key],2.6)
        limit=474 if key==628947538 else 332
        for a,b in zip(line,line[1:]):
            if min(a.y,b.y)<limit or (a-b).length<.05:
                continue
            road_segment(geometry,render,physics,grade,a,b,width)


def sports_frame(geometry, outline):
    edges=[b-a for a,b in geometry.edges(outline.points)]
    long=max(edges,key=lambda edge:edge.length_squared)
    short=min(edges,key=lambda edge:edge.length_squared)
    return geometry.Frame(outline.center,(-long.y,long.x)),long.length,short.length


def mark(geometry, mesh, frame, a,b,height,key='lines'):
    geometry.beam(mesh,frame.point(*a,height),frame.point(*b,height),.065,.014,key)


def arc(geometry, mesh, frame, center,radii,height, start=0,end=2*pi):
    vertices=[(center[0]+radii[0]*cos(start+(end-start)*i/32),center[1]+radii[1]*sin(start+(end-start)*i/32))
              for i in range(33)]
    for a,b in zip(vertices,vertices[1:]):
        mark(geometry,mesh,frame,a,b,height)


def lines(geometry, mesh, frame, xs,ys,height):
    vertices=[(x,y) for x,y in ((xs[0],ys[0]),(xs[1],ys[0]),(xs[1],ys[1]),(xs[0],ys[1]))]
    for a,b in geometry.edges(vertices):
        mark(geometry,mesh,frame,a,b,height)


def basketball(geometry, mesh, frame, length,width,height, *, paint_surface=True):
    limit=length*.457
    span=width*.445
    if paint_surface:
        mesh.polygon(frame.rect(0,0,limit*2,span*2),height+.006,'court_inner')
    top=height+.025
    lines(geometry,mesh,frame,(-limit,limit),(-span,span),top)
    mark(geometry,mesh,frame,(0,-span),(0,span),top)
    arc(geometry,mesh,frame,(0,0),(width*.12,width*.12),top)
    for side in (-1,1):
        side_x=side*(limit-width*.32)
        level=width*.17
        lines(geometry,mesh,frame,tuple(sorted((side_x,side*limit))),(-level,level),top)
        arc(geometry,mesh,frame,(side_x,0),(width*.12,width*.12),top)
        arc(geometry,mesh,frame,(side*limit,0),(width*.41,width*.40),top,
            pi/2 if side>0 else -pi/2,3*pi/2 if side>0 else pi/2)
        pole=side*length*.485
        board=side*length*.425
        geometry.tube(mesh,frame.point(pole,0,height),frame.point(pole,0,height+3.61),.071,'hoop',8)
        geometry.tube(mesh,frame.point(pole,0,height+3.15),frame.point(board,0,height+3.37),.053,'hoop',6)
        mesh.prism(frame.rect(board,0,.095,1.68),height+2.84,height+3.63,'lines')
        x=board-side*.23
        loop=[frame.point(x+.213*cos(i*pi/8),.213*sin(i*pi/8),height+3.055) for i in range(16)]
        for a,b in geometry.edges(loop):
            geometry.tube(mesh,a,b,.019,'rim',5)


def soccer(geometry, mesh, frame, length,width,height):
    limit=length*.468
    span=width*.46
    for x in range(-5,5):
        mesh.polygon(frame.rect((x+.5)*limit/5,0,limit/5,span*2),height+.006,
                     'pitch_light' if x%2==0 else 'pitch')
    top=height+.025
    lines(geometry,mesh,frame,(-limit,limit),(-span,span),top)
    mark(geometry,mesh,frame,(0,-span),(0,span),top)
    arc(geometry,mesh,frame,(0,0),(width*.109,width*.109),top)
    for side in (-1,1):
        lines(geometry,mesh,frame,tuple(sorted((side*(limit-width*.20),side*limit))),(-width*.22,width*.22),top)
        goal=side*limit
        for y in (-1.70,1.70):
            geometry.tube(mesh,frame.point(goal,y,height),frame.point(goal,y,height+2.1),.042,'lines',8)
        geometry.tube(mesh,frame.point(goal,-1.70,height+2.1),frame.point(goal,1.70,height+2.1),.042,'lines',8)


def add_sports(geometry, render, physics, grade):
    extents={}
    for group,ids in SPORTS.items():
        minor=SIDE_COURTS.get(group,())
        for key in (*ids,*minor):
            site=grade.courts[key]
            frame,length,width=sports_frame(geometry,site)
            height=grade.court_grades[key]
            lower=-.38 if group==15 else height-.30
            for mesh in (render,physics):
                mesh.prism(site.points,lower,height,'pitch' if group==11 else 'court_outer')
            if group==11:
                soccer(geometry,render,frame,length,width,height)
            elif key in minor:
                render.polygon(frame.rect(0,0,length*.84,width*.76),height+.012,'court_inner')
            else:
                basketball(geometry,render,frame,length,width,height)
            extents[key]=[round(length,2),round(width,2),height]
    return extents


def three(point,z):
    return [round(point.x,3),round(z,3),round(-point.y,3)]


def build_northwest_terrain(visible_scene, collision_scene, map_path, projected, geometry):
    """Build northwest terrain, water, roads and sports geometry; return v31 controls."""
    grade=load_northwest_grade(map_path,projected)
    clear_covered_courts((visible_scene,collision_scene),grade)
    ground,water,road,sports,physics=[geometry.Mesh() for _ in range(5)]
    add_north_ground(geometry,ground,physics,grade)
    add_site_aprons(geometry,ground,physics,grade)
    add_lake(geometry,ground,water,physics,grade)
    add_roads(geometry,road,physics,grade)
    extents=add_sports(geometry,sports,physics,grade)
    palette=materials()
    for scene,mesh,name,skins in (
        (visible_scene,ground,'西北校区 · 按图地形和心境湖岸',palette),
        (visible_scene,water,'48 心境湖水面',palette),
        (visible_scene,road,'西北校区 · 定图道路和校园步道',palette),
        (visible_scene,sports,'10/11/13/15 西北球场',palette),
        (collision_scene,physics,'西北校区 · 山坡道路和场地碰撞',None),
    ):
        obj=mesh.object(scene,name,skins)
        obj['source_collection']='13  北区 · 教学与生活区'
        obj['layout_source']='第31版校园轮廓及场地形体，资料包 XYZ 高程格网'
        if mesh is ground:
            upper_terrain_tools().join_surface(obj,smooth=True)
    landmarks={}
    for key,ids in SPORTS.items():
        site=sum((grade.courts[i].center for i in ids),Vector((0,0)))/len(ids)
        nearest=min(ids,key=lambda i:(grade.courts[i].center-site).length_squared)
        level=grade.court_grades[nearest]
        pos=three(grade.courts[nearest].center,level)
        landmarks[str(key)]={'position':pos,'camera_pos':[pos[0]-36,level+27,pos[2]+48],
                             'camera_target':[pos[0],level+1,pos[2]],'walk_pos':pos,
                             'source_footprints':[*ids,*SIDE_COURTS.get(key,())]}
    west=Vector((grade.water.x0-4.2,grade.water.center.y))
    lake=three(grade.water.center,LAKE_LEVEL)
    landmarks['48']={'position':lake,'camera_pos':[lake[0]-50,28,lake[2]+51],
                     'camera_target':lake,'walk_pos':three(west,grade(*west)),
                     'source_footprints':[LAKE]}
    hull=[three(p,grade(*p)) for p in north_clip(grade.boundary.points,332)]
    return {'boundary_source':BOUNDARY,'bounds':[list(map(min,zip(*hull))),list(map(max,zip(*hull)))],
            'landmarks':landmarks,'building_grades':grade.building_grades,'court_dimensions_m':extents,
            'roads':sorted(ROADS)}
