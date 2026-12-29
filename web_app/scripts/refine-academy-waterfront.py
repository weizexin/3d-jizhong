"""Use the waterfront photographs to finish the school portals, bridge and library tower.

Run with Blender:
  --python scripts/refine-academy-waterfront.py -- <assets> <survey-shapes.json> <output.glb>
"""

from argparse import ArgumentParser
from copy import deepcopy
import importlib
import json
from math import ceil, cos, pi, sin
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector


PALETTE = {
    'stone': ('学堂正门浅灰石', 'bcbfba', .80),
    'stone_cool': ('学堂正门浅灰石侧面', 'a8afac', .84),
    'joint': ('学堂灰石分缝', '767e79', .86),
    'eave': ('学堂檐底暖黄木', 'c5a170', .79),
    'eave_light': ('学堂椽头浅金木', 'd6b68a', .78),
    'dark': ('学堂深灰窗框', '394445', .63),
    'glass': ('学堂正面深色窗玻璃', '465558', .28),
    'roof': ('高二学堂正门青瓦', '3f6355', .68),
    'tile': ('高二学堂正门瓦陇', '577867', .63),
    'ridge': ('高二学堂正门瓦脊', '25483d', .64),
    'wood': ('学堂正门浅棕木匾', 'a37251', .60),
    'gold': ('学堂正门金字', 'edc879', .43),
    'planter': ('兰溪湖桥侧花箱', '6b4940', .88),
    'planter_stone': ('高二学堂院前花池石缘', 'b5b2a5', .86),
    'earth': ('花池土色', '524034', .94),
    'leaf': ('兰溪湖花箱深红叶', '963343', .93),
    'leaf_light': ('兰溪湖花箱朱红叶', 'c14e5a', .88),
    'green': ('兰溪湖花箱深绿色叶', '385431', .92),
    'green_light': ('高二学堂低篱亮叶', '5a713d', .92),
    'bridge_joint': ('状元桥桥板细缝', '807265', .92),
    'library_stair': ('图书馆临水楼梯浅灰踏板', 'a8a8a0', .82),
    'library_steel': ('图书馆楼梯深灰栏杆', '353d3d', .59),
}

ACADEMY = Path('zones/academies_v50.glb')
ACADEMY_COLLIDER = Path('colliders/academies_v50_collider.glb')
CAMPUS_LAYER = '12  湖畔 · 教学区与场馆'


def exposed_stone(mesh, frame, x, y, bottom, top, width, depth):
    mesh.prism(frame.rect(x,y,width,depth),bottom,top,'stone')
    joint_width = .012
    for step in range(1, ceil((top-bottom)/.54)):
        z = bottom + step*.54
        if z >= top-.06:
            break
        mesh.prism(frame.rect(x,y+depth/2+.003,width,joint_width),z,z+.010,'joint')


def stepped_lintel(mesh, frame, x, front, spring, width):
    w = width / 2
    height, bevel, depth = .24, .31, .19
    points = [(-w,0),(-w+bevel,bevel),(w-bevel,bevel),(w,0)]
    # A single extrusion keeps the chamfer and horizontal head flush.
    shape = [(x+u,spring+v) for u,v in points]
    shape += [(x+u,spring+v+height) for u,v in reversed(points)]
    mesh.extrusion(frame, shape, front-depth, front, 'stone')


def entrance_frame(geometry, landmark, scale):
    x, _, z = landmark['entrance']['position']
    dx, _, dz = landmark['entrance']['forward']
    return geometry.Frame((x/scale,-z/scale),(dx,-dz))


