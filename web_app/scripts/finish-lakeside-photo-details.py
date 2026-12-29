"""Fit the boat-notch masonry, library roof rails and Qingling Hall trusses.

blender -b --python-use-system-env --python finish-lakeside-photo-details.py --     INPUT_ASSETS OUTPUT_ASSETS PROJECT_SCRIPTS

Only writes the two visual GLBs containing the new details. Existing water,
boat, walks, roofs and other mesh payloads are preserved by the GLB graft.
"""

from argparse import ArgumentParser
from collections import Counter
from importlib import import_module
import json
from math import ceil, cos, pi, sin
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.ops import linemerge


ACADEMIES = Path('zones/academies_v50.glb')
MODERN = Path('zones/zone_02_campus_modern.glb')
SURFACES = {
    'masonry': ('纪中号驳岸 · 黄褐砌石', (.43, .32, .19), .90),
    'joint': ('纪中号驳岸 · 石缝', (.27, .21, .14), .95),
    'coping': ('纪中号驳岸 · 浅色压顶', (.62, .52, .35), .84),
    'paving': ('纪中号驳岸 · 红棕滨水砖', (.34, .24, .17), .92),
    'post': ('纪中号驳岸 · 米白石柱', (.72, .68, .53), .84),
    'chain': ('纪中号驳岸 · 深灰柱链', (.12, .108, .086), .72),
    'library': ('图书馆 · 屋顶灰白钢栏', (.62, .62, .55), .56),
    'truss': ('庆龄堂 · 临湖暗灰钢桁架', (.40, .44, .43), .54),
    'truss_main': ('庆龄堂 · 临湖桁架主弦', (.31, .36, .355), .56),
    'support': ('庆龄堂 · 临湖檐口浅灰支座', (.53, .56, .536), .78),
}
SHORE_BRANCHES = (
    ((-236.6,110.891),(-229.993,109.009),(-226.097,108.016),(-223.344,108.070),
     (-220.721,107.311),(-218.127,105.642),(-217.830,104.890)),
    ((-202.120,111.530),(-201.203,113.710),(-200.574,119.089),
     (-200.658,123.813),(-200.294,125.510)),
)
LIBRARY_CURVE = (
    (-191.575,149.615),(-191.666,151.087),(-191.005,155.313),
    (-189.679,159.588),(-188.038,163.224),(-185.867,166.218),
    (-183.070,169.338),(-180.131,171.956),(-177.873,174.412),
    (-175.866,177.946),(-174.862,181.137),(-174.476,184.293),
    (-174.544,188.272),(-175.989,196.740),
)


def materials():
    result={}
    for key,(name,linear_rgb,roughness) in SURFACES.items():
        mat=bpy.data.materials.new(name)
        mat.diffuse_color=(*linear_rgb,1)
        mat.use_nodes=True
        shader=mat.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value=(*linear_rgb,1)
        shader.inputs['Roughness'].default_value=roughness
        if key in {'chain','library','truss','truss_main'}:
            shader.inputs['Metallic'].default_value=.30
        result[key]=mat
    return result


def xyz(point,z):
    return Vector((point[0],point[1],z))


def boundary(mesh, material_filter=None):
    edges=Counter()
    for poly in mesh.polygons:
        material=mesh.materials[poly.material_index].name
        if material_filter is not None and material_filter not in material:
            continue
        points=[tuple(round(value,3) for value in mesh.vertices[i].co.xy) for i in poly.vertices]
        for a,b in zip(points,points[1:]+points[:1]):
            if a!=b:
                edges[tuple(sorted((a,b)))]+=1
    ring=linemerge([edge for edge,n in edges.items() if n==1])
    if not (ring.geom_type=='LineString' and ring.is_ring):
        raise ValueError(f'Expected a single closed boundary, saw {ring.geom_type}')
    return Polygon(ring.coords)


