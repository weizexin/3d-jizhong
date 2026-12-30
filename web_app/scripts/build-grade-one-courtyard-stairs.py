"""Connect all four marked Grade One courtyard stair positions to the original aisles."""
import argparse
import json
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))

ACADEMY = '19 高一学堂 · v50'
SUPPLEMENTAL_GUARDS = '19 高一学堂 · 补齐临空栏杆'
NEW = '19 高一学堂 · 两院四处楼梯和接桥'
ORIGIN = Vector((-330,-151,0))
Q = Vector((.999390304,.034913704,0))
R = Vector((.034913704,-.999390304,0))
UP = Vector((0,0,1))
LEVELS = import_module('grade-one-levels').FLOOR_ELEVATIONS
# q, r centre of the small stair enclosure and the four surveyed aisle lips.
SITES = {
    'A': (5.215,-17.529,-27.579,-7.596,1),
    'B': (5.948,17.338,7.609,26.947,1),
    'C': (-6.313,17.170,7.609,26.947,-1),
    'D': (-6.486,-17.977,-27.579,-7.596,-1),
}
RUN = 2.95
TURN = 1.40
ENTRY = 1.30
WIDTH = 1.78
CENTER_GAP = .24
BRIDGE = 2.05
FLOOR_THICKNESS = .20
PALETTE = {
    'tile': '学堂 · 后楼梯接板米灰砖',
    'steel': '学堂 · 临空栏杆深灰钢漆',
    'cap': '学堂 · 后楼梯红棕扶手',
    'planter': '南区 · 花台',
}


def world(q,r,y):
    return ORIGIN+Q*q+R*r+UP*y


def runtime(q,r,y):
    p=world(q,r,y)
    return [round(p.x,5),round(p.z,5),round(-p.y,5)]


def local(p):
    offset=p-ORIGIN
    return offset.dot(Q),offset.dot(R),p.z


def bridge_center(q,sign):
    return q-sign*3.40


def planter_sections():
    for west,east,r0,r1 in (('D','A',-18.8363,-16.3367),('C','B',16.0279,18.5274)):
        q_west=bridge_center(SITES[west][0],-1)+BRIDGE/2+.022
        q_east=bridge_center(SITES[east][0],1)-BRIDGE/2-.022
        yield q_west,q_east,r0,r1


def corners(q0,q1,r0,r1):
    return [Vector((q,r)) for q,r in ((q0,r0),(q1,r0),(q1,r1),(q0,r1))]


def build(geometry,guards):
    visible,physical=geometry.Mesh(),geometry.Mesh()
    routes={}
    def rail(a,b,stair=False):
        guards.guard(geometry,visible,physical,Vector(a),Vector(b),stair)
    def platform(q0,q1,r0,r1,y):
        for mesh in (visible,physical):
            mesh.prism(corners(q0,q1,r0,r1),y-FLOOR_THICKNESS,y,'tile')
    def flight(a,b,r0,r1,low,high):
        going=(b-a)/10
        rise=(high-low)/10
        for i in range(10):
            x=a+i*going
            y=low+(i+1)*rise
            visible.prism(corners(x,x+going,r0,r1),y-.30,y,'tile')
        physical.prism(corners(a,b,r0,r1),[low-.23,high-.23,high-.23,low-.23],[low,high,high,low],'tile')
        for r in (r0+.055,r1-.055):
            rail((a,r,low),(b,r,high),True)
    for label,(q,r,near,far,sign) in SITES.items():
        centre=bridge_center(q,sign)
        bridge_q=(centre-BRIDGE/2,centre+BRIDGE/2)
        a=q-sign*(RUN/2)
        b=q+sign*(RUN/2)
        inner_r=(r-CENTER_GAP/2,r+CENTER_GAP/2)
        total_r=(inner_r[0]-WIDTH,inner_r[1]+WIDTH)
        run_lines=((total_r[0]+inner_r[0])/2,(inner_r[1]+total_r[1])/2)
        bridges=[]
        spans=[]
        for index,y in enumerate(LEVELS):
            # Attach the near edge to the flat aisle, across the previous rail line.
            platform(*bridge_q,near-.36,far+.36,y)
            bridge_outer=centre-sign*(BRIDGE/2-.055)
            bridge_inner=centre+sign*(BRIDGE/2-.055)
            rail((bridge_outer,near-.274,y),(bridge_outer,far+.274,y))
            rail((bridge_inner,near-.274,y),(bridge_inner,total_r[0],y))
            rail((bridge_inner,total_r[1],y),(bridge_inner,far+.274,y))
            # At the bridge side both flights start or finish on the same protected landing.
            apron_q=centre+sign*BRIDGE/2
            platform(apron_q-sign*.015,a,total_r[0],total_r[1],y)
            for rr in total_r:
                rail((apron_q-sign*.012,rr,y),(a,rr,y))
            rail((a,r-CENTER_GAP/2+.04,y),(a,r+CENTER_GAP/2-.04,y))
            if index==0:
                rail((a,inner_r[1]+.045,y),(a,total_r[1]-.045,y))
            if index==len(LEVELS)-1:
                rail((a,total_r[0]+.045,y),(a,inner_r[0]-.045,y))
            bridges.append([runtime(centre,rr,y) for rr in (near-.82,near,far,far+.82)])
        for lower,upper in zip(LEVELS,LEVELS[1:]):
            middle=(lower+upper)/2
            flight(a,b,total_r[0],inner_r[0],lower,middle)
            flight(b,a,inner_r[1],total_r[1],middle,upper)
            turn_end=b+sign*TURN
            platform(b,turn_end,*total_r,middle)
            for rr in total_r:
                rail((b,rr,middle),(turn_end,rr,middle))
            rail((turn_end,total_r[0],middle),(turn_end,total_r[1],middle))
            rail((b,inner_r[0]+.035,middle),(b,inner_r[1]-.035,middle))
            interchange=b+sign*.72
            spans.append([runtime(*p) for p in (
                (centre,near-.82,lower),(centre,run_lines[0],lower),(a,run_lines[0],lower),
                (b,run_lines[0],middle),(interchange,run_lines[0],middle),
                (interchange,run_lines[1],middle),(b,run_lines[1],middle),
                (a,run_lines[1],upper),(centre,run_lines[1],upper),(centre,far+.82,upper),
            )])
        # Slender structure stays inside the rails, away from the walking lines.
        for qq in (centre-sign*.85,b+sign*1.15):
            for rr in (total_r[0]+.16,total_r[1]-.16):
                highest = LEVELS[-1]-.20 if qq==centre-sign*.85 else (LEVELS[-1]+LEVELS[-2])/2-.20
                for mesh in (visible,physical):
                    mesh.prism(corners(qq-.14,qq+.14,rr-.14,rr+.14),.17,highest,'tile')
        routes[label]={'marker':runtime(q,r,LEVELS[0]),'bridges':bridges,'stairs':spans,
                       'stair_width_m': WIDTH, 'bridge_width_m': BRIDGE,
                       'staircase_footprint_m':[round(RUN+TURN+ENTRY,2),2*WIDTH+CENTER_GAP]}
    for west,east,r0,r1 in planter_sections():
        for q0,q1 in ((west,west+.015),(east-.015,east)):
            for mesh in (visible,physical):
                mesh.prism(corners(q0,q1,r0,r1),.610,1.080,'planter')
    # Local q and r axes form a clockwise basis in Blender's plane.
    for mesh in (visible,physical):
        mesh.vertices=[world(*p) for p in mesh.vertices]
        mesh.faces=[face[::-1] for face in mesh.faces]
    return visible,physical,routes


