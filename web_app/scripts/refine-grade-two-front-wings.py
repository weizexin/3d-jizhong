"""Refinish the Grade Two wing galleries. Blender arguments: <assets> <new-assets>."""

from argparse import ArgumentParser
import importlib
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


# Atlas-space endpoints of the rails transferred from the Grade One short
# galleries and of the original Grade Two long gallery rails.
SHORT_RUNS = (
    ((-196.853,-186.933),(-200.471,-186.810),False),
    ((-196.745,-184.441),(-200.392,-184.316),True),
    ((-231.914,-185.750),(-235.474,-185.632),False),
    ((-231.825,-183.029),(-235.517,-182.907),True),
)
LONG_RUNS = (
    ((-197.025,-198.583),(-196.601,-184.697)),
    ((-236.020,-197.305),(-235.596,-183.419)),
)
UP = Vector((0,0,1))
PALETTE = {
    'iron': ('黑漆钢栏', '292e30'),
    'brick_1': ('暗红清水砖', '9a5041'),
    'brick_2': ('红清水砖', 'a65948'),
    'brick_3': ('朱红清水砖', 'ae6150'),
    'mortar': ('浅灰砖缝', 'ae9184'),
    'skirt': ('米灰压顶石', 'b5ac9e'),
}


def guard(geometry, visible, collision, start, end, *, base, top, original_posts):
    a,b=Vector((*start,0)),Vector((*end,0))
    geometry.beam(collision,a+UP*top,b+UP*top,.085,top-base,'rail')
    pitch=(b-a).length/(original_posts-1)
    splits=ceil(pitch/.125)
    for i in range(original_posts-1):
        for step in range(1,splits):
            foot=a.lerp(b,(i+step/splits)/(original_posts-1))
            geometry.tube(visible,foot+UP*(base+.075),foot+UP*(top-.041),.011,'iron',6)


def brick_course(geometry, mesh, start, end, sign, *, bottom, top, depth):
    a,b=Vector(start),Vector(end)
    along=(b-a).normalized()
    outward=Vector((sign*along.y,-sign*along.x))
    center=(a+b)/2
    frame=geometry.Frame(center+outward*.049,outward)
    length=(b-a).length
    mesh.prism(frame.rect(0,0,length+.05,depth),bottom,top,'mortar')
    n=ceil((top-bottom)/.076)
    for row in range(n):
        z=bottom+row*(top-bottom)/n
        dz=(top-bottom)/n
        first=-length/2-.105*(row%2)
        for cell in range(ceil(length/.222)+1):
            x=first+.222*cell
            lo,hi=max(-length/2,x),min(length/2,x+.216)
            if hi-lo>.013:
                material=('brick_1','brick_2','brick_3')[(row*17+cell*23)%3]
                mesh.prism(frame.rect((lo+hi)/2,depth*.48,hi-lo,.026),z+.004,z+dz-.004,material)
    mesh.prism(frame.rect(0,.008,length+.07,depth+.044),top,top+.033,'skirt')


def build(geometry, scene, physics, palette):
    visible, collision=geometry.Mesh(),geometry.Mesh()
    for a,b,exterior in SHORT_RUNS:
        guard(geometry,visible,collision,a,b,base=4.218,top=5.275,original_posts=23)
        sign=1 if exterior else -1
        brick_course(geometry,visible,a,b,sign,bottom=4.196,top=4.324,depth=.17)
        if exterior:
            outward=Vector((0,.05))
            brick_course(geometry,visible,Vector(a)+outward,Vector(b)+outward,sign,
                         bottom=.593,top=1.39,depth=.18)
    for a,b in LONG_RUNS:
        guard(geometry,visible,collision,a,b,base=4.14,top=5.155,original_posts=22)
    view=visible.object(scene,'高二学堂前翼 · 清水砖墙与连廊护栏',palette)
    collider=collision.object(physics,'高二学堂前翼 · 连续栏杆碰撞')
    for obj in (view,collider):
        obj['layout_source']='v50 高一学堂短廊与高二原栏杆端柱；实拍红砖与黑色细直栏'


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('assets',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    exp=importlib.import_module('export-v50-academies')
    geo=importlib.import_module('v50-garden')
    lanxi=importlib.import_module('v50-lanxi')
    waterfront=importlib.import_module('refine-academy-waterfront')
    codec=importlib.import_module('compact-campus-glb')
    scene=bpy.data.scenes.new('高二前翼临空边')
    physics=bpy.data.scenes.new('高二前翼碰撞')
    palette={key:lanxi.material('学堂前翼 · '+name,tuple(geo.linear(int(value[i:i+2],16)/255) for i in (0,2,4)),.80)
             for key,(name,value) in PALETTE.items()}
    build(geo,scene,physics,palette)
    with TemporaryDirectory() as folder:
        for stage,path,collision in ((scene,waterfront.ACADEMY,False),(physics,waterfront.ACADEMY_COLLIDER,True)):
            addon=Path(folder)/path.name
            exp.export_scene(stage,addon,collider=collision)
            doc,raw=codec.read_glb(args.assets/path)
            patch,payload=codec.read_glb(addon)
            raw=waterfront.add_supplement(doc,raw,patch,payload,codec)
            doc,raw=codec.compact(doc,raw)
            target=args.output/path
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:
                stream.write(codec.write_glb(doc,raw))
    print('Two front wings, four short guard runs and two long guard runs.',flush=True)


if __name__=='__main__':
    main()
