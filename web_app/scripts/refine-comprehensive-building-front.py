"""Add the photographed ground frontage and youth post office to the comprehensive teaching building.

    blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
      --python scripts/refine-comprehensive-building-front.py -- SOURCE_ASSETS OUTPUT_ASSETS
"""

from argparse import ArgumentParser
from importlib import import_module
import json
from math import ceil, cos, floor, pi, radians, sin
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector
from mathutils.geometry import delaunay_2d_cdt

ASSETS = (
    (Path('zones/academies_v50.glb'), False),
    (Path('colliders/academies_v50_collider.glb'), True),
)
SITE = (-391.0, -126.0)
ANGLE = radians(2)
UP = Vector((0, 0, 1))
SURFACE = .245
ROAD_EAST = -.124
SHUTTER_OFFSET = .91
WING_WALL = 9.033
WING_WEST = -21.72
WING_EAST = 20.836
GROUND_CEILING = 4.01
POST_SITE = (10.2, 17.5)
ISLAND_SITE = (-6.2, 17.4)
POST_MARK = '青少年邮局'
FRONT_MARK = '新综合教学楼 · 实拍首层'
EVIDENCE = '用户实拍 01–07、住建局竣工斜航拍、现行模型楼墙/沥青面与场坪扫点'
PALETTE = {
    'brick': ((.47, .151, .109), .85, 0),
    'brick_dark': ((.321, .083, .057), .88, 0),
    'plaster': ((.64, .614, .541), .85, 0),
    'cap': ((.765, .735, .651), .8, 0),
    'stone': ((.449, .414, .359), .89, 0),
    'paving': ((.375, .347, .296), .87, 0),
    'asphalt': ((.089, .094, .101), .91, 0),
    'dark': ((.034, .039, .041), .91, 0),
    'metal': ((.19, .203, .21), .56, .42),
    'ochre': ((.592, .363, .111), .61, .26),
    'glass': ((.059, .111, .13), .25, .15),
    'wood': ((.178, .073, .027), .8, 0),
    'roof': ((.147, .234, .176), .76, 0),
    'ridge': ((.085, .16, .119), .72, 0),
    'gold': ((.783, .522, .156), .57, .25),
    'grass': ((.198, .273, .067), .91, 0),
    'edge': ((.297, .322, .118), .94, 0),
}

# Local east, outward (positive Blender Y). These are model placements relative
# to the measured exterior wall and the existing road near X−369, Z108–116.
# Crossing diagonals at the apron edge avoid the local boundary cut to the west.
APRON = (
    (-21.79, -7.25), (-26.35, -7.25), (-26.35, 8.9), (-25.2, 12.0),
    (-22.3, 14.0), (-16.1, 17.55), (-12.7, 20.1), (-1.6, 21.65),
    (9.6, 22.7), (16.4, 22.7), (21.1, 20.5), (25.25, 19.8),
    (25.25, 13.65), (22.25, 12.65), (20.73, 8.97), (-21.79, 8.97),
)


def styles():
    palette = {}
    for name, (color, roughness, metallic) in PALETTE.items():
        material = bpy.data.materials.new(f'{FRONT_MARK} · {name}')
        material.diffuse_color = (*color, 1)
        material.use_nodes = True
        shader = material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value = (*color, 1)
        shader.inputs['Roughness'].default_value = roughness
        shader.inputs['Metallic'].default_value = metallic
        palette[name] = material
    return palette


def create(geometry, scene, mesh, name, palette, *, walk=False):
    obj = mesh.object(scene, name, palette)
    obj['layout_source'] = EVIDENCE
    if walk:
        obj['collider_kind'] = 'walkable_surface'
    if palette and 'brick' in mesh.materials:
        uv_map = obj.data.uv_layers.new(name='Brick proportions')
        for face, material in zip(obj.data.polygons, mesh.materials):
            if material != 'brick':
                continue
            axis = int(abs(face.normal.y) < abs(face.normal.x))
            for loop in face.loop_indices:
                point = obj.data.vertices[obj.data.loops[loop].vertex_index].co
                uv_map.data[loop].uv = (point[axis] / 1.92, point.z / .60)
    return obj


