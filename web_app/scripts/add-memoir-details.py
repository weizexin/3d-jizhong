#!/usr/bin/env python3
"""Add three small, photo-verified memoir details to the published campus GLB.

Pure-Python GLB editing (no Blender, no new dependencies).  Existing meshes,
materials, nodes and binary data are only appended to; nothing is rewritten.

Evidence (see .workbuddy-reference/验收清单.md):
  * 纪中号木船    - 用户实拍-逸仙湖木船.jpg (露天灰褐风化木船，高翘船首与船尾、水平板条、
                   开敞甲板、栏柱、固定支座) + image235.jpeg 手绘导览图定位 + entry 435
  * 浣霞亭两棵异木棉 - image233.jpeg (two pink trees behind the lakeside pavilion) + entry 435
  * 书香园拱桥球灯   - image292.jpeg / image90.jpeg (globe lamp beside the white arch bridge) + entry 384

Usage:
    python3 web_app/scripts/add-memoir-details.py --assets web_app/public/assets
    python3 web_app/scripts/add-memoir-details.py --assets web_app/public/assets --verify
"""

from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
import json
import math
from pathlib import Path
from struct import calcsize, pack, unpack_from
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ASSETS = PROJECT_ROOT / 'web_app' / 'public' / 'assets'
TARGET = Path('zones/academies_v50.glb')

# (name, category, three.js position, camera, target, description)
NEW_NODES = (
    '回忆录 · 逸仙湖纪中号木船',
    '回忆录 · 浣霞亭异木棉 1',
    '回忆录 · 浣霞亭异木棉 2',
    '回忆录 · 书香园拱桥球灯',
)

# 纪中号木船: enlarged and moored inside the narrow bay of 逸仙湖 on the
# 庆龄广场 side, as marked by 用户红圈.png.  Water surface elevation 0.2;
# scaled 2.40x about the water surface (plus 0.35 m lift) so roughly half the
# hull rests on the existing bank and half sits in the water, filling the inlet
# gap visible in the screenshot while leaving the 庆龄广场 paving clear.
# Local frame: +z bow, +x shore side, y up.
BOAT_CENTER = (-213.0, -102.0)
BOAT_YAW_DEG = 48.0
BOAT_HALF_LEN = 6.30
BOAT_WATER_Y = 0.2
BOAT_SCALE = 2.40
BOAT_LIFT = 0.35
BOAT_CAMERA = (-190.5, 16.0, -73.5)
BOAT_CAMERA_TARGET = (-213.0, 4.0, -102.0)
BOAT_WALK = (-215.7, 0.08, -88.5)
# (local z, half beam, gunwale top y, keel y) - stern -6.3 .. bow +6.3
BOAT_PROFILE = (
    (-6.30, 0.50, 2.70, 1.30),
    (-5.80, 0.80, 2.55, 1.05),
    (-4.90, 1.25, 2.15, 0.58),
    (-3.80, 1.62, 1.78, 0.26),
    (-2.50, 1.86, 1.58, 0.10),
    (-1.20, 1.98, 1.53, 0.04),
    (0.30, 2.00, 1.52, 0.03),
    (1.80, 1.98, 1.56, 0.04),
    (3.10, 1.82, 1.72, 0.12),
    (4.20, 1.50, 2.15, 0.36),
    (5.10, 1.10, 3.15, 0.85),
    (5.80, 0.72, 4.05, 1.45),
    (6.30, 0.26, 4.75, 2.15),
)

# 书香园拱桥球灯: on the grass at the west side of the bridge's SOUTH head.
# The bridge is a child of the "校园平面校准" node (x/z scale 1.078), so its
# local axis x=-309.4 lands at world x=-333.533 and its south end at z=233.236.
# Measured walkable ground at the chosen spot is y=-0.108 (campus outline
# collider); visible outline mesh sits at y=-0.065, so the base is sunk to -0.16.
LAMP_CENTER = (-336.0, 234.8)
LAMP_GROUND_Y = -0.108
LAMP_BASE_BOTTOM_Y = -0.16
LAMP_BASE_TOP_Y = 0.30
LAMP_CAMERA = (-326.0, 5.6, 247.5)
LAMP_CAMERA_TARGET = (-333.3, 2.2, 227.0)
# "走到这里" lands on the garden path that leaves the south bridge head
# towards (-332.0, 237.7), top y=0.26 in both the visible and collider meshes.
LAMP_WALK = (-333.5, 0.26, 234.8)

LANDMARK_ANCHORS = {
    # Exact values from the e7eef44 baseline; used only to prove they were not moved.
    'third_canteen': [-401.016, 31.82, -319.088],
    'boys_three_a': [-395.1125, 31.82, -395.6707],
    'yunding_basketball': [-418.425, 26.82, -262.7],
    'upper_plaza': [-396.43817, 31.841800000000003, -353.40807],
    'terrace_stairs': [-348.72545, 16.017, -347.00497],
}
EXPECTED_TERRACE = {
    'grade_m': 26.82,
    'canteen_grade_m': 31.82,
    'columns': 3,
    'rows': 2,
    'court_centres_blender_xy': [
        [-435.375, 247.925], [-418.425, 247.925], [-401.475, 247.925],
        [-435.375, 277.475], [-418.425, 277.475], [-401.475, 277.475],
    ],
}

