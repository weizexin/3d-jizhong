"""Place Alumni Hall and Muzhen Hall on their separate V31 footprints.

Blender --python align-v31-alumni-and-muzhen.py -- ASSETS OUTPUT SURVEY UPSTREAM
UPSTREAM is the original web export's assets directory. If necessary pass
--scripts and --heritage to use the local Blender helper and heritage bundle.
"""

from argparse import ArgumentParser
from hashlib import sha256
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector
from mathutils.geometry import tessellate_polygon


MODERN=Path('zones/zone_02_campus_modern.glb')
HERITAGE=Path('zones/zone_01_heritage_core.glb')
COLLIDER=Path('colliders/campus_collider.glb')
FOLIAGE=Path('zones/zone_03_foliage.glb')
TREE_MARKER='v31_alumni_muzhen_roots'
ALUMNI_ID=630760492
MUZHEN_ID=630760494
ALUMNI='校友楼 · 确认图楼体'
ADDITION='慕贞堂 · 确认图后部附体'
MUZHEN_ENTRY='慕贞堂 · 朝牌坊正门及石阶'
MUZHEN_FRONT=(0,0,1)
OBSOLETE={'西侧教学楼','西侧教学楼 · 建筑细部','校友楼 · 门前步道与台基','校友楼 · L形侧翼'}
ALUMNI_PALETTE={
    'stone':('校友楼 · 基础灰石','b0a993',.83),
    'wall':('校友楼 · 暖灰墙','b4a38d',.86),
    'trim':('校友楼 · 窗间线脚','c8bca5',.87),
    'frame':('校友楼 · 窗框','344541',.82),
    'glass':('校友楼 · 玻璃','427078',.25),
    'tile':('校友楼 · 青绿瓦','336b61',.61),
    'ridge':('校友楼 · 瓦檐及瓦陇','315b50',.68),
}
MUZHEN_PALETTE={
    'stone':('慕贞堂 · 门廊灰石','bdb19b',.84),
    'wall':('慕贞堂 · 门廊砖墙','a5604c',.85),
    'roof':('慕贞堂 · 门廊青瓦','2f685c',.57),
}


def source(node):
    return node.get('extras',{}).get('source_object',node['name'])


def rings(survey,export,scale):
    records={key:points for key,kind,points in json.loads(survey.read_text(encoding='utf-8-sig'))
             if kind=='BUILDING' and key in (ALUMNI_ID,MUZHEN_ID)}
    project=export.survey_transform()
    if any(len(points)!=9 or points[0]!=points[-1] for points in records.values()):
        raise ValueError('Expected closed, eight-corner footprints for both surveyed buildings')
    return {key:[scale*(project@Vector((*point,0))).xy for point in points[:-1]]
            for key,points in records.items()}


def palette(colors,garden):
    result={}
    for key,(name,code,roughness) in colors.items():
        material=bpy.data.materials.new(name)
        rgb=[garden.linear(int(code[i:i+2],16)/255) for i in (0,2,4)]
        material.diffuse_color=(*rgb,1)
        material.use_nodes=True
        shader=material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value=(*rgb,1)
        shader.inputs['Roughness'].default_value=roughness
        result[key]=material
    return result


def ccw(garden,ring):
    return list(ring if garden.signed_area(ring)>0 else reversed(ring))


def corners(alumni):
    roof=[]
    for i,p in enumerate(alumni):
        entering=(p-alumni[i-1]).normalized()
        leaving=(alumni[(i+1)%len(alumni)]-p).normalized()
        miter=Vector((entering.y+leaving.y,-entering.x-leaving.x))
        roof.append(p+miter*(.57/(1+entering.dot(leaving))))
    return roof


def vertex3(co,z):
    return Vector((co.x,co.y,z))


