"""Batched classroom models for the high-school teaching buildings.

X is centred between the two side walls. Y runs from the teaching wall at 0
through the rear wall at depth. Z is measured above the finished floor. All
coordinates and cutouts are in metres, before campus placement.
"""

from collections import namedtuple
from math import ceil, cos, pi, sin
from pathlib import Path
from random import Random
from struct import pack
from tempfile import TemporaryDirectory
from zlib import compress, crc32

import bpy
from mathutils import Matrix, Vector


Material = namedtuple('Material', 'label color roughness metallic emission')
MATERIALS = {
    'maple': Material('单人桌椅暖黄木纹', (1.0, 1.0, 1.0), 0.48, 0, 0),
    'maple_edge': Material('单人桌椅木板暖棕包边', (0.52, 0.259, 0.067), 0.53, 0, 0),
    'desk_frame': Material('单人桌椅银灰金属管架', (0.46, 0.49, 0.51), 0.52, 0.22, 0),
    'book_tray': Material('单人课桌灰色书斗', (0.240, 0.221, 0.206), 0.64, 0.25, 0),
    'shoe': Material('单人桌椅黑色脚套', (0.020, 0.022, 0.021), 0.80, 0, 0),
    'wood': Material('暖棕课桌木面', (0.350, 0.138, 0.052), 0.47, 0, 0),
    'wood_dark': Material('深棕椅面及桌沿', (0.237, 0.086, 0.031), 0.59, 0, 0),
    'light_wood': Material('浅木课桌面', (0.530, 0.322, 0.163), 0.57, 0, 0),
    'aqua': Material('蓝绿色桌椅包边', (0.070, 0.285, 0.322), 0.48, 0, 0),
    'tube': Material('桌椅灰色支架', (0.260, 0.276, 0.277), 0.50, 0.27, 0),
    'dark_tube': Material('桌椅深色支架', (0.094, 0.085, 0.078), 0.53, 0.20, 0),
    'board': Material('墨绿黑板', (0.021, 0.077, 0.052), 0.72, 0, 0),
    'silver': Material('黑板铝框与窗帘杆', (0.430, 0.446, 0.438), 0.46, 0.35, 0),
    'black': Material('屏幕边框及音箱', (0.024, 0.027, 0.028), 0.58, 0.10, 0),
    'screen': Material('教学屏浅蓝底色', (0.335, 0.536, 0.631), 0.44, 0, 0.53),
    'screen_ink': Material('教学屏示意线', (0.069, 0.301, 0.426), 0.54, 0, 0.18),
    'paper': Material('浅色课本页', (0.725, 0.682, 0.560), 0.83, 0, 0),
    'book_red': Material('砖红书封', (0.362, 0.083, 0.055), 0.67, 0, 0),
    'book_blue': Material('靛青书封', (0.043, 0.112, 0.205), 0.66, 0, 0),
    'book_green': Material('灰绿书封', (0.107, 0.216, 0.145), 0.71, 0, 0),
    'curtain': Material('墨绿布帘', (0.020, 0.092, 0.048), 0.93, 0, 0),
    'curtain_tie': Material('深绿色帘扣', (0.044, 0.157, 0.086), 0.89, 0, 0),
    'white': Material('风扇与灯盘暖白外壳', (0.748, 0.719, 0.649), 0.57, 0.01, 0),
    'fan': Material('浅灰风扇叶片', (0.375, 0.418, 0.400), 0.56, 0.15, 0),
    'lamp': Material('日光灯白光', (0.830, 0.899, 0.875), 0.32, 0, 1.25),
    'lectern': Material('讲桌浅灰板面', (0.477, 0.446, 0.381), 0.65, 0, 0),
    'platform': Material('讲台浅褐地砖', (0.432, 0.358, 0.263), 0.68, 0, 0),
    'platform_edge': Material('讲台踏步边缘', (0.309, 0.247, 0.171), 0.69, 0, 0),
    'ac': Material('立式空调暖米白外壳', (0.650, 0.561, 0.394), 0.66, 0, 0),
    'ac_vent': Material('立式空调回风口', (0.128, 0.112, 0.087), 0.73, 0, 0),
}
BOX_FACES = ((3, 2, 1, 0), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5),
             (2, 3, 7, 6), (3, 0, 4, 7))


MAPLE_TEXTURE = '单人桌椅 · 暖黄金木纹'
_MAPLE_DIRECTORY = None


