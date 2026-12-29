"""Recreate Zheshen Square and the split staircase to the first canteen.

Blender --python refine-zheshen-square.py -- SOURCE OUTPUT --survey MAP_JSON
The script uses existing GLB tools in web_app/scripts; use --scripts when run
outside that directory. It writes a separate candidate and leaves SOURCE intact.
"""

from argparse import ArgumentParser
from hashlib import sha256
from importlib import import_module
import json
from math import ceil, cos, pi, sin
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Vector
from shapely import Polygon, box, constrained_delaunay_triangles, union_all


MODERN = Path('zones/zone_02_campus_modern.glb')
CAMPUS_COLLISION = Path('colliders/campus_collider.glb')
ACADEMIES = Path('zones/academies_v50.glb')
ACADEMY_COLLISION = Path('colliders/academies_v50_collider.glb')
FOLIAGE = Path('zones/zone_03_foliage.glb')
SCIENCE = 630760451
OLD_ART = 630760450
DINING_WINGS = (630760479, 630760481)
MAIN_PAVEMENT = ((-249.45, 300.12), (-242.3, 286.01), (-209.15, 284.89),
                 (-197.15, 293.20), (-193.35, 311.43), (-182.44, 311.9),
                 (-182.42, 354.95), (-220.2, 354.44), (-246.75, 348.99))
MID_LEVEL = 2.65
CANTEEN_LEVEL = 3.98
CANTEEN_ORIGINAL_LEVEL = .28
STEP_BANDS = ((1.45, 7.60), (10.15, 16.10), (18.72, 24.90), (27.57, 33.55), (36.12, 42.50))
SOUTH_APPROACH = ((-226.6, 274.3), (-219.4, 274.2), (-217, 288.0), (-224.8, 288.4))
NORTH_APPROACH = ((-238.1, 353.3), (-230.7, 353.5), (-231.0, 366.2), (-237.0, 366.3))
STONE = '哲生广场 · 灰花岗石'
LIGHT = '哲生广场 · 淡灰踏面'
DARK = '哲生广场 · 水洗深灰石'
JOINT = '哲生广场 · 石缝'
WALL = '哲生广场 · 毛面挡石'
BRONZE = '哲生广场 · 深色浮雕铜'
SOIL = '哲生广场 · 树池'
TRUNK = '哲生广场 · 树皮'
LEAF = '哲生广场 · 修剪小叶'
LEAF_DARK = '哲生广场 · 阴叶'
FLOWER = '哲生广场 · 紫红地被'
WHITE = '哲生广场 · 灯罩'
MATERIALS = {
    STONE: ('#a8aaa5', .9),
    LIGHT: ('#cac8be', .87),
    DARK: ('#969b98', .92),
    JOINT: ('#737870', .97),
    WALL: ('#a4a39c', .93),
    BRONZE: ('#3e3b38', .78),
    SOIL: ('#574c39', .96),
    TRUNK: ('#756555', .92),
    LEAF: ('#527144', .9),
    LEAF_DARK: ('#3d5735', .92),
    FLOWER: ('#80374f', .94),
    WHITE: ('#f4ecd9', .77),
}


def read_survey(survey_file, metadata, tools):
    wanted = {SCIENCE, OLD_ART, *DINING_WINGS}
    projection = tools.exporter.survey_transform()
    horizontal = metadata['horizontal_scale']
    rings = {
        key: Polygon([(horizontal*(projection@Vector((x,y,0))).xy) for x,y in points])
        for key, _, points in json.loads(survey_file.read_text(encoding='utf-8-sig')) if key in wanted
    }
    if set(rings) != wanted or not all(polygon.is_valid for polygon in rings.values()):
        raise ValueError('Expected four valid v31 georeferencing footprints')
    return rings


def front_geometry(ring, garden):
    pts = [Vector(xy) for xy in list(ring.exterior.coords)[:-1]]
    if garden.signed_area(pts) < 0:
        pts.reverse()

    def facing(pair):
        v = (pair[1]-pair[0]).normalized()
        return v.y < -.98

    start, end = max(filter(facing, garden.edges(pts)), key=lambda p: (p[1]-p[0]).length)
    return garden.Frame((end.x,end.y,0),(-1,(end.x-start.x)/(end.y-start.y),0)), (end-start).length


