"""Place the upper-landing flagpoles and add engineering computer rooms below the dome."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from old_science_computer_lab import build_lab


MODERN=Path('zones/zone_02_campus_modern.glb')
COLLIDER=Path('colliders/campus_collider.glb')
FLAG='庆龄广场 · 台阶上方三面旗'
PLINTH='庆龄广场 · 三面旗石台'
SCHOOL='L 形教学楼'
FLOOR=2.156
SHOP_GRADE=.04
FLAG_TARGET=(-157.45,67.35)
FLAG_PREVIOUS=(-148.1,74.4)
LAB_NAME='旧科学馆 · 四层电脑室'


def foundation(layout,geometry,scene,physical,materials):
    mesh=geometry.Mesh()
    material='庆龄广场 · 台基麻灰石'
    # Work around the edge of the surveyed plaza, at the stair-top datum.
    for x0,x1,y0,y1,z0,z1 in (
        (-160.25,-143.8,62.9,71.8,1.74,FLOOR),
        (-151.0,-143.9,87.3,102.0,-.14,FLOOR),
    ):
        footprint=[Vector((x,y)) for x,y in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))]
        mesh.prism(footprint,z0,z1,material)
    name='庆龄广场 · 旗台及相邻校舍同标高落台'
    obj=mesh.object(scene,name+('碰撞' if physical else ''),materials)
    obj['source_object']=obj.name


def lab(geometry,furniture,scene,physical,mat):
    structure=geometry.Mesh()
    fittings=furniture.ClassroomMesh()
    for level in range(4):
        floor=SHOP_GRADE+level*3.55
        footprint=[Vector(p) for p in ((-145.6,29.40),(-133.25,29.40),(-133.25,41.30),(-145.6,41.30))]
        structure.prism(footprint,floor-.17,floor+.015,'庆龄广场 · 台基麻灰石')
        representation,colliders=build_lab(10.25,11.65,3.28)
        transform=Matrix(((0,1,0,-145.2),(-1,0,0,35.35),(0,0,1,floor+.025),(0,0,0,1)))
        if not physical:
            fittings.append_transformed(representation,transform)
        else:
            for x,y,z,dx,dy,dz in colliders:
                vertices=[transform@Vector((x+i*dx/2,y+j*dy/2,z)) for i,j in ((-1,-1),(1,-1),(1,1),(-1,1))]
                center=transform@Vector((x,y,z))
                structure.prism([p.to_2d() for p in vertices],center.z-dz/2,center.z+dz/2,'庆龄广场 · 台基麻灰石')
    item=structure.object(scene,LAB_NAME+('碰撞' if physical else '楼板'),mat)
    item['source_object']=item.name
    if not physical:
        collection=bpy.data.collections.new('旧科学馆电脑室')
        scene.collection.children.link(collection)
        obj=fittings.emit(LAB_NAME,Matrix.Identity(4),collection)
        obj['source_object']=LAB_NAME


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('destination',type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    helpers=import_module('rotate-heritage-halls')
    layout=import_module('relocate-qingling-square')
    geometry=import_module('v50-garden')
    furniture=import_module('classroom_furniture')
    codec=import_module('compact-campus-glb')
    graft=import_module('connect-heritage-gate').graft
    data=json.loads((args.source/'landmarks.json').read_text())
    args.destination.mkdir(exist_ok=False)
    with TemporaryDirectory(dir=args.destination) as folder:
        temp=Path(folder)
        for path,physical in ((MODERN,False),(COLLIDER,True)):
            original,raw=helpers.read_glb((args.source/path).read_bytes())
            targets={SCHOOL,PLINTH+'碰撞'} if physical else {SCHOOL,FLAG,PLINTH}
            affected={i for i in layout.nodes_in_scene(original) if layout.source(original,i) in targets}
            if len(affected)!=len(targets):
                raise ValueError('Current Qingling plaza parts were not found')
            scene,objects=layout.embedded_meshes(helpers,original,raw,affected,temp/'existing.glb')
            for obj in objects:
                ident=obj.get('source_object',obj.name)
                if ident==SCHOOL:
                    for v in obj.data.vertices:
                        if v.co.z>-.12:
                            v.co.z+=FLOOR-SHOP_GRADE
                else:
                    tx,ty=(a-b for a,b in zip(FLAG_TARGET,FLAG_PREVIOUS))
                    obj.data.transform(Matrix.Translation(Vector((tx,ty,0))))
            materials=None if physical else layout.existing_palette(scene,{m['name'] for m in original['materials']},
                                                                     ('庆龄广场 · 台基麻灰石',))
            foundation(layout,geometry,scene,physical,materials)
            lab(geometry,furniture,scene,physical,materials)
            supplement=layout.export_scene(scene,temp/'additional.glb',physical=physical)
            if not physical:
                extra,_=helpers.read_glb(supplement)
                known={m['name'] for m in original['materials']}
                original['materials'].extend(m for m in extra['materials'] if m['name'] not in known)
            layout.deactivate(original,affected)
            joined=temp/'joined.glb'
            joined.write_bytes(graft(helpers,helpers.write_glb(original,raw),supplement))
            model,buffer=codec.read_glb(joined)
            model,buffer=codec.compact(model,buffer)
            out=args.destination/path
            out.parent.mkdir()
            out.write_bytes(codec.write_glb(model,buffer))
    markers={point['id']:point for point in data['landmarks']}
    for key,value in {'position':[-162.405,FLOOR,-113.047],
                      'walk_pos':[-148.0,FLOOR,-99.2]}.items():
        markers['l_shaped_teaching'][key]=value
        markers['l_shaped_teaching']['blender_'+key]=[value[0],-value[2],value[1]]
    markers['qingling_square']['walk_pos']=[-151.8,FLOOR,-66.7]
    markers['qingling_square']['blender_walk_pos']=[-151.8,66.7,FLOOR]
    data['local_revision']['qingling_square']['steps']['flag_top_landing_world']=[FLAG_TARGET[0],FLOOR+.22,-FLAG_TARGET[1]]
    data['local_revision']['qingling_square']['flag_and_teaching_entrance_elevation_m']=FLOOR
    for level in range(4):
        y=round(SHOP_GRADE+level*3.55,3)
        marker=dict(id=f'old_science_lab_{level+1}',name=f'旧科学馆{level+1}楼电脑室',
                    category='teaching',zone='zone_02_campus_modern',
                    zone_asset='assets/zones/zone_02_campus_modern.glb',
                    position=[-138.7,y,-35.35],walk_pos=[-134.23,y+.015,-35.35],
                    camera_pos=[-134.23,y+1.65,-35.35],camera_target=[-145.10,y+1.65,-35.35],
                    description='球形天文台下的电脑室。双人桌上有显示器、键盘和主机，最前方是讲台。')
        data['landmarks'].append(marker)
    (args.destination/'landmarks.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    print('QINGLING_ALIGNED', FLAG_TARGET, FLOOR, 'old science labs', 4,flush=True)


if __name__=='__main__':
    main()
