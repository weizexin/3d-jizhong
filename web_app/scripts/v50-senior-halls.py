"""Build the senior teaching halls from the confirmed v31 footprints."""

import json
from math import ceil
from pathlib import Path

import bpy
from mathutils import Vector


SCIENCE_ID = 630760451
ARTS_IDS = (-905, -906, -907, -908)
SCIENCE_GRADE = 1.62
ARTS_GRADE = .22
STOREY = 3.55
ARTS_CORRIDOR = 2.12
PALETTE = {
    'brick': ('红砖', '#a46756', .84),
    'shade': ('走廊背砖', '#72564b', .86),
    'cream': ('浅色层带', '#ddd0b9', .78),
    'stone': ('灰石墙脚', '#928d80', .86),
    'glass': ('蓝灰格窗', '#405e6b', .36),
    'metal': ('深灰栏杆与窗框', '#454d47', .64),
    'roof': ('青绿屋瓦', '#32614e', .59),
    'tile': ('青绿瓦陇', '#43715a', .56),
    'arts_brick': ('文科楼红砖栏板与通高柱', '#ac5950', .83),
    'arts_mosaic': ('文科楼廊内暗红小方砖', '#865f60', .86),
    'arts_roof': ('文科楼灰色平屋面', '#92918a', .91),
    'arts_concrete': ('文科楼浅灰混凝土层带', '#c2c4bd', .84),
    'arts_aluminum': ('文科楼银色扶手', '#b3b9b7', .35),
    'arts_frame': ('文科楼灰白金属窗框', '#bfc2bd', .49),
    'arts_glass': ('文科楼教室窗玻璃', '#536972', .29),
    'arts_door': ('文科楼深色教室门', '#473a3b', .58),
}


def make_materials(linear, *, textured=True):
    result = {}
    for key, (name, color, roughness) in PALETTE.items():
        material = bpy.data.materials.new(f'高三教学区 · {name}')
        rgba = (*(linear(int(color[i:i+2], 16)/255) for i in (1,3,5)), 1)
        material.diffuse_color = rgba
        material.use_nodes = True
        shader = material.node_tree.nodes['Principled BSDF']
        shader.inputs['Base Color'].default_value = rgba
        shader.inputs['Roughness'].default_value = roughness
        if key == 'arts_aluminum':
            shader.inputs['Metallic'].default_value = .5
        result[key] = material
    if textured:
        apply_arts_texture(result['arts_brick'], mosaic=False)
        apply_arts_texture(result['arts_mosaic'], mosaic=True)
    return result


