"""Export the rebuilt Grade One classroom shells, corridor doors and glazing."""
from argparse import ArgumentParser
from importlib import import_module
from math import ceil
from pathlib import Path
import json
import sys

import bpy
from mathutils import Vector

ROOM_TOP = 3.33
WALL = .26
DOOR_TOP = 2.36
FLOOR_THICKNESS = .23

COLORS = {
    'plaster': ('暖白墙', 'ded8ca', .80),
    'ceiling': ('暖白天花板', 'ebe6dd', .83),
    'mortar': ('清水砖灰缝', 'a17e68', .88),
    'brick': ('红砖', 'a55a48', .85),
    'brick_dark': ('深红砖', '974f3f', .85),
    'brick_light': ('暖红砖', 'b36751', .85),
    'threshold': ('门外齐平走廊地砖', 'cec69c', .75),
    'concrete': ('灰石带', 'b4afa2', .88),
    'grout': ('米灰地砖灰缝', '928d80', .90),
    'tile': ('米灰教室地砖', 'bbb6a8', .81),
    'tile_light': ('浅米灰教室地砖', 'c7c1b4', .81),
    'tile_warm': ('暖米灰教室地砖', 'bdb3a1', .81),
    'skirting': ('灰色踢脚线', '877f72', .87),
    'doorframe': ('深棕门框', '624236', .75),
    'windowframe': ('墨灰玻璃窗框', '485450', .66),
    'glass': ('微青通透平板玻璃', 'a7cacf', .22),
}


class Classroom:
    def __init__(self, room, geometry, visible, physical):
        self.room = room
        self.geometry = geometry
        self.visible = visible
        self.physical = physical
        self.half = room['width']/2
        self.depth = room['depth']
        self.level = room['floor_y']
        self.origin = Vector(room['origin_xz'])
        self.along = Vector(room['depth_axis_xz'])
        self.across = Vector(room['width_axis_xz'])

    def xy(self, x, z):
        p = self.origin + x*self.along + z*self.across
        return Vector((p.x, -p.y))

    def outline(self, x0, x1, z0, z1):
        return [self.xy(x, z) for x,z in ((x0,z0),(x1,z0),(x1,z1),(x0,z1))]

    def box(self, mesh, x0, x1, z0, z1, y0, y1, material):
        mesh.prism(self.outline(x0,x1,z0,z1), self.level+y0, self.level+y1, material)

    def solid(self, x0,x1,z0,z1,y0,y1, name):
        self.box(self.visible,x0,x1,z0,z1,y0,y1,name)
        self.box(self.physical,x0,x1,z0,z1,y0,y1,name)

    def horizontal(self, mesh, x0,x1,z0,z1,y, name, reverse=False):
        points=self.outline(x0,x1,z0,z1)
        if (self.geometry.signed_area(points)<0)==(not reverse):
            points.reverse()
        mesh.face([(p.x,p.y,self.level+y) for p in points],name)

    def wall_box(self, side, start, end, y0, y1, name, *, collide=True):
        off = side*self.half
        z0,z1=sorted((off,off+side*WALL))
        if collide:
            self.solid(start,end,z0,z1,y0,y1,name)
        else:
            self.box(self.visible,start,end,z0,z1,y0,y1,name)

    def brick_face(self, side, start, end, y0, y1):
        if end-start<.045 or y1-y0<.035:
            return
        self.wall_box(side,start,end,y0,y1,'mortar')
        outside = side*(self.half+WALL)
        inside = side*self.half
        self.box(self.visible,start,end,*sorted((inside,inside+side*.009)),y0,y1,'plaster')
        if y0==0:
            self.box(self.visible,start,end,*sorted((inside,inside-side*.012)),.012,.107,'skirting')
        for row in range(ceil((y1-y0)/.085)):
            lo=y0+row*.085+.004
            hi=min(y1,y0+(row+1)*.085)-.004
            if hi-lo<.006:
                continue
            offset=start-.112*(row%2)
            for col in range(ceil((end-offset)/.225)):
                a=max(start,offset+col*.225)+.0035
                b=min(end,offset+(col+1)*.225)-.0035
                if b-a<.012:
                    continue
                material=('brick','brick','brick','brick_dark','brick_light')[(row*17+col*23)%5]
                self.box(self.visible,a,b,*sorted((outside,outside+side*.010)),lo,hi,material)

    def open_side(self, side):
        windows=[{**w,'kind':'window'} for w in self.room['curtain_windows'] if w['side']==side]
        doors=[{**d,'kind':'door'} for d in self.room['door_openings'] if d['side']==side]
        openings=sorted(windows+doors,key=lambda o:o['start'])
        cursor = 0.
        for o in openings:
            a,b=o['start'],o['end']
            self.brick_face(side,cursor,a,0,ROOM_TOP)
            cursor=b
            if o['kind']=='door':
                self.brick_face(side,a,b,DOOR_TOP,ROOM_TOP)
                self.frame(side,a,b,0,DOOR_TOP,'doorframe',sill=False)
            else:
                self.brick_face(side,a,b,0,o['sill'])
                self.brick_face(side,a,b,o['head'],ROOM_TOP)
                self.frame(side,a,b,o['sill'],o['head'],'windowframe',sill=True)
        self.brick_face(side,cursor,self.depth,0,ROOM_TOP)

    def frame(self, side, start,end,bottom,top,name, *, sill):
        off = side*(self.half+WALL*.49)
        z0,z1 = off-.10, off+.10
        for a,b in ((start,start+.045),(end-.045,end)):
            self.box(self.visible,a,b,z0,z1,bottom,top,name)
        self.box(self.visible,start,end,z0,z1,top-.055,top,name)
        if not sill:
            return
        self.box(self.visible,start,end,z0,z1,bottom,bottom+.049,name)
        center=(start+end)/2
        self.box(self.visible,center-.022,center+.022,z0,z1,bottom,top,name)
        self.box(self.visible,start+.035,end-.035,off-.008,off+.008,bottom+.031,top-.035,'glass')
        self.box(self.physical,start,end,off-.02,off+.02,bottom,top,'glass')
        self.box(self.visible,start-.055,end+.055,off-.20,off+.20,bottom-.050,bottom,'concrete')

    def build_floor(self, separate_wall):
        half,depth = self.half,self.depth
        for mesh in (self.visible,self.physical):
            self.box(mesh,-separate_wall/2,depth+separate_wall/2,-half-WALL-.025,half+WALL+.025,
                     -FLOOR_THICKNESS,0,'concrete')
        for side in self.room['corridor_sides']:
            z0,z1=sorted((side*(half+WALL),side*(half+.718)))
            self.box(self.visible,-separate_wall/2,depth+separate_wall/2,z0,z1,-FLOOR_THICKNESS,.003,'threshold')
            self.box(self.physical,-separate_wall/2,depth+separate_wall/2,z0,z1,-FLOOR_THICKNESS,0,'threshold')

    def build(self, separate_wall):
        half,depth = self.half,self.depth
        self.build_floor(separate_wall)
        self.horizontal(self.visible,0,depth,-half,half,.009,'grout')
        nx,nz=ceil(depth/.64),ceil(2*half/.64)
        for i in range(nx):
            for j in range(nz):
                tone=(i*31+j*17+i*j*7)%15
                mat='tile_warm' if tone==1 else 'tile_light' if tone in (2,3,4) else 'tile'
                self.horizontal(self.visible,depth*i/nx+.004,depth*(i+1)/nx-.004,
                                -half+2*half*j/nz+.004,-half+2*half*(j+1)/nz-.004,.013,mat)
        self.solid(-separate_wall,0,-half,half,0,ROOM_TOP,'plaster')
        if self.room['id'].endswith('04') or self.room.get('partition_after'):
            self.solid(depth,depth+separate_wall,-half,half,0,ROOM_TOP,'plaster')
        self.horizontal(self.visible,0,depth,-half,half,3.30,'ceiling',reverse=True)
        self.box(self.physical,0,depth,-half,half,3.30,3.34,'ceiling')
        for side in (-1,1):
            self.open_side(side)

