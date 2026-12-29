"""Refine the Alumni Hall entry from the courtyard photograph."""

from argparse import ArgumentParser
from importlib import import_module
from math import cos, pi, sin
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
MODERN=Path('zones/zone_02_campus_modern.glb')
PHYSICAL=Path('colliders/campus_collider.glb')
FLOOR=5.14
ENTRY=(-101.7,77.15)
STYLES={
    'stone': ('校友楼实拍 · 门廊浅灰石',(.53,.515,.459),.82),
    'brick': ('校友楼实拍 · 塔体红砖',(.54,.133,.093),.88),
    'tile': ('校友楼实拍 · 绿瓦',(.101,.243,.164),.73),
    'tile_ridge': ('校友楼实拍 · 深绿瓦垄',(.057,.154,.102),.74),
    'silver': ('校友楼实拍 · 银色字及窗框',(.49,.524,.52),.46),
    'curtain': ('校友楼实拍 · 窗后青绿色',(.064,.174,.157),.75),
    'metal': ('校友楼实拍 · 双球灯柱',(.47,.32,.157),.57),
    'white': ('校友楼实拍 · 乳白灯球',(.85,.85,.80),.42),
}


def palette():
    result={}
    for key,(label,rgb,roughness) in STYLES.items():
        material=bpy.data.materials.new(label)
        material.use_nodes=True
        material.diffuse_color=(*rgb,1)
        shader=material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value=(*rgb,1)
        shader.inputs['Roughness'].default_value=roughness
        result[key]=material
    return result


def sphere(mesh, center, radius):
    # Use the latitude rings from the isolated WorkBuddy globe component.
    rings = [[center+Vector((radius*sin(pi*k/8)*cos(pi*j/8),
                             radius*sin(pi*k/8)*sin(pi*j/8),
                             radius*cos(pi*k/8))) for j in range(16)] for k in range(1,8)]
    top,bottom=center+Vector((0,0,radius)),center-Vector((0,0,radius))
    for i in range(16):
        j=(i+1)%16
        mesh.face([top,rings[0][i],rings[0][j]],'white')
        for upper,lower in zip(rings,rings[1:]):
            mesh.face([upper[i],lower[i],lower[j],upper[j]],'white')
        mesh.face([bottom,rings[-1][j],rings[-1][i]],'white')


def twin_lamp(garden, mesh, frame):
    base=frame.point(-5.1,2.7,FLOOR)
    garden.tube(mesh,base,base+Vector((0,0,2.79)),.065,'metal',10)
    for side in (-1,1):
        root=base+Vector((0,0,2.43))
        middle=root+frame.right.to_3d()*side*.37+Vector((0,0,.33))
        tip=root+frame.right.to_3d()*side*.67+Vector((0,0,.15))
        garden.tube(mesh,root,middle,.038,'metal')
        garden.tube(mesh,middle,tip,.032,'metal')
        sphere(mesh,tip-Vector((0,0,.13)),.19)


def add_sign(scene, materials, facade):
    font=Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')
    if not font.exists():
        return
    # Positive Blender Z is up, and this facade faces south.
    for i,letter in enumerate('校友楼'):
        label=f'校友楼 · 竖排银字 {letter}'
        curve=bpy.data.curves.new(label,'FONT')
        curve.font=bpy.data.fonts.load(str(font),check_existing=True)
        curve.body=letter
        curve.size=1.28
        curve.align_x='CENTER'
        curve.extrude=.038
        obj=bpy.data.objects.new(label,curve)
        scene.collection.objects.link(obj)
        obj.matrix_world=Matrix.Translation(facade.point(10.1,.32,FLOOR+10.6-i*1.67)) @ Matrix.Rotation(pi/2,4,'X')
        curve.materials.append(materials['silver'])
        bpy.context.view_layer.objects.active=obj
        obj.select_set(True)
        bpy.ops.object.convert(target='MESH')
        obj['source_object']=obj.name
        obj.select_set(False)


