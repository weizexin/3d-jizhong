"""Set the flag and Alumni Hall on the upper terrace and descend west to Qingling Hall."""

from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path
from math import ceil
import json
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from shapely import LineString, Point, Polygon, box, constrained_delaunay_triangles, get_parts, orient_polygons

sys.path.insert(0,str(Path(__file__).resolve().parent))

MODERN=Path('zones/zone_02_campus_modern.glb')
COLLIDER=Path('colliders/campus_collider.glb')
ALUMNI='校友楼 · 确认图楼体'
LOW=.04
HIGH=5.14
PREVIOUS_HIGH=2.156
OLD_SCIENCE_SECOND_FLOOR=3.605
FIRST_RISER, TOP_RISER=-187.2,-174.6
STAIR_Y0, STAIR_Y1=55.4,86.2
STAIR_COUNT=28
UPPER_WALK=(TOP_RISER,63.0,-108.3,85.25)
OLD_SCIENCE='旧科学馆'
DOME='43 旧科学馆 · 屋顶天文台穹顶'
SCHOOL='L 形教学楼'
PLINTH='庆龄广场 · 三面旗石台'
FLAG='庆龄广场 · 台阶上方三面旗'
LAB='旧科学馆 · 四层电脑室'
FLAG_X, FLAG_Y=-171.0,68.50
ZONE_ONE_GRADE=.26
ZONE_ONE={'51 男生宿舍一区 · 外观','51 男生宿舍一区 · 碰撞',
          '男生宿舍一区北侧建筑 · 外观','男生宿舍一区北侧建筑 · 碰撞'}
ACADEMY_PATHS=(Path('zones/academies_v50.glb'),Path('colliders/academies_v50_collider.glb'))
COURT_GARDEN = ((-173.2,39.0),(-151.2,39.75),(-151.2,55.8),(-171.9,59.1))
GARDEN_STEP_START, GARDEN_STEP_END = -163.35, -151.2
GARDEN_STEP_Y0, GARDEN_STEP_Y1 = 51.1,54.3
ROUNDABOUT_ASCENT = ((-132.58,-77.65),(-114.38,-47.4),(-118,-32),(-118,-19),
                     (-118,5),(-117,22),(-116,41),(-118,59),(-120,75))
ROAD = '庆龄广场 · 转盘至校训牌弯坡'
GARDEN = '庆龄广场 · 旧科学馆下沉花园'


def section_mesh(mesh, geometry, top, material):
    for polygon in get_parts(geometry):
        if polygon.geom_type != 'Polygon' or polygon.area < .0004:
            continue
        for triangle in get_parts(constrained_delaunay_triangles(polygon)):
            footprint = [Vector(point) for point in list(triangle.exterior.coords)[:-1]]
            mesh.prism(footprint, -.19, top, material)


def paving(garden, outline, walk, scene, palette, physical):
    mesh = garden.Mesh()
    stone = '庆龄广场 · 台基麻灰石'
    seam = '庆龄广场 · 柔灰方砖'
    light = '庆龄广场 · 淡米方砖'
    west = outline.intersection(box(-400, 0, FIRST_RISER, 170))
    side_stone = outline.intersection(
        box(FIRST_RISER, 0, TOP_RISER, STAIR_Y0).union(box(FIRST_RISER, STAIR_Y1, TOP_RISER, 170)))
    garden_extent = Polygon(COURT_GARDEN)
    east = outline.intersection(box(TOP_RISER, 0, 0, 170)).union(walk).union(side_stone)
    east = east.difference(garden_extent)
    for section, top in ((west, LOW), (east, HIGH)):
        section_mesh(mesh, section, top, stone)
        if not physical:
            a, b, c, d = section.bounds
            for i, x in enumerate(range(int(a)-1, int(c)+1)):
                for j, y in enumerate(range(int(b)-1, int(d)+1)):
                    cell = section.intersection(box(x+.018, y+.018, x+.982, y+.982))
                    for polygon in get_parts(orient_polygons(cell)):
                        if polygon.geom_type != 'Polygon' or polygon.area < .001:
                            continue
                        loop = [Vector(point) for point in list(polygon.exterior.coords)[:-1]]
                        mesh.polygon(loop, top+.008, light if (i*13+j*47)%11 in (1,6) else seam)
    name = '庆龄广场 · 上层旗台和下层庆龄堂广场'
    mesh.object(scene, name+('碰撞' if physical else ''), palette)

    stairs = garden.Mesh()
    stepped_run(stairs, FIRST_RISER, TOP_RISER, STAIR_Y0, STAIR_Y1, stone, light, physical)
    stairs.object(scene, '庆龄广场 · 28级下行石阶'+('碰撞' if physical else ''), palette)
    inner = garden.Mesh()
    section_mesh(inner, garden_extent, LOW, '庆龄广场 · 校舍台地草面')
    steps = garden.Mesh()
    stepped_run(steps, GARDEN_STEP_START, GARDEN_STEP_END, GARDEN_STEP_Y0, GARDEN_STEP_Y1,
                stone, light, physical)
    mesh_suffix = '碰撞' if physical else ''
    inner.object(scene, GARDEN+mesh_suffix, palette)
    steps.object(scene, GARDEN+'边梯'+mesh_suffix, palette)
    if not physical:
        garden_detail(garden, scene, palette, garden_extent)
    route_mesh(garden, scene, palette, physical)

    rails = garden.Mesh()
    rail_material = '庆龄广场 · 深棕护栏'
    for y in (STAIR_Y0, STAIR_Y1):
        for i in range(10):
            x = FIRST_RISER+(TOP_RISER-FIRST_RISER)*i/9
            garden.tube(rails, (x,y-.035,HIGH), (x,y-.035,HIGH+1.0), .028, rail_material, 6)
        garden.tube(rails, (FIRST_RISER,y-.035,HIGH+1), (TOP_RISER,y-.035,HIGH+1), .034, rail_material, 6)
    green = '庆龄广场 · 校舍台地草面'
    zone_one = box(-131.5,164.6,-51.4,225.2)
    dorm_ground = garden.Mesh()
    section_mesh(dorm_ground, zone_one, HIGH, green)
    dorm_surface=dorm_ground.object(scene, '庆龄广场 · 男生一区同标高台地'+('碰撞' if physical else ''),palette)
    dorm_surface['shared_elevation_m']=HIGH
    rails.object(scene, '庆龄广场 · 台阶两侧挡墙护栏'+('碰撞' if physical else ''), palette)


