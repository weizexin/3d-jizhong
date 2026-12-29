"""Refit the small ball gym against the photographed entrance.

Run under Blender with: --python refine-small-ball-gym.py -- SOURCE_ASSETS NEW_ASSETS SCRIPTS
Produces only the modern visual pack, campus collision pack, and entrance pose.
"""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import cos, pi, sin, sqrt
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Matrix, Vector


MODERN = Path('zones/zone_02_campus_modern.glb')
COLLIDER = Path('colliders/campus_collider.glb')
MAIN = 'O6 · 小球馆'
DETAIL = MAIN + ' · 细部'
FACADE = '45 小球馆 · 带玻璃雨棚的门廊'
STEPS = '45 小球馆 · 门前三级石阶'
FRONT = -254.28
PLINTH = .42
DOOR_LOW, DOOR_HIGH = -25.19, -18.68
FLOOR_LOW = -.104
COLORS = {
    'brick': ('砖红墙与壁柱', '#ad6656', .92, 0, 1),
    'stone': ('米灰花岗岩', '#c5bdaf', .87, 0, 1),
    'step': ('石阶浅灰饰面', '#bbb8b1', .87, 0, 1),
    'floor': ('门前暖红铺砖', '#ad8675', .92, 0, 1),
    'grout': ('门前砖缝', '#a39382', .92, 0, 1),
    'glass': ('窗格烟灰蓝玻璃', '#455363', .25, .20, 1),
    'glass_light': ('窗格映天空玻璃', '#60798a', .29, .15, 1),
    'door': ('茶黑玻璃门', '#363532', .25, .14, 1),
    'scroll': ('暖褐木匾', '#70482d', .69, 0, 1),
    'gold': ('匾额金字', '#e5bd61', .36, .30, 1),
    'metal': ('墨灰分格钢框', '#3c3f3e', .55, .26, 1),
    'canopy': ('雨棚夹胶玻璃', '#89a8a4', .20, .12, .48),
    'frame': ('雨棚浅灰钢框', '#9caca7', .52, .30, 1),
    'eave': ('青绿檐底', '#4a7569', .82, .08, 1),
    'roof': ('青灰金属屋面', '#526e60', .75, .12, 1),
    'roof_rib': ('深青绿屋脊和压条', '#40564c', .77, .14, 1),
}


def materials(geometry, academy):
    palette = {}
    for key, (label, tone, roughness, metallic, alpha) in COLORS.items():
        rgb = tuple(geometry.linear(int(tone[start:start+2], 16)/255) for start in (1, 3, 5))
        rgba = (*rgb, alpha)
        material = bpy.data.materials.new('小球馆 · ' + label)
        material.use_nodes = True
        material.diffuse_color = rgba
        shader = material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value = rgba
        shader.inputs['Roughness'].default_value = roughness
        shader.inputs['Metallic'].default_value = metallic
        shader.inputs['Alpha'].default_value = alpha
        if alpha < 1:
            material.surface_render_method = 'BLENDED'
        if key == 'brick':
            texture = material.node_tree.nodes.new('ShaderNodeTexImage')
            texture.image = academy.image_for_finish('小球馆 · 墙体赤陶砖', rgba, academy.BRICK)
            material.node_tree.links.new(texture.outputs['Color'], shader.inputs['Base Color'])
        palette[key] = material
    return palette


def box(mesh, x0, x1, y0, y1, z0, z1, material):
    plan = [Vector((x, y)) for x, y in ((x0,y0), (x1,y0), (x1,y1), (x0,y1))]
    mesh.prism(plan, z0, z1, material)


def face(mesh, points, material):
    # Front surfaces face the approach on the +X side.
    mesh.face([(x,y,z) for x,y,z in points], material)


def port_window(mesh, center, level, radius):
    plane = FRONT-.055
    rim = FRONT+.023
    for i in range(36):
        p, q = i*2*pi/36, (i+1)*2*pi/36
        offset = lambda x, a, r: (x, center+cos(a)*r, level+sin(a)*r)
        face(mesh, [(plane,center,level),offset(plane,p,radius),offset(plane,q,radius)], 'glass')
        face(mesh, [offset(rim,p,radius-.033),offset(rim,p,radius+.014),
                    offset(rim,q,radius+.014),offset(rim,q,radius-.033)], 'metal')
        face(mesh, [offset(plane,p,radius),offset(rim,p,radius),
                    offset(rim,q,radius),offset(plane,q,radius)], 'metal')


