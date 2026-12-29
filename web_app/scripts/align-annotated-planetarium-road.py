"""Fit the marked bent road to the existing roundabout and upper Alumni Hall terrace."""

from argparse import ArgumentParser
from hashlib import sha256
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from shapely import LineString, Point

sys.path.insert(0,str(Path(__file__).resolve().parent))

MODERN=Path('zones/zone_02_campus_modern.glb')
COLLIDER=Path('colliders/campus_collider.glb')
LOW=.04
TOP=5.14
START_BLEND = ((-138.47,-76.22),(-135.41,-76.47),(-132.58,-77.65))
ASCENT = ((-132.58,-77.65),(-134.05,-66.7),(-133.24,-62.16),(-109.08,-51.19),
          (-80.53,-37.29),(-66.1,-30.2),(-62.22,-27.78),(-66.2,-24.0),(-81.25,-11.67),
          (-95.15,3.71),(-103.92,24.21),(-109.7,44.0),(-109.05,54.3),
          (-110.6,59.55),(-120.01,66.67))
CREST = (-110.6,59.55)
LEVEL = ((-120.01,66.67),(-127.32,82.77),(-130.98,93.76),(-134.63,107.67),
         (-137.4,113.0))
MAIN='定向图 · 天象馆绕弯上行至校训牌'
HEIGHT_TARGETS = ((0.,.04),(16.8,.36),(45.0,.88),(100.,2.13),(156.,3.33),(183.,4.59))
LEGACY={'庆龄广场 · 转盘至校训牌弯坡','庆龄广场 · 转盘至校训牌弯坡碰撞',
        '天象馆转盘 · 向校训牌接路斑马线','天象馆转盘 · 校训牌坡脚弧接'}
SURFACES={
    'asphalt':('定向图 · 校路铅灰沥青',(.177,.187,.173)),
    'edge':('定向图 · 绿化缓坡',(.233,.304,.117)),
    'crossing':('定向图 · 人行斑马短线',(.73,.749,.71)),
}


def path():
    points=[Vector(v) for v in (*START_BLEND[:-1],*ASCENT,*LEVEL[1:])]
    for _ in range(2):
        points=[points[0],*[p for a,b in zip(points,points[1:]) for p in (a.lerp(b,.25),a.lerp(b,.75))],points[-1]]
    return LineString([(v.x,v.y) for v in points])


def slope(distance,start,flat):
    start_run=distance-start
    if start_run <= 0:
        return LOW
    if distance>=flat:
        return TOP
    controls=[*HEIGHT_TARGETS,(flat-start,TOP)]
    for (a,z0),(b,z1) in zip(controls,controls[1:]):
        if a<=start_run<=b:
            return z0+(z1-z0)*(start_run-a)/(b-a)
    raise ValueError(f'Invalid road grade interpolation at {distance}')


def station(line,distance):
    p=line.interpolate(distance)
    a=line.interpolate(max(0.,distance-.39))
    b=line.interpolate(min(line.length,distance+.39))
    offset=Vector((a.y-b.y,b.x-a.x)).normalized()
    return Vector((p.x,p.y)),offset


def pave(scene,garden,template,physical,palette,line,start,flat):
    mesh=garden.Mesh()
    prev=None
    count=ceil(line.length/.65)
    # Long shoulders are blended into the lower site. Between buildings, the
    # shoulder is narrower so the previously confirmed building footprints stay clear.
    for i in range(count+1):
        distance=i*line.length/count
        current,lateral=station(line,distance)
        z=slope(distance,start,flat)
        verge=min(4.7,2.6+.34*z)
        boundary_z=TOP if distance>flat+4. else -.015
        if flat-12 < distance <= flat+4:
            q=(distance-(flat-12))/16
            boundary_z=LOW+(TOP-LOW)*q
        row=[(*(current+lateral*u),h) for u,h in ((-verge,boundary_z),(-2.13,z+.012),
                                                     (2.13,z+.012),(verge,boundary_z))]
        if prev:
            for band,key in enumerate(('edge','asphalt','edge')):
                a,b,c,d=prev[band],row[band],row[band+1],prev[band+1]
                mesh.face([a,b,c],key)
                mesh.face([a,c,d],key)
        prev=row
    mesh.object(scene,MAIN+('碰撞' if physical else ''),palette)
    if not physical:
        marks=garden.Mesh()
        at=start+13.1
        for j in range(7):
            u=(j-3)*.51
            points=[]
            for d,o in ((at-1.38,u-.155),(at+1.38,u-.155),(at+1.38,u+.155),(at-1.38,u+.155)):
                location,lateral=station(line,d)
                points.append((*(location+lateral*o),slope(d,start,flat)+.022))
            marks.face(points[:3],'crossing')
            marks.face([points[0],points[2],points[3]],'crossing')
        marks.object(scene,MAIN+' · 转盘接路斑马线',palette)