def boat_shell(mesh):
    vertices=set()
    for poly in mesh.polygons:
        name=mesh.materials[poly.material_index].name
        if '风化板' in name or '船壳内侧' in name:
            vertices.update(poly.vertices)
    return MultiPoint([tuple(mesh.vertices[i].co.xy) for i in vertices]).convex_hull


def rounded_corners(points):
    values=[Vector(point) for point in points]
    rounded=[values[0]]
    for prior,current,nxt in zip(values,values[1:],values[2:]):
        begin=current.lerp(prior,.16)
        end=current.lerp(nxt,.16)
        for index in range(6):
            p=index/5
            rounded.append((1-p)**2*begin+2*p*(1-p)*current+p*p*end)
    rounded.append(values[-1])
    return LineString([tuple(point) for point in rounded])


class Curve:
    def __init__(self,line,inside):
        self.line=line
        p, out=self.sample(line.length/2)
        self.outward_sign=-1 if inside.covers(Point(p+out)) else 1

    def sample(self, distance):
        line=self.line
        start=Vector(line.interpolate(max(0,distance-.10)).coords[0])
        end=Vector(line.interpolate(min(line.length,distance+.10)).coords[0])
        along=(end-start).normalized()
        normal=Vector((-along.y,along.x))
        return Vector(line.interpolate(distance).coords[0]),normal

    def point(self,distance,offset=0):
        center,normal=self.sample(distance)
        return center+normal*offset*self.outward_sign


def strip(mesh,curve,start,end,inner,outer,base,top,material):
    points=[curve.point(s,n) for s,n in ((start,inner),(end,inner),(end,outer),(start,outer))]
    mesh.prism(points,base,top,material)


def stone_post(mesh, center):
    def octagon(radius):
        return [center+radius*Vector((cos(i*pi/4),sin(i*pi/4))) for i in range(8)]
    mesh.prism(octagon(.119),.45,.52,'coping')
    mesh.prism(octagon(.088),.52,.995,'post')
    mesh.prism(octagon(.108),.995,1.064,'coping')


def sagged_chain(garden,mesh,start,end):
    distance=(end-start).length
    drop=min(.15,distance*.11)
    previous=start
    for i in range(1,9):
        t=i/8
        p=start.lerp(end,t)
        p.z-=4*t*(1-t)*drop
        garden.tube(mesh,previous,p,.012,'chain',6)
        previous=p


def shoreline(scene,garden,water,shell,palette):
    mesh=garden.Mesh()
    proof=[]
    clearance=shell.buffer(.69)
    for reference in SHORE_BRANCHES:
        pieces=rounded_corners(reference).difference(clearance)
        runs=(pieces,) if pieces.geom_type=='LineString' else pieces.geoms
        line=max(runs,key=lambda segment:segment.length)
        fit=Curve(line,water)
        reach=line.length
        length_samples=[reach*i/ceil(reach/.38) for i in range(ceil(reach/.38)+1)]
        shore_error=max(water.boundary.distance(Point(fit.point(s))) for s in length_samples)
        if shore_error > .44 or reach<5:
            raise ValueError(f'Boat-notch wall does not match the existing bank: {shore_error:.3f} m')
        for a,b in zip(length_samples,length_samples[1:]):
            strip(mesh,fit,a,b,-.055,.25,.075,.377,'joint')
            strip(mesh,fit,a,b,-.092,.339,.375,.457,'coping')
        for course in range(2):
            count=ceil(reach/.49)
            for block in range(count):
                a=(block+course*.5)*reach/count+.010
                b=min(reach,(block+1+course*.5)*reach/count-.010)
                if b>a+.015:
                    strip(mesh,fit,a,b,-.075,.007,.104+course*.129,.222+course*.129,'masonry')
        for a,b in zip(length_samples,length_samples[1:]):
            apron=[fit.point(a,.31),fit.point(b,.31),fit.point(b,1.38),fit.point(a,1.38)]
            if Polygon(apron).intersects(shell.buffer(.18)):
                continue
            mesh.prism(apron,.174,.270,'paving')
        count=max(3,round(reach/1.83))
        poles=[fit.point(.21+(reach-.42)*i/count,.161) for i in range(count+1)]
        minimum=min(shell.distance(Point(p)) for p in poles)
        if minimum < .37:
            raise ValueError(f'Boat overlaps the stone posts: {minimum:.3f} m')
        for post in poles:
            stone_post(mesh,post)
        for a,b in zip(poles,poles[1:]):
            run=(b-a).normalized()*.070
            sagged_chain(garden,mesh,xyz(a+run,.880),xyz(b-run,.880))
        proof.append({'length_m':round(reach,3),'posts':len(poles),'shore_offset_m':round(shore_error,3),
                      'hull_clearance_m':round(minimum,3),
                      'ends_xy':[(round(x,3),round(y,3)) for x,y in (fit.point(0),fit.point(reach))]})
    obj=mesh.object(scene,'纪中号 · 缺口两翼弧形石驳岸与柱链',palette)
    obj['layout_source']='用户逸仙湖水面正视实拍、v31 湖岸模型及纪中号现版网格包络'
    return proof