def box(mesh, frame, left, right, back, front, bottom, top, material):
    mesh.prism(
        frame.rect((left + right) / 2, (back + front) / 2, right - left, front - back),
        bottom, top, material,
    )


def elevation(across, out):
    # The existing dark asphalt lies at Y≈−0.125 nearby. Blend to the existing
    # teaching-building apron at the far side of a 6 m long tie-in.
    toward_road = min(1, max(0, (across - 18.5) / 6.25))
    across_front = min(1, max(0, (out - 9.0) / 4.6))
    before_ramp = SURFACE - .086 * across_front
    return before_ramp + (ROAD_EAST - before_ramp) * toward_road


def asphalt_ring():
    ring = []
    corners = [Vector(p) for p in reversed(APRON)]
    for i, current in enumerate(corners):
        previous, upcoming = corners[i - 1], corners[(i + 1) % len(corners)]
        entering = current.lerp(previous, min(.72 / (previous - current).length, .19))
        leaving = current.lerp(upcoming, min(.72 / (upcoming - current).length, .19))
        curve = [entering.lerp(current, t).lerp(current.lerp(leaving, t), t)
                 for t in (0, .25, .5, .75, 1)]
        if ring:
            start = ring[-1]
            count = ceil((entering - start).length / 1.25)
            ring.extend(start.lerp(entering, j / count) for j in range(1, count))
        ring.extend(curve)
    return ring


def inside_ring(point, ring):
    x, y = point
    return sum((a.y > y) != (b.y > y) and x < a.x + (b.x - a.x) * (y - a.y) / (b.y - a.y)
               for a, b in zip(ring, ring[1:] + ring[:1])) % 2 == 1


def ground(geometry, scene, frame, materials):
    mesh = geometry.Mesh()
    ring = asphalt_ring()
    lo_x, hi_x = floor(min(p.x for p in ring)), ceil(max(p.x for p in ring))
    lo_y, hi_y = floor(min(p.y for p in ring)), ceil(max(p.y for p in ring))
    lattice = [Vector((x + .328, y + .231))
               for x in range(lo_x, hi_x) for y in range(lo_y, hi_y)]
    points = ring + [point for point in lattice if inside_ring(point, ring)]
    vertices, _, faces, *_ = delaunay_2d_cdt(points, [], (list(range(len(ring))),), 1, 1e-5, False)
    for face in faces:
        a, b, c = (frame.point(*vertices[i], elevation(*vertices[i])) for i in face)
        mesh.face((a, b, c) if (b - a).cross(c - a).z > 0 else (a, c, b), 'asphalt')
    create(geometry, scene, mesh, FRONT_MARK + ' · 转角沥青路与入口接面', materials, walk=True)

    mesh = geometry.Mesh()
    for i, a in enumerate(ring):
        b = ring[(i + 1) % len(ring)]
        if min(a.y,b.y) < 12.7 or max(a.x,b.x) > 22.5:
            continue
        previous, following = ring[i - 1], ring[(i + 2) % len(ring)]
        normals = [Vector(((q - p).y, (p - q).x)).normalized()
                   for p, q in ((previous,a),(a,b),(b,following))]
        a_outer = a + (normals[0] + normals[1]).normalized() * .56
        b_outer = b + (normals[1] + normals[2]).normalized() * .56
        mesh.face([frame.point(*a, elevation(*a)),frame.point(*a_outer, -.171),
                   frame.point(*b_outer, -.171),frame.point(*b, elevation(*b))], 'edge')
    create(geometry, scene, mesh, FRONT_MARK + ' · 沥青与草地顺坡', materials, walk=True)

    mesh = geometry.Mesh()
    # The stone strip under the eave is continuous around the masonry corner.
    box(mesh, frame, WING_WEST, WING_EAST, WING_WALL - .17, WING_WALL + 1.94,
        .09, SURFACE + .03, 'paving')
    box(mesh, frame, WING_WEST - 1.94, WING_WEST, -7.25, WING_WALL + 1.94,
        .09, SURFACE + .03, 'paving')
    create(geometry, scene, mesh, FRONT_MARK + ' · 檐下石铺通道', materials, walk=True)

    center_x, center_y = ISLAND_SITE
    curb = geometry.Mesh()
    outer = [frame.point(center_x + 3.4 * cos(i*pi/28), center_y + 1.64 * sin(i*pi/28)).to_2d()
             for i in range(56)]
    inner = [frame.point(center_x + 3.22 * cos(i*pi/28), center_y + 1.46 * sin(i*pi/28)).to_2d()
             for i in range(56)]
    island_height = elevation(center_x, center_y) + .16
    for i, j in ((i, (i + 1) % 56) for i in range(56)):
        curb.prism([outer[i], outer[j], inner[j], inner[i]], .10, island_height, 'cap')
    curb.polygon(inner, island_height - .025, 'grass')
    create(geometry, scene, curb, FRONT_MARK + ' · 草地转环石缘', materials, walk=True)


