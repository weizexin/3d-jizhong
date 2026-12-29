"""Restore the three existing Yunding Road courts on coordinated hillside landings."""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from shapely.geometry import LineString, MultiPoint, Point, Polygon, box
from shapely.ops import unary_union

SITES = {630760501:9.70, 630760506:9.30, 630760507:17.80}
WALKS = (
    ("弯坡至附场", ((-391.93,271.43),(-394.,271.40),(-405.6,270.80)), 22.31,17.8, .7,1.7),
    ("附场至主场", ((-407.1,274.6),(-406.,280.),(-412.4,284.6),(-423.1,282.4)), 17.8,9.7, 2.55,5.6),
    ("主场至西场", ((-440.3,277.),(-441.6,270.3),(-444.,264.5)), 9.7,9.3, 2.9,4.55),
)
SOURCE_NAMES = (
    "14–61 第三饭堂及男生三区 · 山坡",
    "16–14 文科楼至第三饭堂 · 渐进山坡",
    "西南校区 · 红线等高坡地",
    "西北校区 · 山坡道路和场地碰撞",
    "西北校区 · 按图地形",
    "10/11/13/15 西北球场",
)
PALETTE = {
    "lines":"球场白色标线",
    "court_outer":"篮球场砖红缓冲区",
    "court_inner":"篮球场墨绿",
    "rim":"篮圈砖红",
    "hoop":"篮架蓝灰色支柱",
    "platform":"西北校道铺面",
    "support":"山坡灰褐土",
    "rail":"篮架蓝灰色支柱",
}
VIS = Path("zones/academies_v50.glb")
PHYS = Path("colliders/academies_v50_collider.glb")
LABEL = "15 云顶路篮球场 · 山坡台地与接路"
WALK_WIDTH = 2.25


def load(path,encoding="utf-8"):
    return json.loads(path.read_text(encoding=encoding))


def survey_sites(meta,path):
    north_x,north_z=meta["world_bounds"]["north_direction"]
    scale=meta["horizontal_scale"]*meta["map31_web_update"]["scale"]
    def project(x,y):
        east,north=x-31,y-170.4
        return (scale*(east*(-north_z)+north*north_x),scale*(-east*north_x-north*north_z))
    return {key:Polygon([project(x,y) for x,y in line]) for key,kind,line in load(path,"utf-8-sig") if key in SITES}


def mark(obj,label):
    obj["source_object"]=label
    obj["source_collection"]="13  北区 · 教学与生活区"
    obj["layout_source"]="第31版球场轮廓和现有食堂弯坡，场坪高程按XYZ格网与台地接法估计"
    return obj


def read_ground(root, *, exclude=()):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    layers=[]
    limit=box(-493,205,-368,325)
    for relative in (Path("colliders/campus_collider.glb"),PHYS):
        before=set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=str(root/relative))
        bpy.context.view_layer.update()
        for obj in set(bpy.data.objects)-before:
            if obj.type!="MESH" or obj.get("source_object",obj.name).startswith(exclude):
                continue
            world=[obj.matrix_world@Vector(c) for c in obj.bound_box]
            coords=[p.xy for p in world]
            xs,ys=zip(*coords)
            b=box(min(xs),min(ys),max(xs),max(ys))
            if not b.intersects(limit):
                continue
            level=BVHTree.FromPolygons([obj.matrix_world @ p.co for p in obj.data.vertices],
                                       [tuple(f.vertices) for f in obj.data.polygons])
            layers.append((b.bounds,level))
    def cast(x,y):
        heights=[]
        for (x0,y0,x1,y1), tree in layers:
            if x0 <= x <= x1 and y0 <= y <= y1:
                p=tree.ray_cast(Vector((x,y,80.)),Vector((0,0,-1)),95.)[0]
                if p is not None:
                    heights.append(p.z)
        return max(heights,default=-.18)
    return cast