def stepped_run(mesh, start, finish, y0, y1, stone, light, physical):
    run = (finish-start)/(STAIR_COUNT-1)
    rise = (HIGH-LOW)/STAIR_COUNT
    for i in range(STAIR_COUNT):
        x = start+i*run
        end = min(x+run+.006, finish+.055)
        footprint = [Vector(point) for point in ((x,y0),(end,y0),(end,y1),(x,y1))]
        elevation = LOW+(i+1)*rise
        mesh.prism(footprint, -.19, elevation, stone)
        if not physical:
            loop = [Vector(point) for point in ((x+.008,y0),(end-.02,y0),(end-.02,y1),(x+.008,y1))]
            mesh.polygon(loop, elevation+.007, light)


def garden_detail(garden, scene, palette, extent):
    details = garden.Mesh()
    paving = '庆龄广场 · 柔灰方砖'
    trail = LineString([(-172.4,44.3),(-167.2,44.3),(-164.0,47.1),(-163.8,52.7)])
    section_mesh(details, trail.buffer(.94, cap_style='flat').intersection(extent), LOW+.024, paving)
    for x0,y0,x1,y1 in ((-171.45,49.25,-167.6,53.9),(-163.7,41.4,-158.15,43.45),(-158.4,45.5,-153.9,48.4)):
        bed = box(x0,y0,x1,y1)
        section_mesh(details, bed, LOW+.15, '庆龄广场 · 台基麻灰石')
        section_mesh(details, bed.buffer(-.2), LOW+.48, '庆龄广场 · 花园深绿低篱')
    details.object(scene, GARDEN+'内园路与矮篱', palette)


def route_stations():
    """Densify the existing centerline and ease the grade into the upper junction."""
    route = LineString(ROUNDABOUT_ASCENT)
    first = 0.
    last = route.project(Point(ROUNDABOUT_ASCENT[-2]))
    count = ceil(route.length/.75)
    for index in range(count+1):
        distance = route.length*index/count
        center = route.interpolate(distance)
        before = route.interpolate(max(0,distance-.6))
        after = route.interpolate(min(route.length,distance+.6))
        lateral = Vector((before.y-after.y,after.x-before.x)).normalized()
        t = max(0.,min(1.,(distance-first)/(last-first)))
        yield Vector((center.x, center.y)), lateral, LOW+(HIGH-LOW)*(3*t*t-2*t*t*t)


def route_mesh(garden, scene, palette, physical):
    mesh = garden.Mesh()
    last = None
    road = '校道 · 铅灰'
    shoulder = '庆龄广场 · 校舍台地草面'
    for center,lateral,elevation in route_stations():
        grade = elevation-LOW
        offsets = (-4.2-grade*.65,-2.15,2.15,4.2+grade*.65)
        heights = (.012,elevation+.009,elevation+.009,.012)
        row=[(*tuple(center+lateral*x),z) for x,z in zip(offsets,heights)]
        if last:
            for i,material in enumerate((shoulder,road,shoulder)):
                a,b,c,d = last[i],row[i],row[i+1],last[i+1]
                mesh.face([a,b,c],material)
                mesh.face([a,c,d],material)
        last = row
    mesh.object(scene, ROAD+('碰撞' if physical else ''),palette)


