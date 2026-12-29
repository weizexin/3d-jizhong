"""Apply the court surfaces and roundabout crossings confirmed by new aerial photographs."""

from argparse import ArgumentParser
from copy import deepcopy
from importlib import import_module
import json
from math import cos, pi, sin
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
MODERN=Path('zones/zone_02_campus_modern.glb')
COLLIDER=Path('colliders/campus_collider.glb')
SCIENCE='旧科学馆旁篮球场'
PLANETARIUM='篮球场 · 弧线、罚球区与油漆区'
SCIENCE_PAINT=(.40,.111,.102,1)
SCIENCE_CYAN=(.103,.523,.509,1)
PLANETARIUM_BLUE=(.038,.31,.56,1)
CROSSINGS=(
    ('转盘往校训牌',(-132.58,-77.65),(-114.38,-47.4),7.2),
)


def surface_changes(doc, layout):
    material_ids={}
    expected=set()
    for index in layout.nodes_in_scene(doc):
        node=doc['nodes'][index]
        name=layout.source(doc,index)
        if name=='旧科学馆 · 天文台小教室课桌椅与讲台' and abs(node['translation'][2]+38.6) < .015:
            # The kit's local Y starts at the teaching wall rather than the room center.
            node['translation'][2] += 7.43/2
        if name==SCIENCE:
            replacements={'O6 · 球场绿':('旧科学馆篮球场 · 浅青铺面',SCIENCE_CYAN)}
        elif name.startswith(PLANETARIUM):
            replacements={'场地 · 海松绿硅胶':('天象馆旁篮球场 · 深蓝铺面',PLANETARIUM_BLUE)}
        else:
            continue
        expected.add(name)
        for part in doc['meshes'][node['mesh']]['primitives']:
            old=doc['materials'][part['material']]
            if old['name'] not in replacements:
                continue
            label,rgb=replacements[old['name']]
            if label not in material_ids:
                material=deepcopy(old)
                material['name']=label
                material['pbrMetallicRoughness']['baseColorFactor']=list(rgb)
                material_ids[label]=len(doc['materials'])
                doc['materials'].append(material)
            part['material']=material_ids[label]
    if len(expected)!=4 or len(material_ids)!=2:
        raise ValueError(f'Expected the science courts and three planetarium courts, got {expected}')


def ground_sampling(source,helper,layout,folder):
    doc,raw=helper.read_glb((source/COLLIDER).read_bytes())
    selected={i for i in layout.nodes_in_scene(doc) if layout.source(doc,i) in {
        '校内道路 · 第31版及高德核对','庆龄广场 · 转盘至校训牌弯坡碰撞'}}
    scene,objects=layout.embedded_meshes(helper,doc,raw,selected,folder/'road-only.glb')
    vertices=[]
    triangles=[]
    for obj in objects:
        obj.data.calc_loop_triangles()
        offset=len(vertices)
        vertices.extend(obj.matrix_world@v.co for v in obj.data.vertices)
        triangles.extend(tuple(index+offset for index in face.vertices) for face in obj.data.loop_triangles)
    bvh=BVHTree.FromPolygons(vertices,triangles,all_triangles=True)
    bpy.data.scenes.remove(scene)
    return bvh


