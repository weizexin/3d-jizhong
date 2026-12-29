"""Carry the library tower’s existing side guards to the rear of each platform.

Run under Blender with: --python complete-library-tower-guards.py -- SOURCE_GLB OUTPUT_GLB SURVEY_MAP SCRIPTS
"""

from argparse import ArgumentParser
from importlib import import_module
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector


LIBRARY = '06 图书馆 · 连续阅览楼与临水楼梯塔'
GUARDS = '06 图书馆 · 楼梯塔平台两侧回栏'
RAIL = '图书馆 · 深色细密金属栏杆'


def rail_run(mesh, geometry, start, end):
    supports = max(2, ceil((end-start).length/.115))
    for k in range(1,supports+1):
        toe = start.lerp(end,k/supports)
        geometry.tube(mesh,toe,toe+Vector((0,0,.93)),.013,'rail',5)
    for height in (.19,.90):
        offset = Vector((0,0,height))
        geometry.tube(mesh,start+offset,end+offset,.024,'rail',6)


def continuation(geometry, tower, heights):
    base_a, a, b, base_b = tower
    near, back = (a+b)/2, (base_a+base_b)/2
    outward, side = (near-back).normalized(), (b-a).normalized()
    depth, half = (near-back).length, (b-a).length/2
    if not (11 < depth < 14 and 3 < half < 3.5):
        raise ValueError('The tower plan no longer matches the aligned footprint')

    mesh=geometry.Mesh()
    for level,height in enumerate(heights):
        projects = level == 0 or level >= 3
        edge = half + (.14 if projects else -.22)
        # On the wider slabs the ends turn into the rear brick wall.
        rear = -depth + (.49 if projects else 1.01)

        def at(u,v):
            p = near+side*u+outward*v
            return Vector((p.x,p.y,height))

        for sign in (-1,1):
            terminal = at(sign*edge,rear)
            rail_run(mesh,geometry,at(sign*edge,-2.72),terminal)
            if projects:
                rail_run(mesh,geometry,terminal,at(sign*(half-.28),rear))
    return mesh


def main():
    parser=ArgumentParser(description=__doc__)
    for name in ('source','output','survey','scripts'):
        parser.add_argument(name,type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0,str(args.scripts))
    geometry=import_module('v50-garden')
    library=import_module('v50-library')
    projector=import_module('export-v50-academies')
    helper=import_module('rotate-heritage-halls')
    layout=import_module('relocate-qingling-square')
    graft=import_module('connect-heritage-gate').graft
    original=args.source.read_bytes()
    source,_=helper.read_glb(original)
    target,=(
        source['nodes'][index] for index in layout.nodes_in_scene(source)
        if layout.source(source,index)==LIBRARY
    )
    existing = {source['materials'][primitive['material']]['name']
                for primitive in source['meshes'][target['mesh']]['primitives']}
    if RAIL not in existing:
        raise ValueError('Expected the original front and side steel railing material')
    root,=(node for node in source['nodes'] if node['name']=='校园平面校准')
    x,y,z=root['scale']
    if (x,y,z)!=(1.078,1,1.078):
        raise ValueError('Unexpected campus calibration')
    ring=library.points_on_plan(args.survey,projector.survey_transform())
    tower=[ring[i] for i in (4,5,6,8)]
    heights=[library.PLINTH+library.TOWER_STOREY*i+.15 for i in range(6)]
    scene=bpy.data.scenes.new('Library tower platform return rails')
    material=bpy.data.materials.new(RAIL)
    obj=continuation(geometry,tower,heights).object(scene,GUARDS,{'rail':material})
    obj['layout_source']='第31版图书馆轮廓和原楼梯塔平台边缘'
    obj.data.transform(Matrix.Diagonal((x,z,y,1)))
    with TemporaryDirectory() as directory:
        addition=layout.export_scene(scene,Path(directory)/'library-guards.glb')
        output=graft(helper,original,addition)
    with args.output.open('xb') as out:
        out.write(output)
    print('LIBRARY_GUARDS',len(heights),'platforms',len(obj.data.polygons),'polygons',flush=True)


if __name__=='__main__':
    main()
