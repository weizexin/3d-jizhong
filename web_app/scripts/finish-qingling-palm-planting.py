"""Add the avenue palms and clipped planting visible in the Qingling Square photographs."""

from importlib import import_module
from math import ceil, cos, pi, sin
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))

COLORS = {
    '棕榈灰皮': (.25, .19, .12),
    '棕榈深叶': (.08, .205, .057),
    '棕榈新叶': (.145, .29, .067),
    '整形围篱': (.077, .181, .035),
    '低花篱': (.24, .057, .059),
    '花坛浅石': (.44, .388, .28),
    '栽植土': (.23, .16, .081),
    '天文台红砖基座': (.49, .115, .058),
    '天文台浅石压边': (.53, .49, .41),
    '天文台深色窗框': (.055, .065, .057),
    '天文台小教室窗玻璃': (.22, .36, .36),
    '花园栏杆': (.063, .071, .062),
}
GROUND = .053


def polar(x, y, a, distance, z):
    return Vector((x + cos(a) * distance, y + sin(a) * distance, z))


def palm(garden, mesh, x, y, height, phase):
    ground = Vector((x, y, GROUND))
    foot = [polar(x, y, i * pi / 2 + pi / 4, .81, GROUND).to_2d() for i in range(4)]
    mesh.prism(foot, GROUND, GROUND + .09, '栽植土')
    neck = ground + Vector((.14, -.08, height * .64))
    crown = neck + Vector((.12, .09, height * .36))
    garden.tube(mesh, ground, neck, .15, '棕榈灰皮', sides=8)
    garden.tube(mesh, neck, crown, .116, '棕榈灰皮', sides=8)
    for i in range(10):
        a = (i + phase) * 2 * pi / 10
        length = 1.7 + (i % 4) * .21
        tip_height = crown.z + (.41 if i >= 7 else -.78)
        ribs = [crown, polar(crown.x, crown.y, a, length*.39, crown.z+.66),
                polar(crown.x, crown.y, a, length*.78, crown.z+.32),
                polar(crown.x, crown.y, a, length, tip_height)]
        size = (.09, .36, .26, .004)
        left, right = [], []
        for p, w in zip(ribs, size):
            left.append(polar(p.x, p.y, a+pi/2, w, p.z-.055))
            right.append(polar(p.x, p.y, a-pi/2, w, p.z-.055))
        for j in range(3):
            mesh.face([left[j], ribs[j], ribs[j+1], left[j+1]], '棕榈新叶')
            mesh.face([ribs[j], right[j], right[j+1], ribs[j+1]], '棕榈深叶')


def bed_arc(mesh, x, y, outer, inner, bottom, top, material):
    for quadrant in range(4):
        start = quadrant*pi/2 + .32
        span = pi/2 - .64
        for i in range(10):
            a, b = [start + span*j/10 for j in (i, i+1)]
            path = [polar(x, y, t, r, 0).to_2d() for t, r in ((a,inner),(a,outer),(b,outer),(b,inner))]
            mesh.prism(path, bottom, top, material)


def low_room(scene, garden, furniture, palette):
    x, y, z = -142.3, 38.6, 16.385
    mesh = garden.Mesh()
    brick = '天文台红砖基座'
    stone = '天文台浅石压边'
    frame_mat = '天文台深色窗框'
    glass = '天文台小教室窗玻璃'
    for i, front in enumerate(((0,1),(1,0),(0,-1),(-1,0))):
        facade = garden.Frame((x+4*front[0],y+4*front[1],0), (*front,0))
        if i == 3:
            mesh.prism(facade.rect(-2.43,-.12,3.14,.26), z, z+2.56, brick)
            mesh.prism(facade.rect(2.43,-.12,3.14,.26), z, z+2.56, brick)
            mesh.prism(facade.rect(0,-.12,1.72,.26), z+2.31, z+2.67, brick)
            continue
        mesh.prism(facade.rect(0,-.12,8.0,.26), z, z+.93, brick)
        mesh.prism(facade.rect(0,-.12,8.0,.26), z+2.13, z+2.67, brick)
        for u,w in ((-3.24,1.52),(0,1.03),(3.24,1.52)):
            mesh.prism(facade.rect(u,-.12,w,.26), z+.93, z+2.13, brick)
        for u in (-1.495,1.495):
            mesh.prism(facade.rect(u,.025,1.92,.14), z+.87, z+.97, stone)
            mesh.prism(facade.rect(u,-.03,1.92,.07), z+2.07, z+2.13, frame_mat)
            for left in (u-.955,u,u+.955):
                mesh.prism(facade.rect(left,-.03,.05,.07), z+.97, z+2.07, frame_mat)
            mesh.face([facade.point(u-.93,-.065,z+.97),facade.point(u+.93,-.065,z+.97),
                       facade.point(u+.93,-.065,z+2.07),facade.point(u-.93,-.065,z+2.07)],glass)
    floor = garden.Frame((x,y,0),(0,1,0))
    mesh.prism(floor.rect(0,0,8,8),z-.05,z+.025,stone)
    mesh.object(scene, '旧科学馆 · 天文台小教室的砖墙与窗框',palette)
    fittings,_=furniture.build_classroom(7.43,7.43,2.61, details=False)
    collection=bpy.data.collections.new('天文台小教室')
    scene.collection.children.link(collection)
    obj=fittings.emit('旧科学馆 · 天文台小教室课桌椅与讲台',
                      Matrix.Translation(Vector((x,y-7.43/2,z+.026))), collection)
    obj['source_object']=obj.name