def grill_lines(mesh, frame, left, right, wall, threshold, head):
    box(mesh, frame, left, right, wall + .205, wall + .246, threshold, head, 'dark')
    spacing = .116
    line_count = int((head - threshold) / spacing)
    for i in range(1, line_count):
        low = threshold + spacing * i
        box(mesh, frame, left + .037, right - .037, wall + .288, wall + .309, low, low + .017, 'metal')
        # Offset grille latches on alternate rails evoke a folded metal mesh.
        for j in range(i % 2 + 1, max(2, int((right - left) / .32)), 2):
            u = left + .32 * j
            box(mesh, frame, u - .008, u + .008, wall + .287, wall + .31, low - .09, low + .015, 'metal')
    for u in (left + .024, (left + right) / 2, right - .024):
        box(mesh, frame, u - .027, u + .027, wall + .274, wall + .322, threshold, head, 'dark')


def segment(geometry, scene, frame, materials, physical, start, end, y, bay_count, label):
    mesh = geometry.Mesh()
    bay = (end - start) / bay_count
    thickness = .63
    soffit = y + 2.3
    box(mesh, frame, start, end, y - .16, soffit, GROUND_CEILING, 4.30, 'plaster')
    box(mesh, frame, start, end, soffit - .17, soffit + .04, 4.30, 4.91, 'brick')
    box(mesh, frame, start, end, soffit - .24, soffit + .078, 4.91, 4.966, 'brick_dark')
    for i in range(bay_count + 1):
        u = start + i * bay
        left, right = max(start, u - thickness/2), min(end, u + thickness/2)
        box(mesh, frame, left, right, y - .07, y + SHUTTER_OFFSET + .375, SURFACE, 4.01, 'brick')
        # Making the beam a collidable overhead element keeps its underside
        # separate from the walkable paving and preserves the passage below.
        box(mesh, frame, max(start,u - .11), min(end,u + .11), y + .23, soffit - .05,
            GROUND_CEILING - .28, GROUND_CEILING, 'plaster')
        if not physical and label == '连续长檐':
            box(mesh, frame, left - .035, right + .035, y - .032, y + SHUTTER_OFFSET + .408,
                SURFACE, SURFACE + .63, 'plaster')
    create(geometry, scene, mesh, FRONT_MARK + ' · ' + label, materials)

    if physical:
        return
    mesh = geometry.Mesh()
    for i in range(bay_count):
        left, right = start + i * bay + thickness/2, start + (i + 1) * bay - thickness/2
        grille = y + SHUTTER_OFFSET
        grill_lines(mesh, frame, left, right, grille, SURFACE + .12, 3.29)
        box(mesh, frame, left, right, grille + .194, grille + .351, 3.29, 3.858, 'ochre')
        box(mesh, frame, left, right, grille + .306, grille + .37, 3.29, 3.345, 'ochre')
        box(mesh, frame, left, right, grille + .300, grille + .369, SURFACE + .083, SURFACE + .145, 'metal')
    create(geometry, scene, mesh, FRONT_MARK + ' · ' + label + '卷格栅及赭色门楣', materials)


