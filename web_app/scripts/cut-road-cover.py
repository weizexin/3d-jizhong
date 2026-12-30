"""Cut the rendered low terrain strictly along existing confirmed asphalt."""
import argparse
import json
import math
from pathlib import Path
import sys

import numpy as np
from shapely import LineString, Polygon, constrained_delaunay_triangles, get_parts, prepare, union_all

ROUTES = {
    'first-08', 'first-09', 'first-11', 'first-12', 'first-33', 'model-33', 'track-west-close',
}

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('geometry', type=Path)
    ap.add_argument('routes', type=Path)
    ap.add_argument('output', type=Path)
    args=ap.parse_args(sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else None)
    shapes=json.loads(args.geometry.read_text())
    data=json.loads(args.routes.read_text())['polylines']
    corridors=union_all([LineString(row['xz']).buffer(9.25 if row["id"] == "first-11" else 6.5) for row in data if row['id'] in ROUTES])
    prepare(corridors)
    road_tiles=[]
    for mesh in shapes['roads']:
        vertices=np.asarray(mesh['positions']).reshape(-1,3)
        for face in np.asarray(mesh['indices']).reshape(-1,3):
            points=vertices[face]
            if abs(points[:,1]).max() > 3:
                continue
            asphalt=Polygon(points[:,(0,2)])
            if asphalt.area > 1e-7 and corridors.intersects(asphalt):
                road_tiles.append(corridors.intersection(asphalt))
    # Use unbuffered geometry so the road covers each entire coplanar cutout.
    footprint=union_all(road_tiles)
    assert 4_500 < footprint.area < 9_500, footprint.area
    prepare(footprint)
    revised,stats=[],[]
    for mesh in shapes['terrain']:
        vertices=np.asarray(mesh['positions']).reshape(-1,3)
        normals=np.asarray(mesh['normals']).reshape(-1,3)
        source=np.asarray(mesh['indices']).reshape(-1,3)
        result_vertices=vertices.tolist()
        result_normals=normals.tolist()
        result_faces=[]
        clipped, area = 0, 0
        fragments={}
        for face in source:
            points=vertices[face]
            # Walls and overpasses may project over a road while staying far above it.
            if points[:,1].max() > 3 or points[:,1].min() < -1:
                result_faces.append(face.tolist())
                continue
            surface=Polygon(points[:,(0,2)])
            if surface.area < 1e-7 or not footprint.intersects(surface):
                result_faces.append(face.tolist())
                continue
            difference=surface.difference(footprint)
            missing=surface.area-difference.area
            if missing<1e-6:
                result_faces.append(face.tolist())
                continue
            area+=missing
            clipped+=1
            x0,z0=points[0,(0,2)]
            transform=(points[1:,(0,2)]-[[x0,z0]]).T
            inverse=np.linalg.inv(transform)
            orientation=np.linalg.det(transform)
            for polygon in get_parts(difference):
                if polygon.geom_type != 'Polygon' or polygon.area < 1e-9:
                    continue
                for part in get_parts(constrained_delaunay_triangles(polygon)):
                    if part.area < 1e-9:
                        continue
                    corners=np.asarray(part.exterior.coords)[:3]
                    turns=(corners[1,0]-corners[0,0])*(corners[2,1]-corners[0,1])-(corners[1,1]-corners[0,1])*(corners[2,0]-corners[0,0])
                    if turns*orientation<0:
                        corners=np.flip(corners,axis=0)
                    local=[]
                    coords=(corners-[[x0,z0]]) @ inverse.T
                    for (x,z),(u,v) in zip(corners,coords):
                        weights=np.array([1-u-v,u,v])
                        y=weights @ points[:,1]
                        normal=weights @ normals[face]
                        length=np.linalg.norm(normal)
                        if length>1e-7:
                            normal/=length
                        key=tuple(round(t,6) for t in [x,y,z,*normal])
                        if key not in fragments:
                            fragments[key]=len(result_vertices)
                            result_vertices.append([x,y,z])
                            result_normals.append(normal.tolist())
                        local.append(fragments[key])
                    if len(set(local))==3:
                        result_faces.append(local)
        stats.append({'source':len(source),'cut_triangles':clipped,'cut_area_m2':round(area,2),'result':len(result_faces)})
        if clipped:
            used=sorted({i for face in result_faces for i in face})
            index_map={old:new for new,old in enumerate(used)}
            revised.append({
                'positions':[v for i in used for v in result_vertices[i]],
                'normals':[v for i in used for v in result_normals[i]],
                'indices':[index_map[i] for face in result_faces for i in face],
            })
        else:
            revised.append(None)
    assert sum(stat['cut_area_m2'] for stat in stats)>2_000, stats
    print(json.dumps({'asphalt_footprint_m2':round(footprint.area,2),'terrain':stats}))
    args.output.write_text(json.dumps({'checksum':shapes['checksum'],'parts':revised}))

main()