class Walk:
    def __init__(self,label,xy,high,low,upper,lower):
        self.label=label
        path=[Vector(p) for p in xy]
        for _ in range(2):
            path=[path[0], *(p for a,b in zip(path,path[1:]) for p in (a.lerp(b,.20),a.lerp(b,.80))), path[-1]]
        self.xy=path
        self.line=LineString(path)
        self.run=self.line.length
        self.base=high
        self.destination=low
        self.upper=upper
        self.lower=lower
        self.flat_end=self.run-lower
        self.grade_length=self.flat_end-upper
        rise=high-low
        self.steps=ceil(rise/.172) if rise>.6 else 0
        self.rise=rise/self.steps if self.steps else 0.
        self.tread=self.grade_length/(self.steps or 1)
        if self.steps and self.tread<.27:
            raise ValueError(f"Insufficient tread depth at {label}")
        self.cutmarks=[upper+i*self.tread for i in range(self.steps+1)] if self.steps else [upper,self.flat_end]
        self.kinks=[self.line.project(Point(p)) for p in path[1:-1]]
        self.stations=sorted({0.,self.run,*self.cutmarks,*self.kinks})
        self.limits=[self.cross_section(t) for t in self.stations]
        self.rims=[pair[0] for pair in self.limits]+[pair[-1] for pair in reversed(self.limits)]
        self.area=self.line.buffer(WALK_WIDTH/2,cap_style="flat",join_style="round")
        if not self.area.is_valid:
            raise ValueError(f"The pedestrian route self-overlaps at {label}")

    def center(self,t):
        return Vector(self.line.interpolate(t).coords[0])

    def cross_section(self,t):
        p=self.center(t)
        left=(p-self.center(max(0.,t-.04)))
        right=(self.center(min(self.run,t+.04))-p)
        directions=[v.normalized() for v in (left,right) if v.length>.0001]
        axis=sum(directions,Vector((0.,0.))).normalized()
        normal=Vector((-axis.y,axis.x))*WALK_WIDTH/2
        if len(directions)==2:
            normal/=max(.78,axis.dot(directions[0]))
        return p+normal,p-normal

    def level(self,t):
        if t<=self.upper:
            return self.base
        if t>=self.flat_end:
            return self.destination
        if self.steps:
            return self.base-ceil((t-self.upper)/self.tread)*self.rise
        return self.base+(self.destination-self.base)*(t-self.upper)/self.grade_length


def vec(point, y):
    return Vector((point[0],point[1],y))