def wall_perimeter(mesh, frame, width, depth, base, eave, front_setback):
    for center in (-width / 2 + .19, width / 2 - .19):
        box(mesh, frame, center - .19, center + .19, -depth/2, depth/2, base, eave, 'brick')
    box(mesh, frame, -width/2, width/2, -depth/2, -depth/2 + .28, base, eave, 'brick')
    box(mesh, frame, -width/2, width/2, depth/2 - front_setback - .14, depth/2 - front_setback,
        base, eave, 'brick')


def shelter_roof(geometry, mesh, frame, width, depth, eave, rise, with_tiles):
    ridge_half = width * .235

    def roof_line(x, side, s):
        # The eaves extend out from the short ridge and turn up at the corners.
        offset_x = x * (1 - s) + (x * ridge_half / (width / 2)) * s
        corner = .28 * (abs(x) / (width/2))**6 * (1 - s)**3
        return frame.point(offset_x, side * depth/2 * (1 - s), eave + rise * s**1.7 + corner)

    bands = 5
    for hand in (-1, 1):
        for i in range(bands):
            s, t = i / bands, (i + 1) / bands
            a, b = roof_line(hand * width/2, 1, s), roof_line(hand * width/2, -1, s)
            c, d = roof_line(hand * width/2, -1, t), roof_line(hand * width/2, 1, t)
            span = [a, b, c] if (d - c).length < 1e-6 else [a, b, c, d]
            mesh.face(span[::-1] if hand == 1 else span, 'roof')
    for side in (-1, 1):
        for i in range(bands):
            s, t = i / bands, (i + 1) / bands
            row = [roof_line(x, side, v) for x, v in ((-width/2,s),(width/2,s),(width/2,t),(-width/2,t))]
            mesh.face(row[::-1] if side == 1 else row, 'roof')
        if with_tiles:
            n = max(12, round(width / .146))
            for i in range(n + 1):
                x = -width/2 + width * i/n
                for j in range(4):
                    a = roof_line(x, side, j/4) + UP * .027
                    b = roof_line(x, side, (j+1)/4) + UP * .027
                    geometry.tube(mesh, a, b, .027, 'ridge', 5)
            for hand in (-1, 1):
                for j in range(5):
                    a = roof_line(hand * width/2, side, j/5) + UP * .038
                    b = roof_line(hand * width/2, side, (j+1)/5) + UP * .038
                    geometry.tube(mesh, a, b, .062, 'ridge', 7)
    if with_tiles:
        start = frame.point(-ridge_half - .10, 0, eave + rise + .054)
        end = frame.point(ridge_half + .10, 0, eave + rise + .054)
        geometry.tube(mesh, start, end, .105, 'ridge', 9)


def shop_glazing(mesh, frame, x, width, y, floor, ceiling):
    box(mesh, frame, x-width/2, x+width/2, y-.025,y+.023,floor,ceiling,'glass')
    for u in (x - width/2, x, x + width/2):
        box(mesh, frame, u-.03,u+.03,y-.027,y+.048,floor,ceiling,'metal')
    for z in (floor, ceiling):
        box(mesh, frame, x-width/2,x+width/2,y-.034,y+.049,z-.029,z+.029,'metal')