def entrance_end_wall(mesh):
    left, right = DOOR_HIGH, -11.49
    center, radius = -14.69, .55
    box(mesh, FRONT-.65, FRONT, left, right, .23, .72, 'stone')
    bottoms = (.72, 3.41, 6.34)
    tops = (3.41, 6.34, 10.94)
    for lo, hi, level in zip(bottoms, tops, (1.71,4.92,8.63)):
        box(mesh, FRONT-.46, FRONT, left, center-radius, lo, hi, 'brick')
        box(mesh, FRONT-.46, FRONT, center+radius, right, lo, hi, 'brick')
        for step in range(24):
            a = step*2*radius/24-radius
            b = (step+1)*2*radius/24-radius
            za, zb = sqrt(max(0,radius**2-a*a)), sqrt(max(0,radius**2-b*b))
            face(mesh, [(FRONT,center+a,lo),(FRONT,center+b,lo),
                        (FRONT,center+b,level-zb),(FRONT,center+a,level-za)], 'brick')
            face(mesh, [(FRONT,center+a,level+za),(FRONT,center+b,level+zb),
                        (FRONT,center+b,hi),(FRONT,center+a,hi)], 'brick')
        port_window(mesh,center,level,radius)


def window_grid(mesh, a, b, low, high, columns, rows, *, door=False):
    x = FRONT-.48 if door else FRONT-.37
    frame = .055 if door else .073
    for j in range(rows):
        for i in range(columns):
            y0, y1 = a + (b-a)*i/columns, a + (b-a)*(i+1)/columns
            z0, z1 = low + (high-low)*j/rows, low + (high-low)*(j+1)/rows
            pane = 'door' if door else 'glass_light' if (i+j*3)%7 in (1, 4) else 'glass'
            box(mesh,x-.035,x,y0+frame/2,y1-frame/2,z0+frame/2,z1-frame/2,pane)
    for i in range(columns+1):
        y = a+(b-a)*i/columns
        box(mesh,x-.026,x+.092,y-frame/2,y+frame/2,low-frame/2,high+frame/2,'metal')
    for j in range(rows+1):
        z = low+(high-low)*j/rows
        box(mesh,x-.022,x+.093,a-frame/2,b+frame/2,z-frame/2,z+frame/2,'metal')
    if door:
        center=(a+b)/2
        for offset in (-.19,.19):
            y = center+offset
            box(mesh,x+.088,x+.15,y-.024,y+.024,1.23,1.55,'frame')


def facade_geometry(geom):
    mesh = geom.Mesh()
    y0, y1 = -42.46, -11.50
    box(mesh,-256.16,FRONT+.16,y0,y1,.23,.72,'stone')
    box(mesh,FRONT-.43,FRONT+.055,y0,DOOR_HIGH,4.21,4.77,'stone')
    # The wall and the roof's eave use the measured bar heights on the existing shell.
    box(mesh,-256.15,-252.997,-42.78,-11.19,10.94,11.56,'eave')
    box(mesh,FRONT-.68,FRONT+.065,y0,y1,10.20,10.94,'stone')

    divisions = [-42.44,-38.04,-33.62,-29.20,DOOR_LOW,DOOR_HIGH]
    for i, (a, b) in enumerate(zip(divisions, divisions[1:])):
        box(mesh,-256.01,FRONT+.105,a-.03,a+.47,.67,10.21,'brick')
        if i == len(divisions)-2:
            continue
        start,end = a+.49,b-.029
        window_grid(mesh,start,end,4.77,10.15,4,5)
        pane=(end-start)/4
        for column in (0,2):
            u=start+pane*column+.054
            v=u+pane-.108
            hinge,base=6.90,6.13
            x0,x1=FRONT-.33,FRONT+.04
            face(mesh,[(x1,u,base),(x1,v,base),(x0,v,hinge),(x0,u,hinge)],'glass_light')
            box(mesh,x1-.025,x1+.05,u,v,base-.022,base+.026,'metal')
            for edge in (u,v):
                geom.beam(mesh,(x0,edge,hinge),(x1,edge,base),.04,.048,'metal')
        # Banded, slightly inset sills at the foot of the tall glazed bays.
        box(mesh,FRONT-.47,FRONT+.060,start,end,4.75,4.84,'stone')
        box(mesh,FRONT-.52,FRONT+.025,start,end,.69,1.20,'brick')
        box(mesh,FRONT-.52,FRONT+.025,start,end,3.22,4.23,'brick')
        window_grid(mesh,start,end,1.2,3.22,4,2)

    # The reddish portal sits below the upper window, between pale stone jambs.
    window_grid(mesh,DOOR_LOW+.51,DOOR_HIGH-.43,4.77,10.15,6,5)
    for y in (DOOR_LOW+.48, DOOR_HIGH-.25):
        box(mesh,FRONT-.45,FRONT+.21,y-.13,y+.13,PLINTH,4.24,'stone')
    box(mesh,FRONT-.41,FRONT+.061,DOOR_LOW+.61,DOOR_HIGH-.38,3.56,4.22,'brick')
    window_grid(mesh,DOOR_LOW+.63,DOOR_HIGH-.40,PLINTH,3.54,6,4,door=True)
    entrance_end_wall(mesh)

    # Set the low canopy over the steps, with the outer edge pitched downward.
    back, fore = FRONT+.125, -251.37
    low, high = 3.74, 4.06
    a, b = DOOR_LOW-.17, DOOR_HIGH+.06
    for i in range(6):
        start,end = a+(b-a)*i/6,a+(b-a)*(i+1)/6
        face(mesh,[(back,start,high),(fore,start,low),(fore,end,low),(back,end,high)],'canopy')
    for i in range(7):
        y=a+(b-a)*i/6
        geom.beam(mesh,(back,y,high+.035),(fore,y,low+.035),.098,.094,'frame')
    for ratio in (0,.48,1):
        x,z=back+(fore-back)*ratio,high+(low-high)*ratio
        box(mesh,x-.048,x+.048,a-.037,b+.037,z-.066,z+.034,'frame')
    for y in (a+.21,b-.21):
        start,end=(back,y,3.67),(fore-.10,y,3.73)
        geom.beam(mesh,start,end,.10,.11,'frame')
        geom.tube(mesh,(back,y,4.52),(fore-.31,y,3.77),.031,'frame',sides=8)
    box(mesh,FRONT+.004,FRONT+.134,-17.71,-12.76,2.38,3.25,'scroll')
    box(mesh,FRONT+.118,FRONT+.153,-17.64,-12.83,2.41,2.443,'gold')
    box(mesh,FRONT+.118,FRONT+.153,-17.64,-12.83,3.183,3.214,'gold')
    return mesh