def load_maple_image():
    # Blender's glTF exporter may reopen the packed image's source during its export scene copy.
    # Keep the source available for the lifetime of this module.
    global _MAPLE_DIRECTORY
    if _MAPLE_DIRECTORY is None:
        _MAPLE_DIRECTORY = TemporaryDirectory()
    source = Path(_MAPLE_DIRECTORY.name) / 'single-desk-maple.png'
    source.write_bytes(maple_png())
    image = bpy.data.images.load(str(source))
    image.pack()
    image.name = MAPLE_TEXTURE
    image.colorspace_settings.name = 'sRGB'
    return image


def maple_png():
    """Small repeatable wood veneer image with grain running along the board."""
    width, height = 128, 64
    data = bytearray()
    for y in range(height):
        v = y / height
        data.append(0)  # PNG filter for this scanline.
        for x in range(width):
            u = x / width
            wave = 0.17 * sin(2 * pi * (u + v)) + 0.08 * sin(4 * pi * (u - 2 * v))
            grain = (3.7 * sin(2 * pi * (11 * v + wave)) +
                     1.7 * sin(2 * pi * (23 * v + wave * 1.7)) +
                     2.2 * sin(2 * pi * (3 * v + 0.22 * sin(4 * pi * u))))
            data.extend(round(component + gain * grain) for component, gain in ((215, 1), (163, 1.1), (83, 0.8)))

    def chunk(kind, content):
        return pack('>I', len(content)) + kind + content + pack('>I', crc32(kind + content))

    return (b'\x89PNG\r\n\x1a\n' +
            chunk(b'IHDR', pack('>2I5B', width, height, 8, 2, 0, 0, 0)) +
            chunk(b'IDAT', compress(data)) + chunk(b'IEND', b''))


def classroom_material(key):
    style = MATERIALS[key]
    name = '学堂教室 · ' + style.label
    existing = bpy.data.materials.get(name)
    if existing:
        return existing
    material = bpy.data.materials.new(name)
    rgba = (*style.color, 1.0)
    material.diffuse_color = rgba
    material.use_nodes = True
    shader = material.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = rgba
    shader.inputs['Roughness'].default_value = style.roughness
    shader.inputs['Metallic'].default_value = style.metallic
    shader.inputs['Emission Color'].default_value = rgba
    shader.inputs['Emission Strength'].default_value = style.emission
    if key == 'maple':
        image = bpy.data.images.get(MAPLE_TEXTURE)
        if image is None:
            image = load_maple_image()
        texture = material.node_tree.nodes.new('ShaderNodeTexImage')
        texture.image = image
        material.node_tree.links.new(texture.outputs['Color'], shader.inputs['Base Color'])
    return material