def update_structure(obj, ident):
    for vertex in obj.data.vertices:
        p = vertex.co
        if ident.startswith((PLINTH, FLAG)):
            p.x += FLAG_X+157.45
            p.y += FLAG_Y-67.35
            p.z += HIGH-PREVIOUS_HIGH
        elif ident == SCHOOL:
            if p.z > -.12:
                p.z += HIGH-PREVIOUS_HIGH
        elif ident == ALUMNI:
            if p.z > -.14:
                p.z += HIGH-LOW
        elif ident in {OLD_SCIENCE, DOME}:
            fraction = max(0, min(1, (p.z-LOW)/(OLD_SCIENCE_SECOND_FLOOR-LOW)))
            p.z += fraction*(HIGH-OLD_SCIENCE_SECOND_FLOOR)
        elif p.z > 3.38:
            p.z += HIGH-OLD_SCIENCE_SECOND_FLOOR


def adjust(helpers,layout,garden,codec,graft,base,step,physical,outline,destination,temp):
    original,binary=helpers.read_glb(base.read_bytes())
    old_yard={'庆龄广场 · 红框整场铺地','庆龄广场 · 台基地面和收边','庆龄广场 · 边缘护栏',
              '庆龄广场 · 红框整场基台碰撞','庆龄广场 · 台地挡墙碰撞','庆龄广场 · 边缘护栏碰撞',
              '庆龄广场 · 旗台及相邻校舍同标高落台','庆龄广场 · 旗台及相邻校舍同标高落台碰撞'}
    old_yard.add(step)
    target = {ALUMNI, SCHOOL, OLD_SCIENCE, PLINTH+'碰撞', LAB+'碰撞'} if physical else {
        ALUMNI, SCHOOL, OLD_SCIENCE, DOME, PLINTH, FLAG, LAB, LAB+'楼板'}
    selected = {i for i in layout.nodes_in_scene(original) if layout.source(original,i) in target}
    if len(selected) != len(target):
        raise ValueError('Some Qingling and science building geometry was missing')
    scene, objects = layout.embedded_meshes(helpers,original,binary,selected,temp/'parts.glb')
    for obj in objects:
        update_structure(obj, obj.get('source_object',obj.name))
    names={m['name'] for m in original.get('materials',())}
    stone='庆龄广场 · 台基麻灰石'
    seam='庆龄广场 · 柔灰方砖'
    light='庆龄广场 · 淡米方砖'
    rail='庆龄广场 · 深棕护栏'
    green='庆龄广场 · 校舍台地草面'
    hedge='庆龄广场 · 花园深绿低篱'
    road='校道 · 铅灰'
    palette=None if physical else layout.existing_palette(scene,names,(stone,seam,light,rail,green,hedge,road))
    if palette:
        palette[seam].diffuse_color=(.43,.435,.409,1)
        palette[light].diffuse_color=(.475,.461,.426,1)
        palette[rail].diffuse_color=(.09,.073,.055,1)
        for key,color in ((green,(.24,.32,.109,1)),(hedge,(.09,.24,.045,1)),
                          (rail,(.09,.073,.055,1)),(road,(.155,.162,.15,1))):
            material=palette[key]
            material.diffuse_color=color
            material.use_nodes=True
            shader=material.node_tree.nodes.get('Principled BSDF')
            shader.inputs['Base Color'].default_value=color
            shader.inputs['Roughness'].default_value=.89
    walk=box(*UPPER_WALK).union(box(-151.0,83.0,-140.2,106.3))
    walk=walk.union(box(-181.0,47.8,-175.1,54.0))
    walk=walk.union(box(-116.5,69.4,-91.0,107.8))
    walk=walk.union(box(-182.6,84.4,-140.2,105.4)).union(box(-175.0,100.8,-139.8,123.0))
    spine=LineString([(-141.6,99.8),(-137.4,113.0),(-132.0,126.0),(-126.5,143.7),(-122.7,165.0)])
    walk=walk.union(spine.buffer(2.8, cap_style='flat', join_style='round'))
    junction=LineString([(-107.3,102.4),(-110.1,112.6),(-119.0,120.6),(-134.8,121.8)])
    walk=walk.union(junction.buffer(2.8, cap_style='flat', join_style='round'))
    paving(garden,outline,walk,scene,palette,physical)
    supplement=layout.export_scene(scene,temp/'staged.glb',physical=physical)
    if not physical:
        extra,_=helpers.read_glb(supplement)
        original['materials'].extend(m for m in extra['materials'] if m['name'] not in names)
    selected.update(i for i in layout.nodes_in_scene(original) if layout.source(original,i) in old_yard)
    layout.deactivate(original,selected)
    merged=temp/'merged.glb'
    merged.write_bytes(graft(helpers,helpers.write_glb(original,binary),supplement))
    d,b=codec.read_glb(merged)
    d,b=codec.compact(d,b)
    destination.parent.mkdir()
    destination.write_bytes(codec.write_glb(d,b))


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('destination',type=Path)
    parser.add_argument('academy_assets',type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    helpers=import_module('rotate-heritage-halls')
    layout=import_module('relocate-qingling-square')
    garden=import_module('v50-garden')
    codec=import_module('compact-campus-glb')
    graft=import_module('connect-heritage-gate').graft
    data=json.loads((args.source/'landmarks.json').read_text())
    square=data['local_revision']['qingling_square']
    outline=Polygon(square['paved_outline_blender'])
    args.destination.mkdir(exist_ok=False)
    with TemporaryDirectory(dir=args.destination) as directory:
        tmp=Path(directory)
        for path,step,physical in ((MODERN,'庆龄广场 · 校道上行石阶',False),(COLLIDER,'庆龄广场 · 上行石阶通行碰撞',True)):
            adjust(helpers,layout,garden,codec,graft,args.source/path,step,physical,outline,args.destination/path,tmp)
    for path in ACADEMY_PATHS:
        model,buffer=codec.read_glb(args.academy_assets/path)
        nodes=[i for i in layout.nodes_in_scene(model) if layout.source(model,i) in ZONE_ONE]
        if len(nodes)!=2:
            raise ValueError(f'Expected two Boys District 1 buildings in {path}')
        for i in nodes:
            node=model['nodes'][i]
            node['translation']=[*node.get('translation',(0,0,0))]
            node['translation'][1] += HIGH-ZONE_ONE_GRADE
        (args.destination/path).write_bytes(codec.write_glb(model,buffer))
    square['steps'].update(extent_blender=[[TOP_RISER,STAIR_Y0],[FIRST_RISER,STAIR_Y1]],
                           tread_run_m=TOP_RISER-FIRST_RISER, width_m=STAIR_Y1-STAIR_Y0,
                           rise_m=HIGH-LOW, risers=STAIR_COUNT, descending_to='庆龄堂与下层广场',
                           flag_top_landing_world=[FLAG_X,HIGH+.22,-FLAG_Y])
    square['flag_and_teaching_entrance_elevation_m'] = HIGH
    square['level_route_alumni'] = dict(elevation=HIGH,from_x=FLAG_X,to_x=-110.0)
    square['old_science_floor_elevations_m'] = [LOW,HIGH]
    marks={item['id']:item for item in data['landmarks']}
    for key in ('alumni_hall','l_shaped_teaching','qingling_square'):
        item = marks[key]
        for field in ('walk_pos','position'):
            item[field][1] = HIGH
            xyz = item[field]
            item['blender_'+field] = [xyz[0],-xyz[2],xyz[1]]
    for floor in range(2,5):
        item=marks[f'old_science_lab_{floor}']
        for field in ('walk_pos','position','camera_pos','camera_target'):
            item[field][1] = round(item[field][1]+HIGH-OLD_SCIENCE_SECOND_FLOOR,4)
    dorm=next(item for item in marks.values() if item['name']=='男生宿舍一区')
    for field in ('walk_pos','position'):
        dorm[field][1]=HIGH
        xyz=dorm[field]
        dorm['blender_'+field]=[xyz[0],-xyz[2],xyz[1]]
    square['boys_district_one_elevation_m']=HIGH
    square['roundabout_to_motto_ramp']={'levels_m':[LOW,HIGH],'centerline_blender':ROUNDABOUT_ASCENT,
                                      'junction_xy_blender':ROUNDABOUT_ASCENT[-2]}
    square['old_science_sunken_garden']={'level_m':LOW,'outline_blender':COURT_GARDEN,
                                         'edge_stair_risers':STAIR_COUNT}
    marks['qingling_square']['description']='向庆龄堂方向下28级台阶至下层广场。旗杆位于上缘，与校友楼方向及L形教学楼同高。旧科学馆一楼对应下层，二楼对应上层。'
    (args.destination/'landmarks.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    print('QINGLING_DESCEND_WEST',TOP_RISER,FIRST_RISER,'ALUMNI_LEVEL',HIGH,flush=True)


if __name__=='__main__':
    main()