def palette_for(scene, graph, tools, colors):
    names = {m['name'] for m in graph.get('materials', ())}
    palette = tools.layout.existing_palette(scene, names, colors)
    for label, (color, roughness) in colors.items():
        material = palette[label]
        rgb = [tools.garden.linear(int(color[i:i+2],16)/255) for i in (1,3,5)]
        material.diffuse_color = (*rgb,1)
        material.use_nodes = True
        shader = material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value = (*rgb,1)
        shader.inputs['Roughness'].default_value = roughness
    return palette


def shapes(geometry):
    parts = getattr(geometry, 'geoms', (geometry,))
    return (piece for piece in parts if piece.geom_type=='Polygon' and piece.area>1e-5)


def slab(mesh, shape, low, high, material):
    for polygon in shapes(shape):
        # Triangulate holes as well as outer contours to keep door and ward edges exact.
        for tri in constrained_delaunay_triangles(polygon).geoms:
            points = [Vector(xy) for xy in list(tri.exterior.coords)[:-1]]
            mesh.prism(points, low, high, material)


def pave(mesh, shape, elevation):
    xs, ys, xe, ye = shape.bounds
    for column in range(int(xs)-1,ceil(xe)+1):
        for row in range(int(ys)-1,ceil(ye)+1):
            tile = box(column+.016,row+.016,column+.984,row+.984)
            gray = DARK if (column*31+row*7)%9 in (2,5) else STONE
            for polygon in shapes(shape.intersection(tile)):
                for tri in constrained_delaunay_triangles(polygon).geoms:
                    mesh.polygon([Vector(xy) for xy in list(tri.exterior.coords)[:-1]],
                                 elevation+.008,gray)


def incline(mesh, polygon, far_height, near_height, material):
    mesh.prism([Vector(xy) for xy in polygon], -.52,
               (far_height,far_height,near_height,near_height),material)


def round_crown(mesh, x, y, z, width, height, material):
    count = 10
    rings = [[(x+radius*cos(i*2*pi/count),y+radius*sin(i*2*pi/count),z+elevation)
              for i in range(count)] for radius,elevation in
             ((width*.72,-height*.50),(width,-height*.13),
              (width*.93,height*.22),(width*.50,height*.5))]
    for lower, upper in zip(rings,rings[1:]):
        for i in range(count):
            j = (i+1)%count
            mesh.face((lower[i],lower[j],upper[j],upper[i]),material)
    mesh.face(rings[0][::-1],material)
    mesh.face(rings[-1],material)


def steps(mesh, frame, u0, u1, outer, inner, low, high, count, physical):
    depth = (outer-inner)/count
    for index in range(count):
        z = low+(high-low)*(index+1)/count
        end = outer-index*depth+.015
        start = outer-(index+1)*depth-.012
        treads = frame.rect((u0+u1)/2,(start+end)/2,u1-u0,end-start)
        mesh.prism(treads, -.52, z, STONE)
        if not physical:
            nose = frame.rect((u0+u1)/2,end-.035,u1-u0,.06)
            mesh.prism(nose,z-.032,z+.008,LIGHT)


def planter(mesh, frame, along, outer, inner, low, high, physical):
    width = 1.54
    loop = frame.rect(along,(outer+inner)/2,width,outer-inner)
    mesh.prism(loop, -.52, (high+.46,high+.46,low+.46,low+.46), WALL)
    if physical:
        return
    near = frame.rect(along,(outer+inner)/2,width-.24,outer-inner-.24)
    mesh.prism(near, low+.33, (high+.503,high+.503,low+.51,low+.51), SOIL)
    for index in range(9):
        fraction = (index+.5)/9
        p = frame.point(along,outer-.2-(outer-inner-.4)*fraction,
                        low+.52+(high-low)*fraction)
        round_crown(mesh,p.x,p.y,p.z,.69,.20,FLOWER)


