"""Refresh map landmarks and viewpoints for the rebuilt campus geometry."""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import dist
from pathlib import Path


ASSET = 'assets/zones/academies_v50.glb'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def triplet(x,y,z):
    return [round(value,3) for value in (x,z,-y)]


def place(item, coordinates, *, asset=None):
    for name, values in coordinates.items():
        x,y,z = item[name] = values
        item[f'blender_{name}'] = [x,-z,y]
    if asset:
        item['zone_asset'] = asset
    item.pop('verification',None)


def gate(item):
    place(item,{'camera_pos':[0,7.8,64.0], 'camera_target':[0,8.0,0], 'walk_pos':[0,.09,8]})
    item['description'] = '老校区三连牌坊式山门，中门题有宋庆龄书写的校名。中坊两侧的低檐接到侧坊，再沿青瓦直廊西接皓东堂、东接寿屏堂。两堂外墙与中坊砖柱齐线。'


def gate_hall(item, forward, fit):
    x,y,z = item['position']
    scale,shift = fit
    x = round(x*scale+shift,3)
    place(item,{'position':[x,y,round(z+forward,3)],
                'camera_pos':[x,7.4,round(z+forward+26,3)],
                'camera_target':[x,4.85,round(z+forward+2.9,3)],
                'walk_pos':[x,.034,13.5]})
    anchor = item['survey']['projected_xy']
    item['survey']['offset_m'] = round(dist((x,-item['position'][2]),anchor),3)
    item['description'] += ' 朝校门外的砖墙面与中坊砖柱对齐，沿青瓦直廊接至牌坊。'


def lobby(item, data):
    entry = triplet(*data['position'])
    forward = triplet(*data['forward'])
    x,y,z = entry
    dx,_,dz = forward
    place(item,{'camera_pos':[round(x+dx*34,3),12.6,round(z+dz*34,3)],
                'camera_target':[x,y+4.2,z],'walk_pos':triplet(*data['stair_foot'])})
    item['description'] = '大堂正门居中，面向状元桥。门前有三级灰石台阶，二楼朝桥一侧是办公室，院侧有带护栏的连通走廊。'
    item['entrance'] = {'position':entry,'forward':forward,'bridge_approach':triplet(*data['approach']),
                        'stair_treads_m':data['stair_tread_heights_m']}
    room = data['lobby']
    item['lobby'] = {'level_m':round(room['level_m'],3), 'clear_width_m':round(room['clear_width_m'],3),
                     'cross_gallery':[triplet(*point) for point in room['cross_gallery']]}


def surveyed(item, data, description):
    keys = ('position','camera_pos','camera_target','walk_pos')
    place(item,{key:data[key] for key in keys},asset=ASSET)
    item['description'] = description
    anchor = item['survey'].get('projected_xy')
    x,_,z = item['position']
    item['survey'].update({'map_version':31,'footprints':data['source_footprints']})
    if anchor:
        item['survey']['offset_m'] = round(dist((x,-z),anchor),3)


def pavilion(item):
    place(item,{'position':[-225.55,.61,-175.0], 'camera_pos':[-207,10.3,-161.0],
                'camera_target':[-225.55,3.61,-175.0], 'walk_pos':[-233,.16,-174.3]})
    item['description'] = '在逸仙湖西岸校道旁，隔湖可望图书馆。亭址沿第31版西岸示意校正。'
    x,_,z = item['position']
    item['survey'].update({'map_version':31,'offset_m':round(dist((x,-z),item['survey']['projected_xy']),3)})


def science(item, data):
    surveyed(item,{**data,'walk_pos':data['entrance']},
             '位于兰溪湖岸西北侧的陆地上，入口坡道从状元桥北端接入。红砖钟塔保留相邻两面的钟盘和青绿翘檐。')
    item['entrance'] = {'position':data['entrance'],'bridge_approach':data['bridge_approach']}
    item['survey']['site_offset_east_north_m'] = data['site_offset_east_north_m']
    item['survey']['shore_clearance_m'] = data['survey_shore_clearance_m']