def floor_mesh(geometry,northwest,sites,walks,mask,ground,collider,*, levels=SITES, mark_courts=True):
    mesh=geometry.Mesh()
    pad_set={key:polygon.buffer(.20,join_style="mitre") for key,polygon in sites.items()}
    for key,ring in sites.items():
        top=levels[key]
        pad=pad_set[key]
        poly=list(pad.exterior.coords)[:-1]
        if not pad.exterior.is_ccw:
            poly.reverse()
        mesh.polygon([Vector(p) for p in poly],top,"court_outer")
        if not collider and mark_courts:
            coords=[Vector(p) for p in list(ring.exterior.coords)[:-1]]
            frame,length,width=northwest.sports_frame(geometry,SimpleNamespace(points=coords,center=Vector(ring.centroid.coords[0])))
            if key==630760507:
                mesh.polygon(frame.rect(0,0,length*.84,width*.76),top+.012,"court_inner")
            else:
                northwest.basketball(geometry,mesh,frame,length,width,top)

    for trail in walks:
        step_previous=None
        for i,(a,b) in enumerate(zip(trail.stations,trail.stations[1:])):
            left,right=trail.limits[i]
            end_left,end_right=trail.limits[i+1]
            if trail.steps:
                ha=hb=trail.level((a+b)/2)
            else:
                ha,hb=trail.level(a),trail.level(b)
            if step_previous is not None and abs(ha-step_previous)>.001:
                mesh.face((vec(right,ha),vec(left,ha),vec(left,step_previous),vec(right,step_previous)),"platform")
            mesh.face((vec(right,ha),vec(end_right,hb),vec(end_left,hb),vec(left,ha)),"platform")
            step_previous=hb

        if not collider:
            # Only rails on flights; leave the sports and main path portals open.
            previous=None
            for d in [1.+i*1.25 for i in range(ceil(trail.run/1.25)) if 1.+i*1.25 < trail.run-1.1]:
                if trail.area.boundary.distance(Point(trail.cross_section(d)[0]))>.28:
                    continue
                rails=[]
                for side in trail.cross_section(d):
                    h=trail.level(d)
                    if any(region.covers(Point(side)) for region in pad_set.values()):
                        rails.append(None)
                        continue
                    p=vec(side,h+.93)
                    geometry.tube(mesh,vec(side,h),p,.036,"rail",6)
                    rails.append(p)
                if previous:
                    for l,r in zip(previous,rails):
                        if l is not None and r is not None:
                            geometry.tube(mesh,l,r,.032,"rail",6)
                previous=rails

    # Join exposed cut or fill edges to the old terrain. The highest existing
    # surface is sampled at the face boundary and on intermediate vertices.
    def edge_level(point):
        pos=Point(point)
        for key,region in pad_set.items():
            if region.distance(pos)<.015:
                return levels[key]
        shortest=min(walks,key=lambda walk:walk.area.distance(pos))
        return shortest.level(shortest.line.project(pos))

    for region in (mask.geoms if mask.geom_type=="MultiPolygon" else (mask,)):
        for edge in (region.exterior,*region.interiors):
            n=max(1,ceil(edge.length/.70))
            positions=[edge.interpolate(i*edge.length/n).coords[0] for i in range(n)]
            for a,b in zip(positions,positions[1:]+positions[:1]):
                aa,bb=edge_level(a)-.012,edge_level(b)-.012
                ga,gb=ground(*a),ground(*b)
                if max(abs(aa-ga),abs(bb-gb))>.04:
                    mesh.face((vec(a,aa),vec(b,bb),vec(b,gb),vec(a,ga)),"support")
    return mesh


def apply_overlay(path,out,temporary,settings,collider):
    helpers=settings.helpers
    clip=settings.clip
    raw=path.read_bytes()
    document,binary=helpers.read_glb(raw)
    if clip.prune_inactive_nodes(document):
        active=temporary/"active.glb"
        active.write_bytes(helpers.write_glb(document,binary))
    else:
        active=path
    accessible=clip.scene_nodes(document)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(active))
    bpy.context.view_layer.update()
    scene=bpy.context.scene
    replacements=[]
    limit=box(-520,170,-350,336)
    remaining=box(-2000,-2000,1000,1700).difference(settings.mask)
    for obj in tuple(scene.objects):
        if obj.type!="MESH":
            continue
        name=clip.mesh_name(obj)
        if not name.startswith(SOURCE_NAMES):
            continue
        bounds=[(obj.matrix_world @ Vector(point)).xy for point in obj.bound_box]
        envelope=MultiPoint(bounds).convex_hull
        if not envelope.intersects(limit):
            continue
        exclusion=remaining
        if name.startswith("10/11/13/15 西北球场"):
            # Include outside markings and hoop supports only at the three
            # confirmed footprints, leaving the rest of the northwest batch.
            exclusion=box(-2000,-2000,1000,1700).difference(
                unary_union([p.buffer(.8) for p in settings.sites.values()])
            )
        mesh=clip.trim_surface(obj,exclusion)
        replacement=bpy.data.objects.new(f"云顶局部 · {obj.name}",mesh)
        mark(replacement,name)
        scene.collection.objects.link(replacement)
        replacements.append(replacement)
        clip.drop_node(document,accessible[obj.name])
        print("EARTHWORK",name,len(obj.data.polygons),len(mesh.polygons),flush=True)
    land= floor_mesh(settings.geometry,settings.northwest,settings.sites,
                     settings.walks,settings.mask,settings.ground,collider)
    palette=None if collider else {key:bpy.data.materials[name] for key,name in PALETTE.items()}
    extras=mark(land.object(scene,LABEL+("碰撞" if collider else ""),palette),LABEL+("碰撞" if collider else ""))
    for obj in scene.objects:
        obj.select_set(obj in [*replacements,extras])
    layer=temporary/"local.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(layer),use_selection=True,use_active_scene=True,
        export_extras=True,export_animations=False,
        export_materials="NONE" if collider else "EXPORT",
        export_draco_mesh_compression_enable=True,export_draco_position_quantization=18,
    )
    clip.prune_inactive_nodes(document)
    out.parent.mkdir(exist_ok=True)
    out.write_bytes(settings.graft(helpers,helpers.write_glb(document,binary),layer.read_bytes()))