def mesh_uv(obj):
    layer=obj.data.uv_layers.new(name='RunningBond')
    for face_ in obj.data.polygons:
        normal = face_.normal
        axis = 1 if abs(normal.x) >= abs(normal.y) else 0
        for index in face_.loop_indices:
            point=obj.data.vertices[obj.data.loops[index].vertex_index].co
            layer.uv[index].vector=(point[axis]/1.92,point.z/.60)


def lettering(scene, material):
    font_path = Path('/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc')
    if not font_path.is_file():
        raise FileNotFoundError(font_path)
    curve = bpy.data.curves.new('小球馆 · 门匾字样','FONT')
    curve.body = '小 球 館'
    curve.font = bpy.data.fonts.load(str(font_path), check_existing=True)
    curve.align_x = curve.align_y = 'CENTER'
    curve.size = 1.84
    curve.extrude = .009
    curve.materials.append(material)
    obj = bpy.data.objects.new(curve.name,curve)
    scene.collection.objects.link(obj)
    axes=Matrix(((0,1,0),(0,0,1),(1,0,0))).transposed().to_4x4()
    obj.matrix_world=Matrix.Translation((FRONT+.144,-15.13,2.799)) @ axes
    obj['source_object'] = obj.name


def steps_geometry(geometry, physical):
    steps=geometry.Mesh()
    a,b=DOOR_LOW+.22,DOOR_HIGH-.13
    if physical:
        # A continuous grade keeps Rapier's capsule from catching opposing risers.
        box(steps,FRONT-.25,-252.98,a,b,-.155,.42,'step')
        face(steps,[(-252.98,a,.42),(-252.07,a,-.129),(-252.07,b,-.129),(-252.98,b,.42)],'step')
    else:
        for x, stop, height in ((FRONT-.25,-252.94,.42),(-252.94,-252.52,.245),(-252.52,-252.10,.070)):
            box(steps,x,stop,a,b,-.155,height,'step')
            box(steps,stop-.05,stop+.002,a,b,height-.031,height+.007,'stone')
    # Keep the brick apron under the existing raised campus route.
    x0,x1=-253.035,-250.62
    y0,y1=-42.1,-16.0
    if not physical:
        face(steps,[(x0,y0,FLOOR_LOW),(x1,y0,FLOOR_LOW),(x1,y1,FLOOR_LOW),(x0,y1,FLOOR_LOW)],'grout')
        for row in range(10):
            left=x0+(x1-x0)*row/10+.003
            right=x0+(x1-x0)*(row+1)/10-.003
            for col in range(97):
                y=y0+(col+(row%2)*.5)*.27+.003
                top=min(y1,y+.264)
                if top>y:
                    face(steps,[(left,y,FLOOR_LOW+.008),(right,y,FLOOR_LOW+.008),
                                (right,top,FLOOR_LOW+.008),(left,top,FLOOR_LOW+.008)],'floor')
    # The approach connects to the existing level apron at the north side.
    z0,z1=FLOOR_LOW,.025
    face(steps,[(x0,y1,z0),(x1,y1,z0),(x1,-14.90,z1),(x0,-14.90,z1)],'step')
    return steps