def sports(landmarks):
    gym = landmarks['small_ball_gym']
    place(gym,{'position':[-266.42,0,25.03], 'camera_pos':[-220,28,46],
               'camera_target':[-266.42,8,25.03],'walk_pos':[-231.5,1.529,23.2]})
    gym['description'] = '小球馆位于网球场以南、兰溪湖西岸，入口设有玻璃雨棚。'
    gym['survey'].update({'map_version':31,'footprints':[628947550],'offset_m':.006})

    court = landmarks['tennis_court']
    place(court,{'position':[-274.76,.229,-12.61],'camera_pos':[-247,21,-38],
                 'camera_target':[-274.76,.9,-12.61],'walk_pos':[-276,.103,-3]})
    court['description'] = '庆龄堂东南侧的露天网球场。邻近的主路向状元桥方向分两段石阶下降。'
    court['survey'].update({'map_version':31,'footprints':[-904],
                            'offset_m':round(dist((-274.76,12.61),court['survey']['projected_xy']),3)})


def add_landmark(data, id, name, category, survey):
    item = {'id':id,'name':name,'category':category,'zone':'zone_02_campus_modern','survey':survey}
    data['landmarks'].append(item)
    return item


def northwest_landmarks(data, landmarks, terrain, buildings):
    identities = {
        10:('flag_platform_basketball','升旗台篮球场','sports','第31版图示的两列篮球场及侧边小场。'),
        11:('flag_platform_football','升旗台足球场','sports','升旗台附近的足球场，场地沿第31版确认图布置。'),
        13:('hillside_courts','男生三区旁篮球场','sports','沿男生三区山坡布置的四块台地篮球场。'),
        15:('yunding_basketball','云顶路篮球场','sports','云顶路旁的两块主篮球场及一块小场。'),
        48:('xinjing_lake','心境湖','lake','西北片区的心境湖，水面和湖岸沿第31版确认图布置。'),
    }
    by_number = {item['survey']['id']:item for item in data['landmarks']
                 if 'id' in item.get('survey',{})}

    def upsert(number,id,name,category,match='第31版确认图'):
        item = by_number.get(number) or landmarks.get(id)
        if item is None:
            item = add_landmark(data,id,name,category,{'id':number,'match':match})
        return item

    for key,pose in terrain['landmarks'].items():
        number = int(key)
        id,name,category,description = identities[number]
        item = upsert(number,id,name,category)
        surveyed(item,pose,description)
        if number in (10,11,13,15):
            item['survey']['map_dimensions_m'] = {str(footprint):terrain['court_dimensions_m'][str(footprint)]
                for footprint in pose['source_footprints'] if str(footprint) in terrain['court_dimensions_m']}

    for pose in buildings['landmarks']:
        number = pose['map_id']
        gym = number == 9
        item = upsert(number,pose['id'],pose['name'],'sports' if gym else 'residential',
                      '第31版推定名称' if gym else '第31版确认图')
        description = ('位于西北运动区，馆舍平面按第31版图示轮廓复建。' if gym else
                       '宿舍位置、朝向和占地轮廓依据第31版确认图。楼层和立面细节为示意。')
        surveyed(item,{**pose,'source_footprints':[pose['footprint']]},description)
        item['survey']['map_dimensions_m'] = pose['map_dimensions_m']
        item['survey']['map_footprint_m2'] = pose['map_footprint_m2']

    overview = landmarks['north_living_teaching']
    place(overview,{'position':[-258,15,-417], 'camera_pos':[-85,175,-258], 'camera_target':[-248,15,-445],
                    'walk_pos':terrain['landmarks']['48']['walk_pos']},asset=ASSET)
    overview['description'] = '俯瞰心境湖、升旗台球场、女生宿舍与通向职工宿舍的西北校道。'