class ClassroomMesh:
    """One indexed mesh with a surface palette. Combine many rooms when needed."""

    def __init__(self):
        self.vertices = []
        self.faces = []
        self.surfaces = []
        self.face_uvs = []

    def add(self, points, faces, material, uvs=None):
        points = list(points)
        faces = list(faces)
        offset = len(self.vertices)
        self.vertices.extend(points)
        self.faces.extend(tuple(offset + index for index in face) for face in faces)
        self.surfaces.extend([material] * len(faces))
        self.face_uvs.extend(uvs if uvs is not None else [None] * len(faces))

    def box(self, center, size, material, angle=0):
        cx, cy, cz = center
        hx, hy, hz = (component / 2 for component in size)
        c, s = cos(angle), sin(angle)
        points = [(cx + c * x - s * y, cy + s * x + c * y, cz + z)
                  for z in (-hz, hz)
                  for x, y in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))]
        self.add(points, BOX_FACES, material)

    def prism_z(self, profile, low, high, material):
        """Extrude a counterclockwise XY outline between two elevations."""
        n = len(profile)
        faces = [tuple(reversed(range(n))), tuple(range(n, n * 2))]
        faces.extend((index, (index + 1) % n, (index + 1) % n + n, index + n) for index in range(n))
        self.add(((x, y, z) for z in (low, high) for x, y in profile), faces, material)

    def rod(self, a, b, radius, material, sides=10):
        start, end = Vector(a), Vector(b)
        axis = (end - start).normalized()
        basis = axis.cross(Vector((0, 0, 1)))
        if basis.length_squared < 0.001:
            basis = axis.cross(Vector((0, 1, 0)))
        basis.normalize()
        other = axis.cross(basis)
        rings = [center + radius * (basis * cos(i * 2 * pi / sides) + other * sin(i * 2 * pi / sides))
                 for center in (start, end) for i in range(sides)]
        faces = [tuple(reversed(range(sides))), tuple(range(sides, sides * 2))]
        faces.extend((i, (i + 1) % sides, (i + 1) % sides + sides, i + sides) for i in range(sides))
        self.add(rings, faces, material)

    def append_transformed(self, other, matrix):
        """Append the transformed surfaces of another room to this batch."""
        offset = len(self.vertices)
        self.vertices.extend(matrix @ Vector(point) for point in other.vertices)
        self.faces.extend(tuple(offset + index for index in face) for face in other.faces)
        self.surfaces.extend(other.surfaces)
        self.face_uvs.extend(other.face_uvs)

    def emit(self, name, matrix=None, collection=None):
        """Create one mesh object in a Blender collection and return it."""
        if not self.faces:
            raise ValueError('Cannot emit an empty classroom mesh')
        data = bpy.data.meshes.new(name)
        data.from_pydata(self.vertices, [], self.faces)
        material_indices = {}
        for polygon, key in zip(data.polygons, self.surfaces):
            if key not in material_indices:
                material_indices[key] = len(data.materials)
                data.materials.append(classroom_material(key))
            polygon.material_index = material_indices[key]
            polygon.use_smooth = key in ('desk_frame', 'shoe')
        if any(uvs is not None for uvs in self.face_uvs):
            uv_layer = data.uv_layers.new(name='UVMap')
            for polygon, coords in zip(data.polygons, self.face_uvs):
                if coords is not None:
                    for loop_index, uv in zip(polygon.loop_indices, coords):
                        uv_layer.data[loop_index].uv = uv
        data.update()
        obj = bpy.data.objects.new(name, data)
        destination = collection if collection is not None else bpy.context.scene.collection
        destination.objects.link(obj)
        obj.matrix_world = matrix if matrix is not None else Matrix.Identity(4)
        return obj


def teaching_wall(mesh, width, height, variant):
    board_width = min(width * 0.72, 5.65)
    board_bottom = min(1.01, height * 0.34)
    board_height = min(1.20, height * 0.42)
    mid = board_bottom + board_height / 2
    mesh.box((0, 0.066, mid), (board_width, 0.105, board_height), 'silver')
    mesh.box((0, 0.126, mid), (board_width - 0.079, 0.022, board_height - 0.084), 'board')
    mesh.box((0, 0.158, board_bottom - 0.014), (board_width, 0.129, 0.044), 'silver')
    screen_width = board_width * (0.43 if variant == 'modern' else 0.36)
    screen_height = board_height - 0.134
    mesh.box((0, 0.165, mid), (screen_width, 0.079, screen_height), 'black')
    mesh.box((0, 0.209, mid), (screen_width - 0.086, 0.013, screen_height - 0.077), 'screen')
    # Model a generic teaching graphic on the active display.
    for shift in (-0.15, 0.15):
        points = [(screen_width * (shift + 0.22 * cos(i * pi / 12)), 0.218,
                   mid + 0.28 * screen_height * sin(i * pi / 12)) for i in range(25)]
        for a, b in zip(points, points[1:]):
            mesh.rod(a, b, 0.006, 'screen_ink', sides=4)
    for x in (-0.26, 0.0, 0.26):
        mesh.box((screen_width * x, 0.219, mid + screen_height * 0.013), (0.091, 0.004, 0.008), 'screen_ink')
    for side in (-1, 1):
        speaker_x = side * min(width / 2 - 0.37, board_width / 2 + 0.24)
        speaker_z = min(height - 0.28, board_bottom + board_height + 0.36)
        mesh.box((speaker_x, 0.12, speaker_z), (0.22, 0.20, 0.15), 'black')
        for dx in (-0.034, 0.034):
            mesh.rod((speaker_x + dx, 0.217, speaker_z), (speaker_x + dx, 0.226, speaker_z),
                     0.026, 'dark_tube')
    clock_x = min(width / 2 - 0.5, board_width / 2 + 0.56)
    clock_z = min(height - 0.35, board_bottom + board_height + 0.73)
    mesh.rod((clock_x, 0.027, clock_z), (clock_x, 0.089, clock_z), 0.147, 'black', sides=20)
    mesh.rod((clock_x, 0.09, clock_z), (clock_x, 0.096, clock_z), 0.128, 'white', sides=20)
    mesh.rod((clock_x, 0.101, clock_z), (clock_x + 0.051, 0.101, clock_z + 0.075), 0.005, 'black', sides=4)
    mesh.rod((clock_x, 0.101, clock_z), (clock_x - 0.059, 0.101, clock_z + 0.04), 0.005, 'black', sides=4)