MATERIALS = {
    # 纪中号木船: weathered grey-brown timber (no white hull, no canopy, no cabin, no portholes)
    'boat_plank_a': ('回忆录 · 纪中号木船风化板浅', (0.66, 0.62, 0.55, 1.0)),
    'boat_plank_b': ('回忆录 · 纪中号木船风化板深', (0.54, 0.50, 0.44, 1.0)),
    'boat_deck_wood': ('回忆录 · 纪中号木船开敞甲板', (0.60, 0.53, 0.43, 1.0)),
    'boat_rail': ('回忆录 · 纪中号木船栏柱栏杆', (0.68, 0.65, 0.58, 1.0)),
    'boat_mast': ('回忆录 · 纪中号木船桅杆', (0.72, 0.70, 0.64, 1.0)),
    'boat_trim': ('回忆录 · 纪中号木船深色构件', (0.42, 0.37, 0.31, 1.0)),
    'boat_hull_dark': ('回忆录 · 纪中号木船船壳内侧', (0.35, 0.32, 0.28, 1.0)),
    'boat_support': ('回忆录 · 纪中号木船固定支座', (0.58, 0.57, 0.53, 1.0)),
    'tree_trunk': ('回忆录 · 异木棉枝干', (0.32, 0.25, 0.20, 1.0)),
    'tree_blossom': ('回忆录 · 异木棉粉花', (0.88, 0.42, 0.60, 1.0)),
    'tree_blossom_light': ('回忆录 · 异木棉浅粉花', (0.95, 0.60, 0.72, 1.0)),
    'lamp_post': ('回忆录 · 拱桥球灯灰柱', (0.55, 0.57, 0.56, 1.0)),
    'lamp_globe': ('回忆录 · 拱桥球灯乳白球罩', (0.96, 0.92, 0.76, 1.0)),
    'lamp_cap': ('回忆录 · 拱桥球灯铜顶', (0.42, 0.36, 0.22, 1.0)),
}

# Materials used only by cylinder_single() geometry; every triangle must be
# wound so its geometric normal points along the stored outward normal.
CYLINDER_ONLY_MATERIALS = {
    '回忆录 · 纪中号木船桅杆',
    '回忆录 · 异木棉枝干',
    '回忆录 · 拱桥球灯灰柱',
    '回忆录 · 拱桥球灯铜顶',
}


# --------------------------------------------------------------------------- #
# GLB I/O (same flat static GLB layout as the other scripts in this folder)
# --------------------------------------------------------------------------- #

def read_glb(path: Path):
    raw = path.read_bytes()
    magic, version, size, json_size, chunk = unpack_from('<4sIII4s', raw)
    if (magic, version, size, chunk) != (b'glTF', 2, len(raw), b'JSON'):
        raise ValueError(f'Invalid glTF 2.0 header: {path}')
    offset = 20 + json_size
    bin_size, bin_chunk = unpack_from('<I4s', raw, offset)
    if bin_chunk != b'BIN\0' or bin_size != len(raw) - offset - 8:
        raise ValueError(f'Expected exactly one embedded BIN chunk: {path}')
    return json.loads(raw[20:offset].decode('utf-8')), raw[offset + 8:]


def write_glb(document, payload: bytes) -> bytes:
    metadata = json.dumps(document, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    metadata += b' ' * (-len(metadata) % 4)
    body = pack('<I4s', len(payload), b'BIN\0') + payload
    body += b'\0' * (-len(body) % 4)
    return (pack('<4sIII4s', b'glTF', 2, 20 + len(metadata) + len(body),
                 len(metadata), b'JSON') + metadata + body)


def append_view(document, payload: bytearray, data: bytes, target: int | None):
    offset = len(payload) + (-len(payload) % 4)
    payload.extend(b'\0' * (offset - len(payload)))
    view = {'buffer': 0, 'byteOffset': offset, 'byteLength': len(data)}
    if target is not None:
        view['target'] = target
    document['bufferViews'].append(view)
    payload.extend(data)
    return len(document['bufferViews']) - 1


def append_accessor(document, view, component_type, count, kind, bounds=None):
    accessor = {'bufferView': view, 'componentType': component_type,
                'count': count, 'type': kind}
    if bounds is not None:
        accessor['min'], accessor['max'] = bounds
    document['accessors'].append(accessor)
    return len(document['accessors']) - 1


# --------------------------------------------------------------------------- #
# Minimal geometry builders (world-space coordinates, Y up)
# --------------------------------------------------------------------------- #

class Part:
    __slots__ = ('vertices', 'normals', 'indices', 'material')

    def __init__(self, material: str):
        self.vertices: list[tuple[float, float, float]] = []
        self.normals: list[tuple[float, float, float]] = []
        self.indices: list[int] = []
        self.material = material

    def quad(self, a, b, c, d, normal=None):
        if normal is None:
            u = [b[i] - a[i] for i in range(3)]
            v = [c[i] - a[i] for i in range(3)]
            normal = (u[1] * v[2] - u[2] * v[1],
                      u[2] * v[0] - u[0] * v[2],
                      u[0] * v[1] - u[1] * v[0])
            length = math.sqrt(sum(n * n for n in normal)) or 1.0
            normal = tuple(n / length for n in normal)
        base = len(self.vertices)
        for point in (a, b, c, d):
            self.vertices.append(tuple(float(x) for x in point))
            self.normals.append(tuple(float(x) for x in normal))
        self.indices.extend((base, base + 1, base + 2, base, base + 2, base + 3))

    def tri(self, a, b, c, normal=None):
        self.quad(a, b, c, c, normal)  # degenerate 4th vertex, still two valid triangles? no
        # replace the last quad with a single triangle
        self.vertices.pop()
        self.normals.pop()
        self.indices.pop()  # remove trailing (base, base+2, base+3)
        self.indices.pop()
        self.indices.pop()


def box(parts, center, size, material):
    cx, cy, cz = center
    sx, sy, sz = (v / 2 for v in size)
    x0, x1, y0, y1, z0, z1 = cx - sx, cx + sx, cy - sy, cy + sy, cz - sz, cz + sz
    part = Part(material)
    corners = ((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
               (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1))
    faces = ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4),
             (3, 7, 6, 2), (0, 4, 7, 3), (1, 2, 6, 5))
    for f in faces:
        part.quad(*(corners[i] for i in f))
    parts.append(part)


