"""Pack the old science hall courts inside the surrounding campus roads.

Blender: --python scripts/align-old-science-courts.py -- ASSETS OUTPUT
Pass --geometry for a local Shapely installation.
"""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import bpy
from mathutils import Vector


MODERN = Path('zones/zone_02_campus_modern.glb')
COLLIDER = Path('colliders/campus_collider.glb')
TREES = Path('zones/zone_03_foliage.glb')
OLD = 'O6 · 科学馆旁篮球场'
LAYOUT = '旧科学馆旁篮球场'
COURTS = (
    (-170.50,-20.0,-160.10,2.95),
    (-159.45,-20.0,-149.05,2.95),
    (-148.40,-20.0,-138.00,2.95),
    (-183.00,-17.4,-171.50,-10.35),
    (-180.50,-9.2,-171.50,-2.15),
)
MATERIALS = {
    'court_outer':'O6 · 球场红',
    'court_inner':'O6 · 球场绿',
    'lines':'O6 · 白线',
    'hoop':'O6 · 铁青',
    'rim':'O6 · 朱漆',
}


def plan():
    from shapely import Polygon, union_all
    courts = [[Vector((x,-z)) for x,z in ((left,near),(right,near),(right,far),(left,far))]
              for left,near,right,far in COURTS]
    return courts, union_all([Polygon(ring) for ring in courts])


def mesh_courts(scene, geometry, sports, layout, physics):
    mesh = geometry.Mesh()
    for ring in layout:
        mesh.prism(ring,-.23,-.006,'court_outer')
        if physics:
            continue
        center = sum(ring,Vector((0,0))) / len(ring)
        frame,length,width=sports.sports_frame(geometry,SimpleNamespace(points=ring,center=center))
        sports.basketball(geometry,mesh,frame,length,width,-.006)
    palette = None if physics else {key:bpy.data.materials.new(name) for key,name in MATERIALS.items()}
    obj=mesh.object(scene,LAYOUT,palette)
    obj['layout_source']='最新红框标注 · 旧科学馆旁校道围合地块'
    if physics:
        obj['collider_kind']='real_structure'


def prune_court_trees(scene, clip, document, file, region):
    from shapely import box
    bpy.context.window.scene=bpy.data.scenes.new('Courts foliage source')
    bpy.ops.import_scene.gltf(filepath=str(file),loglevel=4)
    bpy.context.view_layer.update()
    accessible=clip.scene_nodes(document)
    keep=box(-5000,-5000,5000,5000).difference(region)
    changed=0
    for old in bpy.context.scene.objects:
        if old.type!='MESH' or 'Foliage_' not in clip.mesh_name(old) or clip.in_bounds(old,keep):
            continue
        mesh, stems, _ = clip.trim_tree_batch(old,keep)
        if mesh is None:
            continue
        clip.drop_node(document,accessible[old.name])
        if mesh.polygons:
            obj=bpy.data.objects.new('球场树木净空 · '+old.name,mesh)
            for key,value in old.items():
                obj[key]=value
            obj['source_object']='Foliage_'+clip.mesh_name(old).split('Foliage_')[-1]
            scene.collection.objects.link(obj)
        changed+=stems
    print('COURT_TREES',changed,flush=True)


def update_metadata(data, area):
    item, = [entry for entry in data['landmarks'] if entry['id']=='science_courts']
    center=area.centroid
    updates={
        'position':[round(center.x,3),.02,round(-center.y,3)],
        'camera_pos':[-123.3,20.9,24.2],
        'camera_target':[round(center.x,3),.1,round(-center.y,3)],
        'walk_pos':[-154.3,.014,-8.5],
    }
    item.update(name=LAYOUT,description='旧科学馆旁、校道围合地块内的三片主场和两片小场。')
    for key,(x,y,z) in updates.items():
        item[key]=[x,y,z]
        item['blender_'+key]=[x,-z,y]
    item.pop('verification',None)
    item['survey']={'id':31,'map_version':31,'match':'最新红框标注及四周校道实测'}
    hall, = [entry for entry in data['landmarks'] if entry['id']=='old_science_hall']
    hall['walk_pos']=[-157.9,-.125,-22.0]
    hall['blender_walk_pos']=[-157.9,22.0,-.125]
    revision=data['local_revision']
    revision['old_science_courts']={'surface_area_m2':round(area.area,2),
                                    'fit':'围合地块内三片主场及两片小场','court_bounds_xz':COURTS}


def main():
    parser=ArgumentParser(description=__doc__)
    for name in ('assets','output'):
        parser.add_argument(name,type=Path)
    parser.add_argument('--geometry',type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    args.output.mkdir(parents=True,exist_ok=False)
    scripts=Path(__file__).resolve().parent
    sys.path.insert(0,str(scripts))
    if args.geometry:
        sys.path.insert(0,str(args.geometry.resolve()))
    codec=import_module('compact-campus-glb')
    helpers=import_module('rotate-heritage-halls')
    layout=import_module('relocate-qingling-square')
    clip=import_module('clip-campus-boundary')
    geometry=import_module('v50-garden')
    sports=import_module('v50-northwest-terrain')
    export=import_module('export-v50-academies')
    graft=import_module('connect-heritage-gate').graft
    data=json.loads((args.assets/'landmarks.json').read_text())
    courts,area=plan()
    for path in (MODERN,COLLIDER,TREES):
        physics=path==COLLIDER
        full_path=args.assets/path
        document,binary=helpers.read_glb(full_path.read_bytes())
        scene=bpy.data.scenes.new(LAYOUT)
        with TemporaryDirectory() as scratch:
            scratch=Path(scratch)
            if path in (MODERN,COLLIDER):
                obsolete={i for i in layout.nodes_in_scene(document)
                          if layout.source(document,i).startswith(OLD) or layout.source(document,i)==LAYOUT}
                if len(obsolete) not in (1,2):
                    raise ValueError('Expected the original oversized court meshes')
                layout.deactivate(document,obsolete)
                mesh_courts(scene,geometry,sports,courts,physics)
            if path==TREES:
                prune_court_trees(scene,clip,document,full_path,area)
            old=helpers.write_glb(document,binary)
            if scene.objects:
                addon=scratch/'site.glb'
                # Map exported material slots back to the existing materials.
                layout.existing_palette(scene,{m['name'] for m in document.get('materials',[])})
                export.export_scene(scene,addon,collider=physics)
                old=graft(helpers,old,addon.read_bytes())
            stage=scratch/'combined.glb'
            stage.write_bytes(old)
            doc,raw=codec.compact(*codec.read_glb(stage))
            dest=args.output/path
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(codec.write_glb(doc,raw))
    update_metadata(data,area)
    (args.output/'landmarks.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    print('COURT_SURVEY_AREA',round(area.area,2),flush=True)


if __name__=='__main__':
    main()