def palette_materials():
    result={}
    for label,(name,color) in SURFACES.items():
        m=bpy.data.materials.new(name)
        m.use_nodes=True
        shader=m.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value=(*color,1)
        shader.inputs['Roughness'].default_value=.86
        result[label]=m
    return result


def main():
    cli=ArgumentParser(description=__doc__)
    cli.add_argument('source',type=Path)
    cli.add_argument('output',type=Path)
    args=cli.parse_args(sys.argv[sys.argv.index('--')+1:])
    helper=import_module('rotate-heritage-halls')
    layout=import_module('relocate-qingling-square')
    garden=import_module('v50-garden')
    graft=import_module('connect-heritage-gate').graft
    codec=import_module('compact-campus-glb')
    line=path()
    start=line.project(Point(ASCENT[0]))
    flat=line.project(Point(CREST))
    if flat-start<=HEIGHT_TARGETS[-1][0]:
        raise ValueError('Upper grade start precedes the last rising control point')
    args.output.mkdir()
    metadata=json.loads((args.source/'landmarks.json').read_text())
    with TemporaryDirectory(dir=args.output) as temp:
        tmp=Path(temp)
        for rel,physical in ((MODERN,False),(COLLIDER,True)):
            original,raw=helper.read_glb((args.source/rel).read_bytes())
            selected={i for i in layout.nodes_in_scene(original) if layout.source(original,i) in LEGACY}
            if not selected:
                raise ValueError(f'Missing the initial ramp geometry in {rel}')
            layout.deactivate(original,selected)
            scene=bpy.data.scenes.new('Marked roundabout main road')
            bpy.context.window.scene=scene
            palette=None if physical else palette_materials()
            pave(scene,garden,original,physical,palette,line,start,flat)
            payload=layout.export_scene(scene,tmp/'overlay.glb',physical=physical)
            if not physical:
                added,_=helper.read_glb(payload)
                original['materials'].extend(added['materials'])
            joined=tmp/'joined.glb'
            joined.write_bytes(graft(helper,helper.write_glb(original,raw),payload))
            doc,bin_data=codec.compact(*codec.read_glb(joined))
            data=codec.write_glb(doc,bin_data)
            target=args.output/rel
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(data)
            metadata['export_stats'][rel.name].update(bytes=len(data),size_mb=round(len(data)/1048576,3),
                 size_mb_decimal=round(len(data)/1000000,3),sha256=sha256(data).hexdigest(),
                 objects=sum('mesh' in node for node in doc['nodes']),
                 faces=sum(doc['accessors'][v['indices']]['count']//3 for n in doc['meshes']
                           for v in n['primitives'] if 'indices' in v),materials_count=len(doc.get('materials',[])))
    samples=[[round(line.interpolate(i*line.length/90).x,3),
              round(line.interpolate(i*line.length/90).y,3),
              round(slope(i*line.length/90,start,flat)+.012,3)] for i in range(91)]
    metadata['local_revision']['qingling_square']['roundabout_to_motto_ramp']={
        'source':'用户第二张标注定向图，红线取样后吸附现有转盘与上层平台',
        'levels_m':[LOW,TOP],'level_start_blender':CREST,'road_width_m':4.26,
        'junction_xy_blender':CREST,'marked_flat_reference_xy_blender':ASCENT[-1],'centerline_blender':list(line.coords),
        'grade_samples_blender':samples,'length_m':round(line.length,2),
    }
    (args.output/'landmarks.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n')
    print('ANNOTATED_ROAD_PROFILE',round(start,3),round(flat,3),round(line.length,3),flush=True)


if __name__=='__main__':
    main()
