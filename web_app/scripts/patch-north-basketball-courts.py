"""将云顶和男三区确证的漆面、场坪及局部墙脚写入新资产目录。"""

from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from struct import pack
import json
import sys

def accessor(document, payload, rows, *, indices=False):
    columns = list(zip(*rows))
    data = [value for row in rows for value in row]
    content = pack(f"<{len(data)}{'H' if indices else 'f'}", *data)
    views = document["bufferViews"]
    offset = len(payload)
    payload.extend(content)
    payload.extend(b"\0" * (-len(payload) % 4))
    views.append({
        "buffer": 0, "byteOffset": offset, "byteLength": len(content),
        "target": 34963 if indices else 34962,
    })
    accessors = document["accessors"]
    accessors.append({
        "bufferView": len(views) - 1, "componentType": 5123 if indices else 5126,
        "count": len(rows), "type": "SCALAR" if indices else "VEC3",
        "min": [min(column) for column in columns], "max": [max(column) for column in columns],
    })
    return len(accessors) - 1


def piece(document, payload, triangles, material=None):
    vertices = [point for triangle in triangles for point in triangle]
    element = {
        "attributes": {"POSITION": accessor(document, payload, vertices)},
        "indices": accessor(document, payload, [(i,) for i in range(len(vertices))], indices=True),
        "mode": 4,
    }
    if material is not None:
        element["material"] = material
        normals = []
        for a, b, c in triangles:
            u = [value - start for start, value in zip(a, b)]
            v = [value - start for start, value in zip(a, c)]
            cross = [u[(i + 1) % 3] * v[(i + 2) % 3] - u[(i + 2) % 3] * v[(i + 1) % 3] for i in range(3)]
            length = sum(value * value for value in cross) ** .5
            normals.extend([tuple(value / length for value in cross)] * 3)
        element["attributes"]["NORMAL"] = accessor(document, payload, normals)
    return element


def material(document, name, factor, roughness):
    materials = document["materials"]
    if any(item.get("name") == name for item in materials):
        raise ValueError(f"作用范围已重铺（{name}）。")
    materials.append({
        "name": name,
        "pbrMetallicRoughness": {
            "baseColorFactor": [*factor, 1], "metallicFactor": 0, "roughnessFactor": roughness,
        },
    })
    return len(materials) - 1



VISUAL = Path('zones/academies_v50.glb')
COLLISION = Path('colliders/academies_v50_collider.glb')
YUNDING = "15 云顶路篮球场 · 山坡台地与接路"
BOYS = "10/11/13/15 西北球场"
BASE = "篮球场砖红缓冲区"
OLD_PAINT = "篮球场墨绿"
CONCRETE = "北区篮球场 · 水泥底坪"
BLUE = "北区篮球场 · 蓝灰色球场漆"
KEY = "北区篮球场 · 砖红罚球区"
STONE = "云顶路场边 · 青灰砌筑缝"
FACE = "云顶路篮球场 · 沿东侧原挡墙封闭墙脚"
POLES = ("云顶路篮球场 · 篮架立柱碰撞", "男三区篮球场 · 篮架立柱碰撞")
REVISION = "north_court_finishes_v28"


def source_name(node):
    return node.get('extras', {}).get('source_object', node.get('name'))


def find_node(document, name):
    [index] = [i for i in document["scenes"][document.get("scene", 0)]["nodes"]
               if source_name(document['nodes'][i]) == name]
    return index


def material_index(document, name):
    [index] = [i for i, entry in enumerate(document['materials']) if entry.get('name') == name]
    return index


def add_root(document, name, parts, *, physical=False):
    metadata = {"source_object": name, "source_collection": "13  北区 · 教学与生活区"}
    if physical:
        metadata["collider_kind"] = "terrain"
    else:
        metadata["layout_source"] = "沿现行挡墙及原坡肩边线封闭模型墙脚透空，现地墙高待确认"
    document["scenes"][document.get("scene", 0)]["nodes"].append(len(document['nodes']))
    document['nodes'].append({"name": name, "mesh": len(document['meshes']), "extras": metadata})
    document['meshes'].append({"name": name, "primitives": parts})


def filter_fingerprint(codec, document, bin_data, excluded):
    copy = deepcopy(document)
    for scene in copy['scenes']:
        scene['nodes'] = [i for i in scene['nodes'] if source_name(copy['nodes'][i]) not in excluded]
    return codec.fingerprint(copy, bin_data)