def platform_and_lectern(mesh, width, depth):
    platform_width = min(width * 0.73, 5.9)
    platform_depth = min(1.35, depth * 0.21)
    platform_height = 0.12
    mesh.box((0, platform_depth / 2, platform_height / 2),
             (platform_width, platform_depth, platform_height), 'platform')
    mesh.box((0, platform_depth - 0.018, platform_height - 0.016),
             (platform_width, 0.038, 0.036), 'platform_edge')
    podium_x = min(1.05, platform_width * 0.25)
    podium_y = min(0.84, platform_depth * 0.69)
    mesh.box((podium_x, podium_y, platform_height + 0.43), (0.71, 0.49, 0.86), 'lectern')
    mesh.box((podium_x, podium_y, platform_height + 0.88), (0.87, 0.59, 0.046), 'wood')
    mesh.box((podium_x, podium_y, platform_height + 0.055), (0.75, 0.53, 0.095), 'black')
    mesh.box((podium_x, podium_y + 0.249, platform_height + 0.60), (0.56, 0.013, 0.36), 'light_wood')
    return (podium_x, podium_y, platform_height + 0.45, 0.87, 0.59, 0.9)


def desk_positions(width, depth, entries):
    """Place exactly seven rows of four two-seat desk groups.

    Width and depth are pre-scale modelling metres (survey Three metres / 1.078).
    Door entries open onto continuous side aisles, so no row is skipped.
    """
    desk_width, desk_depth = 1.20, 0.43
    pair_gap, center_gap = 0.18, 0.90
    chair_rear = 0.43 + 0.175
    platform_depth = min(1.35, depth * 0.21)
    front = platform_depth + 0.15 + desk_depth / 2
    rear = depth - 0.82 - chair_rear
    # The smallest academy room still gives a full seven-row pitch of about 1 m.
    pitch = min(1.18, (rear - front) / 6)
    first = (front + rear) / 2 - 3 * pitch
    rows = [first + index * pitch for index in range(7)]
    inner = center_gap / 2 + desk_width / 2
    outer = inner + desk_width + pair_gap
    offsets = (-outer, -inner, inner, outer)
    return [(x, y, desk_width, desk_depth) for y in rows for x in offsets]


def computer_lab_shared_desk(mesh, x, y, width, depth, variant):
    top = 'light_wood' if variant == 'modern' else 'wood'
    edge = 'aqua' if variant == 'modern' else 'wood_dark'
    frame = 'tube' if variant == 'modern' else 'dark_tube'
    chair_top = 'aqua' if variant == 'modern' else 'wood_dark'
    # One continuous double desktop.
    mesh.box((x, y, 0.742), (width, depth, 0.040), edge)
    mesh.box((x, y, 0.764), (width - 0.020, depth - 0.020, 0.008), top)
    mesh.box((x, y, 0.604), (width - 0.075, depth - 0.070, 0.025), 'dark_tube')
    mesh.box((x, y - depth * 0.4, 0.655), (width - 0.075, 0.024, 0.10), edge)
    for side in (-1, 1):
        leg_x = x + side * (width / 2 - 0.047)
        for leg_y in (-1, 1):
            mesh.box((leg_x, y + leg_y * (depth / 2 - 0.047), 0.365), (0.029, 0.029, 0.73), frame)
        mesh.box((leg_x, y, 0.235), (0.029, depth - 0.086, 0.025), frame)
    chair_y = y + 0.43
    chair_width, chair_depth = 0.36, 0.35
    for side in (-1, 1):
        chair_x = x + side * width * 0.25
        mesh.box((chair_x, chair_y, 0.436), (chair_width, chair_depth, 0.037), chair_top)
        mesh.box((chair_x, chair_y + 0.144, 0.742), (chair_width, 0.035, 0.161), chair_top)
        for leg_side in (-1, 1):
            leg_x = chair_x + leg_side * 0.142
            mesh.box((leg_x, chair_y - 0.13, 0.216), (0.026, 0.026, 0.432), frame)
            mesh.box((leg_x, chair_y + 0.144, 0.381), (0.026, 0.026, 0.762), frame)
            mesh.box((leg_x, chair_y, 0.19), (0.026, 0.30, 0.024), frame)