def library_rail(scene,garden,roof,palette):
    curve=Curve(LineString(LIBRARY_CURVE),roof)
    mesh=garden.Mesh()
    post_base=16.159
    post_count=ceil(curve.line.length/1.83)
    segments=ceil(curve.line.length/.42)
    cross_error=max(roof.boundary.distance(Point(point)) for point in LIBRARY_CURVE)
    if cross_error>.11:
        raise ValueError(f'Library rail misses the measured roof edge: {cross_error:.3f} m')
    for index in range(post_count+1):
        point=curve.point(curve.line.length*index/post_count,.063)
        garden.tube(mesh,xyz(point,post_base),xyz(point,post_base+.50),.023,'library',8)
    for index in range(segments):
        a=curve.point(curve.line.length*index/segments,.063)
        b=curve.point(curve.line.length*(index+1)/segments,.063)
        garden.tube(mesh,xyz(a,post_base+.23),xyz(b,post_base+.23),.020,'library',6)
        garden.tube(mesh,xyz(a,post_base+.50),xyz(b,post_base+.50),.029,'library',8)
    obj=mesh.object(scene,'图书馆 · 临湖曲面屋顶栏杆',palette)
    obj['layout_source']='用户两张逸仙湖航拍、现版图书馆浅灰屋面边界；只补临水弧段'
    return {'length_m':round(curve.line.length,3),'post_count':post_count+1,
            'roof_edge_offset_m':round(cross_error,4),'post_base_elevation_m':post_base}


def trusses(scene,garden,facade,metadata,palette):
    gym=next(item for item in metadata['landmarks'] if item['id']=='qingling_gym')
    x,_,z=gym['position']
    frame=facade.Frame((x,-z))
    lattice=garden.Mesh()

    def frame_side(at,begin,end,span_count,bottom,top):
        for h in (bottom,top):
            garden.tube(lattice,at(begin,h),at(end,h),.083,'truss_main',8)
        spans=[begin+(end-begin)*index/span_count for index in range(span_count+1)]
        for index,p in enumerate(spans):
            p0,p1=at(p,bottom),at(p,top)
            garden.tube(lattice,p0,p1,.068 if index%4==0 else .039,'truss',8)
        for index,(a,b) in enumerate(zip(spans,spans[1:])):
            mid=(a+b)/2
            garden.tube(lattice,at(a,bottom),at(mid,top),.039,'truss',8)
            garden.tube(lattice,at(mid,top),at(b,bottom),.039,'truss',8)
            if index%4==0:
                garden.tube(lattice,at(a,top),at(b,bottom),.025,'truss',6)

    section=facade.Mesh(frame)
    for center in (-21.93,-10.98,0,10.98,21.93):
        section.box(26.24,26.63,center-.185,center+.185,12.77,14.658,'support')
    frame_side(lambda v,h:frame.point(26.680,v,h),-25.34,25.34,24,12.87,14.60)
    # The lake can see the return under the pool-side roof edge and the east portico.
    frame_side(lambda u,h:frame.point(u,25.94,h),2.0,24.73,10,14.44,15.51)
    section.box(26.640,26.712,-25.34,25.34,12.79,12.86,'support')
    for face,material in zip(section.faces,section.materials):
        lattice.face([section.vertices[i] for i in face],material)
    obj=lattice.object(scene,'庆龄堂 · 临湖檐口双面外露钢桁架',palette)
    obj['layout_source']='用户湖上实拍与庆龄堂前立面、原屋面实测内檐尺寸'
    return {'front_length_m':50.68,'front_clear_height_m':1.73,
            'front_bays':24,'return_length_m':22.73,'return_bays':10,
            'front_face_local_u_m':26.68,'front_roof_edge_local_u_m':29.14}


