"""Refine the old science hall junction and the planetarium court edge from site photos.

Run with Blender. Pass the current asset directory, a new output directory and
the campus web_app/scripts directory after --. Only the updated GLBs and
landmarks.json are written.
"""
from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil, cos, pi, radians, sin
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from shapely import Polygon, box as area_box

MODERN = Path('zones/zone_02_campus_modern.glb')
COLLIDER = Path('colliders/campus_collider.glb')
RAMP = '定向图 · 天象馆绕弯上行至校训牌'
NORTH_BLOCK = '看台北楼'
PATH_LABEL = '旧科学馆球场 · 沿场缓坡校道'
CROSS_LABEL = '旧科学馆球场 · 入场缓坡'
ROCK_NAME = '旧科学馆球场 · 纪中人题字石'
MOTTO_NAME = '旧科学馆校道 · 校训牌'
DIAL_NAME = '天象馆篮球场 · 石座日晷'
BLOCK_NAME = '田径场 · 北侧两层操房'
BOAT_NAME = '逸仙湖纪中号 · 船舷题字'

# Browser X, Y, Z. Endpoints meet the current campus asphalt.
SLOPE = [
    (-107.0, 5.097, -54.0), (-104.5, 4.40, -44.7),
    (-99.7, 3.58, -34.0), (-96.9, 2.66, -22.1),
    (-96.4, 1.75, -10.0), (-96.1, 1.00, 0.0),
    (-96.5, .34, 9.8), (-97.1, .06, 16.5),
    (-98.5, -.041, 27.0), (-100.9, -.058, 35.2),
    (-105.1, -.055, 41.1), (-107.2, -.060, 43.5),
]
COURT_LINK = [(-96.8, .202, 13.1), (-99.25, .105, 13.25), (-102.0, -.004, 13.35)]
ROCK = (-103.0, -.115, -10.6)
MOTTO = (-106.9, -.136, -40.2)
DIAL = (-74.7, -.073, 103.2)
MATERIALS = {
    'road': ('实拍校道 · 温灰沥青', (.205, .216, .209)),
    'grass': ('校园 · 草木', (.214, .275, .122)),
    'stone': ('实拍石构 · 浅灰花岗石', (.41, .44, .44)),
    'stone_l': ('实拍石构 · 基座浅灰', (.57, .60, .60)),
    'stone_d': ('实拍石构 · 石底深灰', (.19, .22, .22)),
    'stone_mid': ('实拍石构 · 石纹灰', (.34, .37, .38)),
    'stone_cool': ('实拍石构 · 石纹冷灰', (.29, .32, .33)),
    'gray_grout': ('实拍石构 · 地面灰铺装', (.29, .31, .31)),
    'red': ('刻字 · 胭脂红', (.36, .038, .025)),
    'ink': ('题字 · 墨黑', (.026, .019, .016)),
    'brick': ('操房 · 暖红砖', (.38, .095, .063)),
    'brick_joint': ('操房 · 浅砖缝', (.27, .107, .083)),
    'glass': ('操房 · 深青玻璃', (.068, .132, .157)),
    'glass_frame': ('操房 · 米灰窗框', (.51, .50, .46)),
    'metal': ('操房 · 银灰栏杆', (.32, .35, .35)),
    'roof': ('操房 · 深灰缓坡瓦', (.14, .169, .157)),
    'cream': ('操房 · 米灰柱梁', (.58, .58, .54)),
    'plaza_grout': ('庆龄广场旗台 · 暖灰砖缝', (.235, .177, .149)),
    'paver_a': ('庆龄广场旗台 · 红陶砖浅色', (.335, .144, .105)),
    'paver_b': ('庆龄广场旗台 · 红陶砖中色', (.294, .122, .090)),
    'paver_c': ('庆龄广场旗台 · 红陶砖深色', (.268, .105, .075)),
}

def material_palette():
    palette = {}
    for key, (name, color) in MATERIALS.items():
        material = bpy.data.materials.new(name)
        material.use_nodes = True
        shader = material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value = (*color, 1)
        shader.inputs['Roughness'].default_value = .83
        palette[key] = material
    return palette


