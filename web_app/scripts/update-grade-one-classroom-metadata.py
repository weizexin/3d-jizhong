from pathlib import Path
import argparse
import json


def main():
    parser = argparse.ArgumentParser(description='Update the Grade One classroom view after relayout.')
    parser.add_argument('assets', type=Path)
    parser.add_argument('room_layout', type=Path)
    parser.add_argument('furniture_layout', type=Path)
    args = parser.parse_args()
    path = args.assets/'landmarks.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    room_plan = json.loads(args.room_layout.read_text(encoding='utf-8'))
    furniture = json.loads(args.furniture_layout.read_text(encoding='utf-8'))
    front = next(room for room in room_plan['rooms'] if room['id']=='north-101')
    furniture_plan = next(room for room in furniture['rooms'] if room['id']==front['id'])
    anchor = [front['origin_xz'][0],front['floor_y'],front['origin_xz'][1]]
    walk = furniture_plan['route_points']['1:1'][3]
    camera = [walk[0],round(walk[1]+1.65,4),walk[2]]
    target = [anchor[0],round(anchor[1]+1.53,4),anchor[2]]
    landmarks = {entry['id']:entry for entry in data['landmarks']}
    classroom = landmarks['grade_one_classroom']
    for key, xyz in zip(('position','walk_pos','camera_pos','camera_target'),(anchor,walk,camera,target)):
        classroom[key]=xyz
        classroom[f'blender_{key}']=[xyz[0],-xyz[2],xyz[1]]
    classroom['description']='北排一楼第一间教室。每两张暖黄木纹单人桌并排，走廊侧前后各一道门，中间两扇宽玻璃窗。'
    landmarks['grade_one']['description'] = (
        '高一学堂北、中、南三排教室和后侧梯厕均为三层，临状元桥的老前楼为两层。'
        '每排每层四个开间，中排一楼两端为教室，中间两个开间贯通留空。'
    )
    entry=data['local_revision']['academy_classrooms']['grade_one']
    floors = room_plan['floor_elevations_m']
    bay_specs = room_plan['open_bays']
    open_bays = [bay['id'] for bay in bay_specs]
    if len(floors) != 3 or len(room_plan['rooms']) != 34 or open_bays != ['middle-102', 'middle-103']:
        raise ValueError('Expected the three-storey layout with two open ground-floor bays')
    first, second = bay_specs

    def world(bay, along, across):
        x, z = [p + along * a + across * b for p, a, b in zip(
            bay['origin_xz'], bay['depth_axis_xz'], bay['width_axis_xz']
        )]
        return [round(x, 5), bay['floor_y'], round(z, 5)]

    side_offset = first['width'] / 2 + .53
    open_walks = [
        [world(bay, bay['depth'] / 2, side * side_offset) for side in (-1, 0, 1)]
        for bay in bay_specs
    ]
    open_walks.append([world(first, .65, 0), world(second, second['depth'] - .65, 0)])
    entry.pop('classrooms_per_floor_per_row', None)
    entry.update(teaching_storeys=len(floors), rear_stair_and_restroom_storeys=3,
                 model_storey_elevations_m=floors, bays_per_floor_per_row=4,
                 middle_ground_floor_classrooms=2, middle_ground_floor_open_bays=open_bays,
                 middle_ground_open_walks_xyz=open_walks,
                 bay_pitch_m=room_plan['bay_pitch_m'], forward_extension=room_plan['front_extension'],
                 classroom_count=len(room_plan['rooms']), classroom_clear_depth_m=round(front['depth'], 2),
                 corridor_frontage_count=sum(len(room['corridor_sides']) for room in room_plan['rooms']))
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    main()
