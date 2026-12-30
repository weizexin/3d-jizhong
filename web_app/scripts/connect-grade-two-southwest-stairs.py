"""Open and connect the third-floor mouth of the Grade Two southwest rear stair."""
import argparse
import json
from importlib import import_module
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bmesh
import bpy
from mathutils import Vector


GUARDS = '22 高二学堂 · 补齐临空栏杆'
CONNECTION = '22 高二学堂 · 西南排后梯三四层接板与护栏'
LEVEL = 7.69
MIDDLE = 9.465
TOP = 11.24
LEFT = (-212.98, -209.43)
RIGHT = (-207.66, -204.11)
SCALE = 1.078
# Grade Two is translated before the campus horizontal calibration.
OFFSET = Vector((-3.243316650390625, .1493419110774994, 0))
MATERIALS = {
    'steel': '学堂 · 临空栏杆深灰钢漆',
    'cap': '学堂 · 后楼梯红棕扶手',
    'tile': '学堂 · 后楼梯接板米灰砖',
}


def world(atlas):
    return Vector(((atlas.x + OFFSET.x) * SCALE, (atlas.y + OFFSET.y) * SCALE, atlas.z))


def atlas(world):
    return Vector((world.x / SCALE - OFFSET.x, world.y / SCALE - OFFSET.y, world.z))


def remove_terminal_guard(obj, existing):
    def on_guard(p):
        p = atlas(p)
        q, r = p.dot(existing.ACROSS), p.dot(existing.REAR)
        return -209.44 <= q <= -203.51 and 244.37 <= r <= 244.49 and 7.65 <= p.z <= 8.79

    work = bmesh.new()
    try:
        work.from_mesh(obj.data)
        faces = [face for face in work.faces if all(on_guard(v.co) for v in face.verts)]
        if len(faces) < 12:
            raise ValueError(f'Third-floor end guard was not found in {obj.name}: {len(faces)} faces')
        print(f'Replaced only the third-floor rear stair end guard: {len(faces)} triangle faces')
        bmesh.ops.delete(work,geom=faces,context='FACES')
        work.to_mesh(obj.data)
        obj.data.update()
    finally:
        work.free()


def connector(existing, geometry):
    visual, physical = geometry.Mesh(), geometry.Mesh()
    pos = existing.position
    def guard(a, b, slope=False):
        existing.guard(geometry, visual, physical, pos(*a), pos(*b), slope)
    def landing(bounds, start, finish, y):
        q0, q1 = bounds
        points = [pos(q,r,y).to_2d() for q,r in ((q0,start),(q1,start),(q1,finish),(q0,finish))]
        for mesh in (visual,physical):
            mesh.prism(points,y-.155,y,'tile')

    # Use the apron profile of the flight immediately below.
    landing(RIGHT, 244.490, 245.423, LEVEL)
    left_inner, left_outer = LEFT[1]-.058, LEFT[0]+.058
    right_inner, right_outer = RIGHT[0]+.058, RIGHT[1]-.058
    guard((LEFT[1]+.048,244.43,LEVEL),(RIGHT[0]-.048,244.43,LEVEL))
    guard((RIGHT[1]+.048,244.43,LEVEL),(-203.57,244.43,LEVEL))
    guard((right_inner,244.49,LEVEL),(right_inner,249.82,MIDDLE),True)
    guard((left_inner,250.13,MIDDLE),(left_inner,244.52,TOP),True)
    guard((right_inner,249.83,MIDDLE),(left_inner,249.83,MIDDLE))
    guard((right_outer,244.49,LEVEL),(right_outer,249.76,MIDDLE),True)
    guard((right_outer,249.76,MIDDLE),(right_outer,251.63,MIDDLE),True)
    guard((left_outer,250.21,MIDDLE),(left_outer,244.52,TOP),True)
    guard((left_outer,250.21,MIDDLE),(left_outer,251.63,MIDDLE),True)
    guard((right_outer,251.63,MIDDLE),(left_outer,251.63,MIDDLE))

    # The original masonry steps stay visible. Match the continuous physics
    # slopes of the two lower storeys so both ends can negotiate the new run.
    right = sum(RIGHT)/2
    left = sum(LEFT)/2
    sloped_segments = [
        ((right,244.62,LEVEL+.006),(right,245.392,LEVEL+.205)),
        ((right,245.392,LEVEL+.205),(right,249.727,MIDDLE+.007)),
        ((right,249.727,MIDDLE+.007),(right,249.87,MIDDLE+.001)),
        ((left,250.77,MIDDLE+.006),(left,250.265,MIDDLE+.205)),
        ((left,250.265,MIDDLE+.205),(left,245.937,TOP+.008)),
        ((left,245.937,TOP+.008),(left,245.25,TOP+.001)),
    ]
    for a,b in sloped_segments:
        existing.bar(physical,pos(*a),pos(*b),3.48,.15,'tile')
    for mesh in (visual,physical):
        mesh.vertices = [world(p) for p in mesh.vertices]
    return visual,physical


