"""Batched classroom models for the high-school teaching buildings.

X is centred between the two side walls. Y runs from the teaching wall at 0
through the rear wall at depth. Z is measured above the finished floor. All
coordinates and cutouts are in metres, before campus placement.
"""

from collections import namedtuple
from math import ceil, cos, floor, pi, sin
from random import Random

import bpy
from mathutils import Matrix, Vector


Material = namedtuple('Material', 'label color roughness metallic emission')
MATERIALS = {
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
    return material


class ClassroomMesh:
    """One indexed mesh with a surface palette. Combine many rooms when needed."""

    def __init__(self):
        self.vertices = []
        self.faces = []
        self.surfaces = []

    def add(self, points, faces, material):
        points = list(points)
        faces = list(faces)
        offset = len(self.vertices)
        self.vertices.extend(points)
        self.faces.extend(tuple(offset + index for index in face) for face in faces)
        self.surfaces.extend([material] * len(faces))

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
    desk_width, desk_depth = 0.54, 0.43
    center_gap, side_gap = 1.12, 0.78
    within_group_gap, pair_gap = 0.045, 0.49
    max_group_width = (width - center_gap) / 2 - side_gap
    group_layout = []
    group_used = 0.0
    for index in range(4):
        gap = pair_gap if index == 2 else within_group_gap
        offset = 0 if index == 0 else group_used + gap
        if offset + desk_width > max_group_width:
            break
        group_layout.append(center_gap / 2 + offset + desk_width / 2)
        group_used = offset + desk_width
    # Clear a transverse path between each corridor door and the middle aisle.
    # Include the front of a desk and the back of its chair in the row bounds.
    start = min(2.21, depth * 0.38)
    end = depth - 1.33
    chair_rear = 0.43 + 0.175
    half_aisle = 0.60
    usable_ranges = []
    for entry in sorted(set(entries)):
        clear_before = entry - half_aisle - chair_rear
        clear_after = entry + half_aisle + desk_depth / 2
        if clear_before >= start:
            usable_ranges.append((start, min(clear_before, end)))
        start = max(start, clear_after)
        if start > end:
            break
    if end >= start:
        usable_ranges.append((start, end))
    row_counts = [floor((end - start) / 0.98) + 1 for start, end in usable_ranges]
    while sum(row_counts) > 7:
        largest = max(range(len(row_counts)), key=row_counts.__getitem__)
        row_counts[largest] -= 1
    rows = []
    for (start, end), count in zip(usable_ranges, row_counts):
        pitch = min(1.18, (end - start) / (count - 1)) if count > 1 else 0.0
        midpoint = (start + end) / 2
        rows.extend(midpoint + (index - (count - 1) / 2) * pitch for index in range(count))
    return [(side * x, y, desk_width, desk_depth)
            for y in rows for side in (-1, 1) for x in group_layout]


def desk_and_chair(mesh, x, y, width, depth, variant):
    top = 'light_wood' if variant == 'modern' else 'wood'
    edge = 'aqua' if variant == 'modern' else 'wood_dark'
    frame = 'tube' if variant == 'modern' else 'dark_tube'
    chair_top = 'aqua' if variant == 'modern' else 'wood_dark'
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
    mesh.box((x, chair_y, 0.436), (chair_width, chair_depth, 0.037), chair_top)
    mesh.box((x, chair_y + 0.144, 0.742), (chair_width, 0.035, 0.161), chair_top)
    for side in (-1, 1):
        leg_x = x + side * 0.142
        mesh.box((leg_x, chair_y - 0.13, 0.216), (0.026, 0.026, 0.432), frame)
        mesh.box((leg_x, chair_y + 0.144, 0.381), (0.026, 0.026, 0.762), frame)
        mesh.box((leg_x, chair_y, 0.19), (0.026, 0.30, 0.024), frame)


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
                    variant='modern', ac_side=None, details=True, entry_centers=()):
    """Return (visuals, blocker boxes) for an empty room, with clear circulation.

    Blockers are (centre x, y, z, size x, y, z). The walkable 12 cm lectern
    platform has no blocker. For each window use (wall, start, end, sill, head).
    Start/end follow Y on left/right walls and X on the front/back walls.
    Supply 'left' or 'right' as ac_side only if a free front corner is known.
    entry_centers lists Y positions of doors along either long wall.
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
        desk_and_chair(mesh, x, y, desk_width, desk_depth, variant)
        if details:
            books(mesh, rng, x, y, variant)
        first, last = y - desk_depth / 2, y + 0.43 + 0.175
        blockers.append((x, (first + last) / 2, 0.391, desk_width, last - first, 0.782))
    fixtures(mesh, width, depth, height)
    curtains(mesh, width, depth, height, curtain_windows)
    if ac_side:
        blockers.append(floor_air_conditioner(mesh, width, ac_side == 'left'))
    return mesh, blockers