def overlay(source,scene,garden,helper,layout,folder):
    colors={'key':('旧科学馆篮球场 · 砖红罚球区',SCIENCE_PAINT),
            'cross':('天象馆转盘 · 旧白标线',(.69,.73,.71,1)),
            'road':('天象馆转盘 · 灰色接缝铺面',(.179,.189,.173,1))}
    palette={}
    for key,(name,rgba) in colors.items():
        material=bpy.data.materials.new(name)
        material.use_nodes=True
        shader=material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value=rgba
        shader.inputs['Roughness'].default_value=.91
        palette[key]=material
    courts=garden.Mesh()
    align=import_module('align-old-science-courts')
    sports=import_module('v50-northwest-terrain')
    from types import SimpleNamespace
    for ring in align.plan()[0][:3]:
        center=sum(ring,Vector((0,0)))/len(ring)
        frame,length,width=sports.sports_frame(garden,SimpleNamespace(points=ring,center=center))
        for side in (-1,1):
            courts.polygon(frame.rect(side*(length*.457-width*.16),0.,width*.32,width*.34),.009,'key')
        radius=width*.118
        circle=[frame.point(radius*cos(i*pi/16),radius*sin(i*pi/16),.009).to_2d() for i in range(32)]
        courts.polygon(circle,.009,'key')
    courts.object(scene,'旧科学馆旁篮球场 · 实拍砖红罚球区',palette)
    crossings=garden.Mesh()
    samples={}
    ground=ground_sampling(source,helper,layout,folder)
    bpy.context.window.scene=scene
    for name,start,finish,distance in CROSSINGS:
        a,b=Vector(start),Vector(finish)
        direction=(b-a).normalized()
        center=a+direction*distance
        frame=garden.Frame(center,direction)
        heights=[]
        for i in range(7):
            p=[]
            valid=True
            for v in frame.rect((i-3)*.51,0,.31,2.67):
                hit,*_=ground.ray_cast(Vector((*v,5)),Vector((0,0,-1)),8.)
                if hit is None or abs(hit.z)>1.75:
                    valid=False
                    break
                heights.append(hit.z)
                p.append((v.x,v.y,hit.z+.016))
            if not valid:
                continue
            crossings.face([p[0],p[1],p[2]],'cross')
            crossings.face([p[0],p[2],p[3]],'cross')
        if len(heights)!=28:
            raise ValueError(f'{name}: expected 28 supported paint corners, got {len(heights)}')
        samples[name]={'center_blender_xy':list(center),'visual_surface_elevation_range_m':[min(heights),max(heights)]}
    crossings.object(scene,'天象馆转盘 · 向校训牌接路斑马线',palette)
    apron=garden.Mesh()
    curve=[Vector(p) for p in ((-138.47,-76.22),(-135.41,-76.47),(-132.58,-77.65),(-130.50,-74.21))]
    last=None
    for i,point in enumerate(curve):
        before=curve[max(0,i-1)]
        after=curve[min(len(curve)-1,i+1)]
        tangent=(after-before).normalized()
        lateral=Vector((-tangent.y,tangent.x))
        row=[]
        for mult in (-1,0,1):
            xy=point+lateral*(2.14*mult)
            hit,*_=ground.ray_cast(Vector((*xy,2)),Vector((0,0,-1)),5.)
            z=max(.047,hit.z+.017 if hit else .048)
            row.append((xy.x,xy.y,z))
        if last:
            for j in range(2):
                a,b,c,d=last[j],row[j],row[j+1],last[j+1]
                apron.face([a,b,c],'road')
                apron.face([a,c,d],'road')
        last=row
    apron.object(scene,'天象馆转盘 · 校训牌坡脚弧接',palette)
    return samples


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    helper=import_module('rotate-heritage-halls')
    layout=import_module('relocate-qingling-square')
    garden=import_module('v50-garden')
    graft=import_module('connect-heritage-gate').graft
    doc,raw=helper.read_glb((args.source/MODERN).read_bytes())
    surface_changes(doc,layout)
    args.output.mkdir()
    scene=bpy.data.scenes.new('Verified photographic road and court finish')
    bpy.context.window.scene=scene
    with TemporaryDirectory(dir=args.output) as directory:
        stage=Path(directory)
        crossings=overlay(args.source,scene,garden,helper,layout,stage)
        payload=layout.export_scene(scene,stage/'paint.glb')
        overlay_doc,_=helper.read_glb(payload)
        doc['materials'].extend(overlay_doc['materials'])
        target=args.output/MODERN
        target.parent.mkdir()
        target.write_bytes(graft(helper,helper.write_glb(doc,raw),payload))
    print('AERIAL_COURTS_AND_CROSSINGS',json.dumps(crossings,ensure_ascii=False),flush=True)


if __name__=='__main__':
    main()
