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
    landmarks['grade_one']['description']='高一学堂北、中、南三排教室及后侧楼梯间和厕所均为三层，临状元桥的老前楼为两层。每排每层四间教室，相邻各排由庭院两侧的楼梯和走廊连通。'
    entry=data['local_revision']['academy_classrooms']['grade_one']
    floors = room_plan['floor_elevations_m']
    if len(floors) != 3 or len(room_plan['rooms']) != 36:
        raise ValueError('Expected the confirmed three-storey, 36-room layout')
    entry.update(teaching_storeys=len(floors), rear_stair_and_restroom_storeys=3,
                 model_storey_elevations_m=floors, classrooms_per_floor_per_row=4,
                 classroom_count=len(room_plan['rooms']), classroom_clear_depth_m=round(front['depth'], 2),
                 corridor_frontage_count=sum(len(room['corridor_sides']) for room in room_plan['rooms']))
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    main()