SINGLE_DESK_GAP = 0.044
DESK_TOP = 0.768
CHAIR_OFFSET = 0.43


def rounded_wood_panel(mesh, width, depth, corner, thickness, transform):
    """Round the panel corners while retaining a thin, separate veneer edge."""
    profile = []
    for quadrant, (side_x, side_y) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for step in range(3):
            angle = (quadrant + step / 2) * pi / 2
            profile.append((side_x * (width / 2 - corner) + corner * cos(angle),
                            side_y * (depth / 2 - corner) + corner * sin(angle)))
    count = len(profile)
    rings = [transform(u, v, n) for n in (-thickness / 2, thickness / 2) for u, v in profile]
    outline_uv = [((u / width) + 0.5, (v / depth) + 0.5) for u, v in profile]
    mesh.add(rings, (tuple(reversed(range(count))), tuple(range(count, count * 2))),
             'maple', (list(reversed(outline_uv)), outline_uv))
    mesh.add(rings, ((i, (i + 1) % count, (i + 1) % count + count, i + count)
                      for i in range(count)), 'maple_edge')


def bent_tube(mesh, points, radius, *, foot_caps=False, sides=6):
    """One continuous oval-ended frame in the local YZ plane."""
    points = [Vector(point) for point in points]
    if foot_caps:
        boot = 0.027
        front = points[0] + (points[1] - points[0]).normalized() * boot
        rear = points[-1] + (points[-2] - points[-1]).normalized() * boot
        points = [points[0], front, *points[1:-1], rear, points[-1]]
    vertices = []
    for index, point in enumerate(points):
        axis = (points[min(index + 1, len(points) - 1)] - points[max(index - 1, 0)]).normalized()
        cross = axis.cross(Vector((1, 0, 0)))
        for side in range(sides):
            angle = side * 2 * pi / sides
            vertices.append(point + radius * (Vector((cos(angle), 0, 0)) + cross * sin(angle)))
    tube_faces, caps = [], []
    for band in range(len(points) - 1):
        target = caps if foot_caps and band in (0, len(points) - 2) else tube_faces
        for i in range(sides):
            first = band * sides
            following = (i + 1) % sides
            target.append((first + i, first + following, first + following + sides, first + i + sides))
    end_faces = [tuple(reversed(range(sides))), tuple(range((len(points) - 1) * sides, len(points) * sides))]
    if foot_caps:
        mesh.add(vertices, (*caps, *end_faces), 'shoe')
    else:
        tube_faces.extend(end_faces)
    mesh.add(vertices, tube_faces, 'desk_frame')


def single_desk_and_chair(mesh, x, y, width, depth):
    rounded_wood_panel(mesh, width, depth, 0.020, 0.027,
                       lambda u, v, n: (x + u, y + v, DESK_TOP - 0.0135 + n))
    # The book tray is open towards the pupil, with its own side and bottom panels.
    tray_width, tray_depth = width - 0.077, depth - 0.063
    mesh.box((x, y, 0.616), (tray_width, tray_depth, 0.016), 'book_tray')
    mesh.box((x, y - tray_depth / 2 + 0.007, 0.669), (tray_width, 0.016, 0.103), 'book_tray')
    for side in (-1, 1):
        mesh.box((x + side * (tray_width / 2 - 0.007), y, 0.669),
                 (0.016, tray_depth, 0.103), 'book_tray')
        leg_x = x + side * (width / 2 - 0.049)
        bent_tube(mesh, [(leg_x, y - 0.173, 0.002), (leg_x, y - 0.164, 0.665),
                         (leg_x, y - 0.120, 0.726), (leg_x, y + 0.112, 0.726),
                         (leg_x, y + 0.151, 0.660), (leg_x, y + 0.191, 0.002)],
                  0.014, foot_caps=True)
    middle = width / 2 - 0.049
    mesh.rod((x - middle, y - 0.171, 0.13), (x + middle, y - 0.171, 0.13),
             0.011, 'desk_frame', sides=6)

    chair_y = y + CHAIR_OFFSET
    rounded_wood_panel(mesh, 0.36, 0.35, 0.026, 0.021,
                       lambda u, v, n: (x + u, chair_y + v, 0.444 + n))
    rounded_wood_panel(mesh, 0.35, 0.155, 0.023, 0.019,
                       lambda u, v, n: (x + u, chair_y + 0.138 + v * 0.16 - n, 0.748 + v))
    for side in (-1, 1):
        leg_x = x + side * 0.133
        bent_tube(mesh, [(leg_x, chair_y - 0.158, 0.002), (leg_x, chair_y - 0.106, 0.415),
                         (leg_x, chair_y - 0.067, 0.427), (leg_x, chair_y + 0.105, 0.415),
                         (leg_x, chair_y + 0.154, 0.002)],
                  0.013, foot_caps=True)
        bent_tube(mesh, [(leg_x, chair_y + 0.101, 0.413), (leg_x, chair_y + 0.137, 0.605),
                         (leg_x, chair_y + 0.153, 0.805)], 0.012)
    mesh.rod((x - 0.133, chair_y + 0.141, 0.158), (x + 0.133, chair_y + 0.141, 0.158),
             0.009, 'desk_frame', sides=6)