def portal(geometry, scene, palette, landmark, scale, *, second_year):
    frame = entrance_frame(geometry,landmark,scale)
    label = '高二学堂' if second_year else '高一学堂'
    fabric = geometry.Mesh()
    # Land the outer pilasters between the original window bays.
    outer = 8.12 if second_year else 6.08
    inner = 3.14 if second_year else 3.68
    floor = .59 if second_year else .61
    top = 7.17 if second_year else 7.91
    face = -.02 if second_year else -.60
    # The door stays open. The pilasters sit on the jambs and masonry between windows.
    for side in (-1,1):
        for center in (side*inner, side*outer):
            exposed_stone(fabric,frame,center,face,.63,top,.47,.29)
            fabric.prism(frame.rect(center,face,.61,.38),floor,floor+.22,'stone_cool')
            fabric.prism(frame.rect(center,face,.58,.34),top-.19,top,'stone_cool')
        x_bay=side*(inner+outer)/2
        width=outer-inner-.46
        for lo,hi in ((floor+.21,1.44),(3.23,4.91 if not second_year else 4.62),(6.72 if second_year else 7.04,top-.13)):
            exposed_stone(fabric,frame,x_bay,face-.07,lo,hi,width,.19)
        stepped_lintel(fabric,frame,x_bay,face+.15,6.19 if second_year else 6.77,width+.07)
        fabric.prism(frame.rect(x_bay,face-.036,width+.12,.36),1.42,1.53,'stone_cool')
        # Align windows on a single glazing plane with a separate stone reveal.
        upper_sill = 4.90 if not second_year else 4.63
        upper_head = 6.71 if not second_year else 6.48
        for low, high in ((1.55,3.20),(upper_sill,upper_head)):
            glazing_y=face+.075
            fabric.prism(frame.rect(x_bay,glazing_y-.032,width,.084),low,high,'dark')
            for pane in range(3):
                u=x_bay+(pane-1)*width/3
                fabric.prism(frame.rect(u,glazing_y+.023,width/3-.056,.015),low+.044,high-.044,'glass')
            fabric.prism(frame.rect(x_bay,glazing_y+.044,width,.031),high-.38,high-.337,'dark')
    if second_year:
        # The borrowed original central stone surround was recessed. Continue its finish
        # up to the visible frontage, above the existing clear door and lobby floor.
        center_face = -.29
        fabric.prism(frame.rect(0,center_face,2*inner-.31,.22),3.41,4.83,'stone')
        fabric.prism(frame.rect(0,center_face,2*inner-.31,.22),6.47,top,'stone')
        stepped_lintel(fabric,frame,0,center_face+.16,6.18,2*inner-.63)
        # Upper windows follow the existing recess, with a sill at the new stone skin.
        fabric.prism(frame.rect(0,-1.16,2*inner-.49,1.99),4.74,4.84,'stone_cool')
        for u in (-2.78,2.78):
            fabric.prism(frame.rect(u,-1.02,.46,1.73),4.78,6.50,'stone_cool')
        fabric.prism(frame.rect(0,.025,3.80,.26),3.48,4.25,'wood')
        lettering(scene,frame,palette['gold'],'高 二 學 堂',.166,3.870,.94)
        fascia_y, fascia_z, fascia_w = .05, 7.36, 32.1
        fabric.prism(frame.rect(0,fascia_y,fascia_w,.72),fascia_z,fascia_z+.24,'eave')
        fabric.prism(frame.rect(0,fascia_y+.30,fascia_w,.24),fascia_z+.19,fascia_z+.28,'eave_light')
        for index in range(-32,33):
            fabric.prism(frame.rect(index*.479,fascia_y,.11,.58),fascia_z-.072,fascia_z+.08,'eave_light')
        roof_center=frame.point(0,-6.35,0)
        roof_frame=geometry.Frame(roof_center.xy,frame.front)
        geometry.roof(fabric,roof_frame,32.35,13.60,7.70,2.37)
        # The two teaching-row roofs follow their original aligned eaves.
        for depth_center, width, depth, rise in ((-32.15,75.86,19.48,1.79),(-62.84,72.04,16.64,1.67)):
            row_center=frame.point(0,depth_center,0)
            row_frame=geometry.Frame(row_center.xy,frame.front)
            geometry.roof(fabric,row_frame,width,depth,11.23,rise)
            for side in (-1,1):
                fabric.prism(row_frame.rect(0,side*(depth/2-.16),width-.28,.40),11.10,11.245,'eave')
                for i in range(-int(width/.96),int(width/.96)+1):
                    fabric.prism(row_frame.rect(i*.477,side*(depth/2-.13),.115,.39),11.068,11.148,'eave_light')
        landscape_bed(geometry,fabric,frame)
    else:
        fabric.prism(frame.rect(0,.285,5.32,.48),4.10,4.72,'wood')
        lettering(scene,frame,palette['gold'],'高 一 學 堂',.536,4.415,1.00)
    obj = fabric.object(scene,f'{label} · 实拍灰石门面细部',palette)
    obj['layout_source']='正门实拍；沿原建筑面与现有门洞定位'