def replace_surface(document, payload, name, data, materials, *, boys=False):
    index = find_node(document, name)
    node = document['nodes'][index]
    if any(k in node for k in ('matrix', 'translation', 'rotation', 'scale', 'children')):
        raise ValueError(f"{name} 的源节点坐标系有变化")
    mesh = document['meshes'][node['mesh']]
    old_base, old_green = [material_index(document, key) for key in (BASE, OLD_PAINT)]
    slab, blue, red = (materials[key] for key in (CONCRETE, BLUE, KEY))
    [existing_base] = [part for part in mesh['primitives'] if part.get('material') == old_base]
    [existing_paint] = [part for part in mesh['primitives'] if part.get('material') == old_green]
    counts = tuple(document['accessors'][part['indices']]['count'] // 3 for part in (existing_base, existing_paint))
    if counts != ((72, 12) if boys else (2, 12)):
        raise ValueError(f"{name} 原底坪和漆面几何结构有变化")
    points = document['accessors'][existing_base["attributes"]["POSITION"]]
    extent = (*points['min'], *points['max'])
    expected = ((-429.438, 24.581, -596.465, -330.311, 30.472, -430.009) if boys else
                (-461.835, 21.300, -297.013, -407.015, 21.300, -234.387))
    if any(abs(a - b) > .003 for a, b in zip(extent, expected)):
        raise ValueError(f"{name} 原场坪边界有变化 {extent}")
    if boys:
        mesh['primitives'] = [part for part in mesh['primitives'] if part not in (existing_base, existing_paint)]
        mesh['primitives'].extend([
            piece(document, payload, data['new_concrete'], slab),
            piece(document, payload, data['preserved_west_slab'], old_base),
            piece(document, payload, data['preserved_west_paint'], old_green),
        ])
    else:
        existing_base['material'] = slab
        mesh['primitives'].remove(existing_paint)
    mesh['primitives'].extend([
        piece(document, payload, data['blue'], blue),
        piece(document, payload, data['keys'], red),
    ])


def patch(codec, path, data, physical):
    document, original = codec.read_glb(path)
    codec.validate_static(document, original)
    excluded = {FACE, *POLES}
    if not physical:
        excluded.update((YUNDING, BOYS))
    if any(source_name(document['nodes'][i]) in {FACE, *POLES}
           for i in document['scenes'][document.get("scene", 0)]['nodes']):
        raise ValueError('北区场坪补片已经应用')
    original_remaining = filter_fingerprint(codec, document, original, excluded)
    payload = bytearray(original)
    if physical:
        for name, subgroup in zip(POLES, ('yunding', 'boys'), strict=True):
            add_root(document, name, [piece(document, payload, data[subgroup]['poles'])], physical=True)
        stone_id = None
    else:
        materials = {
            CONCRETE: material(document, CONCRETE, (.36, .342, .306), .93),
            BLUE: material(document, BLUE, (.057, .141, .193), .89),
            KEY: material(document, KEY, (.276, .099, .066), .88),
        }
        replace_surface(document, payload, YUNDING, data['yunding'], materials)
        replace_surface(document, payload, BOYS, data['boys'], materials, boys=True)
        stone_id = material_index(document, STONE)
    wall_parts = [piece(document, payload, data['yunding']['wall'], stone_id)]
    if not physical:
        names = ('云顶路场边 · 暖灰挡墙石', '云顶路场边 · 灰黄挡墙石')
        wall_parts.extend(piece(document, payload, triangles, material_index(document, name))
                          for triangles, name in zip(data['yunding']['wall_tiles'], names, strict=True))
    add_root(document, FACE, wall_parts, physical=physical)
    document['buffers'][0]['byteLength'] = len(payload)
    packed, data_buffer = codec.compact(document, payload)
    if filter_fingerprint(codec, packed, data_buffer, excluded) != original_remaining:
        raise ValueError("目标场区之外的 GLB 可达图有变化")
    return codec.write_glb(packed, data_buffer), packed


def set_stats(metadata, document, file, blob):
    count = document['accessors']
    reachable = set(document['scenes'][document.get('scene', 0)]['nodes'])
    for node in document['nodes']:
        reachable.update(node.get('children', []))
    relevant_meshes = {document['nodes'][i]['mesh'] for i in reachable if 'mesh' in document['nodes'][i]}
    number = sum(count[part['indices']]['count'] // 3
                 for mesh in relevant_meshes for part in document['meshes'][mesh]['primitives'])
    metadata['export_stats'][file.name].update({
        "bytes": len(blob), "size_mb": round(len(blob)/(1024**2), 3),
        "size_mb_decimal": round(len(blob)/1e6, 3), "sha256": sha256(blob).hexdigest(),
        "faces": number, "objects": len(relevant_meshes), "materials_count": len(document.get('materials', [])),
    })


def main():
    parser = ArgumentParser(description=__doc__)
    for item in ('scripts', 'source', 'output'):
        parser.add_argument(item, type=Path)
    parser.add_argument('--spec', type=Path, default=Path(__file__).with_name('北区场坪补片.json'))
    args = parser.parse_args()
    sys.path.insert(0, str(args.scripts.resolve()))
    codec = import_module("compact-campus-glb")
    data = json.loads(args.spec.read_text())

    metadata = json.loads((args.source / 'landmarks.json').read_text())
    assets = []
    for relative, physical in ((VISUAL, False), (COLLISION, True)):
        blob, document = patch(codec, args.source / relative, data, physical)
        set_stats(metadata, document, relative, blob)
        assets.append((relative, blob))

    station = data['yunding']['wall_stations']
    span = ((station[0][0]-station[-1][0])**2 + (station[0][1]-station[-1][1])**2)**.5
    revision = {
        "yunding": {
            "platform_grade_m": data['yunding']['slab_top_m'],
            "platform_outline_xz": data['yunding']['slab_outline_xz'],
            "courts": 6, "basket_supports": 12, "east_wall_skirt_span_m": round(span, 3),
            "platform_and_road_grade_preserved": True,
            "east_wall_and_portal_record": "估建墙线沿用，墙脚贴现模型土坡封缝，实际墙高与出入口待近照",
        },
        "boys_three": {
            "courts": 4, "basket_supports": 8,
            "court_paint_top_m": [r['top_m'] for r in data['boys']['courts']],
            "west_auxiliary_status": "两处既有场面及位置沿用，实际用途、标高与入口待核",
        },
        "aerial_finish": "用户卫星图支持蓝灰场面与砖红罚球区，水泥外露宽度按模型拟合，各台地保留独立标高",
    }
    metadata['local_revision'][REVISION] = revision
    args.output.mkdir(parents=True, exist_ok=False)
    for relative, blob in assets:
        target = args.output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob)
        print(relative, len(blob), sha256(blob).hexdigest())
    (args.output / 'landmarks.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n')
    print('范围指纹通过', REVISION)


if __name__ == '__main__':
    main()