def cylinder(parts, center, radius, height, material, seg=10, cap=True):
    cx, cy, cz = center
    part = Part(material)
    y0, y1 = cy - height / 2, cy + height / 2
    for i in range(seg):
        a0, a1 = 2 * math.pi * i / seg, 2 * math.pi * (i + 1) / seg
        p0, p1 = (cx + radius * math.cos(a0), cz + radius * math.sin(a0)), \
                 (cx + radius * math.cos(a1), cz + radius * math.sin(a1))
        n0, n1 = (math.cos(a0), 0, math.sin(a0)), (math.cos(a1), 0, math.sin(a1))
        base = len(part.vertices)
        for point, normal in ((p0, n0), (p1, n1)):
            part.vertices.append((point[0], y0, point[1]))
            part.normals.append(normal)
        for point, normal in ((p1, n1), (p0, n0)):
            part.vertices.append((point[0], y1, point[1]))
            part.normals.append(normal)
        part.indices.extend((base, base + 1, base + 2, base, base + 2, base + 3))
        if cap:
            top = Part(material)
            top.tri((cx, y1, cz), (p0[0], y1, p0[1]), (p1[0], y1, p1[1]), (0, 1, 0))
            bottom = Part(material)
            bottom.tri((cx, y0, cz), (p1[0], y0, p1[1]), (p0[0], y0, p0[1]), (0, -1, 0))
            parts.extend((top, bottom))
    parts.append(part)
    return part


def cylinder_single(parts, center, radius, height, material, seg=10):
    """Side + caps in one part (flat-shaded cylinder).

    Every triangle is wound counter-clockwise when seen from outside so its
    geometric normal agrees with the stored outward normal.  The materials are
    double-sided, so reversed winding would make three.js flip the normal on
    the visible outside face and render the cylinder nearly black.
    """
    cx, cy, cz = center
    part = Part(material)
    y0, y1 = cy - height / 2, cy + height / 2
    ring = [(cx + radius * math.cos(2 * math.pi * i / seg),
             cz + radius * math.sin(2 * math.pi * i / seg)) for i in range(seg)]
    for i in range(seg):
        j = (i + 1) % seg
        p0, p1 = ring[i], ring[j]
        n0 = (math.cos(2 * math.pi * i / seg), 0, math.sin(2 * math.pi * i / seg))
        n1 = (math.cos(2 * math.pi * j / seg), 0, math.sin(2 * math.pi * j / seg))
        base = len(part.vertices)
        for point, normal in ((p0, n0), (p1, n1)):
            part.vertices.append((point[0], y0, point[1]))
            part.normals.append(normal)
        for point, normal in ((p1, n1), (p0, n0)):
            part.vertices.append((point[0], y1, point[1]))
            part.normals.append(normal)
        # Vertices are bottom-0, bottom-1, top-1, top-0; reverse the winding.
        part.indices.extend((base, base + 2, base + 1, base, base + 3, base + 2))
        # caps as two triangles with flat normals (reversed to face outward)
        base = len(part.vertices)
        for point in ((cx, y1, cz), (p0[0], y1, p0[1]), (p1[0], y1, p1[1])):
            part.vertices.append(point)
            part.normals.append((0, 1, 0))
        part.indices.extend((base, base + 2, base + 1))
        base = len(part.vertices)
        for point in ((cx, y0, cz), (p1[0], y0, p1[1]), (p0[0], y0, p0[1])):
            part.vertices.append(point)
            part.normals.append((0, -1, 0))
        part.indices.extend((base, base + 2, base + 1))
    parts.append(part)


def ellipsoid(parts, center, radii, material, seg=12, rings=8, smooth=True):
    cx, cy, cz = center
    rx, ry, rz = radii
    part = Part(material)
    for r in range(rings + 1):
        phi = math.pi * r / rings
        for s in range(seg):
            theta = 2 * math.pi * s / seg
            nx, ny, nz = (math.sin(phi) * math.cos(theta),
                          math.cos(phi),
                          math.sin(phi) * math.sin(theta))
            part.vertices.append((cx + rx * nx, cy + ry * ny, cz + rz * nz))
            if smooth:
                n = math.sqrt((nx / rx) ** 2 + (ny / ry) ** 2 + (nz / rz) ** 2) or 1
                part.normals.append((nx / rx / n, ny / ry / n, nz / rz / n))
            else:
                part.normals.append((nx, ny, nz))
    for r in range(rings):
        for s in range(seg):
            a = r * seg + s
            b = r * seg + (s + 1) % seg
            c = (r + 1) * seg + (s + 1) % seg
            d = (r + 1) * seg + s
            part.indices.extend((a, b, c, a, c, d))
    parts.append(part)


def hull(parts, center, outline, low, high, side_material, top_material):
    """Extrude a top-down polygon (list of x/z offsets) into a boat hull."""
    cx, _, cz = center
    side = Part(side_material)
    for i in range(len(outline)):
        j = (i + 1) % len(outline)
        x0, z0 = outline[i]
        x1, z1 = outline[j]
        side.quad((cx + x0, low, cz + z0), (cx + x1, low, cz + z1),
                  (cx + x1, high, cz + z1), (cx + x0, high, cz + z0))
    parts.append(side)
    top = Part(top_material)
    for i in range(1, len(outline) - 1):
        top.tri((cx + outline[0][0], high, cz + outline[0][1]),
                (cx + outline[i][0], high, cz + outline[i][1]),
                (cx + outline[i + 1][0], high, cz + outline[i + 1][1]),
                (0, 1, 0))
    parts.append(top)


# --------------------------------------------------------------------------- #
# The three details
# --------------------------------------------------------------------------- #

def combine(parts):
    """Merge parts sharing a material so one material is one GLB primitive."""
    merged: dict[str, Part] = {}
    for part in parts:
        target = merged.get(part.material)
        if target is None:
            target = merged[part.material] = Part(part.material)
        base = len(target.vertices)
        target.vertices.extend(part.vertices)
        target.normals.extend(part.normals)
        target.indices.extend(base + i for i in part.indices)
    return list(merged.values())


def boat_at(z):
    """Interpolate (half beam, gunwale top y, keel y) along the local z axis."""
    if z <= BOAT_PROFILE[0][0]:
        return BOAT_PROFILE[0][1:]
    for (z0, w0, t0, k0), (z1, w1, t1, k1) in zip(BOAT_PROFILE, BOAT_PROFILE[1:]):
        if z <= z1:
            u = (z - z0) / (z1 - z0)
            return (w0 + u * (w1 - w0), t0 + u * (t1 - t0), k0 + u * (k1 - k0))
    return BOAT_PROFILE[-1][1:]


