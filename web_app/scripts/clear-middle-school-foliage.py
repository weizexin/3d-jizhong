"""Clear planted trees from the rebuilt school and preserve courtyard stems.

Blender --python-exit-code 1 --python clear-middle-school-foliage.py -- \
    INPUT_FOLIAGE.glb OUTPUT_FOLIAGE.glb --scripts /project/web_app/scripts
Pass the local Shapely directory through PYTHONPATH or --geometry.
"""

from argparse import ArgumentParser
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector


OUTER_EAVE = .55
COURT_EAVE = .52
ROOF_HIGH = 16.78
MARKER = "confirmed_teaching_footprints_foliage"
DRACO_MARGIN = .02


def ring_spans(outer, inner):
    x0,y0,x1,y1=outer
    a0,b0,a1,b1=inner
    return (
        (x0,y0,x1,b0), (x0,b1,x1,y1),
        (x0,b0,a0,b1), (a1,b0,x1,b1),
    )


def volumes(eave_spans):
    axes=[Vector((1,0,0)),Vector((0,1,0)),Vector((0,0,1))]
    for x0,y0,x1,y1 in eave_spans:
        lo,hi=(x0,y0,-.45),(x1,y1,ROOF_HIGH)
        yield (lo,hi), [(axis,bound,sign) for axis,v0,v1 in zip(axes,lo,hi)
                        for bound,sign in ((v0,1),(v1,-1))]