def garden_guards(scene,garden,palette):
    mesh=garden.Mesh()
    material='花园栏杆'
    for start,end in (((-171.9,59.1),(-151.2,55.8)),
                      ((-151.2,54.38),(-151.2,55.82)),
                      ((-151.2,45.6),(-151.2,51.0))):
        a,b=Vector((*start,5.14)),Vector((*end,5.14))
        step=ceil((b-a).length/.19)
        for i in range(step+1):
            below=a.lerp(b,i/step)
            above=below+Vector((0,0,1.06))
            garden.tube(mesh,below,above,.012,material,5)
        for h,radius in ((1.07,.026),(.10,.018)):
            delta=Vector((0,0,h))
            garden.tube(mesh,a+delta,b+delta,radius,material,7)
    mesh.object(scene,'旧科学馆 · 下沉花园上缘栏杆',palette)


def main():
    source, target = (Path(arg) for arg in sys.argv[sys.argv.index('--')+1:])
    codec = import_module('rotate-heritage-halls')
    layout = import_module('relocate-qingling-square')
    garden = import_module('v50-garden')
    furniture = import_module('classroom_furniture')
    graft = import_module('connect-heritage-gate').graft
    scene = bpy.context.scene
    for obj in list(scene.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    mesh = garden.Mesh()
    # Plant along the two margins, keeping the long walking axis and stone cross clear.
    for row, y in enumerate((45.45, 81.55)):
        for column, x in enumerate((-229.6, -221.8, -209.7, -201.9)):
            palm(garden, mesh, x, y, 7.2 + ((column+row) % 3)*.62, .51*row+.77*column)
    cx, cy = -215.7366, 62.7123
    bed_arc(mesh, cx, cy, 8.58, 6.55, GROUND, GROUND+.18, '花坛浅石')
    bed_arc(mesh, cx, cy, 8.28, 7.70, GROUND+.17, GROUND+.64, '整形围篱')
    bed_arc(mesh, cx, cy, 7.65, 6.82, GROUND+.17, GROUND+.37, '低花篱')
    palette = {}
    for label, color in COLORS.items():
        material = bpy.data.materials.new(f'庆龄广场 · {label}')
        material.diffuse_color = (*color, 1)
        material.use_nodes = True
        shader = material.node_tree.nodes.get('Principled BSDF')
        shader.inputs['Base Color'].default_value = (*color, 1)
        shader.inputs['Roughness'].default_value = .86
        if '叶' in label:
            material.use_backface_culling = False
        if '玻璃' in label:
            material.surface_render_method = 'BLENDED'
            shader.inputs['Alpha'].default_value = .48
            shader.inputs['Roughness'].default_value = .21
        palette[label] = material
    obj = mesh.object(scene, '庆龄广场 · 两列棕榈与低花篱', palette)
    obj['layout_source'] = '用户提供的逸仙湖三张实拍，位置按现有环形花坛外缘拟合'
    low_room(scene,garden,furniture,palette)
    garden_guards(scene,garden,palette)
    with TemporaryDirectory(dir=target.parent) as directory:
        supplement = layout.export_scene(scene, Path(directory)/'planting.glb')
        base, binary = codec.read_glb(source.read_bytes())
        addon, _ = codec.read_glb(supplement)
        flag = next(node for node in base['nodes']
                    if node.get('extras', {}).get('source_object') == '庆龄广场 · 台阶上方三面旗')
        flag_geometry = base['meshes'][flag['mesh']]
        # The lake photograph shows the central red flag and two bare side poles.
        flag_geometry['primitives'] = [
            primitive for primitive in flag_geometry['primitives']
            if base['materials'][primitive['material']]['name'] != '明黄 · 椽子'
        ]
        dome = next(node for node in base['nodes']
                    if node.get('extras', {}).get('source_object') == '43 旧科学馆 · 屋顶天文台穹顶')
        dome_mesh = base['meshes'][dome['mesh']]
        dome_mesh['primitives'] = [primitive for primitive in dome_mesh['primitives']
                                   if base['materials'][primitive['material']]['name'] != '新校 · 赤陶砖']
        palette_names = {item['name'] for item in base['materials']}
        base['materials'].extend(mat for mat in addon['materials'] if mat['name'] not in palette_names)
        target.write_bytes(graft(codec, codec.write_glb(base, binary), supplement))
    print('QINGLING_PLANTING 8 palms, 4 planting sections', flush=True)


if __name__ == '__main__':
    main()