def surveyed_roof(mesh,plan):
    outline=corners(plan)
    wall_eave=14.48
    for a,b in zip(outline,outline[1:]+outline[:1]):
        mesh.face([vertex3(a,14.3),vertex3(b,14.3),vertex3(b,wall_eave),
                   vertex3(a,wall_eave)],'ridge')

    def elevation(p):
        distances=[]
        for a,b in zip(outline,outline[1:]+outline[:1]):
            edge=b-a
            t=max(0,min(1,(p-a).dot(edge)/edge.length_squared))
            distances.append((p-a-t*edge).length)
        return wall_eave+min(2.58,.51*min(distances))

    def at(p):
        return vertex3(p,elevation(p))

    # Keep a common station count across neighboring triangles, so both sides
    # of each tessellation edge share the same eave and slope coordinates.
    steps=max(3,ceil(max((p-q).length for p in outline for q in outline)/1.5))
    for triangle in tessellate_polygon([outline]):
        a,b,c=(outline[i] for i in triangle) if isinstance(triangle[0],int) else triangle
        grid={(j,k):at(a+(b-a)*(j/steps)+(c-a)*(k/steps))
              for j in range(steps+1) for k in range(steps+1-j)}
        for j in range(steps):
            for k in range(steps-j):
                pieces=[(grid[j,k],grid[j+1,k],grid[j,k+1])]
                if j+k+1<steps:
                    pieces.append((grid[j+1,k],grid[j+1,k+1],grid[j,k+1]))
                for face in pieces:
                    if (face[1]-face[0]).cross(face[2]-face[0]).z<0:
                        face=face[::-1]
                    mesh.face(face,'tile')


def build_alumni(scene,garden,plan,scale,collision):
    original=plan
    plan=ccw(garden,plan)
    mesh=garden.Mesh()
    mesh.prism(plan,-.24,.29,'stone')
    # The exact surveyed perimeter is shared by the modeled walls and collider.
    mesh.prism(plan,.29,14.3,'wall')
    if not collision:
        original_south={tuple(original[6]),tuple(original[7])}
        for a,b in zip(plan,plan[1:]+plan[:1]):
            length=(b-a).length
            along=(b-a)/length
            outward=Vector((along.y,-along.x))

            def tile(lo,hi,x0,x1,n0,n1,style):
                q=[a+along*x+outward*n for x,n in ((x0,n0),(x1,n0),(x1,n1),(x0,n1))]
                mesh.prism(q,lo,hi,style)

            for height in (0.30,3.61,7.08,10.55,14.19):
                tile(height,height+.15,.025,length-.025,0,.08,'trim')
            bays=max(1,round(length/3.34))
            south={tuple(a),tuple(b)}==original_south
            for story in range(4):
                low=.55+3.47*story
                for i in range(bays):
                    x=length*(i+.5)/bays
                    span=min(.78,length/(2.5*bays))
                    if south and story==0 and abs(x-length/2)<1.55:
                        continue
                    tile(low+.85,low+2.64,x-span,x+span,.008,.034,'frame')
                    tile(low+.927,low+2.565,x-span+.062,x+span-.062,.035,.06,'glass')
                    tile(low+.91,low+2.58,x-.018,x+.018,.061,.074,'frame')
                    tile(low+.82,low+.93,x-span-.10,x+span+.10,.015,.11,'stone')
            if south:
                x=length/2
                tile(.33,2.84,x-1.32,x+1.32,.008,.036,'frame')
                for side in (-1,1):
                    center=x+.64*side
                    tile(.37,2.74,center-.56,center+.56,.037,.067,'glass')
                tile(2.83,3.01,x-1.49,x+1.49,.029,.44,'trim')
        surveyed_roof(mesh,plan)
    obj=mesh.object(scene,ALUMNI,None if collision else palette(ALUMNI_PALETTE,garden))
    obj.data.transform(Matrix.Diagonal((1/scale,1/scale,1,1)))
    obj['layout_source']='第31版 630760492'
    if collision:
        obj['collider_kind']='real_structure'


def muzhen_dimensions(plan):
    a,b,c,d=plan[3:7]
    center=(a+b+c+d)/4
    width=((b-c).length+(a-d).length)/2
    depth=((a-b).length+(d-c).length)/2
    return center,width,depth


