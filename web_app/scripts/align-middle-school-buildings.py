"""Build the three teaching blocks confirmed on the annotated campus plan.

Blender: --python scripts/align-middle-school-buildings.py -- BASE_ASSETS NEW_ASSETS SURVEY_MAP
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


VISUAL = Path('zones/zone_02_campus_modern.glb')
COLLIDER = Path('colliders/campus_collider.glb')
JUNIOR = '初中教学楼'
SCIENCE = '旧科学馆'
OLD_NODES = ('科学馆', '初静堂', '中山广场西楼')
L_TEACHING = 'L 形教学楼'
X0, Y0, X1, Y1 = -234.0, 5.10, -194.45, 39.90
END_WING, LONG_WING, GALLERY = 7.8, 7.4, 2.05
LEVELS, GRADE, STOREY = 4, .04, 3.55
COURT_ENTRY_Y, ENTRY_HALF_WIDTH = 22.4, 2.72
SURFACES = {
    'brick': ('初中学堂 · 红砖', 'a55643'),
    'stone': ('初中学堂 · 浅灰门廊石', 'c4c0ad'),
    'shade': ('初中学堂 · 廊底灰白', 'd4d1c3'),
    'glass': ('初中学堂 · 暗灰窗玻璃', '396166'),
    'frame': ('初中学堂 · 深灰窗框与护栏', '2e3c3b'),
    'roof': ('初中学堂 · 青绿瓦', '31665c'),
    'tile': ('初中学堂 · 瓦陇', '528176'),
    'ridge': ('初中学堂 · 瓦脊', '254c42'),
    'tile_floor': ('初中学堂 · 内院铺地', 'b3ad95'),
}


def source(node):
    return node.get('extras', {}).get('source_object', node['name'])


def correct_legacy(document, collision, layout):
    old_buildings = set(OLD_NODES)
    if not collision:
        for name in OLD_NODES:
            old_buildings.add(f'{name} · 建筑细部')
    removed = set()
    for index in layout.nodes_in_scene(document):
        node = document['nodes'][index]
        name = source(node)
        if name in old_buildings:
            removed.add(index)
    if len(removed) != len(old_buildings):
        raise ValueError('Could not isolate the three legacy teaching blocks')
    layout.deactivate(document, removed)


def rectangle(limits):
    x0, y0, x1, y1 = limits
    return [Vector(p) for p in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))]


def wing(mesh, a, b, *, corridor_depth, inward, openings=(), collision=False):
    direction = (b - a).normalized()
    length = (b - a).length
    def point(distance, setback=0):
        return a + direction * distance + inward * setback

    def tile(lower, upper, start, finish, inner, outer, surface):
        mesh.prism([point(start,inner),point(finish,inner),point(finish,outer),point(start,outer)],
                   lower,upper,surface)

    def spans(gaps):
        edge = 0
        for lo, hi in gaps:
            yield edge, lo
            edge = hi
        yield edge, length

    classroom_back = corridor_depth - GALLERY
    for story in range(LEVELS):
        base = GRADE + story * STOREY
        ground_gaps = openings if story == 0 else ()
        for start, finish in spans(ground_gaps):
            low = -.22 if story == 0 else base
            tile(low, base+.22, start, finish, 0, corridor_depth, 'stone')
            tile(base+.22, base+STOREY, start, finish, 0, classroom_back, 'brick')
        # Hold the floor above each passage open along the entire ground route.
        tile(base+STOREY-.29, base+STOREY, 0, length, 0, corridor_depth, 'shade')
        if collision:
            if story:
                tile(base+.22,base+1.23,0,length,corridor_depth-.1,corridor_depth+.018,'frame')
            continue
        bay_count = ceil(length / 3.65)
        bay = length / bay_count
        for index in range(bay_count):
            center = (index+.5) * bay
            lo, hi = center-.32*bay, center+.32*bay
            if any(lo < gap_end and hi > gap_start for gap_start,gap_end in ground_gaps):
                continue
            for side, rim in ((-1, 0), (1, classroom_back)):
                tile(base+1.08,base+2.68,lo,hi,rim+side*.013,rim+side*.09,'frame')
                tile(base+1.14,base+2.62,lo+.065,hi-.065,rim+side*.092,rim+side*.123,'glass')
                tile(base+1.14,base+2.62,center-.025,center+.025,rim+side*.126,rim+side*.154,'frame')
                tile(base+1.66,base+1.711,lo,hi,rim+side*.126,rim+side*.154,'frame')
                tile(base+1.03,base+1.12,lo-.07,hi+.07,rim,rim+side*.17,'stone')
        for index in range(bay_count+1):
            at = max(.16,min(length-.16,index*bay))
            if any(lo-.18 < at < hi+.18 for lo,hi in ground_gaps):
                continue
            tile(base+.22,base+STOREY,at-.16,at+.16,corridor_depth-.24,corridor_depth+.045,'brick')
        if story:
            tile(base+.19,base+.32,0,length,corridor_depth-.09,corridor_depth+.035,'stone')
            tile(base+1.15,base+1.225,0,length,corridor_depth-.08,corridor_depth+.035,'frame')
            bars = max(1,round(length/.19))
            for index in range(1,bars):
                at = index * length / bars
                tile(base+.31,base+1.17,at-.012,at+.012,
                     corridor_depth-.048,corridor_depth-.024,'frame')


def connected_roof(mesh, g, court):
    eave = GRADE+LEVELS*STOREY
    ox0,oy0,ox1,oy1 = X0-.55,Y0-.55,X1+.55,Y1+.55
    ix0,iy0,ix1,iy1 = court
    outside = rectangle((ox0,oy0,ox1,oy1))
    inside = rectangle((ix0+.52,iy0+.52,ix1-.52,iy1-.52))
    crest = [(a+b)/2 for a,b in zip(outside,inside)]
    def raised(p, z):
        return Vector((p.x,p.y,z))
    for edge in range(4):
        following = (edge+1) % 4
        for foot, backwards in ((outside, False),(inside, True)):
            a,b = foot[edge],foot[following]
            c,d = crest[edge],crest[following]
            points = (raised(a,eave),raised(b,eave),raised(d,eave+2.40),raised(c,eave+2.40))
            mesh.face(points[::-1] if backwards else points,'roof')
            spacing = max(2,ceil((b-a).length/.42))
            for j in range(1,spacing):
                t = j/spacing
                p = raised(a.lerp(b,t),eave+.025)
                q = raised(c.lerp(d,t),eave+2.425)
                delta = (b-a).normalized()*.036
                strip = (p-delta.to_3d(),p+delta.to_3d(),q+delta.to_3d(),q-delta.to_3d())
                mesh.face(strip[::-1] if backwards else strip,'tile')
            g.beam(mesh,raised(a,eave+.013),raised(b,eave+.013),.15,.08,'ridge')
        g.beam(mesh,raised(crest[edge],eave+2.40),raised(crest[following],eave+2.40),.24,.18,'ridge')


def materials(garden):
    palette = {}
    for key, (name, color) in SURFACES.items():
        material = bpy.data.materials.new(name)
        rgba = (*[garden.linear(int(color[i:i+2],16)/255) for i in (0,2,4)],1)
        material.diffuse_color = rgba
        material.use_nodes = True
        shader = material.node_tree.nodes['Principled BSDF']
        shader.inputs['Base Color'].default_value = rgba
        shader.inputs['Roughness'].default_value = .79 if key != 'glass' else .28
        palette[key] = material
    for renamed, key in (('cream','shade'),('metal','frame')):
        palette[renamed] = palette[key]
    return palette


def build_middle_school(scene, garden, collision, scale, palette):
    court = (X0+END_WING,Y0+LONG_WING,X1-END_WING,Y1-LONG_WING)
    x0,y0,x1,y1 = court
    quad = rectangle((X0,Y0,X1,Y1))
    mesh = garden.Mesh()
    mesh.prism(rectangle(court),-.24,-.022,'tile_floor')
    wing(mesh,quad[0],quad[1],corridor_depth=LONG_WING,inward=Vector((0,1)),collision=collision)
    wing(mesh,quad[2],quad[3],corridor_depth=LONG_WING,inward=Vector((0,-1)),collision=collision)
    wing(mesh,Vector((X0,y1)),Vector((X0,y0)),corridor_depth=END_WING,
         inward=Vector((1,0)),collision=collision)
    opening = (COURT_ENTRY_Y-y0-ENTRY_HALF_WIDTH,COURT_ENTRY_Y-y0+ENTRY_HALF_WIDTH)
    wing(mesh,Vector((X1,y0)),Vector((X1,y1)),corridor_depth=END_WING,
         inward=Vector((-1,0)),openings=(opening,),collision=collision)
    mesh.prism(rectangle((x1,COURT_ENTRY_Y-2.4,-192.03,COURT_ENTRY_Y+2.4)),
               -.25,-.015,'tile_floor')
    if not collision:
        connected_roof(mesh,garden,court)
    model = mesh.object(scene, f'{JUNIOR} · 四翼与内院', palette)
    model.data.transform(Matrix.Diagonal((1/scale,1/scale,1,1)))
    model['layout_source'] = '第31版 630760440 · 独立回字形初中教学楼'
    if collision:
        model['collider_kind'] = 'real_structure'


def projected_plans(survey_map, projection):
    return {
        key: [ (projection @ Vector((east,north,0))).to_2d() for east,north in outline[:-1]]
        for key, kind, outline in json.loads(survey_map.read_text(encoding='utf-8-sig'))
        if key in (630760441, 630760442) and kind == 'BUILDING' and outline[0] == outline[-1]
    }


def surveyed_building(scene, garden, senior, ring, name, levels, grade, collision, palette):
    if garden.signed_area(ring) < 0:
        ring = ring[::-1]
    mesh = garden.Mesh()
    roofline = grade + levels*STOREY
    mesh.prism(ring,-.36,roofline,'brick')
    if not collision:
        for a,b in garden.edges(ring):
            senior.wall(garden,mesh,a,b,grade,levels)
        roof_center = senior.perimeter_roof(garden,mesh,ring,roofline+.09)
        mesh.polygon(roof_center,roofline+.92,'roof')
    obj = mesh.object(scene,name,palette)
    obj['layout_source'] = '按现场确认图所标原平面边线逐段建模'
    if collision:
        obj['collider_kind'] = 'real_structure'


def landmark_position(item, position, camera, target, walk, description, survey):
    values = dict(position=position, camera_pos=camera, camera_target=target, walk_pos=walk)
    item.update(description=description, survey=survey, **values)
    for key, (x, y, z) in values.items():
        item[f'blender_{key}'] = [x,-z,y]
    item.pop('verification', None)
    item.pop('ground_raycast', None)


def update_landmarks(data):
    landmarks = {item['id']: item for item in data['landmarks']}
    science = landmarks['old_science_hall']
    junior = dict(science,id='middle_school_teaching',name=JUNIOR)
    science['name'] = SCIENCE
    secondary = dict(science,id='l_shaped_teaching',name=L_TEACHING)
    landmark_position(science,[-158.10,.04,-35.267],[-128.1,19.0,-3.5],
                      [-158.1,8.0,-35.267],[-157.9,-.125,-19.4],
                      '庆龄广场侧的旧科学馆，沿确认图的折角轮廓建模。',
                      {'id':43,'map_version':31,'match':'图上明确标注','footprints':[630760441]})
    landmark_position(secondary,[-162.405,.04,-113.047],[-136.1,22.0,-91.4],
                      [-161.0,6.9,-111.5],[-155.8,-.11,-101.8],
                      '图书馆与校友楼之间的 L 形教学楼。',
                      {'map_version':31,'match':'图上明确标注','footprints':[630760442]})
    center = ((X0+X1)/2, -(Y0+Y1)/2)
    size = [round(X1-X0,2),round(Y1-Y0,2)]
    landmark_position(junior,[center[0],GRADE,center[1]],[-180.5,37.5,8.5],
                      [center[0],4.4,center[1]],[-208.0,-.022,-22.3],
                      '庆龄广场旁的回字形初中教学楼，四翼围合露天内院，东侧首层门廊接校道。',
                      {'map_version':31,'match':'现场红框 · 第31版校验尺度',
                       'reference_footprints':[630760440],'size_m':size})
    data['landmarks'].remove(landmarks['zhinan_hall'])
    data['landmarks'].insert(data['landmarks'].index(science),junior)
    data['landmarks'].insert(data['landmarks'].index(science)+1,secondary)
    data['local_revision']['middle_school_placement'] = {
        'reference':'第31版确认定位图及最新回字形标注',
        'center_xz_m':list(center),'wall_footprint_m':size,
        'court_m':[round(size[0]-2*END_WING,2),round(size[1]-2*LONG_WING,2)],
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('assets',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('survey',type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    args.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    codec = import_module('compact-campus-glb')
    layout = import_module('relocate-qingling-square')
    editor = import_module('refine-academy-waterfront')
    export = import_module('export-v50-academies').export_scene
    projection = import_module('export-v50-academies').survey_transform()
    garden = import_module('v50-garden')
    senior = import_module('v50-senior-halls')
    data = json.loads((args.assets/'landmarks.json').read_text())
    plans = projected_plans(args.survey,projection)
    for path, collision in ((VISUAL,False),(COLLIDER,True)):
        document, raw = codec.read_glb(args.assets/path)
        correct_legacy(document,collision,layout)
        scene = bpy.data.scenes.new(JUNIOR)
        palette = None if collision else materials(garden)
        build_middle_school(scene,garden,collision,data['horizontal_scale'],palette)
        surveyed_building(scene,garden,senior,plans[630760441],SCIENCE,4,GRADE,collision,palette)
        surveyed_building(scene,garden,senior,plans[630760442],L_TEACHING,3,GRADE,collision,palette)
        with TemporaryDirectory() as scratch:
            patch = Path(scratch)/'courtyard.glb'
            export(scene,patch,collider=collision)
            addon,payload = codec.read_glb(patch)
            raw = editor.add_supplement(document,raw,addon,payload,codec)
        document,raw = codec.compact(document,raw)
        target = args.output/path
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(codec.write_glb(document,raw))
    update_landmarks(data)
    (args.output/'landmarks.json').write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n')
    print('Built the courtyard school, the surveyed old science hall and the L-shaped teaching block.')


if __name__ == '__main__':
    main()