def openings():
    seen=set()
    for q,_,near,far,sign in SITES.values():
        centre=bridge_center(q,sign)
        for edge,direction in ((near,1),(far,-1)):
            key=centre,edge,direction
            if key in seen:
                continue
            seen.add(key)
            yield centre-BRIDGE/2,centre+BRIDGE/2,edge,direction


def cut_planter_ends(work, obj):
    slots={i for i,material in enumerate(obj.data.materials) if material.name=='南区 · 花台'}
    if obj.data.materials and not slots:
        raise ValueError('Expected the Grade One courtyard planter material')
    marked=work.faces.layers.int.new('courtyard_planter')
    for index,(west,east,r0,r1) in enumerate(planter_sections(),1):
        for face in work.faces:
            if slots and face.material_index not in slots:
                continue
            points=[local(v.co) for v in face.verts]
            if all(-6.558<q<6.248 and r0-.012<r<r1+.012 and .595<y<1.090 for q,r,y in points):
                face[marked]=index
        for q in (west,east):
            faces=[face for face in work.faces if face[marked]==index]
            if len(faces)<8:
                raise ValueError('Could not identify the central courtyard planter')
            members=set(faces)
            for face in faces:
                members.update(face.edges)
                members.update(face.verts)
            bmesh.ops.bisect_plane(work,geom=list(members),dist=.0003,plane_co=world(q,0,0),plane_no=Q)
        remove=[face for face in work.faces if face[marked]==index and
                not west-.002<=local(face.calc_center_median())[0]<=east+.002]
        bmesh.ops.delete(work,geom=remove,context='FACES')
        print(f'Planter {index}: retained {east-west:.3f}m of the central segment',flush=True)
    work.faces.layers.int.remove(marked)