def pedestal(mesh, frame, along, offset, floor, physical, garden):
    foot = frame.rect(along,offset,1.42,1.12)
    body = frame.rect(along,offset,.93,.70)
    mesh.prism(foot,floor,floor+.55,WALL)
    mesh.prism(body,floor+.55,floor+2.78,LIGHT)
    if physical:
        return
    plaque = frame.rect(along,offset+.374,.65,.08)
    mesh.prism(plaque,floor+1.05,floor+1.76,BRONZE)
    face = frame.point(along,offset+.364,floor+2.26)
    lip = frame.point(along,offset+.409,floor+2.26)
    garden.tube(mesh,face,lip,.086,WHITE,12)


def capped_tree(mesh, frame, along, offset, floor, garden):
    foot = frame.point(along,offset,floor)
    garden.tube(mesh,foot,foot+Vector((.04,.04,1.40)),.079,TRUNK,8)
    for x,y,z,width in ((0,0,1.63,.58),(.26,.1,1.18,.38),(-.30,-.03,.96,.43)):
        round_crown(mesh,foot.x+x,foot.y+y,floor+z,width,.40,LEAF if y else LEAF_DARK)


def build_square(scene, physical, palette, frame, rings, grade, tools):
    mesh = tools.garden.Mesh()
    paving = Polygon(MAIN_PAVEMENT).difference(rings[SCIENCE].buffer(.10))
    slab(mesh,paving,-.54,grade,JOINT)
    if not physical:
        pave(mesh,paving,grade)

    # Establish the same ground level as the existing science-school entrance
    # and tie the outer ends back into the ground streets over sloped paving.
    apron = Polygon(((-245.4,303.92),(-238.1,304.08),(-237.86,339.14),(-247.8,338.7)))
    apron = apron.difference(rings[SCIENCE].buffer(.075)).difference(paving)
    slab(mesh,apron,-.53,grade,LIGHT)
    incline(mesh, SOUTH_APPROACH,-.168,grade,LIGHT)
    incline(mesh, NORTH_APPROACH,grade,.58,LIGHT)

    start, finish = STEP_BANDS[0][0],STEP_BANDS[-1][1]
    width = finish-start
    center = (start+finish)/2
    lower = frame.rect(center,19.1,width,3.5)
    mesh.prism(lower,-.52,grade,LIGHT)
    for a,b in STEP_BANDS:
        steps(mesh,frame,a,b,17.4,13.2,grade,MID_LEVEL,6,physical)
        steps(mesh,frame,a,b,9.32,4.15,MID_LEVEL,CANTEEN_LEVEL,8,physical)

    middle = frame.rect(center,11.23,width,3.97)
    mesh.prism(middle,-.52,MID_LEVEL,DARK)
    top = frame.rect(center,1.95,width+.25,4.53)
    mesh.prism(top,-.52,CANTEEN_LEVEL,LIGHT)
    for before, after in zip(STEP_BANDS,STEP_BANDS[1:]):
        along = (before[1]+after[0])/2
        planter(mesh,frame,along,17.45,13.17,grade,MID_LEVEL,physical)
        planter(mesh,frame,along,9.35,4.12,MID_LEVEL,CANTEEN_LEVEL,physical)
        if not physical:
            capped_tree(mesh,frame,along,3.14,CANTEEN_LEVEL,tools.garden)
            capped_tree(mesh,frame,along,10.65,MID_LEVEL,tools.garden)
    for along in (8.80,26.25):
        pedestal(mesh,frame,along,18.52,grade,physical,tools.garden)
    for at in (start-.33,finish+.32):
        # Low stone sides retain the two flights without crossing a walking lane.
        for outer,inner,base,top_z in ((17.43,13.15,grade,MID_LEVEL),
                                       (9.34,4.12,MID_LEVEL,CANTEEN_LEVEL)):
            edge=frame.rect(at,(outer+inner)/2,.59,outer-inner)
            mesh.prism(edge,-.52,(top_z+.38,top_z+.38,base+.38,base+.38),WALL)
        end=frame.rect(at,1.98,.59,4.39)
        mesh.prism(end,-.52,CANTEEN_LEVEL+.40,WALL)
    obj = mesh.object(scene,'哲生广场 · 理科楼平场和第一饭堂双段石阶'+('碰撞' if physical else ''),palette)
    obj['layout_source'] = '第31版 630760451/450/479/481 及哲生广场实拍'
    obj['paving_grade_m'] = grade
    obj['canteen_entrance_grade_m'] = CANTEEN_LEVEL
    return paving.union(Polygon(lower)).union(Polygon(top)).union(Polygon(frame.rect(center,10.8,width,13.4)))


