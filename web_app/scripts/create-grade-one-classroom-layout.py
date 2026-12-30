"""Lay out four teaching bays per row, with an open hall on the middle ground floor."""
import argparse
from importlib import import_module
import json
from pathlib import Path

LEVELS = import_module('grade-one-levels').FLOOR_ELEVATIONS
LONG = (.9993907, -.0348995)
ACROSS = (.0348995, .9993907)
BAYS = (
    ('north', '北排', (-347.05254, 115.17380), 11.172, (1,)),
    ('middle', '中排', (-345.77695, 151.69243), 8.464, (-1, 1)),
    ('south', '南排', (-344.52387, 187.56580), 11.172, (-1,)),
)
ROOM_EDGE = -1.50
BAY_PITCH = 8.45
PARTITION = .21
REAR_Q = -17.292
TEACHING_END_Q = REAR_Q + 4 * BAY_PITCH
FRONT_WALL_Q = 20.7
FRONT_LINK_Q = 28.9

def position(base, along, across):
    return [round(p + along*a + across*b, 6) for p,a,b in zip(base, LONG, ACROSS)]

def build(front_extension=0.):
    if not 0 <= front_extension <= 6.0:
        raise ValueError('Front extension must fit between the teaching rows and the old front hall')
    pitch = BAY_PITCH + front_extension / 4
    rows = []
    rooms = []
    open_bays = []
    for key, label, origin, width, sides in BAYS:
        row = {'id':key, 'origin_xz':origin, 'width':width, 'start_m':ROOM_EDGE,
               'end_m':ROOM_EDGE+4*pitch,'corridor_sides':sides,
               'depth_axis_xz':LONG, 'width_axis_xz':ACROSS}
        rows.append(row)
        depth = pitch-PARTITION
        ranges = ((2.00,depth/2-.17),(depth/2+.17,depth-2.00))
        for level, y in enumerate(LEVELS,1):
            for i in range(4):
                start = ROOM_EDGE+i*pitch+PARTITION/2
                room_code=f'{level}0{i+1}'
                if key == 'middle' and level == 1 and i in (1, 2):
                    open_bays.append({
                        'id': f'{key}-{room_code}', 'width': width, 'depth': depth, 'floor_y': y,
                        'origin_xz': position(origin, start, 0),
                        'depth_axis_xz': LONG, 'width_axis_xz': ACROSS, 'corridor_sides': sides,
                    })
                    continue
                doors=[{'side':s,'start':l,'end':r} for s in sides
                       for l,r in ((.45,1.78),(depth-1.78,depth-.45))]
                windows=[{'side':s,'start':l,'end':r,'sill':.92,'head':2.53}
                         for s in (-1,1) for l,r in ranges]
                rooms.append({
                    'id':f'{key}-{room_code}', 'room':f'{label} {room_code}',
                    'row':key,'level':level,'width':width,'depth':depth,
                    'floor_y':y,'origin_xz':position(origin,start,0),
                    'depth_axis_xz':LONG,'width_axis_xz':ACROSS,
                    'corridor_sides':sides,'door_openings':doors,'curtain_windows':windows,
                    'partition_after': key == 'middle' and level == 1 and i == 0,
                })
    return {
        'rooms': rooms, 'open_bays': open_bays, 'rows': rows, 'floor_elevations_m': LEVELS,
        'partition_m': PARTITION, 'bay_pitch_m': pitch,
        'front_extension': {
            'meters': front_extension, 'axis_origin_xz': [-330, 151], 'axis_xz': LONG,
            'rear_m': REAR_Q, 'teaching_end_m': TEACHING_END_Q,
            'front_wall_m': FRONT_WALL_Q, 'front_link_m': FRONT_LINK_Q,
        },
    }

if __name__=='__main__':
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('output',type=Path)
    arg.add_argument('--front-extension', type=float, default=0.)
    args=arg.parse_args()
    args.output.write_text(json.dumps(build(args.front_extension),ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