def single_desk_pair(mesh, x, y, width, depth):
    single_width = (width - SINGLE_DESK_GAP) / 2
    offset = (single_width + SINGLE_DESK_GAP) / 2
    for side in (-1, 1):
        single_desk_and_chair(mesh, x + side * offset, y, single_width, depth)


def books(mesh, rng, x, y, variant):
    if rng.random() > (0.62 if variant == 'classic' else 0.39):
        return
    bx = x + rng.uniform(-0.12, 0.12)
    by = y + rng.uniform(-0.058, 0.059)
    current_z = 0.768
    for _ in range(rng.randint(1, 4 if variant == 'classic' else 2)):
        book_x = bx + rng.uniform(-0.025, 0.025)
        book_y = by + rng.uniform(-0.013, 0.013)
        width = rng.uniform(0.13, 0.21)
        depth = rng.uniform(0.17, 0.24)
        thickness = rng.uniform(0.012, 0.032)
        angle = rng.uniform(-0.21, 0.21)
        cover = rng.choice(('book_red', 'book_green', 'book_blue'))
        mesh.box((book_x, book_y, current_z + thickness / 2), (width, depth, thickness), 'paper', angle)
        mesh.box((book_x, book_y, current_z + thickness + 0.0028),
                 (width + 0.005, depth + 0.008, 0.0056), cover, angle)
        current_z += thickness + 0.0056


def fixtures(mesh, width, depth, height):
    count = max(2, min(3, ceil(depth / 4)))
    for index in range(count):
        y = (index + 0.5) * depth / count
        for x in (-width * 0.26, width * 0.26):
            tray_z = height - 0.155
            mesh.box((x, y, tray_z), (0.19, 1.19, 0.052), 'white')
            for dx in (-0.052, 0.052):
                mesh.box((x + dx, y, tray_z - 0.033), (0.045, 1.10, 0.017), 'lamp')
            for dy in (-0.47, 0.47):
                mesh.box((x, y + dy, height - 0.072), (0.018, 0.018, 0.15), 'tube')
    for fy in (depth * 0.30, depth * 0.69):
        fan_low = height - 0.37
        mesh.rod((0, fy, fan_low + 0.055), (0, fy, height), 0.023, 'tube')
        mesh.rod((0, fy, height - 0.045), (0, fy, height), 0.102, 'white')
        mesh.rod((0, fy, fan_low - 0.041), (0, fy, fan_low + 0.088), 0.109, 'white', sides=12)
        blade = [(0.08, -0.032), (0.49, -0.105), (0.55, -0.062), (0.49, 0.070), (0.08, 0.046)]
        for rotation in (0, 2 * pi / 3, 4 * pi / 3):
            c, s = cos(rotation), sin(rotation)
            mesh.prism_z([(x * c - y * s, fy + x * s + y * c) for x, y in blade],
                         fan_low - 0.005, fan_low + 0.019, 'fan')


def curtain_point(wall, width, depth, u, inset, z):
    if wall == 'left':
        return -width / 2 + inset, u, z
    if wall == 'right':
        return width / 2 - inset, u, z
    if wall == 'front':
        return u, inset, z
    if wall == 'back':
        return u, depth - inset, z
    raise ValueError(f'Unknown curtain wall {wall!r}')