def palette(geometry):
    materials={}
    for key,(name,color,roughness) in COLORS.items():
        mat=bpy.data.materials.new(f'高一四间教室 · {name}')
        rgb=tuple(geometry.linear(int(color[i:i+2],16)/255) for i in (0,2,4))
        mat.diffuse_color=(*rgb,1)
        mat.use_nodes=True
        shader=mat.node_tree.nodes['Principled BSDF']
        shader.inputs['Base Color'].default_value=(*rgb,1)
        shader.inputs['Roughness'].default_value=roughness
        if key=='glass':
            mat.surface_render_method='BLENDED'
            shader.inputs['Alpha'].default_value=.30
            shader.inputs['Metallic'].default_value=.10
        elif key in ('ceiling','plaster'):
            shader.inputs['Emission Color'].default_value=(*rgb,1)
            shader.inputs['Emission Strength'].default_value=.10
        materials[key]=mat
    return materials

def main():
    parser=ArgumentParser(description=__doc__)
    parser.add_argument('layout',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--scripts',type=Path,required=True)
    args=parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    sys.path.insert(0,str(args.scripts.resolve()))
    geo=import_module('v50-garden')
    exporter=import_module('relocate-qingling-square')
    data=json.loads(args.layout.read_text(encoding='utf-8'))
    rooms=data['rooms']
    opens=data.get('open_bays', [])
    floors = data['floor_elevations_m']
    assert sorted(bay['id'] for bay in opens) == ['middle-102', 'middle-103']
    assert len(rooms) + len(opens) == 4 * len(data['rows']) * len(floors)
    render_mesh, collision_mesh=geo.Mesh(),geo.Mesh()
    for room in rooms:
        Classroom(room,geo,render_mesh,collision_mesh).build(data['partition_m'])
    for bay in opens:
        hall = Classroom(bay, geo, render_mesh, collision_mesh)
        hall.build_floor(data['partition_m'])
        half_partition = data['partition_m'] / 2
        hall.horizontal(render_mesh, -half_partition, hall.depth + half_partition, -hall.half - WALL,
                        hall.half + WALL, .009, 'threshold')
    args.output.mkdir(parents=True,exist_ok=True)
    for kind,mesh,physical in [('教室楼体',render_mesh,False),('教室楼体碰撞',collision_mesh,True)]:
        name='高一学堂 · 四间'+kind
        scene=bpy.data.scenes.new(name)
        obj=mesh.object(scene,name,None if physical else palette(geo))
        obj['layout_source']='用户确认每排四间，同一排采用实测走廊轴、房宽和层高'
        exporter.export_scene(scene,args.output/(kind+'.glb'),physical)
    frontage_count = sum(len(room['corridor_sides']) for room in rooms)
    openings = 2 * frontage_count
    print(f'Rebuilt {len(rooms)} classrooms with {openings} corridor doorways and {openings} corridor windows.')


if __name__=='__main__':
    main()
