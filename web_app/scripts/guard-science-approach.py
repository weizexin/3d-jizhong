"""Guard the measured drops at the science hall without obstructing its portal.

blender -b --factory-startup --python-exit-code 1 --python guard-science-approach.py -- \
  <input-assets> <output-assets> <第31版地图形体.json> [--scripts PATH]
"""

from argparse import ArgumentParser
import importlib
from math import ceil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector


ROOT = '校园平面校准'
ASSETS = {
    False: Path('zones/academies_v50.glb'),
    True: Path('colliders/academies_v50_collider.glb'),
}
APPROACH = '29 新科学馆 · 坡道两侧护栏'
COURTYARD = '29 新科学馆 · 场坪临空护栏'
# Runs were sampled against the final courtyard, road, approach and wing collision.
# Guard the four exposed diagonals and short returns alongside the entrance.
COURT_EXTENTS = (
    (0, .025, .975),
    (2, .012, .988),
    (4, 0, .913),
    (6, .015, .985),
    (7, .7215, .7377),
    (7, .8021, .8190),
)
RAIL_HEIGHT = 1.10
INSET = .12


def survey_runs(science, survey, transform):
    frames, bridges, start, direction, _ = science.survey(survey, transform)
    west = frames[-261]
    u, v = west.local(start)
    side = 1 if v > 0 else -1
    u = max(-west.length*.27, min(west.length*.27, u))
    entrance = west.point(u, side*(west.depth/2+.34))
    through = west.point(u, -side*(west.depth/2+1.60))
    slope, _, heights = science.approach(science.Mesh(), start, direction, entrance, through)
    yard = list(science.ring_edges(science.court_footprint(frames, bridges)))

    ramps = []
    for (a, b), start_ratio in (((0, 1), .57), ((3, 2), .42)):
        first = slope[0][a].lerp(slope[0][b], start_ratio)
        end = slope[2][a].lerp(slope[2][b], .028)
        ramps.append(([(first, heights[1]*start_ratio), (slope[0][b], heights[1]),
                       (slope[1][b], heights[2]), (end, heights[2])], 1 if a==0 else -1))
    floor = science.PLATFORM-.04
    court = [([(yard[i][0].lerp(yard[i][1], start), floor),
               (yard[i][0].lerp(yard[i][1], end), floor)], 1)
             for i, start, end in COURT_EXTENTS]
    return {APPROACH: ramps, COURTYARD: court}


def centerline(points, side):
    def outside(a, b):
        direction = (b-a).normalized()
        return Vector((direction.y, -direction.x))*side

    adjusted = []
    for i, (point, z) in enumerate(points):
        before = outside(points[i-1][0], point) if i else outside(point, points[i+1][0])
        after = outside(point, points[i+1][0]) if i+1 < len(points) else before
        normal = (before+after).normalized()
        xy = point - normal * (INSET / normal.dot(before))
        adjusted.append(Vector((xy.x, xy.y, z)))
    return adjusted


def rail_solid(mesh, a, b, thickness, bottom, top):
    line = (b-a).to_2d().normalized()
    across = Vector((-line.y, line.x))*thickness*.5
    ring = [a.to_2d()-across, b.to_2d()-across, b.to_2d()+across, a.to_2d()+across]
    lows = [a.z+bottom, b.z+bottom, b.z+bottom, a.z+bottom]
    highs = [a.z+top, b.z+top, b.z+top, a.z+top]
    mesh.prism(ring,lows,highs,'frame')


def post(mesh, p, width, bottom, top):
    corners = [(p.x+u*width*.5, p.y+v*width*.5) for u,v in ((-1,-1),(1,-1),(1,1),(-1,1))]
    mesh.prism([Vector(c) for c in corners],p.z+bottom,p.z+top,'frame')


def make_scene(scene, geometry, science, layout, world, collision):
    material = None if collision else science.materials()
    for name, runs in layout.items():
        mesh = geometry.Mesh()
        length = 0.0
        for points, side in runs:
            path = centerline(points,side)
            for i, (a,b) in enumerate(zip(path,path[1:])):
                span = (b-a).to_2d().length
                length += span
                if collision:
                    rail_solid(mesh,a,b,.11,.015,RAIL_HEIGHT)
                    continue
                rail_solid(mesh,a,b,.056,RAIL_HEIGHT-.052,RAIL_HEIGHT)
                rail_solid(mesh,a,b,.036,.14,.178)
                count = ceil(span/.138)
                for j in range(1,count):
                    post(mesh,a.lerp(b,j/count),.021,.17,RAIL_HEIGHT-.035)
                anchors = ceil(span/1.78)
                for j in range(0 if i==0 else 1,anchors+1):
                    post(mesh,a.lerp(b,j/anchors),.066,.025,RAIL_HEIGHT)
        mesh.vertices = [world @ Vector(point) for point in mesh.vertices]
        obj = mesh.object(scene,name+('碰撞' if collision else ''),material)
        obj['source_collection'] = '12  湖畔 · 教学区与场馆'
        obj['layout_source'] = '第31版科学馆场坪与状元桥北岸接馆坡道，终版碰撞实测临空边'
        print(name, f'{length:.2f} 米', '碰撞' if collision else '可视模型', flush=True)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('destination',type=Path)
    parser.add_argument('survey',type=Path)
    parser.add_argument('--scripts',type=Path,default=Path(__file__).resolve().parent)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0,str(args.scripts.resolve()))
    science, geometry, exporter, helpers, gate = [importlib.import_module(name) for name in (
        'v50-science','v50-garden','export-v50-academies','rotate-heritage-halls','connect-heritage-gate'
    )]
    source = {k:(args.source/path).read_bytes() for k,path in ASSETS.items()}
    projected = exporter.survey_transform()
    layout = survey_runs(science,args.survey,projected)
    if any((args.destination/path).exists() for path in ASSETS.values()):
        raise FileExistsError('Specify a new output folder.')
    for collision, path in ASSETS.items():
        scene = bpy.data.scenes.new('Science approach fall protection')
        graph,_ = helpers.read_glb(source[collision])
        sx,sy,sz = next(node['scale'] for node in graph['nodes'] if node['name']==ROOT)
        world = Matrix.Diagonal((sx,sz,sy,1)) @ projected
        make_scene(scene,geometry,science,layout,world,collision)
        with TemporaryDirectory() as folder:
            addon = Path(folder)/'rails.glb'
            exporter.export_scene(scene,addon,collider=collision)
            output = gate.graft(helpers,source[collision],addon.read_bytes())
        destination = args.destination/path
        destination.parent.mkdir(parents=True,exist_ok=True)
        with destination.open('xb') as stream:
            stream.write(output)


if __name__=='__main__':
    main()