def apply_arts_texture(material, *, mosaic):
    columns, rows, cell_w, cell_h = (8,8,8,8) if mosaic else (4,4,32,16)
    size_x,size_y = columns*cell_w,rows*cell_h
    base = (.525,.365,.370) if mosaic else (.665,.335,.296)
    grout = (.369,.286,.278) if mosaic else (.398,.264,.246)
    pixels = []
    for y in range(size_y):
        row, fy = divmod(y,cell_h)
        for x in range(size_x):
            col, fx = divmod((x+(row%2)*cell_w//2) % size_x if not mosaic else x,cell_w)
            joint = fx == 0 or fy == 0
            color = grout if joint else base
            tint = 0 if joint else (((col*13+row*19) % 9)-4)*.009
            pixels.extend((*(component+tint for component in color),1))
    image = bpy.data.images.new(f'{material.name}贴图',width=size_x,height=size_y)
    image.pixels.foreach_set(pixels)
    image.pack()
    nodes = material.node_tree.nodes
    texture = nodes.new('ShaderNodeTexImage')
    texture.image = image
    material.node_tree.links.new(texture.outputs['Color'],nodes['Principled BSDF'].inputs['Base Color'])


def arts_texture_coordinates(obj, palette):
    scales = {palette['arts_brick']:(1.04,.30),palette['arts_mosaic']:(.25,.25)}
    data = obj.data
    coords = data.uv_layers.new(name='文科楼砖缝纹理')
    for face in data.polygons:
        scale = scales.get(data.materials[face.material_index])
        if scale is None:
            continue
        if abs(face.normal.z)<.75:
            axis = Vector((-face.normal.y,face.normal.x,0)).normalized()
            up = Vector((0,0,1))
        else:
            axis,up = Vector((1,0,0)),Vector((0,1,0))
        for i in face.loop_indices:
            point = data.vertices[data.loops[i].vertex_index].co
            coords.data[i].uv = (point.dot(axis)/scale[0],point.dot(up)/scale[1])


def at(point, height):
    return Vector((point.x, point.y, height))


def normal(a,b):
    axis = (b-a).normalized()
    return Vector((axis.y, -axis.x))


def offset_ring(ring, offset):
    result = []
    for i, point in enumerate(ring):
        before = normal(ring[i-1], point)
        after = normal(point, ring[(i+1)%len(ring)])
        result.append(point+(before+after)*offset/(1+before.dot(after)))
    return result


def perimeter_roof(geometry, mesh, ring, eaves):
    outer = offset_ring(ring, .42)
    inner = offset_ring(ring, -1.22)
    for i, (a,b) in enumerate(geometry.edges(outer)):
        c,d = inner[i],inner[(i+1)%len(inner)]
        mesh.face((at(a,eaves),at(b,eaves),at(d,eaves+.80),at(c,eaves+.80)), 'roof')
        count = max(1, ceil((b-a).length/.38))
        for index in range(1,count):
            t = index/count
            geometry.beam(mesh, at(a.lerp(b,t),eaves+.028), at(c.lerp(d,t),eaves+.828), .04, .035, 'tile')
    return inner


def wall(geometry, mesh, a,b,grade,levels, *, corridor=False, portal=False):
    length = (b-a).length
    axis = (b-a).normalized()
    out = normal(a,b)
    count = max(1, round(length/3.20))

    def strip(lo,hi,depth,top,width,height,surface):
        if hi-lo > .002:
            geometry.beam(mesh, at(a+axis*lo+out*depth,top), at(a+axis*hi+out*depth,top), width,height,surface)

    for level in range(levels):
        floor = grade+level*STOREY
        spans = ((0,length),)
        if portal and level == 0:
            spans = ((0,length/2-1.60),(length/2+1.60,length))
        open_corridor = corridor and level > 0
        strip(0,length,0,floor+STOREY+.02,.44,.26,'cream')
        for lo,hi in spans:
            strip(lo,hi,-1.29 if open_corridor else 0,floor+STOREY,.30,STOREY,'shade' if open_corridor else 'brick')
            strip(lo,hi,.01,floor+.21,.40,.37,'stone' if level == 0 else 'cream')
            if open_corridor:
                strip(lo,hi,0,floor+.92,.23,.73,'cream')
                strip(lo,hi,.07,floor+1.08,.06,.048,'metal')
        for index in range(count):
            center = length*(index+.5)/count
            if open_corridor:
                post = length*index/count
                strip(max(0,post-.24),post+.24,.01,floor+STOREY,.38,STOREY,'brick')
                continue
            lo,hi = center-.98,center+.98
            if not any(lo > start and hi < end for start,end in spans):
                continue
            strip(lo,hi,.17,floor+2.59,.05,1.56,'metal')
            strip(lo+.06,hi-.06,.206,floor+2.53,.03,1.44,'glass')
            strip(center-.027,center+.027,.239,floor+2.53,.03,1.44,'metal')
            strip(lo,hi,.239,floor+1.99,.03,.047,'metal')


def science_hall(geometry, mesh, collision, ring):
    grade = SCIENCE_GRADE
    top = grade+4*STOREY
    for a,b in geometry.edges(ring):
        recessed = -277 < (a.x+b.x)/2 < -244 and 288.25 < (a.y+b.y)/2 < 310.40
        wall(geometry,mesh,a,b,grade,4,corridor=recessed)
        mesh.face((at(a,grade-.50),at(b,grade-.50),at(b,grade+.10),at(a,grade+.10)), 'stone')
    collision.prism(ring,grade-.44,top,'brick')
    mesh.polygon(perimeter_roof(geometry,mesh,ring,top+.13),top+.93,'roof')


def arts_corridor(geometry, mesh, collision, a, b, *, portal=False, stair_opening=None):
    length = (b-a).length
    axis, out = (b-a).normalized(), normal(a,b)

    def point(u,depth,z):
        return at(a+axis*u+out*depth,z)

    def strip(lo,hi,depth,bottom,top,width,material, *, solid=False):
        if hi-lo <= .002:
            return
        start,end = point(lo,depth,top),point(hi,depth,top)
        geometry.beam(mesh,start,end,width,top-bottom,material)
        if solid:
            geometry.beam(collision,start,end,width,top-bottom,material)

    def grille(center,floor):
        lo,hi = center-1.01,center+1.01
        glass_bottom,glass_top = floor+.91,floor+2.51
        strip(lo,hi,-ARTS_CORRIDOR+.07,glass_bottom,glass_top,.05,'arts_frame')
        strip(lo+.064,hi-.064,-ARTS_CORRIDOR+.108,glass_bottom+.064,glass_top-.064,.047,'arts_glass')
        for i in range(1,4):
            x = lo+(hi-lo)*i/4
            strip(x-.017,x+.017,-ARTS_CORRIDOR+.145,glass_bottom,glass_top,.032,'arts_frame')
        for i in range(4):
            x = lo+(hi-lo)*(i+.5)/4
            z = floor+1.62
            outline = ((x-.112,z),(x,z+.15),(x+.112,z),(x,z-.15))
            depth = -ARTS_CORRIDOR+.174
            for j,(p,h) in enumerate(outline):
                q,k = outline[(j+1)%4]
                geometry.tube(mesh,point(p,depth,h),point(q,depth,k),.008,'arts_aluminum',4)
            geometry.tube(mesh,point(x,depth,glass_bottom+.04),point(x,depth,z-.15),.008,'arts_aluminum',4)
            geometry.tube(mesh,point(x,depth,z+.15),point(x,depth,glass_top-.04),.008,'arts_aluminum',4)
            arch = ((x-.23,z+.43),(x-.135,z+.44),(x-.075,z+.55),(x,z+.575),
                    (x+.075,z+.55),(x+.135,z+.44),(x+.23,z+.43))
            for (p,h),(q,k) in zip(arch,arch[1:]):
                geometry.tube(mesh,point(p,depth,h),point(q,depth,k),.007,'arts_aluminum',4)

    def door(center,floor):
        lo,hi = center-.53,center+.53
        strip(lo,hi,-ARTS_CORRIDOR+.082,floor+.015,floor+2.61,.055,'arts_door')
        strip(lo+.066,hi-.066,-ARTS_CORRIDOR+.12,floor+.035,floor+2.05,.034,'arts_door')
        strip(lo+.066,hi-.066,-ARTS_CORRIDOR+.124,floor+2.12,floor+2.544,.034,'arts_glass')
        strip(lo+.07,hi-.07,-ARTS_CORRIDOR+.15,floor+2.065,floor+2.115,.033,'arts_frame')
        strip(hi-.19,hi-.12,-ARTS_CORRIDOR+.145,floor+.99,floor+1.03,.032,'arts_aluminum')

    grade = ARTS_GRADE
    opening = (length/2-1.60,length/2+1.60)
    count = max(1,round(length/5.85))
    for level in range(3):
        floor = grade+level*STOREY
        spans = ((0,opening[0]),(opening[1],length)) if portal and level == 0 else ((0,length),)
        wall_spans = spans
        if stair_opening is not None:
            stair_start, stair_end = stair_opening
            wall_spans = [(max(lo, start), min(hi, end))
                          for lo, hi in spans for start, end in ((0, stair_start), (stair_end, length))]
            strip(stair_start,stair_end,-ARTS_CORRIDOR-.075,floor+2.35,floor+STOREY-.26,.18,'arts_mosaic',solid=True)
        strip(0,length,-ARTS_CORRIDOR/2,floor-.31,floor,ARTS_CORRIDOR,'arts_concrete',solid=True)
        strip(0,length,-.01,floor-.32,floor+.045,.345,'arts_concrete')
        for lo,hi in wall_spans:
            strip(lo,hi,-ARTS_CORRIDOR-.075,floor,floor+STOREY-.26,.18,'arts_mosaic',solid=True)
        for lo,hi in spans:
            if level == 0:
                continue
            strip(lo,hi,-.04,floor+.025,floor+.78,.265,'arts_brick')
            strip(lo,hi,-.04,floor+.78,floor+.91,.33,'arts_concrete')
            geometry.tube(mesh,point(lo,-.042,floor+1.073),point(hi,-.042,floor+1.073),
                          .022,'arts_aluminum',8)
            geometry.beam(collision,point(lo,-.042,floor+1.075),point(hi,-.042,floor+1.075),
                          .245,1.075,'arts_brick')
            posts = max(1,round((hi-lo)/1.45))
            for i in range(posts+1):
                u = lo+(hi-lo)*i/posts
                geometry.tube(mesh,point(u,-.04,floor+.898),point(u,-.04,floor+1.071),
                              .012,'arts_aluminum',6)
        for i in range(count):
            center = length*(i+.5)/count
            if any(center-1.04 > lo and center+1.04 < hi for lo,hi in wall_spans):
                grille(center,floor)
            entrance = center-.305*length/count
            if any(entrance-.56 > lo and entrance+.56 < hi for lo,hi in wall_spans):
                door(entrance,floor)

    top = grade+3*STOREY
    strip(0,length,-ARTS_CORRIDOR/2,top-.32,top+.08,ARTS_CORRIDOR,'arts_concrete')
    strip(0,length,-.045,top+.065,top+.93,.27,'arts_brick')
    strip(0,length,-.045,top+.93,top+1.035,.36,'arts_concrete')
    for i in range(1,count):
        center = length*i/count
        if portal and opening[0]-.42 < center < opening[1]+.42:
            continue
        strip(center-.25,center+.25,-.022,grade-.08,top+.93,.49,'arts_brick',solid=True)

    if portal:
        for edge in opening:
            center = edge+(.29 if edge>length/2 else -.29)
            strip(center-.29,center+.29,-.015,grade-.08,top+.93,.57,'arts_brick',solid=True)
        side = opening[1]+1.62
        strip(side-.38,side+.38,-.04,grade-.08,top+2.06,.52,'arts_brick',solid=True)
        strip(side+1.71,side+2.03,-.04,top+.75,top+2.06,.49,'arts_brick')
        strip(side-.12,side+2.03,-.02,top+1.87,top+2.06,.48,'arts_concrete')
        strip(side+.39,side+1.78,-.085,top+1.11,top+1.80,.30,'arts_concrete')


def arts_layout(geometry, parts):
    center = sum((p for ring in parts for p in ring), Vector((0,0)))/16
    short_edge = min((b-a for a,b in geometry.edges(parts[0])),key=lambda edge: edge.length)
    frame = geometry.Frame(center, short_edge if short_edge.y > 0 else -short_edge)
    offsets = [p-center for ring in parts for p in ring]
    width = max(abs(p.dot(frame.right)) for p in offsets)
    depth = max(abs(p.dot(frame.front)) for p in offsets)
    wing = short_edge.length
    return frame, width, depth, wing


def arts_hall(geometry, mesh, collision, parts):
    from senior_science_stairs import build_stair

    grade = ARTS_GRADE
    top = grade+3*STOREY
    frame, width, depth, wing = arts_layout(geometry, parts)
    court_x, court_y = width-wing, depth-wing
    center = frame.center
    stair_x0, stair_x1 = 2.02, 5.92
    stair_depth = court_y+ARTS_CORRIDOR
    stair_end = depth-.51
    outer = frame.rect(0,0,2*width,2*depth)
    inside = frame.rect(0,0,2*court_x,2*court_y)[::-1]
    def north_wall(a,b):
        return abs((b-a).dot(frame.front)) < .01 and ((a+b)/2-center).dot(frame.front) > 0

    for a,b in geometry.edges(outer):
        portal = north_wall(a,b)
        wall(geometry,mesh,a,b,grade,3,portal=portal)
        # Keep the outside corners closed where the collision blocks pull back from the courtyard walk.
        pairs = ((a,a.lerp(b,.5)-1.60*(b-a).normalized()),
                 (a.lerp(b,.5)+1.60*(b-a).normalized(),b)) if portal else ((a,b),)
        for p,q in pairs:
            geometry.beam(collision,at(p,top),at(q,top),.27,top-grade+.40,'brick')
    perimeter_roof(geometry,mesh,outer,top+.13)
    for a,b in geometry.edges(inside):
        portal = north_wall(a,b)
        stair = (court_x+stair_x0+.17, court_x+stair_x1-.17) if portal else None
        arts_corridor(geometry,mesh,collision,a,b,portal=portal,stair_opening=stair)

    # The rectangular side slabs terminate at the inner corners. Fill the corner
    # bays with matching slabs so the walking surface is a continuous ring.
    for sx in (-1,1):
        for sy in (-1,1):
            corner = frame.rect(sx*(court_x+ARTS_CORRIDOR/2),sy*(court_y+ARTS_CORRIDOR/2),
                                ARTS_CORRIDOR+.025,ARTS_CORRIDOR+.025)
            for level in range(4):
                floor = grade+level*STOREY
                mesh.prism(corner,floor-.31,floor,'arts_concrete')
                if level < 3:
                    collision.prism(corner,floor-.31,floor,'arts_concrete')

    def block(x,y,w,d,dx=0,dy=0):
        collision.prism(frame.rect(x+dx/2,y+dy/2,w-abs(dx),d-abs(dy)),grade-.40,top,'brick')
        mesh.polygon(frame.rect(x,y,w,d),top+.855,'arts_roof')

    block(0,-depth+wing/2,2*width,wing,dy=-ARTS_CORRIDOR)
    for side in (-1,1):
        block(side*(width-wing/2),0,wing,2*(depth-wing),dx=side*ARTS_CORRIDOR)
    for lo,hi in ((-width,-1.60),(1.60,stair_x0),(stair_x1,width)):
        block((lo+hi)/2,depth-wing/2,hi-lo,wing,dy=ARTS_CORRIDOR)
    mesh.polygon(frame.rect((stair_x0+stair_x1)/2,depth-wing/2,stair_x1-stair_x0,wing),top+.855,'arts_roof')
    stair_extent = frame.rect((stair_x0+stair_x1)/2,(stair_end+depth)/2,
                              stair_x1-stair_x0,depth-stair_end)
    for part in (mesh,collision):
        part.prism(stair_extent,grade-.4,top,'arts_mosaic')

    for part in (mesh,collision):
        part.prism(frame.rect((stair_x0+stair_x1)/2,(stair_depth+stair_end)/2,
                              stair_x1-stair_x0,stair_end-stair_depth),grade-.24,grade,'arts_concrete')
    # Reuse the two-flight stair profile and its matching collision ramps.
    # Use the arts corridor's original finish palette on the shared stair kit.
    from types import SimpleNamespace
    finishes = {'stone':'arts_concrete', 'metal':'arts_aluminum'}
    def stair_mesh(part):
        return SimpleNamespace(prism=lambda points,low,high,material: part.prism(points,low,high,finishes[material]))
    flights = build_stair(geometry,stair_mesh(mesh),stair_mesh(collision),frame,
                          (stair_x0,stair_x1,stair_depth-.018,stair_end),
                          grade,STOREY,3,door_on_north=False)
    bridge_depth = wing-ARTS_CORRIDOR
    collision.prism(frame.rect(0,depth-bridge_depth/2,3.20,bridge_depth),grade+2.84,top,'brick')
    mesh.polygon(frame.rect(0,depth-wing/2,3.20,wing),top+.855,'roof')
    return flights


def build_senior_halls(visible_scene, collision_scene, map_path, transform, geometry):
    wanted = {SCIENCE_ID,*ARTS_IDS}
    rings = {}
    for key, _, points in json.loads(Path(map_path).read_text(encoding='utf-8-sig')):
        if key in wanted:
            if points[0] != points[-1]:
                raise ValueError(f'Open teaching hall footprint {key}')
            ring = [(transform @ Vector((x,y,0))).to_2d() for x,y in points[:-1]]
            rings[key] = ring if geometry.signed_area(ring) > 0 else ring[::-1]
    if rings.keys() != wanted:
        raise ValueError('The map is missing a senior hall footprint')
    palette = make_materials(geometry.linear)
    for name, draw, footprint in (('12 高三理科楼',science_hall,rings[SCIENCE_ID]),
                                  ('16 高三文科楼',arts_hall,[rings[i] for i in ARTS_IDS])):
        mesh, collision = geometry.Mesh(),geometry.Mesh()
        draw(geometry,mesh,collision,footprint)
        for scene, label, data, materials in ((visible_scene,'建筑',mesh,palette),
                                               (collision_scene,'建筑碰撞',collision,None)):
            obj = data.object(scene, f'{name} · {label}', materials)
            obj['source_collection'] = '13  北区 · 教学与生活区'
            obj['layout_source'] = '第31版确认定位图与 v50 确认定位场景'
            if name.startswith('16 ') and materials:
                arts_texture_coordinates(obj, palette)
                obj['layout_source'] = '第31版确认定位图、v50 确认定位场景与文科楼庭院和走廊实拍'