def at_world(point):
    x, y, z = point
    return Vector((x, -z, y))


def lettering(scene, name, text, frame, xyz, size, material, spacing=1):
    font = bpy.data.fonts.load('/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc',
                               check_existing=True)
    curve = bpy.data.curves.new(name, 'FONT')
    curve.body, curve.font, curve.size = text, font, size
    curve.align_x, curve.align_y = 'CENTER', 'CENTER'
    curve.space_character = spacing
    curve.extrude = .005
    curve.materials.append(material)
    item = bpy.data.objects.new(name, curve)
    item['source_object'] = name
    scene.collection.objects.link(item)
    right, front = frame.right.to_3d(), frame.front.to_3d()
    rotation = Matrix((-right, Vector((0, 0, 1)), front)).transposed().to_4x4()
    item.matrix_world = Matrix.Translation(frame.point(*xyz)) @ rotation
    return item


def rock_lettering(scene, rock, name, text, frame, offset, size, material):
    # Project the glyphs down onto the actual facets so neither broad
    # characters nor raised stone corners cover the inscription.
    surface = BVHTree.FromPolygons([v.co for v in rock.data.vertices],
                                   [p.vertices[:] for p in rock.data.polygons])
    obj = lettering(scene,name,text,frame,offset,size,material)
    bpy.context.view_layer.update()
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    matrix = obj.matrix_world.copy()
    mesh = bpy.data.meshes.new_from_object(evaluated)
    outward = frame.front.to_3d()
    inward = -outward
    for vert in mesh.vertices:
        projected = matrix @ vert.co
        point,norm,_,_ = surface.ray_cast(projected+outward*1.8,inward,3.6)
        vert.co = point+outward*.025 if point is not None else projected
    bpy.data.objects.remove(obj,do_unlink=True)
    glyphs = bpy.data.objects.new(name,mesh)
    glyphs['source_object']=name
    scene.collection.objects.link(glyphs)


def smooth_line(points):
    points = [at_world(point) for point in points]
    # Interpolate elevations along the same smoothed centre line as its plan.
    for _ in range(2):
        parts = [p for a,b in zip(points,points[1:])
                 for p in (a.lerp(b,.23),a.lerp(b,.77))]
        points = [points[0], *parts, points[-1]]
    return [points[0], *[a.lerp(b,i/count) for a,b in zip(points,points[1:])
                         if (count:=ceil((b-a).length/.50))
                         for i in range(1,count+1)]]


def add_road(geometry, scene, palette, controls, name, half, bank):
    mesh = geometry.Mesh()
    points = smooth_line(controls)
    last = None
    for i, point in enumerate(points):
        axis = (points[min(i+1,len(points)-1)]-points[max(i-1,0)]).to_2d().normalized()
        normal = Vector((-axis.y, axis.x))
        z = point.z
        bank_surface = -.09 + min(max(z,0), .25)*.08
        grade_edge = z-.006
        row = [(*(point.to_2d()+normal*offset), level) for offset,level in
               ((-half-bank,bank_surface),(-half,grade_edge),(0,z),
                (half,grade_edge),(half+bank,bank_surface))]
        if last:
            for k,key in enumerate(('grass','road','road','grass')):
                # The row direction and tangent cross to the positive vertical axis.
                mesh.face([last[k],row[k],row[k+1],last[k+1]],key)
        last = row
    mesh.object(scene,name,palette)
    return [[round(p.x,4),round(p.z,4),round(-p.y,4)] for p in points]