def expand_survey_bounds(bounds, survey):
    outline = survey['boundary']
    lower = [min(bounds['min'][axis],survey['min'][axis]) for axis in range(3)]
    upper = [max(bounds['max'][axis],survey['max'][axis]) for axis in range(3)]
    for axis, coordinate in ((0,0),(2,1)):
        lower[axis] = min(lower[axis],min(p[coordinate] for p in outline)-12)
        upper[axis] = max(upper[axis],max(p[coordinate] for p in outline)+12)
    low,high = ([round(value,3) for value in limit] for limit in (lower,upper))
    bounds.update({
        'min':low,'max':high,
        'center':[round((start+end)/2,3) for start,end in zip(low,high)],
        'size':[round(end-start,3) for start,end in zip(low,high)],
        'blender_min':[low[0],-high[2],low[1]],
        'blender_max':[high[0],-low[2],high[1]],
        'campus_outline':outline,'north_direction':survey['north'],
        'note':'覆盖第31版地图的校园边界及现有地形，未计远景背景平板。',
    })


def visible_left_edge(document):
    for index in document['scenes'][document['scene']]['nodes']:
        node = document['nodes'][index]
        source = node.get('extras',{}).get('source_object',node['name'])
        if 'mesh' not in node or source.startswith('背景 · '):
            continue
        matrix = node.get('matrix')
        for primitive in document['meshes'][node['mesh']]['primitives']:
            accessor = document['accessors'][primitive['attributes']['POSITION']]
            if matrix:
                yield matrix[12] + sum(min(matrix[axis*4]*accessor['min'][axis],
                                            matrix[axis*4]*accessor['max'][axis]) for axis in range(3))
            else:
                yield node.get('translation',[0,0,0])[0] + accessor['min'][0]