def boat_point(lx, ly, lz):
    """Local boat frame (+z bow, +x shore side) to Three.js world x/y/z.

    Uniformly enlarge the whole boat (hull, fittings and fixed supports) around
    the 0.2 m water surface so half the hull rests on the bank and half in the
    water; the extra lift keeps the lowest hull above the shore grade while the
    support bottoms stay below ground / water.
    """
    angle = math.radians(BOAT_YAW_DEG)
    c, s = math.cos(angle), math.sin(angle)
    sx, sz = lx * BOAT_SCALE, lz * BOAT_SCALE
    sy = BOAT_WATER_Y + (ly - BOAT_WATER_Y) * BOAT_SCALE + BOAT_LIFT
    return (BOAT_CENTER[0] + sx * c - sz * s, sy, BOAT_CENTER[1] + sx * s + sz * c)


def boat_beam(parts, x, z0, z1, y0, y1, width, height, material):
    """Rectangular beam along local z from (x, y0, z0) to (x, y1, z1)."""
    part = Part(material)
    xa, xb = x - width / 2, x + width / 2
    for lo_x, nx in ((xa, -1), (xb, 1)):
        part.quad((lo_x, y0 - height / 2, z0), (lo_x, y1 - height / 2, z1),
                  (lo_x, y1 + height / 2, z1), (lo_x, y0 + height / 2, z0), (nx, 0, 0))
    part.quad((xa, y0 + height / 2, z0), (xb, y0 + height / 2, z0),
              (xb, y1 + height / 2, z1), (xa, y1 + height / 2, z1), (0, 1, 0))
    part.quad((xa, y0 - height / 2, z0), (xa, y1 - height / 2, z1),
              (xb, y1 - height / 2, z1), (xb, y0 - height / 2, z0), (0, -1, 0))
    parts.append(part)


def boat_parts():
    """纪中号木船: open weathered timber boat fixed against the 逸仙湖 bank.

    Per 用户实拍-逸仙湖木船.jpg: grey-brown weathered timber, high upturned bow and
    raised stern, horizontal plank strakes, open deck with stanchions, no white
    hull / green canopy / cabin / portholes; keel sits on fixed stone-concrete
    supports at the water's edge.
    """
    parts: list[Part] = []
    zs = [-6.30, -6.05, -5.80, -5.35, -4.90, -4.35, -3.80, -3.15, -2.50, -1.85,
          -1.20, -0.45, 0.30, 1.05, 1.80, 2.45, 3.10, 3.65, 4.20, 4.65, 5.10,
          5.45, 5.80, 6.05, 6.30]
    levels = (0.0, 0.25, 0.5, 0.75, 1.0)

    def wf(t):
        """Beam factor: the hull narrows from the gunwale to the keel."""
        return 0.58 + 0.42 * t

    def deck(z):
        w, top, keel = boat_at(z)
        return keel + 0.58 * (top - keel)

    # 1. Four horizontal strake bands per side, each stepping slightly proud.
    for layer in range(4):
        t0, t1 = levels[layer], levels[layer + 1]
        part = Part('boat_plank_a' if layer % 2 == 0 else 'boat_plank_b')
        for z0, z1 in zip(zs, zs[1:]):
            w0, top0, keel0 = boat_at(z0)
            w1, top1, keel1 = boat_at(z1)
            y00, y01 = keel0 + t0 * (top0 - keel0), keel0 + t1 * (top0 - keel0)
            y10, y11 = keel1 + t0 * (top1 - keel1), keel1 + t1 * (top1 - keel1)
            for sign, nx in ((1, 1), (-1, -1)):
                part.quad((sign * (w0 * wf(t0) + 0.015), y00, z0),
                          (sign * (w1 * wf(t0) + 0.015), y10, z1),
                          (sign * (w1 * wf(t1) + 0.055), y11, z1),
                          (sign * (w0 * wf(t1) + 0.055), y01, z0), (nx, 0, 0))
        parts.append(part)

    # 2. Bottom planking and bow/stern end caps.
    bottom = Part('boat_hull_dark')
    for z0, z1 in zip(zs, zs[1:]):
        w0, _, k0 = boat_at(z0)
        w1, _, k1 = boat_at(z1)
        x0, x1 = w0 * wf(0.0) + 0.015, w1 * wf(0.0) + 0.015
        bottom.quad((-x0, k0, z0), (-x1, k1, z1), (x1, k1, z1), (x0, k0, z0), (0, -1, 0))
    parts.append(bottom)
    for z, nz, mat in ((-6.30, -1, 'boat_plank_b'), (6.30, 1, 'boat_plank_a')):
        w, top, keel = boat_at(z)
        cap = Part(mat)
        cap.quad((-w * wf(0.0), keel, z), (w * wf(0.0), keel, z),
                 (w * wf(1.0), top, z), (-w * wf(1.0), top, z), (0, 0, nz))
        parts.append(cap)

    # 3. Gunwale cap rail along both sides.
    for z0, z1 in zip(zs, zs[1:]):
        w0, top0, _ = boat_at(z0)
        w1, top1, _ = boat_at(z1)
        for sign in (1, -1):
            b0, b1 = w0 * wf(1.0) + 0.055, w1 * wf(1.0) + 0.055
            xa0, xb0 = sign * (b0 - 0.10), sign * (b0 + 0.08)
            xa1, xb1 = sign * (b1 - 0.10), sign * (b1 + 0.08)
            y0, y1 = top0 + 0.09, top1 + 0.09
            cap = Part('boat_trim')
            cap.quad((xa0, y0, z0), (xa1, y1, z1), (xb1, y1, z1), (xb0, y0, z0), (0, 1, 0))
            cap.quad((xa0, top0, z0), (xa1, top1, z1), (xa1, y1, z1), (xa0, y0, z0), (-sign, 0, 0))
            cap.quad((xb0, top0, z0), (xb0, y0, z0), (xb1, y1, z1), (xb1, top1, z1), (sign, 0, 0))
            cap.quad((xa0, top0, z0), (xb0, top0, z0), (xb1, top1, z1), (xa1, top1, z1), (0, -1, 0))
            parts.append(cap)

    # 4. Open deck planking and inner bulwark faces up to the gunwale.
    deck_part = Part('boat_deck_wood')
    inner = Part('boat_hull_dark')
    for z0, z1 in zip(zs, zs[1:]):
        w0, top0, _ = boat_at(z0)
        w1, top1, _ = boat_at(z1)
        d0, d1 = deck(z0), deck(z1)
        half0, half1 = w0 * 0.86, w1 * 0.86
        deck_part.quad((-half0, d0, z0), (-half1, d1, z1), (half1, d1, z1), (half0, d0, z0), (0, 1, 0))
        for sign in (1, -1):
            inner.quad((sign * half0, d0, z0), (sign * half1, d1, z1),
                       (sign * (w1 * wf(1.0) + 0.02), top1, z1),
                       (sign * (w0 * wf(1.0) + 0.02), top0, z0), (-sign, 0, 0))
    parts.extend((deck_part, inner))

    # 5. Stanchions and a top rail along both gunwales (open deck, no roof).
    stanchion_z = [-5.95, -5.45, -4.35, -3.25, -2.15, -1.05, 0.05, 1.15, 2.25,
                   3.35, 4.35, 5.25, 5.85, 6.10]
    for sign in (1, -1):
        for z in stanchion_z:
            w, top, _ = boat_at(z)
            box(parts, (sign * (w * wf(1.0) + 0.02), top + 0.30, z), (0.09, 0.60, 0.09), 'boat_rail')
        for z0, z1 in zip(stanchion_z, stanchion_z[1:]):
            w0, top0, _ = boat_at(z0)
            w1, top1, _ = boat_at(z1)
            boat_beam(parts, sign * ((w0 + w1) / 2 * wf(1.0) + 0.02),
                      z0, z1, top0 + 0.56, top1 + 0.56, 0.06, 0.07, 'boat_rail')

    # 6. Fixed supports: three cross beams carried by paired concrete piers.
    for zc in (-4.30, 0.20, 4.00):
        _, _, keel_c = boat_at(zc)
        top_y, bottom_y = keel_c + 0.10, -0.58
        for sx in (-0.78, 0.78):
            box(parts, (sx, (top_y + bottom_y) / 2, zc),
                (0.42, top_y - bottom_y, 0.50), 'boat_support')
        box(parts, (0.0, keel_c + 0.02, zc), (2.15, 0.16, 0.26), 'boat_trim')

    # 7. Low deck fittings (bollards, small locker) - deliberately no cabin.
    for bx, bz in ((0.72, 1.55), (-0.72, 1.55), (0.0, -2.55)):
        box(parts, (bx, deck(bz) + 0.18, bz), (0.26, 0.36, 0.26), 'boat_trim')
    box(parts, (-0.85, deck(-1.55) + 0.16, -1.55), (0.62, 0.22, 0.9), 'boat_plank_b')

    # 8. Main mast and fore mast: slim pale poles with short yards.
    for mz, mtop, radius, yard in ((0.75, 8.35, 0.075, 1.15), (4.15, 7.05, 0.055, 0.75)):
        base_y = deck(mz)
        cylinder_single(parts, (0.0, (base_y + mtop) / 2, mz), radius, mtop - base_y, 'boat_mast', 8)
        cylinder_single(parts, (0.0, base_y + 0.16, mz), 0.16, 0.32, 'boat_trim', 8)
        box(parts, (0.0, mtop - 0.35, mz), (yard, 0.05, 0.05), 'boat_mast')
        box(parts, (0.0, mtop - 0.75, mz), (yard * 0.62, 0.045, 0.045), 'boat_mast')

    # 9. Small dark carved discs on the bow flanks.
    for sign in (1, -1):
        w, top, keel = boat_at(5.30)
        y = keel + 0.72 * (top - keel)
        x = sign * (w * wf(0.72) + 0.075)
        ellipsoid(parts, (x, y, 5.30), (0.05, 0.30, 0.30), 'boat_trim', 10, 5)

    angle = math.radians(BOAT_YAW_DEG)
    c, s = math.cos(angle), math.sin(angle)
    for part in parts:
        part.vertices = [boat_point(*v) for v in part.vertices]
        part.normals = [(nx * c - nz * s, ny, nx * s + nz * c) for nx, ny, nz in part.normals]
    return combine(parts)