def stone(geometry, scene, palette):
    mesh = geometry.Mesh()
    center = at_world(ROCK)
    frame = geometry.Frame(center.xy,(.95,.31))
    z = center.z
    # A raised, tapered planting island under the freestanding boulder.
    outline = [frame.point(x,y).xy for x,y in [(-3.45,-.92),(2.85,-.80),(3.20,-.37),
        (3.14,.64),(2.50,1.05),(-2.87,1.08),(-3.43,.57)]]
    mesh.prism(outline,z-.11,z+.47,'stone_d')
    rim = [(n-frame.center)*1.018+frame.center for n in outline]
    mesh.prism(rim,z+.458,z+.545,'stone')
    bed = [(n-frame.center)*.93+frame.center for n in outline]
    mesh.polygon(bed,z+.547,'grass')
    perimeter = [(-1.56,.48), (-1.88,.30),(-1.94,-.01),(-1.73,-.40),(-1.13,-.51),
                 (-.12,-.57),(.91,-.53),(1.60,-.41),(1.93,.00),(1.84,.41),(.92,.57),(-.33,.54)]
    levels = ((z+.58,.72,-.12),(z+.76,.89,-.05),(z+1.11,1,.03),
              (z+1.58,.97,.01),(z+1.91,.79,-.03),(z+2.02,.45,-.13))
    rings = [[frame.point(x*fac, y*fac+drift, h+.084*sin(i*4+.68*j))
              for i,(x,y) in enumerate(perimeter)]
             for j,(h,fac,drift) in enumerate(levels)]
    for index,(a,b) in enumerate(zip(rings, rings[1:])):
        for i in range(len(a)):
            j = (i+1)%len(a)
            material = ('stone_d' if index==0 else
                        ('stone','stone_mid','stone_cool')[((i*7 + index*3) % 17)//6])
            mesh.face((a[i],a[j],b[j]),material)
            mesh.face((a[i],b[j],b[i]),material)
    cap = frame.point(0,0,z+2.03)
    for i,p in enumerate(rings[-1]):
        mesh.face((p,rings[-1][(i+1)%len(perimeter)],cap),'stone_l')
    rock=mesh.object(scene,ROCK_NAME,palette)
    if palette:
        rock_lettering(scene,rock,ROCK_NAME+' · 刻字','纪中人',frame,(0,.57,z+1.29),.88,palette['red'])


def motto(geometry, scene, palette):
    mesh = geometry.Mesh()
    center = at_world(MOTTO)
    frame = geometry.Frame(center.xy,(.89,-.46))
    z = center.z
    mesh.prism(frame.rect(0,0,11.20,.84),z-.07,z+.21,'stone_d')
    mesh.prism(frame.rect(0,0,10.93,.66),z+.18,z+.27,'stone')
    for x in (-4.67,-2.22,0,2.37,4.77):
        mesh.prism(frame.rect(x,0,.54,.62),z+.23,z+.84,'stone')
        mesh.prism(frame.rect(x,0,.65,.69),z+.72,z+.82,'stone_l')
    for x,w in ((-2.83,4.27),(2.86,4.34),(0,1.18)):
        mesh.prism(frame.rect(x,.034,w,.23),z+.70,z+1.74,'stone_l')
    mesh.prism(frame.rect(0,.117,1.19,.09),z+.61,z+1.82,'stone')
    mesh.prism(frame.rect(0,.18,.94,.09),z+.73,z+1.68,'stone_l')
    if palette:
        # Two recessed white rings and a burgundy band abstract the school seal.
        geometry.tube(mesh,frame.point(0,.225,z+1.205),frame.point(0,.254,z+1.205),.356,'stone',36)
        geometry.tube(mesh,frame.point(0,.254,z+1.205),frame.point(0,.276,z+1.205),.318,'red',36)
        geometry.tube(mesh,frame.point(0,.276,z+1.205),frame.point(0,.292,z+1.205),.233,'stone_l',32)
        lettering(scene,MOTTO_NAME+' · 左幅','祖國高於一切',frame,(2.86,.158,z+1.23),.55,palette['ink'])
        lettering(scene,MOTTO_NAME+' · 右幅','才華貢獻人類',frame,(-2.83,.158,z+1.23),.55,palette['ink'])
    mesh.object(scene,MOTTO_NAME,palette)


def dial(geometry, scene, palette):
    mesh = geometry.Mesh()
    center = at_world(DIAL)
    z = center.z + .12
    frame = geometry.Frame(center.xy,(1,-.12))
    circle = lambda radius,count,shift=0: [frame.point(radius*cos(shift+i*2*pi/count),
                         radius*sin(shift+i*2*pi/count)).xy for i in range(count)]
    mesh.prism(circle(4.22,48),z-.21,z,'gray_grout')
    ring = circle(2.74,8,pi/8)
    mesh.prism(ring,z-.015,z+.79,'stone')
    mesh.prism(circle(2.78,8,pi/8),z+.744,z+.835,'stone_l')
    entrance_normals = [
        (ring[i]+ring[(i+1)%8]-2*center.xy).normalized() for i in range(8)
    ]
    for i,normal in enumerate(entrance_normals):
        edge_a,edge_b = ring[i],ring[(i+1)%8]
        if i%2==0:
            step_frame = geometry.Frame(center.xy, normal)
            for stair in range(5):
                near = 3.65-stair*.225
                far = 3.65-(stair+1)*.225
                mesh.prism(step_frame.rect(0,(near+far)/2,1.10,near-far+.018),
                           z-.015,z+.167*(stair+1),'stone_l')
            for side in (-1,1):
                for t in range(5):
                    lower = 3.62-.225*t
                    c = step_frame.point(side*.69,lower,z+.20+(.167*t))
                    d = step_frame.point(side*.69,lower-.225,z+.20+(.167*(t+1)))
                    geometry.beam(mesh,c,d,.18,.16,'stone')
                for r,h in ((3.62,.03),(2.58,.82)):
                    mesh.prism(step_frame.rect(side*.69,r,.235,.235),z+h,z+h+.60,'stone_l')
        else:
            a,b=Vector((*edge_a,z+1.36)),Vector((*edge_b,z+1.36))
            geometry.beam(mesh,a,b,.20,.48,'stone')
            geometry.beam(mesh,a+Vector((0,0,.036)),b+Vector((0,0,.036)),.25,.055,'stone_l')
            # Recessed panel finish on each side of the parapet.
            edge_frame = geometry.Frame((edge_a+edge_b)/2,normal)
            for side in (-1,1):
                mesh.prism(edge_frame.rect(0,side*.105,1.27,.016),z+.99,z+1.23,'stone_mid')
        post = geometry.Frame(edge_a,normal)
        mesh.prism(post.rect(0,0,.27,.27),z+.81,z+1.60,'stone_l')
        geometry.tube(mesh,post.point(0,0,z+1.60),post.point(0,0,z+1.69),.116,'stone_l',8)
        geometry.tube(mesh,post.point(0,0,z+1.685),post.point(0,0,z+1.75),.067,'stone',8)
    for width,low,high in ((1.64,.79,1.02),(1.34,1.02,1.22),
                           (.99,1.22,1.54),(.68,1.54,2.08)):
        mesh.prism(frame.rect(0,0,width,width),z+low,z+high,'stone_l')
    normal = Vector((.59,-.13,.797)).normalized()
    c = frame.point(0,0,z+2.61)
    geometry.tube(mesh,c-.09*normal,c+.09*normal,.55,'stone_l',48)
    if palette:
        bit = normal.cross(Vector((0,0,1))).normalized()
        tangent = normal.cross(bit)
        for index in range(24):
            angle=index*pi/12
            direction=bit*cos(angle)+tangent*sin(angle)
            geometry.tube(mesh,c+.093*normal+direction*.46,c+.093*normal+direction*.51,.008,'stone_mid',5)
        mesh.face((c+normal*.098,c+normal*.34,c+tangent*.32+normal*.098),'stone_mid')
    mesh.object(scene,DIAL_NAME,palette)


def operation_room(geometry, scene, palette):
    mesh = geometry.Mesh()
    # Reuse the old north stand footprint, with the existing running track to its east.
    frame = geometry.Frame((-110.58,-115), (1,0))
    ground = -.055
    w = 23.75
    floor = 3.20
    roof_z = 6.67
    def slab(x,y,width,depth,a,b,style):
        mesh.prism(frame.rect(x,y,width,depth),a,b,style)
    slab(0,-1.67,w,9.43,ground-.18,floor+.17,'brick')
    slab(0,-1.67,w,9.48,floor+.15,roof_z,'brick')
    slab(-6.65,4.22,9.0,3.4,floor-.23,floor,'cream')
    slab(-6.65,4.26,9.13,3.45,roof_z-.25,roof_z,'cream')
    for x in (-11,-8.04,-5.26,-2.43):
        slab(x,5.66,.49,.49,ground,floor,'cream')
        slab(x,5.66,.49,.49,floor,roof_z-.1,'cream')
    # One straight flight lands at the second floor balcony and avoids the infield.
    for i in range(18):
        x = -1.48-i*.269
        heap = ground+(i+1)*(floor-ground)/18
        slab(x,4.52,.282,1.45,ground-.07,heap,'cream')
    for y in (3.81,5.24):
        for i in range(5):
            x=-1.30-i*1.20
            lower=ground+min(i*4.4,18)*(floor-ground)/18
            geometry.tube(mesh,frame.point(x,y,lower),frame.point(x,y,lower+.88),.031,'metal')
        geometry.tube(mesh,frame.point(-1.23,y,ground+.88),frame.point(-6.29,y,floor+.88),.036,'metal')
    for a,b in ((-11.1,-8.05),(-8.05,-5.25),(-5.25,-2.47)):
        for x in (a,(a+b)/2,b):
            geometry.tube(mesh,frame.point(x,5.81,floor),frame.point(x,5.81,floor+1.01),.035,'metal')
        for h in (.39,.66,.99):
            geometry.tube(mesh,frame.point(a,5.81,floor+h),frame.point(b,5.81,floor+h),.030,'metal')
    for wall_y in (3.046,-6.405):
        for i,x in enumerate((-9.5,-6.2,-2.8,.75,4.5,8.7)):
            for y,h in ((1.62,1.25),(4.86,1.02)):
                ww=2.18 if x<0 else 2.46
                slab(x,wall_y,ww,.071,y-h/2,y+h/2,'glass_frame')
                for j in (-1,0,1):
                    xx=x+j*ww/3
                    slab(xx,wall_y+(1 if wall_y>0 else -1)*.05,ww/3-.097,.018,
                         y-h/2+.068,y+h/2-.074,'glass')
            for k in range(3):
                zz=5.48+k*.15
                slab(x,wall_y+(1 if wall_y>0 else -1)*.069,2.48,.12,zz,zz+.045,'cream')
    # Thin dark roof with photographed shallow pitch and light fascia.
    points=[frame.point(-12.11,-6.80,roof_z+.125),frame.point(12.11,-6.80,roof_z+.125),
            frame.point(12.11,-1.55,roof_z+.55),frame.point(-12.11,-1.55,roof_z+.55)]
    mesh.face(points,'roof')
    mesh.face([points[3],points[2],frame.point(12.11,3.4,roof_z+.12),frame.point(-12.11,3.4,roof_z+.12)],'roof')
    slab(0,3.24,24.25,.32,roof_z-.10,roof_z+.15,'cream')
    slab(0,-6.63,24.25,.33,roof_z-.1,roof_z+.15,'cream')
    slab(-6.48,4.30,9.36,3.54,roof_z-.02,roof_z+.13,'roof')
    mesh.object(scene,BLOCK_NAME,palette)


def preserve_old_ramp(clip, geometry, scene, old, palette):
    mesh = geometry.Mesh()
    old.data.calc_loop_triangles()
    # The published central segment contains two disconnected, steep shoulder
    # strips. Keep the parts that still support the upper and roundabout roads.
    remove = area_box(-132,-44.5,-54,53.0)
    remaining = area_box(-190,-100,-20,145).difference(remove)
    for triangle in old.data.loop_triangles:
        points = [old.data.vertices[i].co.copy() for i in triangle.vertices]
        material = old.data.materials[old.data.polygons[triangle.polygon_index].material_index] if palette else None
        key = 'road' if material and '沥青' in material.name else 'grass'
        for face in clip.clip_triangle(points,remaining):
            mesh.face(face,key)
    mesh.object(scene,old.get('source_object',old.name)+' · 保留两端',palette)
    bpy.data.objects.remove(old,do_unlink=True)


def flag_apron(geometry, scene, palette):
    mesh=geometry.Mesh()
    left,right,south,north=-174.1,-150.0,60.05,81.43
    slab=5.165
    mesh.polygon([Vector(p) for p in ((left,south),(right,south),(right,north),(left,north))],
                 slab,'plaza_grout')
    unit=.26
    for i in range(-1,ceil((right-left)/unit)):
        for j in range(-1,ceil((north-south)/unit)):
            motif=(i+j)%4
            if motif not in (0,2):
                continue
            x0=max(left,left+i*unit+.008)
            y0=max(south,south+j*unit+.008)
            x1=min(right,left+(i+(2 if motif==0 else 1))*unit-.008)
            y1=min(north,south+(j+(2 if motif==2 else 1))*unit-.008)
            if x1-x0>.025 and y1-y0>.025:
                style=('paver_a','paver_b','paver_c')[(i*17+j*31+(i*j)%7)%3]
                mesh.polygon([Vector(p) for p in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))],
                             slab+.005,style)
    mesh.object(scene,'庆龄广场 · 旗台上层红砖铺装',palette)