def main():
    parser=ArgumentParser(description=__doc__)
    for name in ("assets","output","map","scripts"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    sys.path.insert(0,str(args.scripts))
    meta=load(args.assets/"landmarks.json")
    sites=survey_sites(meta,args.map)
    walks=[Walk(*values) for values in WALKS]
    campus=Polygon([(x,-z) for x,z in meta["world_bounds"]["campus_outline"]])
    mask=unary_union([*(p.buffer(.20,join_style="mitre") for p in sites.values()),*(walk.area for walk in walks)])
    if not campus.covers(mask) or mask.geom_type!="Polygon":
        raise ValueError("The Yunding Road court platforms and approach must be connected and inside the surveyed boundary")
    settings=SimpleNamespace(meta=meta,sites=sites,walks=walks,mask=mask,ground=read_ground(args.assets),
                helpers=import_module("rotate-heritage-halls"),clip=import_module("clip-campus-boundary"),
                geometry=import_module("v50-garden"),northwest=import_module("v50-northwest-terrain"),
                graft=import_module("connect-heritage-gate").graft)
    args.output.mkdir(exist_ok=False)
    for table in (
        ("main",630760501),("west",630760506),("service",630760507)
    ):
        name,key=table
        co=sites[key].centroid
        print("COURT_GRADE",name,key,round(co.x,3),round(co.y,3),SITES[key],flush=True)
    for walk in walks:
        print("APPROACH",walk.label,round(walk.run,3),walk.steps,round(walk.rise,4),round(walk.tread,3),flush=True)
    for asset,collider in ((VIS,False),(PHYS,True)):
        with TemporaryDirectory(dir=args.output) as scratch:
            destination=args.output/asset
            apply_overlay(args.assets/asset,destination,Path(scratch),settings,collider)
            payload=destination.read_bytes()
            settings.clip.update_stats(meta["export_stats"],destination.name,payload,settings.helpers.read_glb(payload)[0])
    # Keep the existing selected landmark and update its local vertical coordinates.
    landmark=next(x for x in meta["landmarks"] if x["id"]=="yunding_basketball")
    delta=SITES[630760501]-landmark["position"][1]
    for name in ("position","camera_pos","camera_target","walk_pos"):
        if name in landmark:
            landmark[name][1]=round(landmark[name][1]+delta,3)
        key="blender_"+name
        if key in landmark:
            landmark[key][2]=round(landmark[key][2]+delta,3)
    landmark["description"]="云顶路旁的两块主篮球场及一块小场。按山坡分台地设置，球场可经第三饭堂弯坡支路及台阶连通。局部台地高程依现有地形和格网估计。"
    meta.setdefault("local_revision",{})["yunding_terraces"]={"grade_m":SITES,"source_ids":list(SITES)}
    (args.output/"landmarks.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    (args.output/"云顶坡台地范围.json").write_text(json.dumps({"levels":SITES,
        "paths":[{"label":w.label,"points":[list(p) for p in w.xy],"steps":w.steps} for w in walks],
        "boundary":list(mask.exterior.coords)},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