def lettering(scene, frame, material, text, depth, z, size):
    font_path = Path('/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc')
    font = bpy.data.fonts.load(str(font_path), check_existing=True)
    curve = bpy.data.curves.new(text, 'FONT')
    curve.font, curve.body, curve.size = font, text, size
    curve.space_character = 1.36
    curve.align_x, curve.align_y, curve.extrude = 'CENTER', 'CENTER', .005
    curve.materials.append(material)
    label = '高二学堂' if '二' in text else '高一学堂'
    obj = bpy.data.objects.new(label + ' · 匾额金字', curve)
    obj['source_object'] = obj.name
    obj['source_collection'] = CAMPUS_LAYER
    scene.collection.objects.link(obj)
    obj.location = frame.point(0,depth,z)
    orientation = Matrix((-frame.right.to_3d(),Vector((0,0,1)),frame.front.to_3d())).transposed()
    obj.rotation_euler = orientation.to_euler()


def bed_outline(geometry, frame):
    center=frame.point(5.1,6.25,.025)
    return center,geometry.ring_shape(center.xy,(2.37,1.76),32)


def landscape_bed(geometry, mesh, frame):
    center,shape=bed_outline(geometry,frame)
    mesh.prism(shape,-.32,center.z+.18,'planter_stone')
    inner=geometry.ring_shape(center.xy,(2.22,1.61),32)
    mesh.prism(inner,center.z+.16,center.z+.198,'earth')
    rng=Random(35)
    for i in range(40):
        angle=i*2*pi/40
        point=center+Vector((2.0*cos(angle),1.42*sin(angle),.187))
        small_shrub(mesh,point,.30,.24,rng,('green','green_light'))
    for i in range(36):
        angle=i*2*pi/36
        point=center+Vector((1.46*cos(angle),1.01*sin(angle),.201))
        small_shrub(mesh,point,.24,.23,rng,('leaf','leaf_light','green'))
    for layer, radius in enumerate((.88,.70,.45)):
        for i in range(10):
            angle=i*pi/5
            point=center+Vector((radius*cos(angle),.83*radius*sin(angle),.24+layer*.22))
            small_shrub(mesh,point,.37,.48-layer*.07,rng,('green','green_light'))


def small_shrub(mesh, center, r, h, rng, tones):
    # Low, clustered leaf surfaces remain cheap across all four bridge runs.
    for i in range(12):
        angle = (i/12+rng.uniform(-.03,.03))*2*pi
        spread = r*rng.uniform(.27,1)
        pt = center + Vector((spread*cos(angle), spread*sin(angle), h*rng.uniform(.18,.68)))
        tangent = Vector((-sin(angle),cos(angle),0))*r*.42
        tip = center + Vector((r*.76*cos(angle), r*.76*sin(angle), h*rng.uniform(.62,1)))
        base = center.lerp(pt,.39)
        points = [base,pt+tangent,tip,pt-tangent]
        mesh.face(points,tones[i%len(tones)])
        mesh.face(points[::-1],tones[i%len(tones)])


def bridge_details(geometry, model, scene, palette, survey, projected):
    outline, center, arms, _ = model.segments(survey)
    axes = [arm.normalized() for arm in arms]
    corners = [model.central_corner(center,a,b) for a,b in model.pairs(axes)]
    mesh, rng = geometry.Mesh(), Random(29)

    def atlas(point, y):
        return projected @ Vector((point.x,point.y,y))

    for index, (arm,axis) in enumerate(zip(arms,axes)):
        side = model.left(axis)
        distance = model.crossing(center,arm,outline)
        ramp = min(arm.length-6,distance-1)
        outer = model.HALF_WIDTH
        corners_at_deck = (corners[index-1], corners[index])
        ramp_at_deck = tuple(center + axis*ramp + sign*side*outer for sign in (-1,1))
        end_at_deck = tuple(center+arm+sign*side*outer for sign in (-1,1))
        for ends, heights in (((corners_at_deck,ramp_at_deck),(.75,.75)),
                              ((ramp_at_deck,end_at_deck),(.75,0))):
            incoming,outgoing=ends
            lo,hi=heights
            length=(outgoing[0]-incoming[0]).length
            tracks=max(1,ceil(length/.38))
            for t in range(1,tracks):
                fraction=t/tracks
                y=lo+(hi-lo)*fraction+.007
                a,b=(atlas(p.lerp(q,fraction),y) for p,q in zip(incoming,outgoing))
                geometry.beam(mesh,a.lerp(b,.045),a.lerp(b,.955),.013,.004,'bridge_joint')
        count=max(2,int((ramp-4.8)/4.3))
        for i in range(count):
            at=4.25+(i+.5)*(ramp-4.65)/count
            for sign in (-1,1):
                place=center+axis*at+side*sign*(outer+.17)
                world=atlas(place,.97)
                direction=(atlas(place+axis,0)-atlas(place,0)).to_2d().normalized()
                frame=geometry.Frame(world.xy,(-direction.y,direction.x))
                mesh.prism(frame.rect(0,0,.85,.34),world.z,world.z+.20,'planter')
                mesh.prism(frame.rect(0,0,.77,.28),world.z+.19,world.z+.21,'earth')
                for j in range(3):
                    small_shrub(mesh,frame.point((j-1)*.25,0,world.z+.205),
                                .21,.29,rng,('leaf','leaf_light','green') if i%3 != 1 else ('green','leaf'))
    obj=mesh.object(scene,'状元桥 · 分缝与栏侧花箱',palette)
    obj['layout_source']='状元桥外望高二学堂、望两所学堂的实拍；桥轴与坡度使用第31版'