def add_boat_name(geometry, scene, palette):
    # Follow the existing boat's 48-degree hull axis. Letters are individual
    # meshes so the wooden curvature remains visible rather than being flattened.
    angle=radians(48)
    stern=Vector((-213,102))
    side=Vector((-cos(angle),sin(angle)))
    axis=Vector((-sin(angle),-cos(angle)))
    memoir=import_module('add-memoir-details')
    for direction in (-1,1):
        for i,character in enumerate('紀中號'):
            station = 3.9 - direction * (.42-.42*i)
            station_center=stern+axis*(2.4*station)
            beam,top,keel=memoir.boat_at(station)
            height=memoir.boat_point(0,keel+.57*(top-keel),station)[1]
            face=2.4*(beam*(.58+.42*.57)+.057)+.065
            marks_frame=geometry.Frame(station_center,direction*side)
            lettering(scene,BOAT_NAME+(' · 北舷' if direction>0 else ' · 南舷')+character,
                      character,marks_frame,(0,face,height),.94,palette['ink'])


def landmarks(data):
    names={entry['id']:entry for entry in data['landmarks']}
    additions = [
        ('old_science_court_rock','纪中人题字石',ROCK,(-94.5,3.68,-16.5),(-108.,1.75,-10.8),None,
         '牌坊往旧科学馆、校友楼的路旁，左侧缓坡通向旧科学馆篮球场及天象馆。'),
        ('campus_motto_plaque','校训牌',MOTTO,(-98.0,3.8,-32.2),(-106.9,1.07,-40.2),None,
         '旧科学馆邻近教学楼一侧，祖國高於一切、才華貢獻人類。'),
        ('planetarium_sundial','天象馆篮球场旁日冕（日晷）',DIAL,(-63.8,1.83,102.1),(-83.,2.2,107.1),None,
         '浅灰石栏与分向台阶围合圆盘日晷，后方可望见田径场北侧的两层操房。'),
        ('north_track_training_house','田径场北侧两层操房',(-110.58,.01,115.0),
         (-93.6,4.5,107.4),(-110.6,3.7,115.0),None,
         '沿既有看台北楼地脚重建的两层配套操房，骑楼外廊与球场一侧的露天石梯。'),
        ('old_science_flag_plaza_view','旧科学馆三楼望庆龄广场',(-170.2,8.69,-58.2),
         (-170.2,10.31,-58.47),(-177.6,4.9,-80.7),None,
         '从旧科学馆三楼外廊望升旗台和 L 形教学楼，左侧可见低一层的庆龄广场。'),
    ]
    for id_,name,pos,camera,target,walk,description in additions:
        entry={'id':id_,'name':name,'category':'other','zone':'zone_02_campus_modern',
               'zone_asset':'assets/zones/zone_02_campus_modern.glb','description':description}
        for key,value in [('position',pos),('camera_pos',camera),('camera_target',target),('walk_pos',walk)]:
            if value is not None:
                entry[key]=list(value)
                entry['blender_'+key]=list(at_world(value))
        if id_ in names:
            names[id_].update(entry)
        else:
            data['landmarks'].append(entry)
    boat=names['jizhong_boat']
    for key,value in [('camera_pos',(-220.1,2.25,-82.8)),('camera_target',(-207.7,4.6,-108.8))]:
        boat[key]=list(value)
        boat['blender_'+key]=list(at_world(value))
    boat['description']='庆龄广场侧逸仙湖窄湾的纪中号木船。站在岸边看向船侧，后方左侧为图书馆、右侧为 L 形教学楼。'


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--scripts',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--monuments-only',action='store_true',
                        help='Do not replace the road or the north training house.')
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    if args.source.resolve() == args.output.resolve():
        raise ValueError('Use a new output directory.')
    args.output.mkdir(exist_ok=False,parents=True)
    sys.path.insert(0,str(args.scripts))
    helpers=import_module('rotate-heritage-halls')
    layout=import_module('relocate-qingling-square')
    geometry=import_module('v50-garden')
    graft=import_module('connect-heritage-gate').graft
    clip=import_module('clip-campus-boundary')
    codec=import_module('compact-campus-glb')
    data=json.loads((args.source/'landmarks.json').read_text())
    with TemporaryDirectory(dir=args.output) as tmp:
        tmp=Path(tmp)
        for path,physical in ((MODERN,False),(COLLIDER,True)):
            original,raw=helpers.read_glb((args.source/path).read_bytes())
            target_name=RAMP+('碰撞' if physical else '')
            affected={i for i in layout.nodes_in_scene(original)
                      if layout.source(original,i)==target_name}
            removal={i for i in layout.nodes_in_scene(original)
                      if layout.source(original,i)==NORTH_BLOCK
                      or layout.source(original,i).startswith(NORTH_BLOCK+' · ')}
            if args.monuments_only:
                scene=bpy.data.scenes.new('Photo monuments')
                bpy.context.window.scene=scene
            else:
                if len(affected)!=1 or not removal:
                    raise ValueError(f'{path} lacks the pinned north training room or ramp.')
                scene,(old,)=layout.embedded_meshes(helpers,original,raw,affected,tmp/'old.glb')
            palette=None if physical else material_palette()
            if not args.monuments_only:
                preserve_old_ramp(clip,geometry,scene,old,palette)
                layout.deactivate(original,affected|removal)
                road=add_road(geometry,scene,palette,SLOPE,PATH_LABEL,2.60,3.4)
                court=add_road(geometry,scene,palette,COURT_LINK,CROSS_LABEL,1.38,.60)
                operation_room(geometry,scene,palette)
                data['local_revision']['central_photo_roads_v22']={
                    'east_court_walk_xyz':road,'court_entrance_xyz':court}
            stone(geometry,scene,palette)
            motto(geometry,scene,palette)
            dial(geometry,scene,palette)
            if not physical:
                add_boat_name(geometry,scene,palette)
                flag_apron(geometry,scene,palette)
            addition=layout.export_scene(scene,tmp/'photo.glb',physical=physical)
            if not physical:
                supplement,_=helpers.read_glb(addition)
                known={entry['name'] for entry in original['materials']}
                original['materials'].extend(m for m in supplement['materials'] if m['name'] not in known)
            joined=tmp/'joined.glb'
            joined.write_bytes(graft(helpers,helpers.write_glb(original,raw),addition))
            out=args.output/path
            out.parent.mkdir(exist_ok=True)
            out.write_bytes(codec.write_glb(*codec.compact(*codec.read_glb(joined))))
    landmarks(data)
    if args.monuments_only:
        data['landmarks']=[entry for entry in data['landmarks'] if entry['id']!='north_track_training_house']
    (args.output/'landmarks.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__':
    main()