def muzhen_transform(plan,scale):
    # Keep the hall's original south porch parallel to the ceremonial gate.
    # The surveyed walls vary by just over one degree around the same axis.
    center,width,depth=muzhen_dimensions(plan)
    width_scale=width/22.56/scale
    depth_scale=depth/13.79/scale
    return [width_scale,0,0,0,
            0,1,0,0,
            0,0,depth_scale,0,
            center.x/scale+30.82*width_scale,-8.88,
            -center.y/scale+76.995*depth_scale,1]

def extract_hall(codec,layout,upstream,plan,scale,collision):
    document,raw=codec.read_glb(upstream)
    selected={index for index in layout.nodes_in_scene(document)
              if source(document['nodes'][index]).startswith('慕贞堂 · ')}
    if len(selected)!=(1 if collision else 7):
        raise ValueError('Expected the original Muzhen Hall walls, roof and details')
    transform=muzhen_transform(plan,scale)
    for index in selected:
        node=document['nodes'][index]
        if node.keys()&{'matrix','translation','rotation','scale'}:
            raise ValueError('Expected the original baked-coordinate heritage meshes')
        node['matrix']=transform
        node['extras']['layout_source']='第31版 630760494'
    layout.deactivate(document,set(range(len(document['nodes'])))-selected)
    return codec.compact(document,raw)


def build_muzhen_porch(scene,garden,ring,scale,collision):
    # Keep the small surveyed projection on the back of the main hall.
    a,b=ring[:2]
    q=ccw(garden,[a,b,ring[2],ring[7]])
    mesh=garden.Mesh()
    mesh.prism(q,-.24,.28,'stone')
    direction=(b-a).normalized()
    across=Vector((-direction.y,direction.x))
    for p in (a+.30*direction-.35*across,b-.30*direction-.35*across):
        square=[p+u*direction+v*across for u,v in ((-.17,-.17),(.17,-.17),(.17,.17),(-.17,.17))]
        mesh.prism(square,.28,3.35,'wall')
    mesh.prism(q,3.27,3.46,'stone')
    if not collision:
        ridge=(a+b+ring[2]+ring[7])/4
        top=vertex3(ridge,4.82)
        for m,n in zip(q,q[1:]+q[:1]):
            mesh.face([vertex3(m,3.46),vertex3(n,3.46),top],'roof')
    obj=mesh.object(scene,ADDITION,None if collision else palette(MUZHEN_PALETTE,garden))
    obj.data.transform(Matrix.Diagonal((1/scale,1/scale,1,1)))
    obj['layout_source']='第31版 630760494 北侧附体轮廓'
    if collision:
        obj['collider_kind']='real_structure'


def build_muzhen_entry(scene,garden,ring,scale,collision):
    center,_,depth=muzhen_dimensions(ring)
    south=center.y-depth/2
    mesh=garden.Mesh()

    def vertex(side,offset,height):
        return Vector((center.x+side*1.84,south+offset,height))

    def slope(sections):
        for (a,ha),(b,hb) in zip(sections,sections[1:]):
            mesh.face([vertex(-1,a,ha),vertex(1,a,ha),
                       vertex(1,b,hb),vertex(-1,b,hb)],'stone')
            for side in (-1,1):
                profile=[vertex(side,a,-.23),vertex(side,b,-.23),
                         vertex(side,b,hb),vertex(side,a,ha)]
                mesh.face(profile if side==1 else profile[::-1],'stone')

    # The existing narrow road has a raised curved edge beside the new steps.
    # The approach crosses that edge on a single continuous grade.
    apron=[(-3.82,-.142 if collision else -.062),(-2.45,.008),(-1.64,.015)]
    if collision:
        slope(apron+[(-.85,.143),(.11,.314)])
    else:
        slope(apron)
        for start,end,top in ((-1.64,-1.18,.054),(-1.18,-.69,.123),
                              (-.69,-.25,.196),(-.25,.1,.282)):
            mesh.prism([vertex(side,y,0).xy for side,y in
                        ((-1,start),(1,start),(1,end),(-1,end))],-.22,top,'stone')
    obj=mesh.object(scene,MUZHEN_ENTRY,None if collision else palette({'stone':('慕贞堂 · 正门石阶','bdb19b',.84)},garden))
    obj.data.transform(Matrix.Diagonal((1/scale,1/scale,1,1)))
    obj['layout_source']='主正门与牌坊同向'
    if collision:
        obj['collider_kind']='real_structure'