def clip_guards(obj):
    work=bmesh.new()
    try:
        work.from_mesh(obj.data)
        edit=work.faces.layers.int.new('courtyard_stair_guard')
        apertures={}
        for q0,q1,edge,direction in openings():
            apertures.setdefault((edge,direction),[]).append((q0,q1))
        affected={}
        for face in work.faces:
            points=[local(v.co) for v in face.verts]
            q_min,r_min,y_min=(min(p[i] for p in points) for i in range(3))
            q_max,r_max,y_max=(max(p[i] for p in points) for i in range(3))
            for edge_index,((edge,direction),spans) in enumerate(apertures.items(),1):
                if not any(q_max>=q0 and q_min<=q1 for q0,q1 in spans):
                    continue
                r0,r1=sorted((edge-.39*direction,edge+.02*direction))
                if r_min<r0 or r_max>r1:
                    continue
                for floor_index,y in enumerate(LEVELS,1):
                    if y_min>=y-.009 and y+.02<=y_max<=y+1.21:
                        key=edge_index*10+floor_index
                        face[edit]=key
                        affected[key]=spans
                        break
                if face[edit]:
                    break
        if not affected:
            return False
        removed=0
        for key,spans in sorted(affected.items()):
            for q in sorted(q for span in spans for q in span):
                faces=[face for face in work.faces if face[edit]==key]
                members=set(faces)
                for face in faces:
                    members.update(face.edges)
                    members.update(face.verts)
                bmesh.ops.bisect_plane(work,geom=list(members),dist=.0003,plane_co=world(q,0,0),plane_no=Q)
            faces=[f for f in work.faces if f[edit]==key and
                   any(q0-.002<=local(f.calc_center_median())[0]<=q1+.002 for q0,q1 in spans)]
            if faces:
                removed+=len(faces)
                bmesh.ops.delete(work,geom=faces,context='FACES')
        work.faces.layers.int.remove(edit)
        if obj.get('source_object',obj.name)==ACADEMY:
            cut_planter_ends(work,obj)
        work.normal_update()
        work.to_mesh(obj.data)
        obj.data.update()
        print(f'{obj.get("source_object",obj.name)}: {sum(map(len,affected.values()))} rail openings, {removed} trimmed triangles',flush=True)
        return bool(removed)
    finally:
        work.free()


def overlay(source,target,mesh,scratch,modules,physical):
    helper,layout,graft,codec=modules
    graph,binary=helper.read_glb(source.read_bytes())
    index_names={i:layout.source(graph,i) for i in layout.nodes_in_scene(graph)
                 if layout.source(graph,i) in (ACADEMY,SUPPLEMENTAL_GUARDS)}
    if len(index_names)!=2:
        raise ValueError('Expected the Grade One model and supplemental guard nodes')
    name='physical' if physical else 'visible'
    scene,objects=layout.embedded_meshes(helper,graph,binary,set(index_names),scratch/f'{name}-input.glb')
    modified=set()
    for obj in objects:
        source_name=obj.get('source_object',obj.name)
        if clip_guards(obj):
            modified.add(source_name)
            obj.name=source_name
        else:
            bpy.data.objects.remove(obj,do_unlink=True)
    if ACADEMY not in modified:
        raise ValueError('No measured Grade One circulation guard openings were changed')
    # Keep palette names as references to the source GLB textures and colors.
    palette=None
    if not physical:
        used={material for obj in scene.objects for material in obj.data.materials}
        for material_name in PALETTE.values():
            material=bpy.data.materials.get(material_name)
            if material is not None and material not in used:
                material.name=f'Previous {material_name}'
        palette=layout.existing_palette(scene,{m['name'] for m in graph['materials']},PALETTE.values())
        palette={key:palette[value] for key,value in PALETTE.items()}
    extra=mesh.object(scene,NEW,palette)
    extra['layout_source']='用户标注高一A/B/C/D四梯及对应院侧廊口实测'
    if not physical:
        uv=extra.data.uv_layers.new(name='UVMap')
        for face in extra.data.polygons:
            for i in face.loop_indices:
                q,r,y=local(extra.data.vertices[extra.data.loops[i].vertex_index].co)
                uv.data[i].uv=(q/.91,(r if abs(face.normal.z)>.5 else y)/.91)
    addon=layout.export_scene(scene,scratch/f'{name}-addon.glb',physical)
    layout.deactivate(graph,{index for index,n in index_names.items() if n in modified})
    target.write_bytes(graft.graft(helper,helper.write_glb(graph,binary),addon))
    doc,raw=codec.read_glb(target)
    doc,raw=codec.compact(doc,raw)
    target.write_bytes(codec.write_glb(doc,raw))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('assets',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--scripts',type=Path,default=Path(__file__).resolve().parent)
    args=p.parse_args(sys.argv[sys.argv.index('--')+1:])
    if args.assets.resolve()==args.output.resolve():
        p.error('Input and output directories must differ')
    sys.path.insert(0,str(args.scripts.resolve()))
    geometry=import_module('v50-garden')
    guards=import_module('complete-academy-guards')
    modules=[import_module(name) for name in (
        'rotate-heritage-halls','relocate-qingling-square','connect-heritage-gate','compact-campus-glb')]
    vis,phys,routes=build(geometry,guards)
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        for file,mesh,collision in (('zones/academies_v50.glb',vis,False),
                                    ('colliders/academies_v50_collider.glb',phys,True)):
            target=args.output/file
            target.parent.mkdir(parents=True,exist_ok=True)
            overlay(args.assets/file,target,mesh,Path(tmp),modules,collision)
    data=json.loads((args.assets/'landmarks.json').read_text(encoding='utf-8'))
    data.setdefault('local_revision',{})['grade_one_four_courtyard_stairs']={
        'floor_levels_m': LEVELS,'sites':routes,'going_m': RUN/10,
        'rise_per_step_m': (LEVELS[1]-LEVELS[0])/20}
    (args.output/'landmarks.json').write_text(json.dumps(data,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