def main():
    parser = ArgumentParser(description=__doc__)
    for argument in ('previous','export','assets','output'):
        parser.add_argument(argument,type=Path)
    args = parser.parse_args()
    data, models = read(args.previous), read(args.export)
    landmarks = {item['id']: item for item in data['landmarks']}
    data['landmarks'] = [item for item in data['landmarks'] if item['id'] != 'lakeside_teaching']
    gate(landmarks['gate_paifang'])
    gate_layout = import_module('rotate-heritage-halls')
    for id in ('haodongtang','shoupingtang'):
        item = landmarks[id]
        gate_hall(item,gate_layout.GATE_HALL_FORWARD_M,gate_layout.gate_hall_fit(item['name']))
    lobby(landmarks['junior_academy'],models['grade_two_front'])
    surveyed(landmarks['campus_library'],models['library'],'图书馆紧贴湖的东岸。红砖外墙、连续横窗和临水楼梯塔连成一体，陆侧校道通往入口。')
    surveyed(landmarks['yixian_lake'],models['yixian_lake'],'第31版确认图的46号水域，湖东岸紧贴图书馆，西岸校道可望向临水楼梯塔。')
    pavilion(landmarks['huanxia_pavilion'])
    science(landmarks['new_science_hall'],models['science'])
    sports(landmarks)
    if courtyard := models['senior_terrain'].get('courtyard'):
        arts = landmarks['senior_arts']
        place(arts,{key:courtyard[key] for key in ('camera_pos','camera_target','walk_pos')},asset=ASSET)
        arts['description'] = '高三文科楼三层回廊围合内院。院侧有红砖栏板、浅灰梁带及细金属扶手，院中有卵石弧纹和石桌凳。'
    planetarium = models['planetarium']
    surveyed(landmarks['tianxiangguan'],planetarium,
             '完美天象馆正门朝向转盘。三层青绿瓦檐下是白色廊柱和环形窗带。')
    landmarks['tianxiangguan']['entrance'] = {'position':planetarium['entrance']}
    art = add_landmark(data,'old_art_hall','旧艺术馆','art_museum',
                       {'id':36,'match':'第31版片区轮廓与文科楼对面实拍'})
    surveyed(art,models['old_art_hall'],
             '文科楼对面的旧艺术馆。红砖题名墙向馆内弯，高处留有矩形开口，首层沿街布置玻璃窗。')
    stairs = add_landmark(data,'tennis_main_stairs','网球场旁主路台阶','stairs',
                          {'id':17,'match':'第31版网球场至58号知难堂、状元桥的主路'})
    descent = models['tennis_stairs']
    surveyed(stairs,descent,'从网球场和知难堂附近的上层广场，经两段下行石阶走向状元桥。')
    stairs['stair_route'] = {'risers':descent['riser_count'],'flight_count':descent['flight_count'],
                             'rise_m':descent['upper_to_lower_m'],'route':descent['route']}
    if middle := models.get('grade_two_middle_stairs'):
        stairs = add_landmark(data,'grade_two_middle_stairs','高二学堂中排楼梯','stairs',
                              {'id':22,'match':'高二学堂中排原楼板与现场校对'})
        place(stairs,{key:middle[key] for key in ('position','camera_pos','camera_target','walk_pos')},asset=ASSET)
        stairs['description'] = '从状元桥方向看，左侧回字形楼梯每层三跑。靠过道的一边为平层通道，靠桥的栏杆与教室门口齐线。'
        stairs['survey']['map_version'] = 31
        stairs['stair_route'] = {key:middle[key] for key in (
            'routes','entries','exits','right_lane_width_m','storey_levels_m',
            'width_m','handrail_clear_width_m','door_alignment','flights_per_storey','level_crossing',
        )}
    if survey := models.get('campus_survey'):
        northwest_landmarks(data,landmarks,models['northwest_terrain'],models['northwest_dorms'])
        expand_survey_bounds(data['world_bounds'],survey)
    if slope := models.get('arts_canteen_slope'):
        route = slope['route']
        x,y,z = route[len(route)//2]
        ramp = add_landmark(data,'arts_canteen_slope','文科楼至第三饭堂坡道','other',
                            {'match':'第31版校道与现场校对','map_version':31,
                             'paths':slope['source_paths']})
        place(ramp,{'position':[x,y,z], 'camera_pos':[x-48,y+42,z+53],
                    'camera_target':[x,y+2,z],'walk_pos':slope['approach_origin']},asset=ASSET)
        ramp['description'] = '从文科楼西南侧沿山坡弯着上行，接到第三饭堂门前铺装。'
        ramp['slope_route'] = {key:slope[key] for key in ('route','door','width_m','run_m','rise_m','max_grade_percent')}
    turn = next(frame for frame in data['tour_keyframes'] if frame['id'] == 'tour_07_turn_to_lake')
    turn['name'] = '俯瞰逸仙湖与图书馆'
    turn['target'] = turn['camera_target'] = [-190.0,4.5,-142.5]
    turn['blender_target'] = [-190.0,142.5,4.5]
    turn['description'] = '镜头从文保中轴升起，望向逸仙湖及贴着东岸的图书馆。'
    align = import_module('align-lake-north')
    reader = align.read_helpers()
    left_edges = []
    for path in align.BASELINES:
        content = (args.assets/path).read_bytes()
        graph, _ = reader.read_glb(content)
        data['export_stats'][path.name] = align.statistics(content,graph,data['export_stats'][path.name])
        if path.parts[0]=='zones':
            left_edges.append(min(visible_left_edge(graph)))
    if models.get('arts_canteen_slope'):
        data['world_bounds']['min'][0] = min(left_edges)
        expand_survey_bounds(data['world_bounds'],models['campus_survey'])
    data['local_revision']['gate_gallery_halls'] = ['皓东堂','寿屏堂']
    data['local_revision']['lakeside_library'] = [6,46]
    args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    main()
