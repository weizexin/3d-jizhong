"""Transplant the five user-selected dorm buildings, holding our campus sites."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0,str(Path(__file__).resolve().parent))
from approved_dorm_selectors import classify


MODEL = Path('zones/academies_v50.glb')
COLLIDER = Path('colliders/academies_v50_collider.glb')


def select(layout, document):
    return {i: group for i in layout.nodes_in_scene(document)
            if (group := classify(layout.source(document,i))) is not None}


def centers(objects):
    parts={}
    for obj in objects:
        name=obj.get('source_object',obj.name)
        parts.setdefault(classify(name),[]).extend(v.co for v in obj.data.vertices)
    result={}
    for group,pts in parts.items():
        lo,hi=[Vector(tuple(test(v[j] for v in pts) for j in range(3))) for test in (min,max)]
        midpoint=(lo+hi)/2
        midpoint.z=lo.z
        result[group]=midpoint
    return result


def source_tree(helpers,layout,path,temp_name):
    doc,raw=helpers.read_glb(path.read_bytes())
    selected=select(layout,doc)
    scene,meshes=layout.embedded_meshes(helpers,doc,raw,set(selected),temp_name)
    return doc,raw,selected,scene,meshes


def opaque_bundle(scene):
    for mesh in (o for o in scene.objects if o.type=='MESH'):
        for mat in mesh.data.materials:
            if mat and mat.use_nodes:
                for node in tuple(mat.node_tree.nodes):
                    if node.type=='TEX_IMAGE':
                        mat.node_tree.nodes.remove(node)


def main():
    parser=ArgumentParser(description=__doc__)
    for name in ('current','upstream','output'):
        parser.add_argument(name,type=Path)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    layout=import_module('relocate-qingling-square')
    helpers=import_module('rotate-heritage-halls')
    codec=import_module('compact-campus-glb')
    graft=import_module('connect-heritage-gate').graft
    args.output.mkdir(exist_ok=False)
    moves={}
    with TemporaryDirectory(dir=args.output) as folder:
        temp=Path(folder)
        for relative,physical in ((MODEL,False),(COLLIDER,True)):
            base,buf,obsolete,current_scene,current=source_tree(helpers,layout,args.current/relative,temp/'current.glb')
            old=centers(current)
            _,_,_,scene,up=source_tree(helpers,layout,args.upstream/relative,temp/'upstream.glb')
            fresh=centers(up)
            if fresh.keys()!=old.keys() or len(old)!=5:
                raise ValueError(f'Unexpected dorm selection {list(old)} / {list(fresh)}')
            if not physical:
                moves={group:old[group]-fresh[group] for group in old}
                if fresh['b'].z<10:
                    # The restored B building extends several metres below its entrance threshold.
                    moves['b'].z=31.82-3.17
            for item in up:
                code=classify(item.get('source_object',item.name))
                item.data.transform(Matrix.Translation(moves[code]))
            if not physical:
                opaque_bundle(scene)
            addition=layout.export_scene(scene,temp/'added.glb',physical=physical)
            if not physical:
                extra,_=helpers.read_glb(addition)
                names={m['name'] for m in base['materials']}
                base['materials'].extend(m for m in extra['materials'] if m['name'] not in names)
            layout.deactivate(base,set(obsolete))
            joined=temp/'joined.glb'
            joined.write_bytes(graft(helpers,helpers.write_glb(base,buf),addition))
            d,b=codec.read_glb(joined)
            d,b=codec.compact(d,b)
            dest=args.output/relative
            dest.parent.mkdir(parents=True)
            dest.write_bytes(codec.write_glb(d,b))
            print(relative,'DORMS', {g:tuple(round(v,3) for v in t) for g,t in moves.items()}, flush=True)
    (args.output/'dorm-placements.json').write_text(json.dumps({g:list(t) for g,t in moves.items()}))


if __name__=='__main__':
    main()