def metadata(data,upstream,plans):
    alumni,= [entry for entry in data['landmarks'] if entry['id']=='alumni_hall']
    muzhen=next((entry for entry in data['landmarks'] if entry['id']=='muzhentang'),None)
    if muzhen is None:
        original=json.loads((upstream/'landmarks.json').read_text())
        muzhen=next(entry for entry in original['landmarks'] if entry['id']=='muzhentang')
        data['landmarks'].insert(data['landmarks'].index(alumni)+1,muzhen)
    def place(item,key,position,camera,target,walk,description):
        for name,values in [('position',position),('camera_pos',camera),('camera_target',target),('walk_pos',walk)]:
            a,b,c=values
            item[name]=values
            item['blender_'+name]=[a,-c,b]
        item['description']=description
        item['survey'].update(map_version=31,match='用户确认图同名轮廓',footprints=[key],
                              footprint_blender_xy=[[round(v,4) for v in p] for p in plans[key]],
                              projected_xy=[position[0],-position[2]],offset_m=0)
        item.pop('verification',None)
    place(alumni,ALUMNI_ID,[-110.3348,.29,-93.4262],[-138.4,27,-53.5],
          [-110.3,6.8,-93.4],[-107.2,-.145,-75],
          '位于慕贞堂西侧。楼体沿确认图的折线轮廓，近校道一端为主立面。')
    center,_,depth=muzhen_dimensions(plans[MUZHEN_ID])
    x=round(center.x,4)
    south=round(center.y-depth/2,4)
    place(muzhen,MUZHEN_ID,[-77.4152,.28,-77.0012],[x+7.0,10.1,-south+19],
          [x,4.7,-south], [x,-.061,-south+3.08],
          '位于校友楼东侧、正门牌坊中轴以西。双层柱廊和正门朝向与正门牌坊相同。')
    muzhen['entrance']={'position':[x,.314,-south],'forward':list(MUZHEN_FRONT)}
    muzhen['survey']['front_alignment']='与正门牌坊同向（Three +Z）'


def clear_foliage(original,result,rooms,geometry):
    if geometry is not None:
        sys.path.insert(0,str(geometry.resolve()))
    from shapely import MultiPoint, Polygon, box, union_all
    clip=import_module('clip-campus-boundary')
    codec=import_module('compact-campus-glb')
    layout=import_module('relocate-qingling-square')
    helpers=import_module('rotate-heritage-halls')
    graft=import_module('connect-heritage-gate').graft
    saved=original.read_bytes()
    doc,raw=helpers.read_glb(saved)
    if doc.get('extras',{}).get(TREE_MARKER):
        result.write_bytes(saved)
        return
    footprint=union_all([Polygon([tuple(p) for p in polygon]) for polygon in rooms.values()])
    exclusion=footprint.buffer(.60)
    keep=box(-5000,-5000,5000,5000).difference(exclusion)
    nodes=clip.scene_nodes(doc)
    source_scene=bpy.data.scenes.new('V31 pair original foliage')
    bpy.context.window.scene=source_scene
    bpy.ops.import_scene.gltf(filepath=str(original),loglevel=4)
    bpy.context.view_layer.update()
    cleaned=bpy.data.scenes.new('V31 pair foundation and eave clearance')
    counts=[]
    for obj in tuple(source_scene.objects):
        if obj.type!='MESH':
            continue
        _,prefix,tail=clip.mesh_name(obj).rpartition('Foliage_')
        if not prefix:
            continue
        bounds=MultiPoint([(obj.matrix_world@Vector(p)).xy for p in obj.bound_box]).convex_hull
        if not bounds.intersects(exclusion):
            continue
        mesh,stems,fragments=clip.trim_tree_batch(obj,keep)
        if mesh is None:
            continue
        clip.drop_node(doc,nodes[obj.name])
        if mesh.polygons:
            replacement=bpy.data.objects.new('校友楼和慕贞堂净空 · '+obj.name,mesh)
            for key,value in obj.items():
                replacement[key]=value
            replacement['source_object']=prefix+tail
            cleaned.collection.objects.link(replacement)
        counts.append((prefix+tail,stems,fragments))
        print('V31 BUILDINGS TREE',prefix+tail,stems,fragments,flush=True)
    doc.setdefault('extras',{})[TREE_MARKER]=counts
    original=helpers.write_glb(doc,raw)
    with TemporaryDirectory(dir=result.parent) as tmp:
        tmp=Path(tmp)
        if cleaned.objects:
            # Other new geometry may already have loaded the same materials.
            layout.existing_palette(cleaned,{m['name'] for m in doc['materials']})
            original=graft(helpers,original,layout.export_scene(cleaned,tmp/'trees.glb'))
        pending=tmp/'foliage.glb'
        pending.write_bytes(original)
        doc,raw=codec.compact(*codec.read_glb(pending))
        result.write_bytes(codec.write_glb(doc,raw))