def named_meshes(doc,raw,path,layout,helper,labels):
    selected={i for i in layout.nodes_in_scene(doc) if layout.source(doc,i) in labels}
    if len(selected)!=len(labels):
        raise ValueError(f'Missing original source nodes from file: {labels}')
    _,objects=layout.embedded_meshes(helper,doc,raw,selected,path)
    return {obj.get('source_object',obj.name):obj.data for obj in objects}


def append_visuals(doc,raw,path,scene,helper,layout,graft):
    visual=layout.export_scene(scene,path,physical=False)
    addon,_=helper.read_glb(visual)
    existing={material['name'] for material in doc['materials']}
    doc['materials'].extend(m for m in addon['materials'] if m['name'] not in existing)
    return graft(helper,helper.write_glb(doc,raw),visual)


def main():
    cli=ArgumentParser(description=__doc__)
    for key in ('source','destination','scripts'):
        cli.add_argument(key,type=Path)
    args=cli.parse_args(sys.argv[sys.argv.index('--')+1:])
    if args.source.resolve()==args.destination.resolve():
        raise ValueError('Write to an independent candidate directory before integration')
    sys.path.insert(0,str(args.scripts.resolve()))
    garden=import_module('v50-garden')
    layout=import_module('relocate-qingling-square')
    helper=import_module('rotate-heritage-halls')
    graft=import_module('connect-heritage-gate').graft
    facade=import_module('refine-qingling-gym-facade')
    meta=json.loads((args.source/'landmarks.json').read_text())
    args.destination.mkdir(parents=True,exist_ok=False)
    proofs={}
    water_name='46 逸仙湖 · 水面'
    boat_name='回忆录 · 逸仙湖纪中号木船'
    library_name='06 图书馆 · 连续阅览楼与临水楼梯塔'
    with TemporaryDirectory(dir=args.destination) as folder:
        work=Path(folder)
        for relative in (ACADEMIES,MODERN):
            doc,raw=helper.read_glb((args.source/relative).read_bytes())
            if relative==ACADEMIES:
                selected=named_meshes(doc,raw,work/'sample.glb',layout,helper,
                                      {water_name,boat_name,library_name})
                water=boundary(selected[water_name])
                shell=boat_shell(selected[boat_name])
                roof=boundary(selected[library_name],'浅灰平屋面')
            scene=bpy.data.scenes.new('Photographic lakeside details')
            bpy.context.window.scene=scene
            palette=materials()
            if relative==ACADEMIES:
                proofs['boat_notch']=shoreline(scene,garden,water,shell,palette)
                proofs['library_roof']=library_rail(scene,garden,roof,palette)
            else:
                proofs['qingling_roof']=trusses(scene,garden,facade,meta,palette)
            new=append_visuals(doc,raw,work/'graft.glb',scene,helper,layout,graft)
            rendered=args.destination/relative
            rendered.parent.mkdir(parents=True,exist_ok=True)
            rendered.write_bytes(new)
    (args.destination/'湖岸照片核对.json').write_text(json.dumps(proofs,ensure_ascii=False,indent=2)+'\n')
    print('LAKESIDE_PHOTO_DETAILS',json.dumps(proofs,ensure_ascii=False),flush=True)


if __name__=='__main__':
    main()
