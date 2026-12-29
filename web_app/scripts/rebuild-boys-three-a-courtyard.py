"""Rebuild the surveyed boys' dorm nearest the third canteen around an open court.

Blender: --python rebuild-boys-three-a-courtyard.py -- ASSETS OUTPUT SURVEY
From a staging directory, pass --scripts pointing to web_app/scripts.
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


VISIBLE=Path('zones/academies_v50.glb')
COLLIDER=Path('colliders/academies_v50_collider.glb')
SOURCE='60 男生宿舍三区A座'
REFERENCE=-1
SIDE=39.0
WING=8.15
GROUND=31.82
FLOORS=6
STOREY=3.6
PASSAGE=3.6
EAVE=GROUND+FLOORS*STOREY+.26
SITE_REVISION='dorm_three_a_court'


class Plan:
    def __init__(self,survey,export,scale):
        records=json.loads(survey.read_text(encoding='utf-8-sig'))
        raw,=[p for i,k,p in records if i==REFERENCE and k=='DORM']
        if len(raw)!=5 or raw[0]!=raw[-1]:
            raise ValueError('Expected the confirmed four-corner A dorm outline')
        projection=export.survey_transform()
        ring=[scale*(projection@Vector((*p,0))).xy for p in raw[:-1]]
        self.outline=ring
        self.center=sum(ring,Vector((0,0)))/4
        # The third canteen's exported long facade runs along the campus X axis.
        self.east=Vector((1,0))
        self.north=Vector((0,1))

    def xy(self,u,v):
        return self.center+u*self.east+v*self.north

    def rect(self,southwest,northeast):
        x0,y0=southwest
        x1,y1=northeast
        return [self.xy(u,v) for u,v in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))]


def pitched_canopy(mesh,garden,plan,collision):
    half=SIDE/2
    court=half-WING
    outline=plan.rect((-half-.46,-half-.46),(half+.46,half+.46))
    inside=plan.rect((-court+.28,-court+.28),(court-.28,court-.28))
    ridge=[(a+b)/2 for a,b in zip(outline,inside)]

    def up(p,z):
        return Vector((p.x,p.y,z))

    for edge in range(4):
        j=(edge+1)%4
        c,d=ridge[edge],ridge[j]
        for border in (outline,inside):
            a,b=border[edge],border[j]
            face=[up(a,EAVE),up(b,EAVE),up(d,EAVE+2.82),up(c,EAVE+2.82)]
            if (face[1]-face[0]).cross(face[2]-face[0]).z<0:
                face.reverse()
            mesh.face(face,'roof')
            if collision:
                continue
            garden.beam(mesh,up(a,EAVE-.055),up(b,EAVE-.055),.17,.13,'roof')
            segments=ceil((b-a).length/.48)
            for part in range(1,segments):
                fraction=part/segments
                p=up(a.lerp(b,fraction),EAVE+.019)
                q=up(c.lerp(d,fraction),EAVE+2.839)
                ridge_width=(b-a).normalized().to_3d()*.026
                strip=[p-ridge_width,p+ridge_width,q+ridge_width,q-ridge_width]
                if (strip[1]-strip[0]).cross(strip[2]-strip[0]).z<0:
                    strip.reverse()
                mesh.face(strip,'tile')
        if not collision:
            garden.beam(mesh,up(c,EAVE+2.82),up(d,EAVE+2.82),.26,.20,'roof')


def build(scene,garden,dorms,plan,scale,collision):
    half=SIDE/2
    inner=half-WING
    opening=PASSAGE/2
    mesh=garden.Mesh()
    floors=[
        ((-half,-half),(half,-inner)),
        ((-half,inner),(half,half)),
        ((-half,-inner),(-inner,inner)),
        ((inner,-inner),(half,inner)),
    ]
    # The square ring sits on the existing terrace. Only the dorm's own site is paved.
    mesh.prism(plan.rect((-half,-half),(half,half)),GROUND-.53,GROUND+.036,'base')
    mesh.prism(plan.rect((-inner,-inner),(inner,inner)),GROUND+.036,GROUND+.042,'court')
    mesh.prism(plan.rect((-opening-.36,-half-.8),(opening+.36,-half)),GROUND-.22,GROUND+.034,'cap')
    for lo,hi in floors:
        mesh.prism(plan.rect(lo,hi),GROUND+STOREY,EAVE-.15,'brick')
        mesh.prism(plan.rect(lo,hi),EAVE-.15,EAVE,'cap')
    ground_edges=[
        ((-half,-half),(-opening,-inner)),
        ((opening,-half),(half,-inner)),
        *floors[1:],
    ]
    for lo,hi in ground_edges:
        mesh.prism(plan.rect(lo,hi),GROUND+.036,GROUND+STOREY,'brick')
    # The ground-level entrance continues through the south wing to the court.
    mesh.prism(plan.rect((-opening,-half),(opening,-inner)),GROUND+3.27,GROUND+STOREY,'cap')

    pitched_canopy(mesh,garden,plan,collision)
    palette=None
    if not collision:
        outside=plan.rect((-half,-half),(half,half))
        courtyard=plan.rect((-inner,-inner),(inner,inner))[::-1]
        for boundary in (outside,courtyard):
            for a,b in garden.edges(boundary):
                axis=(b-a).normalized()
                garden.beam(mesh,(a+axis*.015).to_3d()+Vector((0,0,GROUND+STOREY+.1)),
                            (b-axis*.015).to_3d()+Vector((0,0,GROUND+STOREY+.1)),
                            .14,.20,'cap')
                dorms.facade(garden,mesh,a,b,GROUND+STOREY,FLOORS-1,STOREY,entry=False)
                if abs((b-a).dot(plan.north)) < .01 and ((a+b)/2-plan.center).dot(plan.north)<0:
                    middle=(a+b)/2
                    for start,end in ((a,middle-axis*opening),(middle+axis*opening,b)):
                        dorms.facade(garden,mesh,start,end,GROUND,1,STOREY,entry=False)
                else:
                    dorms.facade(garden,mesh,a,b,GROUND,1,STOREY,entry=False)
        palette=dorms.make_palette(garden)
        for key,name,srgb in [('tile','瓦陇',(112,135,122)),('court','内院铺装',(168,162,147))]:
            material=bpy.data.materials.new(f'西北宿舍及周边建筑 · {name}')
            rgba=(*[garden.linear(channel/255) for channel in srgb],1)
            material.diffuse_color=rgba
            material.use_nodes=True
            shader=material.node_tree.nodes['Principled BSDF']
            shader.inputs['Base Color'].default_value=rgba
            shader.inputs['Roughness'].default_value=.85
            palette[key]=material
    obj=mesh.object(scene,SOURCE+(' · 碰撞' if collision else ' · 外观'),palette)
    obj.data.transform(Matrix.Diagonal((1/scale,1/scale,1,1)))
    obj['source_collection']=dorms.COLLECTION
    obj['survey_footprint']=REFERENCE
    obj['layout_source']='第31版确认图原址，方形回字楼与第三饭堂长边平行'
    if collision:
        obj['collider_kind']='real_structure'


def update_metadata(data,plan):
    record,=[i for i in data['landmarks'] if i['id']=='boys_three_a']
    def place(key,p,height):
        record[key]=[round(p.x,4),height,round(-p.y,4)]
        record['blender_'+key]=[record[key][0],-record[key][2],height]

    place('position',plan.center,GROUND)
    place('walk_pos',plan.xy(0,-SIDE/2-2.9),GROUND)
    place('camera_pos',plan.xy(29,-37),GROUND+35)
    place('camera_target',plan.center,GROUND+7.8)
    record['description']='最靠近第三饭堂的男生宿舍三区A座。红砖楼围合成正方形，南侧首层穿廊经上层广场连接饭堂，中间是露天内院。'
    record['survey']['match']='确认图原址；方形回字楼与第三饭堂长边平行'
    record['survey']['modeled_outer_dimensions_m']=[SIDE,SIDE]
    record['survey']['modeled_court_dimensions_m']=[round(SIDE-2*WING,2)]*2
    record['survey']['estimated_floors']=FLOORS
    record['survey']['offset_m']=round((Vector(record['survey']['projected_xy'])-plan.center).length,3)
    data.setdefault('local_revision',{})[SITE_REVISION]={
        'center_blender_xy':[round(v,4) for v in plan.center],
        'outer_blender_xy':[[round(v,4) for v in p] for p in plan.rect((-SIDE/2,-SIDE/2),(SIDE/2,SIDE/2))],
        'outer_side_m':SIDE,'open_courtyard_side_m':round(SIDE-2*WING,2),
        'entrance_clear_width_m':PASSAGE,'ground_m':GROUND,
        'orientation_reference':'third_canteen',
    }


def main():
    parser=ArgumentParser(description=__doc__)
    for name in ('assets','output','survey'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--scripts',type=Path,default=Path(__file__).resolve().parent)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    args.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(args.scripts.resolve()))
    garden=import_module('v50-garden')
    dorms=import_module('v50-northwest-dorms')
    codec=import_module('compact-campus-glb')
    layout=import_module('relocate-qingling-square')
    editor=import_module('refine-academy-waterfront')
    export=import_module('export-v50-academies')
    data=json.loads((args.assets/'landmarks.json').read_text())
    scale=data['horizontal_scale']
    plan=Plan(args.survey,export,scale)
    with TemporaryDirectory(dir=args.output.parent) as scratch:
        for relative,collision in ((VISIBLE,False),(COLLIDER,True)):
            doc,raw=codec.read_glb(args.assets/relative)
            matches={i for i in layout.nodes_in_scene(doc)
                     if doc['nodes'][i]['name'].startswith(SOURCE+' · ')}
            if len(matches)!=1:
                raise ValueError(f'Expected isolated {SOURCE}: {relative}')
            layout.deactivate(doc,matches)
            scene=bpy.data.scenes.new(SOURCE)
            build(scene,garden,dorms,plan,scale,collision)
            addon=Path(scratch)/relative.name
            export.export_scene(scene,addon,collider=collision)
            additional,payload=codec.read_glb(addon)
            raw=editor.add_supplement(doc,raw,additional,payload,codec)
            doc,raw=codec.compact(doc,raw)
            output=args.output/relative
            output.parent.mkdir(parents=True,exist_ok=True)
            blob=codec.write_glb(doc,raw)
            output.write_bytes(blob)
            stats=data.get('export_stats',{}).get(relative.name)
            if stats is not None:
                stats.update(bytes=len(blob),size_mb=round(len(blob)/1048576,3),
                             size_mb_decimal=round(len(blob)/1000000,3),
                             sha256=sha256(blob).hexdigest())
            print('DORM',relative,len(blob),flush=True)
    update_metadata(data,plan)
    (args.output/'landmarks.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')


if __name__=='__main__':
    main()