def kapok_parts(cx, cz, phase):
    """异木棉: brown trunk, forked branches and pink blossom clusters."""
    parts: list[Part] = []
    cylinder_single(parts, (cx, 2.1, cz), 0.42, 4.6, 'tree_trunk', 8)
    # two low forks
    for sign in (-1, 1):
        cylinder_single(parts, (cx + sign * 0.75, 3.9, cz + 0.2), 0.16, 1.9, 'tree_trunk', 6)
    blobs = ((-2.1, 5.5, -0.4, 2.6, 1.9, 2.4, 'tree_blossom'),
             (2.0, 5.7, 0.5, 2.7, 2.0, 2.5, 'tree_blossom_light'),
             (-0.5, 6.5, 1.6, 2.9, 2.1, 2.6, 'tree_blossom'),
             (0.9, 6.2, -1.9, 2.6, 1.9, 2.3, 'tree_blossom_light'),
             (-1.4, 4.6, 2.0, 2.2, 1.6, 2.0, 'tree_blossom_light'),
             (1.7, 4.8, -1.6, 2.1, 1.6, 1.9, 'tree_blossom'))
    for dx, dy, dz, rx, ry, rz, mat in blobs:
        ellipsoid(parts, (cx + dx + phase * 0.15, dy, cz + dz), (rx, ry, rz), mat, 10, 6)
    return parts


def lamp_parts():
    """Single cream globe on a grey post on the bank at the 书香园 bridge south head."""
    parts: list[Part] = []
    cx, cz = LAMP_CENTER
    base_height = LAMP_BASE_TOP_Y - LAMP_BASE_BOTTOM_Y
    base_center = (LAMP_BASE_TOP_Y + LAMP_BASE_BOTTOM_Y) / 2
    cylinder_single(parts, (cx, base_center, cz), 0.32, base_height, 'lamp_post', 8)
    cylinder_single(parts, (cx, 2.3, cz), 0.11, 4.4, 'lamp_post', 8)
    ellipsoid(parts, (cx, 4.65, cz), (0.46, 0.46, 0.46), 'lamp_globe', 12, 8)
    cylinder_single(parts, (cx, 5.05, cz), 0.22, 0.22, 'lamp_cap', 8)
    return parts


