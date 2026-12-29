"""Blend the three surveyed Yunding court terraces into the existing hillside.

Run under Blender with the site's geometry dependencies on PYTHONPATH:
--python-use-system-env --python bed-yunding-courts-into-hillside.py -- ASSETS OUTPUT MAP SCRIPTS
"""

from argparse import ArgumentParser
from hashlib import sha256
from importlib import import_module
import json
from math import ceil, floor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Vector
from shapely import constrained_delaunay_triangles
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union


BANK = "15 云顶路篮球场 · 校界内自然缓接坡面"
RETAIN = "15 云顶路篮球场 · 分台挡墙及临空护栏"
STAIR_COLLIDER = "15 云顶路篮球场 · 两段上坡石阶通行碰撞"
RANGE = {630760501: 8.5, 630760506: 7.0, 630760507: 5.8}
COLORS = {
    "grass_a": ("云顶路场边 · 坡面草", (.109, .164, .080)),
    "grass_b": ("云顶路场边 · 坡面草石", (.118, .169, .081)),
    "grass_c": ("云顶路场边 · 坡阴草", (.108, .160, .078)),
    "mortar": ("云顶路场边 · 青灰砌筑缝", (.218, .218, .185)),
    "rock_a": ("云顶路场边 · 暖灰挡墙石", (.352, .326, .274)),
    "rock_b": ("云顶路场边 · 灰黄挡墙石", (.379, .351, .303)),
    "cap": ("云顶路场边 · 混凝土压顶", (.535, .522, .478)),
    "rail": ("云顶路场边 · 深灰钢栏", (.100, .126, .116)),
}


def material(key):
    name, rgb = COLORS[key]
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*rgb, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*rgb, 1)
    shader.inputs["Roughness"].default_value = .86 if key != "rail" else .7
    return mat