def curtains(mesh, width, depth, height, windows):
    for wall, start, end, sill, head in windows:
        low, high = max(0.32, sill - 0.11), min(height - 0.15, head + 0.13)
        if end - start < 0.7 or high - low < 0.5:
            continue
        point = lambda u, inset, z: curtain_point(wall, width, depth, u, inset, z)
        mesh.rod(point(start - 0.045, 0.086, high + 0.038), point(end + 0.045, 0.086, high + 0.038),
                 0.013, 'silver')
        for side, anchor in ((1, start + 0.021), (-1, end - 0.021)):
            spread = min(0.35, (end - start) * 0.19)
            levels = ((low, 0.69), (low + (high - low) * 0.41, 0.34),
                      (low + (high - low) * 0.64, 0.67), (high, 1.0))
            steps = 12
            points = [point(anchor + side * spread * scale * i / steps,
                            0.09 + 0.029 * cos(i * pi / 2), z)
                      for z, scale in levels for i in range(steps + 1)]
            faces = [(row * (steps + 1) + col, row * (steps + 1) + col + 1,
                      (row + 1) * (steps + 1) + col + 1, (row + 1) * (steps + 1) + col)
                     for row in range(len(levels) - 1) for col in range(steps)]
            mesh.add(points, faces, 'curtain')
            mid_z = levels[1][0]
            mesh.rod(point(anchor - side * 0.006, 0.119, mid_z),
                     point(anchor + side * spread * 0.38, 0.119, mid_z), 0.010, 'curtain_tie')


def floor_air_conditioner(mesh, width, left):
    x = (-1 if left else 1) * (width / 2 - 0.38)
    y = 0.30
    mesh.box((x, y, 0.94), (0.49, 0.42, 1.88), 'ac')
    mesh.box((x, y + 0.216, 1.56), (0.34, 0.015, 0.11), 'ac_vent')
    for row in range(5):
        mesh.box((x, y + 0.224, 0.30 + row * 0.044), (0.32, 0.013, 0.015), 'ac_vent')
    mesh.box((x, y + 0.220, 1.39), (0.07, 0.013, 0.023), 'screen_ink')
    return (x, y, 0.94, 0.49, 0.44, 1.88)


def build_classroom(width, depth, height, *, curtain_windows=(), seed=0,
                    variant='modern', ac_side=None, details=True, entry_centers=(), computer_lab=False):
    """Return (visuals, blocker boxes) for an empty room, with clear circulation.

    Blockers are (centre x, y, z, size x, y, z). The walkable 12 cm lectern
    platform has no blocker. For each window use (wall, start, end, sill, head).
    Start/end follow Y on left/right walls and X on the front/back walls.
    Supply 'left' or 'right' as ac_side only if a free front corner is known.
    entry_centers lists Y positions of doors along either long wall.
    Use computer_lab for the separately modeled shared computer workstation.
    """
    if not (width >= 3.0 and depth >= 3.4 and height >= 2.4):
        raise ValueError(f'Classroom is too small for the furniture kit: {(width, depth, height)}')
    if variant not in ('modern', 'classic') or ac_side not in (None, 'left', 'right'):
        raise ValueError(f'Unknown classroom option: {(variant, ac_side)}')
    rng = Random(seed)
    mesh = ClassroomMesh()
    teaching_wall(mesh, width, height, variant)
    blockers = [platform_and_lectern(mesh, width, depth)]
    for x, y, desk_width, desk_depth in desk_positions(width, depth, entry_centers):
        if computer_lab:
            computer_lab_shared_desk(mesh, x, y, desk_width, desk_depth, variant)
        else:
            single_desk_pair(mesh, x, y, desk_width, desk_depth)
        if details:
            for seat_x in (x - desk_width * 0.25, x + desk_width * 0.25):
                books(mesh, rng, seat_x, y, variant)
        first, last = y - desk_depth / 2, y + 0.43 + 0.175
        blockers.append((x, (first + last) / 2, 0.415, desk_width, last - first, 0.83))
    fixtures(mesh, width, depth, height)
    curtains(mesh, width, depth, height, curtain_windows)
    if ac_side:
        blockers.append(floor_air_conditioner(mesh, width, ac_side == 'left'))
    return mesh, blockers