def build_objects():
    return (
        ('回忆录 · 逸仙湖纪中号木船',
         '用户红圈.png 标注「小船实际位置」：庆龄广场侧逸仙湖窄湾；'
         '按 2.40 倍整体放大，一半上岸、一半在水，填满截图湖面缺口并在图上清楚可见；'
         '用户实拍-逸仙湖木船.jpg 露天灰褐风化木船（高翘船首与船尾、水平板条、开敞甲板、栏柱、固定支座）；'
         'image235.jpeg 手绘导览图标注「纪中船」辅助定位；条目 435「逸仙湖，纪中船」；'
         '落点：庆龄广场侧逸仙湖窄湾（水面标高 0.2，船中心 (-213.0, -102.0)，yaw 48.0°，一半上岸一半在水）',
         boat_parts()),
        ('回忆录 · 浣霞亭异木棉 1', 'image233.jpeg 浣霞亭后两棵粉花异木棉；条目 435「浣霞亭旁的两棵异木棉」', kapok_parts(-256.0, -186.0, 0)),
        ('回忆录 · 浣霞亭异木棉 2', 'image233.jpeg 浣霞亭后两棵粉花异木棉；条目 435「浣霞亭旁的两棵异木棉」', kapok_parts(-258.0, -176.0, 1)),
        ('回忆录 · 书香园拱桥球灯', 'image292.jpeg / image90.jpeg 白石拱桥南桥头西侧岸边球形路灯；条目 384「纪中最美的地方」', lamp_parts()),
    )


# --------------------------------------------------------------------------- #
# Document surgery
# --------------------------------------------------------------------------- #

def add_objects(document, payload: bytearray):
    if document.get('skins') or document.get('animations'):
        raise ValueError('Expected a flat, static exported scene')
    existing = {node.get('name') for node in document['nodes']}
    if all(name in existing for name in NEW_NODES):
        return []  # idempotent: assets already patched

    material_ids = {}
    for key, (name, color) in MATERIALS.items():
        material_ids[key] = len(document['materials'])
        document['materials'].append({
            'name': name, 'doubleSided': True,
            'pbrMetallicRoughness': {'baseColorFactor': list(color),
                                     'metallicFactor': 0, 'roughnessFactor': 0.86},
        })

    roots = document['scenes'][document['scene']]['nodes']
    added = []
    for name, evidence, parts in build_objects():
        primitives = []
        for part in parts:
            if not part.vertices or len(part.indices) % 3:
                raise ValueError(f'Empty / invalid geometry in {name}')
            pos = b''.join(pack('<3f', *v) for v in part.vertices)
            nor = b''.join(pack('<3f', *v) for v in part.normals)
            idx = b''.join(pack('<H', i) for i in part.indices)
            pos_view = append_view(document, payload, pos, 34962)
            nor_view = append_view(document, payload, nor, 34962)
            idx_view = append_view(document, payload, idx, 34963)
            mins = [min(v[k] for v in part.vertices) for k in range(3)]
            maxs = [max(v[k] for v in part.vertices) for k in range(3)]
            pos_acc = append_accessor(document, pos_view, 5126, len(part.vertices), 'VEC3', (mins, maxs))
            nor_acc = append_accessor(document, nor_view, 5126, len(part.normals), 'VEC3')
            idx_acc = append_accessor(document, idx_view, 5123, len(part.indices), 'SCALAR')
            primitives.append({'attributes': {'POSITION': pos_acc, 'NORMAL': nor_acc},
                               'indices': idx_acc, 'material': material_ids[part.material],
                               'mode': 4})
        mesh_index = len(document['meshes'])
        document['meshes'].append({'name': name, 'primitives': primitives})
        node_index = len(document['nodes'])
        document['nodes'].append({'name': name, 'mesh': mesh_index,
                                  'extras': {'source_object': name,
                                             'evidence': evidence,
                                             'layout_source': '《中山纪念中学回忆录》照片与手绘导览图，按现版模型坐标落位'}})
        roots.append(node_index)
        added.append((name, len(primitives), len(document['meshes'][mesh_index]['primitives'])))

    document['buffers'][0]['byteLength'] = len(payload)
    return added


def landmark(id_, name, position, camera, target, walk, description, zone_asset, match=None):
    x, y, z = position
    cx, cy, cz = camera
    tx, ty, tz = target
    wx, wy, wz = walk
    return {
        'id': id_, 'name': name, 'category': 'other',
        'zone': 'zone_02_campus_modern', 'zone_asset': zone_asset,
        'position': list(position), 'blender_position': [x, -z, y],
        'camera_pos': list(camera), 'blender_camera_pos': [cx, -cz, cy],
        'camera_target': list(target), 'blender_camera_target': [tx, -tz, ty],
        'walk_pos': list(walk), 'blender_walk_pos': [wx, -wz, wy],
        'description': description,
        'survey': {'match': match or '《中山纪念中学回忆录》照片、手绘导览图与相邻题注', 'map_version': 31},
    }