def smooth(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


class Hillside:
    def __init__(self, campus, sites, walks, ground, site_heights):
        self.campus = campus
        self.walks = walks
        self.ground = ground
        self.site_heights = site_heights
        self.pads = {key: shape.buffer(.20, join_style="mitre") for key, shape in sites.items()}
        self.portal = unary_union([w.area.buffer(.30,join_style="round") for w in walks])
        self.paved = unary_union([*self.pads.values(), *(w.area.buffer(.10) for w in walks)])
        self.inside = campus.buffer(-.20)
        outlines = unary_union([pad.buffer(RANGE[key]) for key, pad in self.pads.items()])
        self.earthworks = (outlines.intersection(self.inside)
                           .intersection(box(-466.0, 237.0, -393.0, 294.8))
                           .difference(self.paved))
        self.heights = {}

    def elevation(self, xy):
        point = Point(xy)
        old = self.ground(*xy)
        if not self.inside.covers(point):
            return old
        rim = self.inside.boundary.distance(point)
        road = self.portal.distance(point)
        value = old
        for key, pad in self.pads.items():
            distance = pad.distance(point)
            if distance >= RANGE[key]:
                continue
            extent = RANGE[key]
            # The exposed fill climbs up beneath the court. Leave about 2 m
            # of real stone above grade where the terrace is high; taper
            # across the lower shoulder and into undisturbed uphill ground.
            shoulder = (self.site_heights[key] - 1.7) - .44 * distance
            influence = smooth(1.0-distance/extent)
            boundary = rim / (rim + .53 * distance) if rim > 0 else 0.0
            approach = smooth(road / 1.65)
            outer_clip = smooth(min(xy[1] - 237.0, 294.8 - xy[1], -393.0 - xy[0]) / 2.0)
            lifted = old + max(0.0, shoulder-old) * min(influence, boundary) * approach * outer_clip
            value = max(value, lifted)
        return value

    def grade(self, xy):
        key = tuple(round(axis, 5) for axis in xy)
        if key not in self.heights:
            self.heights[key] = self.elevation(key)
        return self.heights[key]


def tagged(geometry, scene, name, palette, source, physical):
    if not geometry.faces:
        return
    obj = source.mark(geometry.object(scene, name, palette), name)
    if name == BANK:
        data = bmesh.new()
        data.from_mesh(obj.data)
        bmesh.ops.remove_doubles(data, verts=list(data.verts), dist=.0001)
        for face in data.faces:
            face.smooth = True
        data.normal_update()
        data.to_mesh(obj.data)
        obj.data.update()
        data.free()
    obj["layout_source"] = "第31版球场定位、等高线坡向和现有三处场坪实测"
    if physical:
        obj["collider_kind"] = "terrain"


def terrain(mesh, hillside, physical):
    size = 1.05
    x0,y0,x1,y1 = hillside.earthworks.bounds
    raised = 0
    maximum = 0.0
    for i in range(floor(x0/size), ceil(x1/size)):
        for j in range(floor(y0/size), ceil(y1/size)):
            region = hillside.earthworks.intersection(box(i*size,j*size,(i+1)*size,(j+1)*size))
            if region.area < .001:
                continue
            # Triangulate the clipped grid cells. Shared vertices stay coincident
            # where a court, campus edge or primary path cuts a panel.
            for tri in constrained_delaunay_triangles(region).geoms:
                if tri.area < .00005:
                    continue
                xy = list(tri.exterior.coords)[:-1]
                if not tri.exterior.is_ccw:
                    xy.reverse()
                z = [hillside.grade(p) for p in xy]
                diff = [h-hillside.ground(*p) for h,p in zip(z,xy)]
                change = max(diff)
                if change <= .022:
                    continue
                maximum = max(maximum, change)
                raised += 1
                style = ("grass_a", "grass_b", "grass_c")[(i*11+j*23+i*j)%3]
                # Keep new fill just above legacy material to avoid z-fighting
                # at the tie-in without introducing a step for the player.
                lift = .009 if not physical else .004
                mesh.face([Vector((x,y,z[k]+lift)) for k,(x,y) in enumerate(xy)], style)
    print("BANK_TRIANGLES", physical, raised, "MAX_RAISE", round(maximum, 3), flush=True)


def height(point, z):
    return Vector((point.x, point.y, z))


def edge_geometry(mesh, hillside, garden, physical):
    # The same safe boundaries drive the rendered railings and solid surfaces.
    retained = rail_run = 0.0
    guards = 0
    for key, pad in hillside.pads.items():
        z = hillside.site_heights[key]
        ring = pad.buffer(.115,join_style="mitre")
        vertices = [Vector(p) for p in list(ring.exterior.coords)[:-1]]
        for a,b in zip(vertices, vertices[1:]+vertices[:1]):
            direction = (b-a).normalized()
            inward = Vector((-direction.y,direction.x))
            if not ring.exterior.is_ccw:
                inward.negate()
            line = LineString((tuple(a),tuple(b)))
            open_edge = line.difference(hillside.portal)
            pieces = [open_edge] if open_edge.geom_type=="LineString" else open_edge.geoms
            for piece in pieces:
                if piece.geom_type!="LineString" or piece.length < .32:
                    continue
                p,q = [Vector(v) for v in (piece.coords[0],piece.coords[-1])]
                divisions = ceil((q-p).length/.78)
                for j in range(divisions):
                    u,v = p.lerp(q,j/divisions),p.lerp(q,(j+1)/divisions)
                    if not hillside.inside.covers(LineString((u,v))):
                        continue
                    earth_u,earth_v = (hillside.grade(tuple(end-inward*.095)) for end in (u,v))
                    if min(earth_u,earth_v) < z - .12:
                        retained += (v-u).length
                        ground_a,ground_b = min(z-.065,earth_u-.09),min(z-.065,earth_v-.09)
                        mesh.face((height(v,ground_b),height(u,ground_a),height(u,z-.03),height(v,z-.03)),
                                  "mortar")
                        if not physical:
                            amount = ceil((z - min(ground_a,ground_b))/.38)
                            for row in range(amount):
                                top=z-.058-row*.38
                                bot=top-.34
                                if max(ground_a,ground_b)>=top:
                                    continue
                                uv,vv = u-inward*.018,v-inward*.018
                                # Slight alternating setback exposes horizontal
                                # mortar lines and a staggered vertical bond.
                                span=(vv-uv)
                                offset=.025 if row%2 else .013
                                uv=uv+span.normalized()*offset
                                vv=vv-span.normalized()*(.014 if row%2 else .030)
                                mesh.face((height(vv,max(bot,ground_b)),height(uv,max(bot,ground_a)),
                                           height(uv,top),height(vv,top)),
                                          ("rock_a","rock_b")[(row+j)%2])
                            garden.beam(mesh,height(u,z-.018),height(v,z-.018),.245,.055,"cap")
                    if max(earth_u,earth_v) >= z - .62:
                        continue
                    rail_run += (v-u).length
                    guards += 1
                    if physical:
                        mesh.face((height(u,z-.05),height(v,z-.05),height(v,z+1.06),height(u,z+1.06)),
                                  "rail")
                    else:
                        garden.tube(mesh,height(u,z+1.05),height(v,z+1.05),.035,"rail",6)
                        garden.tube(mesh,height(u,z+.14),height(v,z+.14),.023,"rail",6)
                        garden.tube(mesh,height(u,z-.06),height(u,z+1.055),.029,"rail",6)
                        for t in (.28,.54,.80):
                            s=u.lerp(v,t)
                            garden.tube(mesh,height(s,z+.15),height(s,z+1.03),.014,"rail",5)
    print("RETAINING", physical, round(retained,2), "GUARDS", guards, round(rail_run,2),flush=True)


def isolate_original_treads(document, binary, helpers, source, hillside, tmp):
    relocation = import_module("relocate-qingling-square")
    original, = [i for i in relocation.nodes_in_scene(document)
                 if source_name(document["nodes"][i]) == source.LABEL+"碰撞"]
    scene, (obj,) = relocation.embedded_meshes(helpers,document,binary,{original},tmp/"existing-steps.glb")
    relocation.deactivate(document,{original})
    work = bmesh.new()
    try:
        work.from_mesh(obj.data)
        removed=[]
        for path in (path for path in hillside.walks if path.steps):
            def belongs(face):
                vertices=[v.co for v in face.verts]
                center=face.calc_center_median()
                middle=path.line.project(Point(center.xy))
                if not path.upper-.075 < middle < path.flat_end+.075:
                    return False
                for p in vertices:
                    xy=Point(p.xy)
                    distance=path.area.distance(xy)
                    t=path.line.project(xy)
                    if distance>.24 or t < path.upper-.30 or t > path.flat_end+.30:
                        return False
                    if abs(p.z-path.level(t))>.25:
                        return False
                return True
            removed += [face for face in work.faces if belongs(face)]
        if len(removed)<130:
            raise ValueError(f"Expected to replace the two original stair flights, found {len(removed)} faces")
        bmesh.ops.delete(work, geom=list(set(removed)), context="FACES")
        work.to_mesh(obj.data)
        obj.data.update()
        print("REPLACED_TREAD_COLLIDERS", len(removed), flush=True)
    finally:
        work.free()
    return scene


def continuous_stairs(mesh, walks):
    for path in walks:
        if not path.steps:
            continue
        # The original horizontal treads remain visible and solid. This
        # continuous top envelope lets the controller climb their nosings.
        inset = min(path.upper * .5, path.lower * .5, .24)
        stations = sorted({path.upper-inset, path.upper, path.flat_end, path.flat_end+inset,
                           *(t for t in path.kinks if path.upper < t < path.flat_end)})
        def ramp_z(t):
            progress = max(0.0, min(1.0, (t-path.upper)/path.grade_length))
            raise_by = .011 if path.upper <= t <= path.flat_end else 0.0
            return path.base + (path.destination-path.base)*progress + raise_by
        for a,b in zip(stations,stations[1:]):
            left,right = path.cross_section(a)
            next_left,next_right = path.cross_section(b)
            za,zb = ramp_z(a),ramp_z(b)
            mesh.face((height(right,za),height(next_right,zb),height(next_left,zb),height(left,za)),
                      "path")


def add_assets(path, output, physical, hillside, source, garden, helpers, graft, codec, tmp):
    raw = path.read_bytes()
    document, binary = helpers.read_glb(raw)
    if any(source_name(node).startswith(BANK) for node in document["nodes"]):
        return raw
    if physical:
        scene = isolate_original_treads(document,binary,helpers,source,hillside,tmp)
    else:
        scene = bpy.data.scenes.new("Yunding court hillside")
    bpy.context.window.scene=scene
    palette = None if physical else {key: material(key) for key in COLORS}
    bank = garden.Mesh()
    details = garden.Mesh()
    terrain(bank, hillside, physical)
    edge_geometry(details, hillside, garden, physical)
    for name, mesh in ((BANK,bank),(RETAIN,details)):
        tagged(mesh,scene,name+("碰撞" if physical else ""),palette,source,physical)
    if physical:
        walk = garden.Mesh()
        continuous_stairs(walk, hillside.walks)
        tagged(walk,scene,STAIR_COLLIDER,None,source,True)
    patch = tmp / f"{output.stem}-local.glb"
    bpy.ops.export_scene.gltf(filepath=str(patch),use_active_scene=True, export_extras=True,
        export_animations=False,export_cameras=False,export_lights=False,
        export_materials="NONE" if physical else "EXPORT",
        export_draco_mesh_compression_enable=True,export_draco_position_quantization=18)
    addition = patch.read_bytes()
    extra, _ = helpers.read_glb(addition)
    if "materials" in extra:
        names = {m["name"] for m in document.get("materials",[])}
        document.setdefault("materials",[]).extend(m for m in extra["materials"] if m["name"] not in names)
    joined = graft(helpers,helpers.write_glb(document,binary),addition)
    intermediary = tmp/"joined.glb"
    intermediary.write_bytes(joined)
    doc, payload = codec.read_glb(intermediary)
    compact_doc, compact_payload = codec.compact(doc,payload)
    return codec.write_glb(compact_doc,compact_payload)


def source_name(node):
    return node.get("extras",{}).get("source_object",node.get("name",""))


def main():
    parser = ArgumentParser(description=__doc__)
    for key in ("assets","output","map","scripts"):
        parser.add_argument(key,type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    sys.path.insert(0,str(args.scripts))
    existing=import_module("regrade-yunding-courts")
    garden=import_module("v50-garden")
    helpers=import_module("rotate-heritage-halls")
    graft=import_module("connect-heritage-gate").graft
    codec=import_module("compact-campus-glb")
    meta=existing.load(args.assets/"landmarks.json")
    sites=existing.survey_sites(meta,args.map)
    campus=Polygon([(x,-z) for x,z in meta["world_bounds"]["campus_outline"]])
    walks=[existing.Walk(*item) for item in existing.WALKS]
    hillside=Hillside(campus,sites,walks,existing.read_ground(args.assets),existing.SITES)
    args.output.mkdir(parents=True,exist_ok=False)
    with TemporaryDirectory(dir=args.output) as scratch:
        for rel, physical in ((existing.VIS,False),(existing.PHYS,True)):
            out=args.output/rel
            out.parent.mkdir(exist_ok=True)
            data=add_assets(args.assets/rel,out,physical,hillside,existing,garden,helpers,graft,codec,Path(scratch))
            out.write_bytes(data)
            if stats:=meta["export_stats"].get(rel.name):
                stats.update(bytes=len(data),size_mb=round(len(data)/1048576,3),
                             size_mb_decimal=round(len(data)/1e6,3),sha256=sha256(data).hexdigest())
    marker=next(e for e in meta["landmarks"] if e["id"]=="yunding_basketball")
    marker["description"]="云顶路山腰的两块主篮球场和一块附场。三处台地与上下自然坡面衔接，落差侧设挡墙、护栏，沿第三饭堂弯坡支路与石阶可到各场。场坪高程依现有地形与高程格网估计。"
    meta["local_revision"]["yunding_terraces"]["boundary_finish"]="按确认校界收坡，补临空栏杆与灰石挡墙"
    (args.output/"landmarks.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    main()
