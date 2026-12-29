"""Twin-flight switchback stair for the senior science building.

The module uses the v50-garden Mesh/Frame API directly.  Local box coordinates
are (x0, x1, y0, y1); the corridor/door side is y1 when door_on_north is True
and y0 otherwise.  Each storey has a near-corridor floor slab, two parallel
runs separated by a clear slot, and a half-landing at the far side.
"""


def build_stair(geometry, visible, collision, frame, box, base, storey, floors, *,
                door_on_north):
    """Build visible stepped flights and continuous collision ramps.

    Returns routes[floor_group][run][point] as Blender world-space Vectors for
    the centreline of each run (start, midpoint, end).
    """
    x0, x1, y0, y1 = box
    if isinstance(floors, int):
        levels = [base + i * storey for i in range(floors)]
    else:
        levels = list(floors)
    if len(levels) < 2:
        return []

    sign = 1 if door_on_north else -1
    near_y = y1 if door_on_north else y0

    def local_y(t):
        return near_y - sign * t

    def p2(x, t):
        return frame.point(x, local_y(t), 0).to_2d()

    def p3(x, t, z):
        return frame.point(x, local_y(t), z)

    def prism_rect(mesh, xa, xb, ta, tb, lower, upper, material):
        points = [p2(xa, ta), p2(xb, ta), p2(xb, tb), p2(xa, tb)]
        if isinstance(lower, (int, float)):
            lower = [lower] * 4
        if isinstance(upper, (int, float)):
            upper = [upper] * 4
        mesh.prism(points, lower, upper, material)

    xm = (x0 + x1) / 2
    lane_w = 1.34
    gap = 0.24
    rail_t = 0.05
    rail_h = 1.0
    slab_t = 0.22

    xl0 = xm - gap / 2 - lane_w
    xl1 = xm - gap / 2
    xr0 = xm + gap / 2
    xr1 = xm + gap / 2 + lane_w

    near_depth = 1.45
    tread = 0.28
    risers = 10
    t_start = near_depth
    t_end = t_start + tread * risers
    land_depth = 1.55
    t_land_end = t_end + land_depth

    # One level floor slab from the door to both run ends at every storey.
    for z in levels:
        for mesh in (visible, collision):
            prism_rect(mesh, x0, x1, 0.0, t_start + .045,
                       z - slab_t, z, 'stone')

    routes = []
    for index in range(len(levels) - 1):
        z0 = levels[index]
        z1 = levels[index + 1]
        zm = z0 + (z1 - z0) / 2
        rise = (z1 - z0) / (2 * risers)

        # Visible stepped run 1 (left lane, away from the corridor).
        for j in range(risers):
            ta = t_start + j * tread
            tb = ta + tread
            top = z0 + (j + 1) * rise
            prism_rect(visible, xl0, xl1, ta, tb, top - slab_t, top, 'stone')

        # Continuous sloped collision ramp for run 1.
        prism_rect(collision, xl0, xl1, t_start, t_end,
                   [z0 - slab_t, z0 - slab_t, zm - slab_t, zm - slab_t],
                   [z0, z0, zm, zm], 'stone')

        # Visible stepped run 2 (right lane, returning toward the corridor).
        for j in range(risers):
            tb = t_end - j * tread
            ta = tb - tread
            top = zm + (j + 1) * rise
            prism_rect(visible, xr0, xr1, ta, tb, top - slab_t, top, 'stone')

        # Continuous sloped collision ramp for run 2.
        prism_rect(collision, xr0, xr1, t_start, t_end,
                   [z1 - slab_t, z1 - slab_t, zm - slab_t, zm - slab_t],
                   [z1, z1, zm, zm], 'stone')

        # Far half-landing connecting the two parallel runs.
        for mesh in (visible, collision):
            prism_rect(mesh, xl0, xr1, t_end - .045, t_land_end,
                       zm - slab_t, zm, 'stone')

        # Guardrails on both sides of each run, following the slope.
        for xedge in (xl0, xl1):
            for mesh in (visible, collision):
                prism_rect(mesh, xedge - rail_t / 2, xedge + rail_t / 2,
                           t_start, t_end,
                           [z0, z0, zm, zm],
                           [z0 + rail_h, z0 + rail_h, zm + rail_h, zm + rail_h],
                           'metal')
        for xedge in (xr0, xr1):
            for mesh in (visible, collision):
                prism_rect(mesh, xedge - rail_t / 2, xedge + rail_t / 2,
                           t_start, t_end,
                           [z1, z1, zm, zm],
                           [z1 + rail_h, z1 + rail_h, zm + rail_h, zm + rail_h],
                           'metal')

        # Landing side rails and far edge rail.
        for xedge in (xl0, xr1):
            for mesh in (visible, collision):
                prism_rect(mesh, xedge - rail_t / 2, xedge + rail_t / 2,
                           t_end, t_land_end,
                           zm, zm + rail_h, 'metal')
        for mesh in (visible, collision):
            prism_rect(mesh, xl0, xr1,
                       t_land_end - rail_t / 2, t_land_end + rail_t / 2,
                       zm, zm + rail_h, 'metal')

        xc_left = (xl0 + xl1) / 2
        xc_right = (xr0 + xr1) / 2
        mid_t = (t_start + t_end) / 2
        routes.append([
            [p3(xc_left, t_start, z0),
             p3(xc_left, mid_t, (z0 + zm) / 2),
             p3(xc_left, t_end, zm)],
            [p3(xc_right, t_end, zm),
             p3(xc_right, mid_t, (zm + z1) / 2),
             p3(xc_right, t_start, z1)],
        ])

    # Close the central slot at the corridor-side slab edge on every floor.
    for z in levels:
        for mesh in (visible, collision):
            prism_rect(mesh, xl1, xr0,
                       t_start - rail_t / 2, t_start + rail_t / 2,
                       z, z + rail_h, 'metal')

    # Ground floor: block the unused right-lane stairwell edge.
    z_bottom = levels[0]
    for mesh in (visible, collision):
        prism_rect(mesh, xr0, xr1,
                   t_start - rail_t / 2, t_start + rail_t / 2,
                   z_bottom, z_bottom + rail_h, 'metal')

    # Top floor: block the open left-lane edge over the stairwell.
    z_top = levels[-1]
    for mesh in (visible, collision):
        prism_rect(mesh, xl0, xl1,
                   t_start - rail_t / 2, t_start + rail_t / 2,
                   z_top, z_top + rail_h, 'metal')

    return routes