NEW_LANDMARKS = (
    landmark('jizhong_boat', '纪中号木船',
             (BOAT_CENTER[0], 0.2, BOAT_CENTER[1]), BOAT_CAMERA, BOAT_CAMERA_TARGET,
             BOAT_WALK,
             '用户红圈标注的庆龄广场侧逸仙湖窄湾内贴岸固定的木船，按 2.40 倍整体放大后一半上岸、一半在水，'
             '填满截图中湖面缺口并在图上清楚可见。用户实拍显示其为露天灰褐色风化木船：'
             '船首与船尾上翘，水平板条船壳、开敞甲板、舷边栏柱，船底由固定支座托住；手绘导览图标注'
             '「纪中船」，条目 435 将「逸仙湖，纪中船」并列为校园风景。',
             'assets/zones/academies_v50.glb',
             match='用户红圈.png（庆龄广场侧逸仙湖窄湾），辅以用户实拍-逸仙湖木船.jpg、《中山纪念中学回忆录》手绘导览图与条目 435 定位'),
    landmark('huanxia_kapok', '浣霞亭旁两棵异木棉',
             (-257.0, 0.6, -181.0), (-240.0, 7.0, -165.0), (-257.0, 4.5, -181.0),
             (-248.0, 0.4, -170.0),
             '逸仙湖西岸、浣霞亭后方坡地上的两棵粉花异木棉。image233.jpeg 中红柱绿瓦水亭后'
             '可见两株开粉花的树；回忆录条目 435 记「浣霞亭旁的两棵异木棉，紫花风铃木」。',
             'assets/zones/academies_v50.glb'),
    landmark('shuxiang_bridge_lamp', '书香园拱桥球灯',
             (LAMP_CENTER[0], LAMP_GROUND_Y, LAMP_CENTER[1]), LAMP_CAMERA, LAMP_CAMERA_TARGET,
             LAMP_WALK,
             '书香园白石拱桥南桥头西侧岸边（相邻园路旁）的乳白球罩路灯。image292.jpeg 与 image90.jpeg '
             '均拍到桥头一侧的球形灯柱，紧邻条目 384「纪中最美的地方」的两张风景照。',
             'assets/zones/academies_v50.glb'),
)


def add_landmarks(assets: Path):
    path = assets / 'landmarks.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    index_by_id = {item['id']: i for i, item in enumerate(data['landmarks'])}
    changed = []
    for item in NEW_LANDMARKS:
        if item['id'] in index_by_id:
            index = index_by_id[item['id']]
            if data['landmarks'][index] == item:
                continue
            # Only the three memoir landmarks owned by this script may be refreshed.
            data['landmarks'][index] = item
        else:
            data['landmarks'].append(item)
        changed.append(item['id'])
    if changed:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return changed


def read_accessor_data(document, payload, index, components):
    acc = document['accessors'][index]
    view = document['bufferViews'][acc['bufferView']]
    fmt = '<' + {5126: 'f', 5123: 'H', 5125: 'I'}[acc['componentType']] * components
    stride = view.get('byteStride') or calcsize(fmt)
    offset = view.get('byteOffset', 0) + acc.get('byteOffset', 0)
    return [unpack_from(fmt, payload, offset + i * stride) for i in range(acc['count'])]