def strip_legacy_stairs(mesh, frame):
    work = bmesh.new()
    try:
        work.from_mesh(mesh)
        out = frame.front
        unused = [face for face in work.faces if max(v.co.z for v in face.verts)<.45
                  and max((v.co.xy-frame.center).dot(out) for v in face.verts)>.61
                  and 18.0<min((v.co.xy-frame.center).dot(frame.right) for v in face.verts)
                  and max((v.co.xy-frame.center).dot(frame.right) for v in face.verts)<50.0]
        if not unused:
            raise ValueError('The former canteen entrance steps were not found')
        bmesh.ops.delete(work,geom=unused,context='FACES')
        loose = [v for v in work.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(work,geom=loose,context='VERTS')
        work.to_mesh(mesh)
        return len(unused)
    finally:
        work.free()


def finish(input_file, output_file, graph, binary, replaced, scene, tools, temp, physical):
    if replaced:
        tools.layout.deactivate(graph,replaced)
    addition = tools.layout.export_scene(scene,temp/(input_file.stem+'-addon.glb'),physical=physical)
    if not physical:
        addon,_ = tools.helpers.read_glb(addition)
        materials = graph.setdefault('materials',[])
        names = {material['name'] for material in materials}
        materials.extend(material for material in addon['materials'] if material['name'] not in names)
    merged = temp/(input_file.stem+'-merged.glb')
    merged.write_bytes(tools.graft(tools.helpers,tools.helpers.write_glb(graph,binary),addition))
    doc, raw = tools.codec.compact(*tools.codec.read_glb(merged))
    output_file.parent.mkdir(parents=True,exist_ok=True)
    output_file.write_bytes(tools.codec.write_glb(doc,raw))


def campus_pair(source, target, frame, rings, grade, tools, temp):
    cleared = None
    for path,physical in ((MODERN,False),(CAMPUS_COLLISION,True)):
        original = source/path
        graph,binary = tools.helpers.read_glb(original.read_bytes())
        if any(tools.layout.source(graph,i).startswith('哲生广场 ·') for i in tools.layout.nodes_in_scene(graph)):
            raise ValueError(f'Already contains reconstructed Zheshen Square: {path}')
        scene = bpy.data.scenes.new('Zheshen Square collision' if physical else 'Zheshen Square visual')
        palette = None if physical else palette_for(scene,graph,tools,MATERIALS)
        cleared = build_square(scene,physical,palette,frame,rings,grade,tools)
        finish(original,target/path,graph,binary,set(),scene,tools,temp,physical)
    return cleared


def cafeteria_pair(source, target, frame, rings, tools, temp):
    for path,physical in ((ACADEMIES,False),(ACADEMY_COLLISION,True)):
        original = source/path
        graph,binary = tools.helpers.read_glb(original.read_bytes())
        identities = {'56 学生第一餐厅 · 建筑与步行碰撞'} if physical else {
            '56 学生第一餐厅 · 外立面','56 学生第一餐厅 · 门头铭牌'}
        chosen = {i for i in tools.layout.nodes_in_scene(graph)
                  if tools.layout.source(graph,i) in identities}
        if len(chosen)!=len(identities):
            raise ValueError(f'The original canteen facade was not found: {path}')
        # The graft helper requires distinct node names; source_object is the
        # stable identity used by both camera marks and subsequent revisions.
        scene, objects = tools.layout.embedded_meshes(tools.helpers,graph,binary,chosen,
                                                     temp/(original.stem+'-canteen.glb'))
        palette = None if physical else palette_for(scene,graph,tools,{WALL:MATERIALS[WALL]})
        for obj in objects:
            if '门头铭牌' not in obj.get('source_object',obj.name):
                removed = strip_legacy_stairs(obj.data,frame)
                print('REMOVED LEGACY STAIR FACES',path,removed,flush=True)
            if 'source_object' not in obj:
                obj['source_object'] = obj.name
            obj.name += ' · 哲生广场标高'
            for v in obj.data.vertices:
                v.co.z += CANTEEN_LEVEL-CANTEEN_ORIGINAL_LEVEL
        base = tools.garden.Mesh()
        footprint = union_all([rings[key] for key in DINING_WINGS])
        slab(base,footprint,-.50,CANTEEN_LEVEL-.043,WALL)
        base.object(scene,'56 学生第一餐厅 · 上台阶石台基'+('碰撞' if physical else ''),palette)
        finish(original,target/path,graph,binary,chosen,scene,tools,temp,physical)


def bounds(graph, index):
    node = graph['nodes'][index]
    accessors = [graph['accessors'][p['attributes']['POSITION']]
                 for p in graph['meshes'][node['mesh']]['primitives']]
    return ([min(a['min'][j] for a in accessors) for j in range(3)],
            [max(a['max'][j] for a in accessors) for j in range(3)])


def nearby_foliage(source,target,cleared,scale,tools,temp):
    original = source/FOLIAGE
    graph,binary = tools.helpers.read_glb(original.read_bytes())
    surface = cleared.buffer(.65)
    names = tools.clip.scene_nodes(graph)
    layer = {}
    for i in tools.layout.nodes_in_scene(graph):
        node = graph['nodes'][i]
        if 'mesh' not in node or 'Foliage_' not in tools.layout.source(graph,i):
            continue
        low,high=bounds(graph,i)
        index,parent=names[node['name']]
        local_scale=scale if parent is not None else 1
        shape=box(low[0]*local_scale,-high[2]*local_scale,high[0]*local_scale,-low[2]*local_scale)
        if shape.intersects(surface):
            layer[i]=shape
    if not layer:
        raise ValueError('Expected pre-existing foliage around the square')
    scene, objects = tools.layout.embedded_meshes(tools.helpers,graph,binary,set(layer),temp/'foliage-before.glb')
    kept = box(-5000,-5000,5000,5000).difference(surface)
    chosen = set()
    for obj in objects:
        original_name = obj.get('source_object',obj.name)
        if obj.name not in names:
            raise ValueError(f'Foliage leaf name changed when imported: {obj.name}')
        replacement, stems, fragments = tools.clip.trim_tree_batch(obj,kept)
        if replacement is None:
            bpy.data.objects.remove(obj,do_unlink=True)
            continue
        chosen.add(names[obj.name][0])
        print('PLAZA TREE BATCH',obj.name,stems,fragments,flush=True)
        if not replacement.polygons:
            bpy.data.objects.remove(obj,do_unlink=True)
            continue
        obj.data=replacement
        obj.name='哲生广场清树 · '+obj.name
        obj['source_object']=original_name
    if scene.objects:
        palette_for(scene,graph,tools,{})
        finish(original,target/FOLIAGE,graph,binary,chosen,scene,tools,temp,False)
    else:
        if chosen:
            tools.layout.deactivate(graph,chosen)
        doc,raw=tools.codec.read_glb(original)
        doc['nodes']=graph['nodes']
        doc['scenes']=graph['scenes']
        doc,raw=tools.codec.compact(doc,raw)
        (target/FOLIAGE).write_bytes(tools.codec.write_glb(doc,raw))


def app_point(point, height):
    return [round(point.x,3),round(height,3),round(-point.y,3)]


def update_metadata(target,metadata,frame,grade):
    marks = {mark['id']:mark for mark in metadata['landmarks']}
    canteen = marks['student_canteen_one']
    bottom = frame.point(21.5,19.3)
    entrance = frame.point(21.5,1.60)
    mid = frame.point(21.5,11.55)
    camera = [-222.2,6.15,-326.75]
    aim = app_point(frame.point(18.2,.6),7.3)
    canteen['position'][1] = CANTEEN_LEVEL
    canteen['walk_pos'] = app_point(entrance,CANTEEN_LEVEL)
    canteen['camera_pos'] = camera
    canteen['camera_target'] = aim
    canteen['description'] = '第一饭堂面向哲生广场。两段并列石阶经中间平台接入红砖柱廊，上方是宿舍阳台。'
    square = dict(id='zheshen_square',name='哲生广场',category='teaching',zone='zone_02_campus_modern',
                  zone_asset='assets/zones/zone_02_campus_modern.glb',position=[-215.,grade,-320.],
                  walk_pos=[-209.8,grade,-326.8],camera_pos=camera,camera_target=aim,
                  description='位于高三理科楼、旧艺术馆与第一饭堂之间。铺石广场与理科楼首层同高，两段台阶通往第一饭堂。')
    for marker in (canteen,square):
        for field in ('position','walk_pos','camera_pos','camera_target'):
            x,y,z=marker[field]
            marker['blender_'+field]=[x,-z,y]
    metadata['landmarks'].append(square)
    metadata['local_revision']['zheshen_square'] = dict(
        survey_buildings=[SCIENCE,OLD_ART,*DINING_WINGS],
        outline_source='第31版相邻建筑及哲生广场西侧支路线；广场边线按实拍和净空拟合',
        pavement_outline_blender=MAIN_PAVEMENT, plaza_elevation_m=grade,
        middle_landing_elevation_m=MID_LEVEL,canteen_elevation_m=CANTEEN_LEVEL, stair_risers=[6,8],
        clear_stair_widths_m=[round(b-a,2) for a,b in STEP_BANDS],
        centerline=[app_point(bottom,grade),app_point(mid,MID_LEVEL),app_point(entrance,CANTEEN_LEVEL)],
        render_camera={'eye':camera,'target':aim})
    for path in (MODERN,CAMPUS_COLLISION,ACADEMIES,ACADEMY_COLLISION,FOLIAGE):
        blob=(target/path).read_bytes()
        tree=json.loads(blob[20:20+int.from_bytes(blob[12:16],'little')])
        record=metadata['export_stats'].setdefault(path.name,{})
        record.update(bytes=len(blob),size_mb=round(len(blob)/1048576,3),
                      size_mb_decimal=round(len(blob)/1e6,3),sha256=sha256(blob).hexdigest(),
                      objects=sum('mesh' in node for node in tree['nodes']),
                      faces=sum(tree['accessors'][p['indices']]['count']//3
                                for m in tree['meshes'] for p in m['primitives'] if 'indices' in p),
                      materials_count=len(tree.get('materials',[])))
    (target/'landmarks.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n')
    print('ZHESHEN SQUARE',metadata['local_revision']['zheshen_square'],flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--scripts',type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument('--survey',type=Path,required=True)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0,str(args.scripts.resolve()))
    from types import SimpleNamespace
    tools = SimpleNamespace(
        helpers=import_module('rotate-heritage-halls'),
        layout=import_module('relocate-qingling-square'),
        garden=import_module('v50-garden'),
        exporter=import_module('export-v50-academies'),
        codec=import_module('compact-campus-glb'),
        clip=import_module('clip-campus-boundary'),
        graft=import_module('connect-heritage-gate').graft,
    )
    metadata=json.loads((args.source/'landmarks.json').read_text())
    grade=next(mark['position'][1] for mark in metadata['landmarks'] if mark['id']=='senior_science_floor_1')
    if not 1.15<grade<2.1:
        raise ValueError('Science ground changed; inspect the two surveyed stair pitches')
    rings=read_survey(args.survey,metadata,tools)
    frame,length=front_geometry(rings[DINING_WINGS[0]],tools.garden)
    if length<63:
        raise ValueError('Could not find the surveyed long west facade')
    args.output.mkdir(exist_ok=False,parents=True)
    with TemporaryDirectory(dir=args.output) as folder:
        temporary=Path(folder)
        footprint=campus_pair(args.source,args.output,frame,rings,grade,tools,temporary)
        cafeteria_pair(args.source,args.output,frame,rings,tools,temporary)
        nearby_foliage(args.source,args.output,footprint,metadata['horizontal_scale'],tools,temporary)
    update_metadata(args.output,metadata,frame,grade)


if __name__=='__main__':
    main()