def remove_old_east(objects, palette):
    for obj in objects:
        original_names = [m.name for m in obj.data.materials]
        work=bmesh.new()
        work.from_mesh(obj.data)
        discard=[]
        for face_ in work.faces:
            name=original_names[face_.material_index]
            if name not in ('O6 · 浅灰','O6 · 基石','O6 · 窗'):
                continue
            if obj.get('source_object') == MAIN and name == 'O6 · 基石':
                continue
            vertices=[v.co for v in face_.verts]
            if min(p.x for p in vertices)>-256.25 and max(p.z for p in vertices)<10.97:
                discard.append(face_)
        if not discard:
            raise ValueError(f'No old front triangles selected in {obj.name}')
        print('REMOVE_EAST',obj.name,len(discard),flush=True)
        bmesh.ops.delete(work,geom=discard,context='FACES')
        work.to_mesh(obj.data)
        work.free()
        for i,name in enumerate(original_names):
            if name in ('O6 · 浅金黄', 'O6 · 金肋', 'O6 · 金影', 'O6 · 铁青'):
                key='roof' if name == 'O6 · 浅金黄' else 'roof_rib'
                obj.data.materials[i]=palette[key]
        obj.data.update()


def append_meshes(document, binary, extra, compact, helpers):
    supplement, payload = helpers.read_glb(extra)
    base_data = binary[8:]
    total = base_data + payload[8:]
    references = {table:len(document.get(table,())) for table in compact.ARRAYS}
    mapping = {table:{i:i+references[table] for i in range(len(supplement.get(table,())))}
               for table in compact.ARRAYS}
    for table in references:
        entries=supplement.get(table)
        if not entries:
            continue
        dest=document.setdefault(table,[])
        for item in entries:
            out=compact.rewrite(table,item,mapping)
            if table=='bufferViews':
                out['byteOffset']=out.get('byteOffset',0)+len(base_data)
            dest.append(out)
    for key in ('extensionsUsed','extensionsRequired'):
        if key in supplement:
            document[key]=sorted(set(document.get(key,()))|set(supplement[key]))
    scene=document['scenes'][document['scene']]
    scene['nodes'].extend(mapping['nodes'][i] for i in supplement['scenes'][supplement['scene']]['nodes'])
    document['buffers'][0]['byteLength']=len(total)
    reduced, binary=compact.compact(document,total)
    return compact.write_glb(reduced,binary)


def main():
    parser=ArgumentParser(description=__doc__)
    for name in ('source','destination','scripts'):
        parser.add_argument(name,type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0,str(args.scripts))
    geom=import_module('v50-garden')
    academy=import_module('academy-materials')
    helpers=import_module('rotate-heritage-halls')
    layout=import_module('relocate-qingling-square')
    compact=import_module('compact-campus-glb')
    args.destination.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=args.destination) as folder:
        folder=Path(folder)
        for relative,physical in ((MODERN,False),(COLLIDER,True)):
            original,binary=helpers.read_glb((args.source/relative).read_bytes())
            if physical:
                scene=bpy.data.scenes.new('Small ball gym step collision')
                palette=None
            else:
                indices={i for i in layout.nodes_in_scene(original) if layout.source(original,i) in (MAIN,DETAIL)}
                if len(indices)!=2:
                    raise ValueError('Expected two surveyed small ball gym shells')
                scene,objects=layout.embedded_meshes(helpers,original,binary,indices,folder/'survey-gym.glb')
                palette=materials(geom,academy)
                remove_old_east(objects,palette)
                layout.deactivate(original,indices)
                new=facade_geometry(geom).object(scene,FACADE,palette)
                new['layout_source']='小球馆用户实拍和第31版地图定位'
                mesh_uv(new)
                lettering(scene,palette['gold'])
            stairs=steps_geometry(geom,physical).object(scene,STEPS,palette)
            stairs['layout_source']='小球馆用户实拍和第31版地图定位'
            extra=layout.export_scene(scene,folder/relative.name,physical=physical)
            result=append_meshes(original,binary,extra,compact,helpers)
            target=args.destination/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:
                stream.write(result)
            print('OUTPUT',target,len(result),flush=True)
    poses={
        'walk_pos':[-251.23,-.129,21.65],
        'camera_pos':[-245.90,3.50,38.18],
        'camera_target':[-254.22,4.26,23.08],
        'description':'东侧入口设三级石阶和斜玻璃雨棚，红砖墙上有“小球馆”金字匾与一列圆窗。'
    }
    (args.destination/'小球馆入口.json').write_text(json.dumps(poses,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