def library_details(geometry, library, scene, palette, survey, projected):
    ring=library.points_on_plan(survey,projected)
    base_a,a,b,base_b=[ring[i] for i in (4,5,6,8)]
    center=(a+b)/2
    outer=(center-(base_a+base_b)/2).normalized()
    hor=(b-a).normalized()
    width=(b-a).length
    depth=(center-(base_a+base_b)/2).length
    mesh=geometry.Mesh()

    def at(u,v,z):
        return Vector((center.x+hor.x*u+outer.x*v,center.y+hor.y*u+outer.y*v,z))

    # The six floor slabs and the gallery remain in place. Each short visible
    # run rises from its lake-side landing back into the existing stair tower.
    for level in range(5):
        z = library.PLINTH + library.TOWER_STOREY*level + .16
        flank = -1 if level%2 == 0 else 1
        for half in range(2):
            sign = flank if half == 0 else -flank
            start_v, end_v = (-.68,-depth+.85) if half == 0 else (-depth+.85,-.68)
            start_z=z+half*library.TOWER_STOREY/2
            steps=9
            u0,u1=sign*.15,sign*(width*.29)
            for i in range(steps):
                v0=start_v+(end_v-start_v)*i/steps
                v1=start_v+(end_v-start_v)*(i+1)/steps
                top=start_z+(i+1)*(library.TOWER_STOREY/(2*steps))
                box=[at(u,v,0).to_2d() for u,v in ((u0,v0),(u1,v0),(u1,v1),(u0,v1))]
                mesh.prism(box,top-.18,top,'library_stair')
            start=at(u0,start_v,start_z+.89)
            end=at(u0,end_v,start_z+library.TOWER_STOREY/2+.89)
            geometry.tube(mesh,start,end,.025,'library_steel',6)
            for t in (.08,.38,.68,.96):
                p=start.lerp(end,t)
                geometry.tube(mesh,p,p-Vector((0,0,.86)),.018,'library_steel',5)
        landing_v=-depth+.62
        corners = [at(u,v,0).to_2d() for u,v in (
            (-width*.30,landing_v-.24),(width*.30,landing_v-.24),
            (width*.30,landing_v+.41),(-width*.30,landing_v+.41))]
        mesh.prism(corners,z+library.TOWER_STOREY/2-.13,z+library.TOWER_STOREY/2,'library_stair')
    # The original joined mesh uses red solid blanks on the bottom and exposed
    # slab edges. This lip follows the tower's existing balconies.
    for level in (0,3,4,5):
        at_z=library.PLINTH+library.TOWER_STOREY*level+.142
        start,end=at(-width/2-.16,.43,at_z),at(width/2+.16,.43,at_z)
        geometry.beam(mesh,start,end,.052,.055,'library_stair')
    obj=mesh.object(scene,'图书馆 · 临水塔折返梯与层板',palette)
    obj['layout_source']='湖岸望图书馆实拍；沿第31版图书馆凸出塔楼的原范围'


def add_supplement(document, payload, addition, addon_payload, schema):
    keys=schema.ARRAYS
    offsets={key:len(document.get(key,[])) for key in keys}
    root=next(node for node in document['nodes'] if node['name']=='校园平面校准')
    schema.validate_static(addition,addon_payload)
    current_names={node['name'] for node in document['nodes']}
    if any(node['name'] in current_names for node in addition['nodes']):
        raise ValueError('Photographic details are already present')
    root['children'].extend(index+offsets['nodes'] for index in addition['scenes'][addition['scene']]['nodes'])
    raw=bytearray(payload)
    for table in keys:
        for entry in addition.get(table,[]):
            for container, key, target in schema.references(table,entry):
                container[key] += offsets[target]
            if table=='bufferViews':
                entry['byteOffset']=len(payload)+entry.get('byteOffset',0)
        if table in addition:
            document.setdefault(table,[]).extend(addition[table])
    for key in ('extensionsUsed','extensionsRequired'):
        document[key]=sorted(set(document.get(key,[])) | set(addition.get(key,[])))
    raw.extend(addon_payload)
    document['buffers'][0]['byteLength']=len(raw)
    return raw