def update(source, target, scratch, tools, mesh, physical):
    helpers, layout, graft, compact, existing = tools
    original, binary = helpers.read_glb(source.read_bytes())
    indices = {i for i in layout.nodes_in_scene(original) if layout.source(original,i)==GUARDS}
    if len(indices)!=1 or any(layout.source(original,i)==CONNECTION for i in layout.nodes_in_scene(original)):
        raise ValueError(f'Expected the original southwest Grade Two guard in {source}')
    label = 'collision' if physical else 'visible'
    scene, (ob,) = layout.embedded_meshes(helpers,original,binary,indices,scratch/f'{label}-original.glb')
    remove_terminal_guard(ob,existing)
    ob['source_object'] = GUARDS
    palette = None
    if not physical:
        names = {material['name'] for material in original['materials']}
        palette = layout.existing_palette(scene,names,MATERIALS.values())
        palette = {key:palette[name] for key,name in MATERIALS.items()}
    connection = mesh.object(scene,CONNECTION,palette)
    connection['layout_source'] = '沿用原高二西南排后梯两组踏步的三层右跑入口与接板'
    supplement = layout.export_scene(scene,scratch/f'{label}-revised.glb',physical)
    layout.deactivate(original,indices)
    target.write_bytes(graft.graft(helpers,helpers.write_glb(original,binary),supplement))
    graph,data = compact.read_glb(target)
    graph,data = compact.compact(graph,data)
    target.write_bytes(compact.write_glb(graph,data))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assets',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--scripts',type=Path,default=Path(__file__).resolve().parent)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    if args.assets.resolve()==args.output.resolve():
        parser.error('Input and output directories must differ')
    sys.path.insert(0,str(args.scripts.resolve()))
    modules=tuple(import_module(name) for name in ('rotate-heritage-halls','relocate-qingling-square',
                  'connect-heritage-gate','compact-campus-glb','complete-academy-guards'))
    existing=modules[-1]
    visible,physical=connector(existing,import_module('v50-garden'))
    with TemporaryDirectory(dir=args.output.parent) as temp:
        for path,mesh,collision in (('zones/academies_v50.glb',visible,False),
              ('colliders/academies_v50_collider.glb',physical,True)):
            target=args.output/path
            target.parent.mkdir(parents=True,exist_ok=True)
            update(args.assets/path,target,Path(temp),modules,mesh,collision)
    markers=json.loads((args.assets/'landmarks.json').read_text(encoding='utf-8'))
    markers.setdefault('local_revision',{})['grade_two_southwest_stairs_fourth_floor_connection']={
        'finished_levels_m':[LEVEL,MIDDLE,TOP],
        'bottom_landing_runtime_xz':[[round(world(existing.position(q,r,LEVEL)).x,4),
                                      round(-world(existing.position(q,r,LEVEL)).y,4)]
                                     for q,r in ((RIGHT[0],244.490),(RIGHT[1],244.490),
                                                 (RIGHT[1],245.423),(RIGHT[0],245.423))],
    }
    (args.output/'landmarks.json').write_text(json.dumps(markers,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__=='__main__':
    main()