def verify(assets: Path):
    document, payload = read_glb(assets / TARGET)
    roots = set(document['scenes'][document['scene']]['nodes'])
    names = {n.get('name'): i for i, n in enumerate(document['nodes'])}
    problems = []
    winding_checked = 0
    winding_bad = 0
    for name in NEW_NODES:
        if name not in names:
            problems.append(f'缺少节点 {name}')
            continue
        if names[name] not in roots:
            problems.append(f'{name} 不在场景根节点中')
        mesh = document['meshes'][document['nodes'][names[name]]['mesh']]
        if not mesh['primitives']:
            problems.append(f'{name} 无网格')
        for primitive in mesh['primitives']:
            if 'KHR_draco_mesh_compression' in primitive.get('extensions', {}):
                problems.append(f'{name} 意外使用 Draco')
            if primitive['attributes']['POSITION'] >= len(document['accessors']):
                problems.append(f'{name} accessor 越界')
            material_name = document['materials'][primitive['material']]['name']
            if material_name in CYLINDER_ONLY_MATERIALS:
                pos = read_accessor_data(document, payload, primitive['attributes']['POSITION'], 3)
                nor = read_accessor_data(document, payload, primitive['attributes']['NORMAL'], 3)
                idx = [i[0] for i in read_accessor_data(document, payload, primitive['indices'], 1)]
                for t in range(0, len(idx), 3):
                    ia, ib, ic = idx[t], idx[t + 1], idx[t + 2]
                    a, b, c = pos[ia], pos[ib], pos[ic]
                    e1 = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
                    e2 = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
                    cross = (e1[1] * e2[2] - e1[2] * e2[1],
                             e1[2] * e2[0] - e1[0] * e2[2],
                             e1[0] * e2[1] - e1[1] * e2[0])
                    length = math.sqrt(sum(v * v for v in cross))
                    if length < 1e-12:
                        continue
                    facing = sum(cross[k] * (nor[ia][k] + nor[ib][k] + nor[ic][k])
                                 for k in range(3)) / length
                    winding_checked += 1
                    if facing <= 0:
                        winding_bad += 1
    if winding_bad:
        problems.append(f'cylinder_single 绕序与法线不一致: {winding_bad}/{winding_checked} 个三角形')
    if document['buffers'][0]['byteLength'] != len(payload):
        problems.append('buffer.byteLength 与 BIN 数据不一致')
    # Bounds of the new objects (Three.js X/Y/Z)
    bounds = {}
    for name in NEW_NODES:
        if name not in names:
            continue
        mesh = document['meshes'][document['nodes'][names[name]]['mesh']]
        lo = [float('inf')] * 3
        hi = [float('-inf')] * 3
        for primitive in mesh['primitives']:
            acc = document['accessors'][primitive['attributes']['POSITION']]
            for k in range(3):
                lo[k] = min(lo[k], acc['min'][k])
                hi[k] = max(hi[k], acc['max'][k])
        bounds[name] = {'min': [round(v, 2) for v in lo], 'max': [round(v, 2) for v in hi]}

    landmarks = json.loads((assets / 'landmarks.json').read_text(encoding='utf-8'))
    by_id = {item['id']: item for item in landmarks['landmarks']}
    for key, expected in LANDMARK_ANCHORS.items():
        actual = by_id.get(key, {}).get('position')
        if actual != expected:
            problems.append(f'现版定位被改动: {key} {actual} != {expected}')
    terrace = landmarks['local_revision'].get('yunding_terraces', {})
    for key in ('grade_m', 'canteen_grade_m', 'columns', 'rows', 'court_centres_blender_xy'):
        if terrace.get(key) != EXPECTED_TERRACE[key]:
            problems.append(f'云顶路六场配置被改动: {key}')
    for key in ('jizhong_boat', 'huanxia_kapok', 'shuxiang_bridge_lamp'):
        if key not in by_id:
            problems.append(f'缺少地标 {key}')
    boat = by_id.get('jizhong_boat', {})
    if boat.get('name') != '纪中号木船':
        problems.append(f'船地标名称应为「纪中号木船」: {boat.get("name")}')
    if boat.get('position') != [BOAT_CENTER[0], BOAT_WATER_Y, BOAT_CENTER[1]]:
        problems.append(f'船地标落点应为庆龄广场侧逸仙湖窄湾: {boat.get("position")}')
    if boat.get('camera_pos') != list(BOAT_CAMERA) or boat.get('camera_target') != list(BOAT_CAMERA_TARGET):
        problems.append('木船地标镜头未同步到放大后的湖湾船位')
    if boat.get('walk_pos') != list(BOAT_WALK):
        problems.append('木船地标「走到这里」未落到庆龄广场侧步行点')
    description = boat.get('description', '')
    for phrase in ('用户红圈', '庆龄广场侧逸仙湖窄湾', '一半上岸', '一半在水', '2.40'):
        if phrase not in description:
            problems.append(f'木船地标描述缺少「{phrase}」')
    boat_bounds = bounds.get('回忆录 · 逸仙湖纪中号木船')
    if boat_bounds:
        if not (boat_bounds['min'][0] <= BOAT_CENTER[0] <= boat_bounds['max'][0]
                and boat_bounds['min'][2] <= BOAT_CENTER[1] <= boat_bounds['max'][2]):
            problems.append(f'木船网格包围盒未落在新船位附近: {boat_bounds}')
    else:
        problems.append('缺少木船网格包围盒')
    lamp = by_id.get('shuxiang_bridge_lamp', {})
    lamp_position = [LAMP_CENTER[0], LAMP_GROUND_Y, LAMP_CENTER[1]]
    if lamp.get('name') != '书香园拱桥球灯':
        problems.append(f'球灯地标名称被改动: {lamp.get("name")}')
    if lamp.get('position') != lamp_position:
        problems.append(f'球灯地标落点应为南桥头西侧: {lamp.get("position")}')
    if lamp.get('camera_pos') != list(LAMP_CAMERA) or lamp.get('camera_target') != list(LAMP_CAMERA_TARGET):
        problems.append('球灯地标镜头未同步到南桥头')
    if lamp.get('walk_pos') != list(LAMP_WALK):
        problems.append('球灯地标「走到这里」未落到南桥头相邻步道')
    report = {
        'asset': str(TARGET), 'sha256': sha256((assets / TARGET).read_bytes()).hexdigest(),
        'node_count': len(document['nodes']), 'mesh_count': len(document['meshes']),
        'landmark_count': len(landmarks['landmarks']),
        'boat_landmark': {'id': boat.get('id'), 'name': boat.get('name'),
                          'position': boat.get('position'),
                          'camera_pos': boat.get('camera_pos'),
                          'camera_target': boat.get('camera_target'),
                          'walk_pos': boat.get('walk_pos')},
        'lamp_landmark': {'id': lamp.get('id'), 'name': lamp.get('name'),
                          'position': lamp.get('position'),
                          'camera_pos': lamp.get('camera_pos'),
                          'camera_target': lamp.get('camera_target'),
                          'walk_pos': lamp.get('walk_pos')},
        'cylinder_winding_checked': winding_checked,
        'cylinder_winding_bad': winding_bad,
        'new_nodes': [n for n in NEW_NODES if n in names],
        'bounds_three_xyz': bounds,
        'anchors_preserved': not any('现版定位被改动' in p or '云顶路六场配置' in p for p in problems),
        'problems': problems,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if problems else 0


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--assets', type=Path, default=DEFAULT_ASSETS,
                        help='发布资产目录（必须在本副本内）')
    parser.add_argument('--verify', action='store_true', help='只校验，不写入')
    args = parser.parse_args(argv)
    assets = args.assets.resolve()
    try:
        assets.relative_to(PROJECT_ROOT)
    except ValueError:
        print('资产目录必须位于本副本内', file=sys.stderr)
        return 1
    if args.verify:
        return verify(assets)
    target = assets / TARGET
    document, payload = read_glb(target)
    original_head = json.dumps({k: v for k, v in document.items()
                                if k not in ('materials', 'meshes', 'nodes', 'accessors',
                                             'bufferViews', 'buffers', 'scenes')},
                               ensure_ascii=False, sort_keys=True)
    work = bytearray(payload)
    added = add_objects(document, work)
    if added:
        result = write_glb(document, bytes(work))
        check_doc, check_payload = read_glb_from_bytes(result)
        if json.dumps({k: v for k, v in check_doc.items()
                       if k not in ('materials', 'meshes', 'nodes', 'accessors',
                                    'bufferViews', 'buffers', 'scenes')},
                      ensure_ascii=False, sort_keys=True) != original_head:
            raise ValueError('Unexpected change outside appended tables')
        if check_payload[:len(payload)] != payload:
            raise ValueError('Original BIN payload was modified')
        target.write_bytes(result)
    else:
        result = target.read_bytes()
    landmark_ids = add_landmarks(assets)
    print(json.dumps({'asset': str(TARGET), 'bytes': len(result),
                      'sha256': sha256(result).hexdigest(),
                      'added_meshes': added, 'added_landmarks': landmark_ids},
                     ensure_ascii=False, indent=2))
    return verify(assets)


def read_glb_from_bytes(raw: bytes):
    magic, version, size, json_size, chunk = unpack_from('<4sIII4s', raw)
    if (magic, version, size, chunk) != (b'glTF', 2, len(raw), b'JSON'):
        raise ValueError('Invalid generated glTF 2.0 header')
    offset = 20 + json_size
    bin_size, bin_chunk = unpack_from('<I4s', raw, offset)
    if bin_chunk != b'BIN\0' or bin_size != len(raw) - offset - 8:
        raise ValueError('Invalid generated BIN chunk')
    return json.loads(raw[20:offset].decode('utf-8')), raw[offset + 8:][:bin_size]


if __name__ == '__main__':
    raise SystemExit(main())
