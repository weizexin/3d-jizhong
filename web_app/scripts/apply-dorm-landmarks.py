"""Apply satellite-confirmed dorm aliases and tested walk positions to landmarks.json."""

from argparse import ArgumentParser
import json
from pathlib import Path


def landmark_index(document):
    landmarks = {entry['id']: entry for entry in document['landmarks']}
    if len(landmarks) != len(document['landmarks']):
        raise ValueError('地标 ID 有重复')
    return landmarks


def aliases(entry, *names):
    entry['search_aliases'] = list(dict.fromkeys([*entry.get('search_aliases', []), *names]))


def placement(entry, xyz):
    if not isinstance(xyz, list) or len(xyz) != 3:
        raise ValueError(f"缺少已验证的 XYZ 落脚点：{entry['id']}")
    x, y, z = xyz
    entry['walk_pos'] = xyz
    entry['blender_walk_pos'] = [x, -z, y]


def pair_landmark(numbers, footprint, position, camera, target, landing):
    first, second = numbers
    pair = f'{first}、{second} 栋'
    entry = {
        'id': f'staff_residence_{first}_{second}',
        'name': f'职工宿舍 {pair}',
        'category': 'residential',
        'zone': 'zone_02_campus_modern',
        'zone_asset': 'assets/zones/academies_v50.glb',
        'position': position,
        'camera_pos': camera,
        'camera_target': target,
        'description': f'西北教工宿舍高排的 {pair}。在山侧校道落脚，沿同一条路可到高排另外两组宿舍。',
        'survey': {'map_version': 31, 'footprints': [footprint], 'building_numbers': numbers,
                   'match': '校友卫星楼号与第31版连体轮廓'},
    }
    aliases(entry, f'{first}栋', f'{second}栋', f'{first}/{second}栋', f'{first}–{second}栋', '教工宿舍')
    placement(entry, landing)
    return entry


def apply(document, fixture):
    landmarks = landmark_index(document)
    revision = document['local_revision']
    key = 'north_dorms_v28'
    landings = fixture['landmark_checks_xyz_m']
    if key in revision or {'staff_residence_22_23', 'staff_residence_24_25'} & landmarks.keys():
        raise ValueError('宿舍楼号修订已存在')
    for landmark_id, footprint in {'dorm_building_19': 630760456, 'girls_three': 630760455,
                                   'boys_dorm_two': 630760478, 'staff_residence': 630760516}.items():
        if landmarks[landmark_id]['survey']['footprints'] != [footprint]:
            raise ValueError(f'地标 {landmark_id} 与校友图匹配的建筑轮廓已发生变动')

    dorm_19 = landmarks['dorm_building_19']
    aliases(dorm_19, '19栋', '升旗台宿舍', '女生宿舍旁')
    placement(dorm_19, landings['dorm_building_19'])
    dorm_19['description'] = '位于升旗台体育区对面的低排宿舍。楼旁落脚点经同层校道可到羽毛球场一侧。'
    dorm_19['survey']['building_numbers'] = [19]

    cd = landmarks['girls_three']
    cd['name'] = '女生宿舍三区（CD 栋）'
    cd['description'] = 'CD 栋位于升旗台西南侧。步行从楼体东侧平地开始，往西可看见宿舍外墙。'
    cd['camera_pos'] = [-258, 20, -489]
    cd['camera_target'] = [-300.5, 7.2, -500]
    cd['blender_camera_pos'] = [-258, 489, 20]
    cd['blender_camera_target'] = [-300.5, 500, 7.2]
    cd.pop('placement_entrance_xz_m', None)
    cd['survey']['building_numbers'] = ['CD']
    cd['survey']['walk_origin'] = '模型实走东侧楼外，C/D 分门待现场照'
    aliases(cd, 'CD栋', 'C栋', 'D栋', 'C/D栋', '女三宿舍')
    placement(cd, landings['girls_three'])

    dorm_18 = landmarks['boys_dorm_two']
    dorm_18['name'] = '男生宿舍二区（18 栋）'
    dorm_18['description'] = '18 栋位于第一饭堂北端附近。沿宿舍旁校道向南，到第一饭堂一侧可走石阶下到哲生广场。'
    dorm_18['survey']['building_numbers'] = [18]
    dorm_18['survey']['number_match'] = '校友卫星批注与相邻屋面跨图匹配'
    aliases(dorm_18, '18栋', '男生二区', '男二宿舍')
    placement(dorm_18, landings['boys_dorm_two'])

    staff = landmarks['staff_residence']
    staff['name'] = '职工宿舍 26、27 栋'
    staff['description'] = '西北教工宿舍高排的北组。两翼在校友卫星图分别标为 26、27 栋，步行从西侧校道开始。'
    staff['survey']['building_numbers'] = [26, 27]
    staff.pop('placement_entrance_xz_m', None)
    aliases(staff, '26栋', '27栋', '26/27栋', '26–27栋', '教工宿舍')
    placement(staff, landings['staff_residence'])

    pairs = [
        pair_landmark([22, 23], 630760514, [-370, 23, -654], [-413, 39, -663],
                      [-370, 31, -654], landings['staff_residence_22_23']),
        pair_landmark([24, 25], 630760513, [-365.5, 23, -596.5], [-405, 39, -601],
                      [-365.5, 31, -596.5], landings['staff_residence_24_25']),
    ]
    index = document['landmarks'].index(staff) + 1
    document['landmarks'][index:index] = pairs

    plaza = landmarks['upper_plaza']
    plaza['description'] = '第三饭堂与男生宿舍三区之间的上层广场。沿广场东侧校道可到 B 座平接入口，另有宽梯下行至理科楼侧。'
    aliases(plaza, '男三广场', '男三区广场', '男三区广场直路', '男三直路')
    aliases(landmarks['boys_three_b'], '男三B座', '男三区B座', '男三直路入口')
    aliases(landmarks['zheshen_square'], '生活区广场', '第一饭堂广场', '一饭广场')

    revision[key] = {
        'survey_building_numbers': {'18': 630760478, '19': 630760456, 'CD': 630760455,
                                    '22/23': 630760514, '24/25': 630760513, '26/27': 630760516},
        'unconfirmed_building_number_candidates': {'20': [630760458, 630760457]},
        'walk_landings_xyz_m': landings,
        'boys_three_paved_axis': {'endpoints_xz_m': [[-388.714, -396.714], [-383.616, -469.144]],
                                  'length_m': 72.6092, 'first_hit_y_range_m': [25.2126, 25.2281]},
    }


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('fixture', type=Path, nargs='?', default=Path(__file__).with_name('data') / 'north-dorm-connections-v28.json')
    args = parser.parse_args()
    document = json.loads(args.source.read_text(encoding='utf-8'))
    fixture = json.loads(args.fixture.read_text(encoding='utf-8'))
    apply(document, fixture)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('x', encoding='utf-8') as stream:
        json.dump(document, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    print(f'已重放宿舍地标修订，候选地标共 {len(document["landmarks"])} 个：{args.output}')


if __name__ == '__main__':
    main()