def frontage(scene,garden,materials,physical):
    frame=garden.Frame(ENTRY,(-.039,-.999))
    mesh=garden.Mesh()
    mesh.prism(frame.rect(0,1.18,6.41,2.72),FLOOR-.19,FLOOR+.025,'stone')
    for u in (-2.73,2.73):
        mesh.prism(frame.rect(u,2.04,.48,.48),FLOOR,8.25,'stone')
        mesh.prism(frame.rect(u,2.04,.61,.61),8.18,8.32,'stone')
    mesh.prism(frame.rect(0,1.09,6.20,3.32),8.18,8.48,'stone')
    if not physical:
        mesh.prism(frame.rect(10.06,.02,2.05,.32),FLOOR+.12,20.92,'brick')
        mesh.prism(frame.rect(10.06,.12,2.18,.36),FLOOR,FLOOR+.56,'stone')
        # The earlier pale-wall block had a small side window below this canopy.
        # A paired glazed lobby and its stone surround make the entry legible.
        mesh.prism(frame.rect(0,.128,3.08,.17),FLOOR,FLOOR+2.61,'stone')
        for u in (-.68,.68):
            mesh.prism(frame.rect(u,.23,1.30,.033),FLOOR+.057,FLOOR+2.46,'curtain')
            mesh.prism(frame.rect(u,.255,.045,.04),FLOOR+.057,FLOOR+2.46,'silver')
        mesh.prism(frame.rect(0,.258,2.72,.037),FLOOR+2.40,FLOOR+2.456,'silver')
        roof_frame=frame.offset(0,1.06)
        # Four pitched faces, with a short ridge along the long facade dimension.
        rim=[roof_frame.point(x,y,8.45) for x,y in ((-3.43,-1.76),(3.43,-1.76),(3.43,1.76),(-3.43,1.76))]
        ridge=(roof_frame.point(-2.24,0,9.63),roof_frame.point(2.24,0,9.63))
        for indices in ((rim[0],rim[1],ridge[1],ridge[0]),(rim[1],rim[2],ridge[1]),
                        (rim[2],rim[3],ridge[0],ridge[1]),(rim[3],rim[0],ridge[0])):
            mesh.face(indices,'tile')
            mesh.face(indices[::-1],'tile')
        for side in (-1,1):
            for j in range(32):
                u=-3.4+j*.219
                a=roof_frame.point(u,side*1.76,8.49)
                b=roof_frame.point(max(-2.23,min(2.23,u*.667)),0,9.66)
                garden.tube(mesh,a,b,.022,'tile_ridge',6)
        garden.tube(mesh,*ridge,.052,'tile_ridge',8)
        twin_lamp(garden,mesh,frame)
        add_sign(scene,materials,frame)
    mesh.object(scene,'校友楼 · 实拍门廊和竖字'+('碰撞' if physical else ''),materials)


def merge(source, output, collision):
    helper=import_module('rotate-heritage-halls')
    layout=import_module('relocate-qingling-square')
    garden=import_module('v50-garden')
    graft=import_module('connect-heritage-gate').graft
    doc,raw=helper.read_glb(source.read_bytes())
    if not collision:
        for material in doc['materials']:
            base=material.get('pbrMetallicRoughness',{})
            if material['name']=='校友楼 · 暖灰墙':
                base['baseColorFactor']=[.485,.118,.084,1.]
            if material['name']=='校友楼 · 玻璃':
                base['baseColorFactor']=[.091,.196,.181,1.]
            if material['name']=='校友楼 · 窗框':
                base['baseColorFactor']=[.390,.418,.409,1.]
    scene=bpy.data.scenes.new('Alumni entrance')
    bpy.context.window.scene=scene
    frontage(scene,garden,None if collision else palette(),collision)
    output.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        payload=layout.export_scene(scene,Path(tmp)/'door.glb',physical=collision)
        if not collision:
            addition,_=helper.read_glb(payload)
            existing={m['name'] for m in doc['materials']}
            doc['materials'].extend(m for m in addition['materials'] if m['name'] not in existing)
        output.write_bytes(graft(helper,helper.write_glb(doc,raw),payload))


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    for path,physical in ((MODERN,False),(PHYSICAL,True)):
        merge(args.source/path,args.output/path,physical)


if __name__=='__main__':
    main()