def letters(scene, frame, material, y, z, digits):
    fonts = (
        Path('/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc'),
        Path('/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc'),
    )
    font_file = next((path for path in fonts if path.is_file()), None)
    if font_file is None:
        return
    name = POST_MARK + ' · 金字'
    caption = bpy.data.curves.new(name, 'FONT')
    caption.body, caption.size, caption.align_x = digits, .252, 'CENTER'
    caption.font = bpy.data.fonts.load(str(font_file), check_existing=True)
    caption.extrude, caption.resolution_u = .005, 2
    caption.materials.append(material)
    obj = bpy.data.objects.new(name, caption)
    bpy.context.window.scene = scene
    scene.collection.objects.link(obj)
    # From the front, readable text advances along negative local frame X.
    heading = Vector((*(-frame.right), 0))
    normal = heading.cross(UP)
    basis = Matrix((heading, UP, normal)).transposed().to_4x4()
    obj.matrix_world = Matrix.Translation(frame.point(0,y,z)) @ basis
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.ops.object.convert(target='MESH')
    obj['source_object'] = name
    obj['layout_source'] = EVIDENCE


def post_office(geometry, scene, frontage, materials, physical):
    base = .235
    mesh = geometry.Mesh()
    post = frontage.offset(*POST_SITE)
    for frame, width, depth, eave in ((post, 6.4, 4.6, 3.39), (post.offset(4.66, -.33), 3.03, 3.84, 2.88)):
        box(mesh, frame, -width/2-.14, width/2+.14, -depth/2-.16, depth/2+.21, base-.30, base, 'stone')
        wall_perimeter(mesh, frame, width, depth, base, eave, .47)
        box(mesh, frame, -width/2, width/2, depth/2-.19, depth/2, eave-.62, eave, 'brick')
        box(mesh, frame, -width/2-.22, width/2+.22, -depth/2-.20, depth/2+.20, eave, eave + .29, 'plaster')
        if not physical:
            shelter_roof(geometry, mesh, frame, width + 1.16, depth + 1.31, eave + .29,
                         1.43 if width > 4 else .74, True)
            if width > 4:
                shop_glazing(mesh, frame, -.99, 1.55, depth/2-.444, base+.67, base+2.13)
                shop_glazing(mesh, frame, .92, 1.04, depth/2-.444, base+.011, base+2.23)
                corner = geometry.Frame(frame.point(-width/2, 0), -frame.right)
                shop_glazing(mesh, corner, -.09, 1.96, .031, base+.37, base+2.21)
                box(mesh, frame, -1.11, 1.11, depth/2+.012, depth/2+.09, eave-.65, eave-.27, 'wood')
                letters(scene, frame, materials['gold'], depth/2+.098, eave-.54, POST_MARK)
                box(mesh, frame, 2.25, 2.64, depth/2+.016, depth/2+.076, base+.65, base+1.15, 'grass')
            else:
                shop_glazing(mesh, frame, .09, min(2.05, width * .72), depth/2-.444, base+.55, base+2.15)
        else:
            # Keep the portal facade solid where the reference shows closed
            # doors. The model's public stop is on the exterior paving.
            box(mesh, frame, -width/2+.24, width/2-.24, depth/2-.24, depth/2-.19, base, eave-.61, 'brick')
    create(geometry, scene, mesh, POST_MARK + ' · 独立绿瓦房及矮附房', materials)


def photo_fixture(geometry, scene, frame, materials, physical):
    ground(geometry, scene, frame, materials)
    segment(geometry, scene, frame, materials, physical, WING_WEST, WING_EAST, WING_WALL, 6, '连续长檐')
    west = geometry.Frame(frame.point(WING_WEST, 0), -frame.right)
    segment(geometry, scene, west, materials, physical, -7.25, WING_WALL + 2.30, 0, 3, '西端转角短檐')
    post_office(geometry, scene, frame, materials, physical)