def main():
    p=ArgumentParser(description=__doc__)
    for name in ('assets','output','survey','upstream'):
        p.add_argument(name,type=Path)
    p.add_argument('--scripts',type=Path,default=Path(__file__).resolve().parent)
    p.add_argument('--heritage',type=Path)
    p.add_argument('--foliage',type=Path)
    p.add_argument('--geometry',type=Path)
    args=p.parse_args(sys.argv[sys.argv.index('--')+1:])
    args.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(args.scripts.resolve()))
    codec=import_module('compact-campus-glb')
    editor=import_module('refine-academy-waterfront')
    layout=import_module('relocate-qingling-square')
    export=import_module('export-v50-academies')
    garden=import_module('v50-garden')
    data=json.loads((args.assets/'landmarks.json').read_text())
    scale=data['horizontal_scale']
    plans=rings(args.survey,export,scale)

    with TemporaryDirectory(dir=args.output.parent) as scratch:
        for rel in (MODERN,HERITAGE,COLLIDER):
            collision=rel==COLLIDER
            original=args.heritage if rel==HERITAGE and args.heritage else args.assets/rel
            doc,raw=codec.read_glb(original)
            names=OBSOLETE|{ALUMNI,ADDITION}
            doomed={i for i in layout.nodes_in_scene(doc) if source(doc['nodes'][i]) in names
                    or source(doc['nodes'][i]).startswith('慕贞堂 · ')}
            layout.deactivate(doc,doomed)
            if rel!=MODERN:
                hall,mesh=extract_hall(codec,layout,args.upstream/rel,plans[MUZHEN_ID],scale,collision)
                raw=editor.add_supplement(doc,raw,hall,mesh,codec)
            scene=bpy.data.scenes.new('V31 confirmed building pair')
            if rel!=HERITAGE:
                build_alumni(scene,garden,plans[ALUMNI_ID],scale,collision)
            if rel!=MODERN:
                build_muzhen_porch(scene,garden,plans[MUZHEN_ID],scale,collision)
                build_muzhen_entry(scene,garden,plans[MUZHEN_ID],scale,collision)
            target=Path(scratch)/rel.name
            export.export_scene(scene,target,collider=collision)
            added,payload=codec.read_glb(target)
            raw=editor.add_supplement(doc,raw,added,payload,codec)
            doc,raw=codec.compact(doc,raw)
            destination=args.output/rel
            destination.parent.mkdir(parents=True,exist_ok=True)
            result=codec.write_glb(doc,raw)
            destination.write_bytes(result)
            stats=data.get('export_stats',{}).get(rel.name)
            if stats is not None:
                stats.update(bytes=len(result),size_mb=round(len(result)/1048576,3),
                             size_mb_decimal=round(len(result)/1000000,3),
                             sha256=sha256(result).hexdigest())
            print('V31 BUILDINGS',rel,'removed prior nodes',len(doomed),'size',len(result),flush=True)
    if args.foliage:
        clear_foliage(args.foliage,args.output/FOLIAGE,plans,args.geometry)
    metadata(data,args.upstream,plans)
    (args.output/'landmarks.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__':
    main()