def clear(source, output, scripts, geometry, survey):
    sys.path.insert(0,str(scripts.resolve()))
    if geometry:
        sys.path.insert(0,str(geometry.resolve()))
    from shapely import Polygon, box, constrained_delaunay_triangles, union_all
    from shapely.geometry.polygon import orient

    clip=import_module("clip-campus-boundary")
    branch=import_module("clear-academy-foliage")
    codec=import_module("compact-campus-glb")
    helpers=import_module("rotate-heritage-halls")
    graft=import_module("connect-heritage-gate").graft
    original=source.read_bytes()
    document,buffer=helpers.read_glb(original)
    if document.get("extras",{}).get("middle_school_courtyard_foliage_v1"):
        raise ValueError("Run from the foliage before the preliminary middle-school trim")
    if document.get("extras",{}).get(MARKER):
        with output.open("xb") as stream:
            stream.write(original)
        print("Middle school foliage is already adjusted.")
        return

    school=import_module("align-middle-school-buildings")
    projection=import_module("export-v50-academies").survey_transform()
    outside=(school.X0,school.Y0,school.X1,school.Y1)
    x0,y0,x1,y1=outside
    courtyard=(x0+school.END_WING,y0+school.LONG_WING,x1-school.END_WING,y1-school.LONG_WING)
    scale=next(n["scale"][0] for n in document["nodes"] if n["name"]=="校园平面校准")
    halls=[Polygon([(p.x*scale,p.y*scale) for p in ring])
           for ring in school.projected_plans(survey,projection).values()]
    root_keep=box(-5000,-5000,5000,5000).difference(union_all([box(*outside).difference(box(*courtyard)),*halls]))
    a0,b0,a1,b1=courtyard
    outer_pad=OUTER_EAVE+DRACO_MARGIN
    inner_pad=COURT_EAVE+DRACO_MARGIN
    eaves=(x0-outer_pad,y0-outer_pad,x1+outer_pad,y1+outer_pad)
    open_court=(a0+inner_pad,b0+inner_pad,a1-inner_pad,b1-inner_pad)
    roof_regions=list(volumes(ring_spans(eaves,open_court)))
    for hall in halls:
        outline = hall.buffer(.49,join_style="mitre")
        for triangle in constrained_delaunay_triangles(outline).geoms:
            points = [Vector((x,y,0)) for x,y in orient(triangle).exterior.coords[:-1]]
            planes = []
            for a,b in zip(points,points[1:]+points[:1]):
                normal = Vector(((a-b).y,(b-a).x,0)).normalized()
                planes.append((normal,normal.dot(a),1))
            vertical=Vector((0,0,1))
            lo,hi=branch.box_limits([Vector((p.x,p.y,z)) for p in points for z in (-.45,ROOF_HIGH)])
            roof_regions.append(((lo,hi),planes+[(vertical,-.45,1),(vertical,ROOF_HIGH,-1)]))
    accessible=clip.scene_nodes(document)
    bpy.context.window.scene=bpy.data.scenes.new("Foliage source")
    bpy.ops.import_scene.gltf(filepath=str(source),loglevel=4)
    bpy.context.view_layer.update()
    originals=tuple(bpy.context.scene.objects)
    cleared=bpy.data.scenes.new("Middle school four-wing foliage clearance")
    counts=dict(stems=0,dangling=0,branch_faces=0,batches=0)
    for obj in originals:
        if obj.type!="MESH":
            continue
        _, prefix, tail=clip.mesh_name(obj).rpartition("Foliage_")
        if not prefix:
            continue
        batch=prefix+tail
        if obj.data.uv_layers or obj.data.color_attributes:
            raise ValueError(f"Unexpected mapped foliage surface: {obj.name}")
        low,high=branch.box_limits([obj.matrix_world@Vector(p) for p in obj.bound_box])
        if not any(branch.overlaps((low,high),bounds) for bounds,_ in roof_regions):
            continue
        stems,stem_count,dangling=clip.trim_tree_batch(obj,root_keep)
        proxy=obj
        if stems is not None:
            proxy=bpy.data.objects.new("Temporary tree stem isolation",stems)
        trimmed,changed=branch.remove_overhang(proxy,roof_regions)
        if stems is not None:
            bpy.data.objects.remove(proxy,do_unlink=True)
        replacement=trimmed or stems
        if replacement is None:
            continue
        clip.drop_node(document,accessible[obj.name])
        if replacement.polygons:
            updated=bpy.data.objects.new("初中四翼树枝净空 · "+obj.name,replacement)
            for key,value in obj.items():
                updated[key]=value
            updated["source_object"]=batch
            cleared.collection.objects.link(updated)
        counts["stems"]+=stem_count
        counts["dangling"]+=dangling
        counts["branch_faces"]+=changed
        counts["batches"]+=1
        print("BATCH",batch,stem_count,dangling,changed,len(replacement.polygons),flush=True)

    document.setdefault("extras",{})[MARKER]={"counts":counts,"outer":outside,"courtyard":courtyard}
    with TemporaryDirectory(dir=output.parent) as working:
        work=Path(working)
        revised=helpers.write_glb(document,buffer)
        if cleared.objects:
            bpy.context.window.scene=cleared
            addon=work/"clearance.glb"
            bpy.ops.export_scene.gltf(
                filepath=str(addon), export_format="GLB", use_active_scene=True,
                export_extras=True, export_animations=False,
                export_draco_mesh_compression_enable=True, export_draco_position_quantization=18,
            )
            revised=graft(helpers,revised,addon.read_bytes())
        pending=work/"foliage.glb"
        pending.write_bytes(revised)
        document,buffer=codec.compact(*codec.read_glb(pending))
        with output.open("xb") as stream:
            stream.write(codec.write_glb(document,buffer))
    print("SCHOOL_FOLIAGE",counts,flush=True)


def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("source",type=Path)
    parser.add_argument("output",type=Path)
    parser.add_argument("--scripts",type=Path,default=Path(__file__).resolve().parent)
    parser.add_argument("--geometry",type=Path)
    parser.add_argument("--survey",type=Path,required=True)
    args=parser.parse_args(sys.argv[sys.argv.index("--")+1:])
    if args.output.exists() or args.output.is_symlink():
        parser.error("Choose a new GLB output path")
    clear(args.source,args.output,args.scripts,args.geometry,args.survey)


if __name__=="__main__":
    main()