def record_landmarks(source, out, frame):
    data = json.loads(source.read_text(encoding='utf-8'))

    def three(x, v, z):
        a, b, c = frame.point(x, v, z)
        return [round(float(a), 4), round(float(c), 4), round(float(-b), 4)]

    def blender(point):
        x, y, z = point
        return [x, -z, y]

    subject = next(mark for mark in data['landmarks'] if mark['id'] == 'grade_two')
    subject['description'] = (
        '校园西门旁，和高一学堂隔路。工程为地上五层、地下两层，二至五层为教学区。'
        '靠西门前场的首层设横向格栅、赭色门楣、连续悬檐和转角石铺通道。'
    )
    postal = {
        'id': 'youth_post_office',
        'name': POST_MARK,
        'category': 'service',
        'zone': 'zone_02_campus_modern',
        'zone_asset': 'assets/zones/academies_v50.glb',
        'description': '新综合教学楼前场的单层红砖绿瓦小屋，旁设一跨较低的附房。外观与相对关系来自实拍，坐标为估建。',
        'position': three(*POST_SITE, .235),
        'walk_pos': three(POST_SITE[0] - .35, POST_SITE[1] + 3.42, .159),
        'camera_pos': three(POST_SITE[0] - 4.35, POST_SITE[1] + 4.42, 1.76),
        'camera_target': three(POST_SITE[0] + 1.3, POST_SITE[1] + .5, 1.96),
    }
    for key in ('position','walk_pos','camera_pos','camera_target'):
        postal[f'blender_{key}'] = blender(postal[key])
    if any(mark['id'] == postal['id'] for mark in data['landmarks']):
        raise ValueError('The youth post office landmark already exists')
    data['landmarks'].insert(data['landmarks'].index(subject) + 1, postal)
    data['local_revision']['comprehensive_school_frontage'] = {
        'source': EVIDENCE,
        'dimension_status': '模型墙线与相邻路面作锚点；宽高比例和邮局落点以照片估建',
        'turning_road': [three(w,v,elevation(w,v)) for w,v in
                         ((24,16.8),(21,15.2),(17,13.25),(5,13.18),(-7,13.07),
                          (-18,13.0),(-23.4,11.4),(-24.6,6.2),(-24.6,-5.5))],
        'postal_front': postal['walk_pos'],
    }
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--')+1:])
    args.output.mkdir()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    geometry = import_module('v50-garden')
    io = import_module('rotate-heritage-halls')
    graft = import_module('connect-heritage-gate').graft
    export = import_module('relocate-qingling-square').export_scene
    frame = geometry.Frame(SITE, (-sin(ANGLE), cos(ANGLE)))
    for asset, physical in ASSETS:
        document, binary = io.read_glb((args.source / asset).read_bytes())
        if not any(node.get('extras', {}).get('source_object') == '66 新综合教学楼 · 五层示意'
                   for node in document['nodes']):
            raise ValueError('Missing the aligned comprehensive-school building')
        scene = bpy.data.scenes.new(FRONT_MARK)
        photo_fixture(geometry, scene, frame, None if physical else styles(), physical)
        output = args.output / asset
        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=args.output) as temporary:
            overlay = export(scene, Path(temporary) / 'photo.glb', physical=physical)
            if not physical:
                extension, _ = io.read_glb(overlay)
                original_brick = next(material for material in document['materials']
                                      if material['name'] == '新校 · 赤陶砖 · 网页'
                                      and material['pbrMetallicRoughness'].get('baseColorTexture', {}).get('texCoord', 0) == 0)
                brick = next(material for material in extension['materials'] if material['name'] == FRONT_MARK + ' · brick')
                brick['pbrMetallicRoughness'].update({
                    'baseColorTexture': original_brick['pbrMetallicRoughness']['baseColorTexture'],
                    'baseColorFactor': [1, 1, 1, 1],
                })
                document['materials'].extend(extension['materials'])
            output.write_bytes(graft(io, io.write_glb(document, binary), overlay))
    record_landmarks(args.source / 'landmarks.json', args.output / 'landmarks.json', frame)


if __name__ == '__main__':
    main()
