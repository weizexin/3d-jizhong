"""Re-export the arts building's walkable courtyard galleries onto the existing campus."""

from argparse import ArgumentParser
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))

BUILDING = '16 高三文科楼 · 建筑'


def export_overlay(source, destination, scene, temp, *, collision):
    academy = import_module('export-v50-academies')
    classroom = import_module('finish-academy-classrooms')
    helper = import_module('rotate-heritage-halls')
    layout = import_module('relocate-qingling-square')
    codec = import_module('compact-campus-glb')

    document, binary = codec.read_glb(source)
    label = BUILDING + ('碰撞' if collision else '')
    obsolete, = (i for i in layout.nodes_in_scene(document) if layout.source(document, i) == label)
    layout.deactivate(document, {obsolete})
    existing = {material['name']: i for i, material in enumerate(document.get('materials', []))}
    path = temp / destination.name
    academy.export_scene(scene, path, collider=collision)
    merged = classroom.graft(codec.write_glb(document, binary), path.read_bytes(), helper,
                              collision=collision, update_daylight=False)
    path.write_bytes(merged)
    document, binary = codec.read_glb(path)
    if not collision:
        # The rebuilt building keeps the original brick and mosaic textures
        # and uses the exported world-aligned UVs with those materials.
        rebuilt, = (n for n in document['nodes'] if n['name'] == BUILDING)
        material_records = document['materials']
        for primitive in document['meshes'][rebuilt['mesh']]['primitives']:
            name = material_records[primitive['material']]['name']
            primitive['material'] = existing.get(name, primitive['material'])
    document, binary = codec.compact(document, binary)
    destination.parent.mkdir(exist_ok=True)
    destination.write_bytes(codec.write_glb(document, binary))


def inspect_layout(geometry, senior, parts, flights, scale):
    frame, width, depth, wing = senior.arts_layout(geometry, parts)
    court_x, court_y = width-wing, depth-wing
    route_x, route_y = court_x+senior.ARTS_CORRIDOR/2, court_y+senior.ARTS_CORRIDOR/2

    def point(v):
        return [round(v.x*scale,5), round(v.z,5), round(-v.y*scale,5)]

    floors = []
    for level in (1, 2):
        ground = senior.ARTS_GRADE+senior.STOREY*level
        cycle = [(route_x,route_y),(-route_x,route_y),(-route_x,-route_y),
                 (route_x,-route_y),(route_x,route_y)]
        floors.append(dict(name=f'高三文科楼{level+1}楼外廊',
                           walk_pos=point(frame.point(5,route_y,ground)),
                           camera_pos=point(frame.point(-7,route_y,ground+1.61)),
                           camera_target=point(frame.point(3,route_y-.21,ground+1.55)),
                           courtyard_cam=point(frame.point(-7,route_y,ground+1.61)),
                           courtyard_target=point(frame.point(8,-court_y/3,ground+1.3)),
                           route=[point(frame.point(x,y,ground)) for x,y in cycle]))
    return dict(
        floors=floors,
        stair_flights=[[[point(p) for p in run] for run in pair] for pair in flights],
        stair_approaches=[
            [point(frame.point(3.97,y,senior.ARTS_GRADE+senior.STOREY*level))
             for y in (route_y,court_y+senior.ARTS_CORRIDOR+.75)]
            for level in range(3)
        ],
        corridor_nominal_width=round(senior.ARTS_CORRIDOR*scale,3),
    )


def main():
    parser = ArgumentParser(description=__doc__)
    for name in ('source', 'destination', 'survey'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    garden = import_module('v50-garden')
    senior = import_module('v50-senior-halls')
    exporter = import_module('export-v50-academies')
    academy = import_module('finish-academy-classrooms')
    survey = json.loads(args.survey.read_text(encoding='utf-8-sig'))
    project = exporter.survey_transform()
    shapes = {id_: points for id_, _, points in survey if id_ in senior.ARTS_IDS}
    parts = []
    for id_ in senior.ARTS_IDS:
        points = shapes[id_]
        if points[0] != points[-1]:
            raise ValueError(f'Open arts footprint {id_}')
        ring = [(project @ Vector((x,y,0))).to_2d() for x,y in points[:-1]]
        parts.append(ring if garden.signed_area(ring) > 0 else ring[::-1])
    visual, physical = garden.Mesh(), garden.Mesh()
    flights = senior.arts_hall(garden, visual, physical, parts)
    material = senior.make_materials(garden.linear, textured=False)
    visual_scene = bpy.data.scenes.new('Arts courtyard galleries')
    physical_scene = bpy.data.scenes.new('Walkable arts galleries')
    building = visual.object(visual_scene,BUILDING,material)
    collision = physical.object(physical_scene,BUILDING+'碰撞')
    senior.arts_texture_coordinates(building,material)
    for obj in (building,collision):
        obj['source_collection'] = '13  北区 · 教学与生活区'
        obj['layout_source'] = '第31版文科楼定位、文科楼外廊实拍、经核对的二三层回廊与楼梯'

    args.destination.mkdir(parents=True,exist_ok=False)
    with TemporaryDirectory(dir=args.destination) as directory:
        for scene, relative, is_collision in ((visual_scene,academy.RENDER,False),
                                              (physical_scene,academy.COLLISION,True)):
            export_overlay(args.source/relative,args.destination/relative,scene,Path(directory),
                           collision=is_collision)
    scale = json.loads((args.source/'landmarks.json').read_text())['horizontal_scale']
    layout = inspect_layout(garden,senior,parts,flights,scale)
    (args.destination/'文科楼外廊定位.json').write_text(json.dumps(layout,ensure_ascii=False,indent=2)+'\n')


if __name__ == '__main__':
    main()