def bridge_finish(doc):
    changes={'v31 · 桥面木板': ('状元桥浅暖灰桥面', [.37,.29,.23,1], .84),
             'v31 · 实木栏杆': ('状元桥暗灰栏边', [.094,.10,.093,1], .65)}
    used=set()
    for node in doc['nodes']:
        if node.get('extras',{}).get('source_object') not in {'v31 · 状元桥桥面与缓坡','v31 · 状元桥栏杆'}:
            continue
        for primitive in doc['meshes'][node['mesh']]['primitives']:
            source=doc['materials'][primitive['material']]
            if source['name'] not in changes:
                continue
            used.add(source['name'])
            mat=deepcopy(source)
            mat['name'], color, roughness=changes[source['name']]
            mat['pbrMetallicRoughness'].update(baseColorFactor=color,roughnessFactor=roughness)
            primitive['material']=len(doc['materials'])
            doc['materials'].append(mat)
    if used!=changes.keys():
        raise ValueError('Expected the original bridge materials')


def main():
    parser=ArgumentParser(description=__doc__)
    for name in ('assets','survey','output'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--collision-output', type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    exp=importlib.import_module('export-v50-academies')
    geo=importlib.import_module('v50-garden')
    lanxi=importlib.import_module('v50-lanxi')
    lib=importlib.import_module('v50-library')
    schema=importlib.import_module('compact-campus-glb')
    doc,binary=schema.read_glb(args.assets/ACADEMY)
    superseded_plaque = {'高一 · 木匾 · 网页','高一 · 金字 · 网页'}
    for node in doc['nodes']:
        if node.get('extras',{}).get('source_object') not in {'19 高一学堂 · v50','22 高二学堂 · v34'}:
            continue
        mesh = doc['meshes'][node['mesh']]
        kept = [part for part in mesh['primitives']
                if doc['materials'][part['material']]['name'] not in superseded_plaque]
        if len(mesh['primitives']) - len(kept) != 2:
            raise ValueError('Expected one original plaque and its lettering on each academy')
        mesh['primitives'] = kept
    data=json.loads((args.assets/'landmarks.json').read_text(encoding='utf-8'))
    landmarks={landmark['id']:landmark for landmark in data['landmarks']}
    scene=bpy.data.scenes.new('兰溪湖实拍细部')
    palette={key:lanxi.material(name,tuple(geo.linear(int(hex_color[i:i+2],16)/255) for i in (0,2,4)),
                                roughness) for key,(name,hex_color,roughness) in PALETTE.items()}
    portal(geo,scene,palette,landmarks['grade_one'],data['horizontal_scale'],second_year=False)
    portal(geo,scene,palette,landmarks['junior_academy'],data['horizontal_scale'],second_year=True)
    bridge_details(geo,lanxi,scene,palette,args.survey,exp.survey_transform())
    library_details(geo,lib,scene,palette,args.survey,exp.survey_transform())
    with TemporaryDirectory() as directory:
        path=Path(directory)/'waterfront.glb'
        exp.export_scene(scene,path)
        addon,payload=schema.read_glb(path)
        binary=add_supplement(doc,binary,addon,payload,schema)
    bridge_finish(doc)
    compact,payload=schema.compact(doc,binary)
    with args.output.open('xb') as stream:
        stream.write(schema.write_glb(compact,payload))

    if args.collision_output:
        scene=bpy.data.scenes.new('高二学堂院前花池碰撞')
        frame=entrance_frame(geo,landmarks['junior_academy'],data['horizontal_scale'])
        center,shape=bed_outline(geo,frame)
        mesh=geo.Mesh()
        mesh.prism(shape,-.32,center.z+.18,'collision')
        mesh.object(scene,'高二学堂 · 院前花池碰撞')
        doc,raw=schema.read_glb(args.assets/ACADEMY_COLLIDER)
        with TemporaryDirectory() as directory:
            path=Path(directory)/'planter.glb'
            exp.export_scene(scene,path,collider=True)
            addon,payload=schema.read_glb(path)
            raw=add_supplement(doc,raw,addon,payload,schema)
        compact,payload=schema.compact(doc,raw)
        with args.collision_output.open('xb') as stream:
            stream.write(schema.write_glb(compact,payload))


if __name__=='__main__':
    main()
