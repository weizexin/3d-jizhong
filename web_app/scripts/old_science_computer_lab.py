"""Old science building computer lab furniture.

Reuses the classic classroom shell, front lectern and seating layout, then
adds a monitor, keyboard and tower case at both seats of every double desk.
Coordinates follow classroom_furniture: X across the room, Y from the
teaching wall towards the rear wall, Z above the finished floor.
"""

try:
    from .classroom_furniture import build_classroom, desk_positions
except ImportError:
    from classroom_furniture import build_classroom, desk_positions


DESK_TOP = 0.768
STATION_OFFSET = 0.115
TOWER_OFFSET = 0.235


def computer_station(mesh, station_x, tower_x, desk_y):
    """Place one monitor, keyboard and tower case on the desk top."""
    # Monitor: dark bezel with a lit screen facing the seated student (+Y).
    monitor_y = desk_y - 0.125
    mesh.box((station_x, monitor_y, 0.866), (0.176, 0.028, 0.132), 'black')
    mesh.box((station_x, monitor_y + 0.015, 0.866), (0.158, 0.005, 0.112), 'screen')
    mesh.box((station_x, monitor_y - 0.008, 0.792), (0.032, 0.022, 0.048), 'dark_tube')
    mesh.box((station_x, monitor_y, 0.773), (0.102, 0.082, 0.010), 'tube')
    # Keyboard: light-grey chassis with a darker key field.
    mesh.box((station_x, desk_y + 0.065, 0.775), (0.172, 0.068, 0.014), 'silver')
    mesh.box((station_x, desk_y + 0.065, 0.7835), (0.154, 0.050, 0.004), 'dark_tube')
    # Tower case: medium-grey body with dark front panel, bays and power light.
    tower_z = DESK_TOP + 0.115
    mesh.box((tower_x, desk_y - 0.105, tower_z), (0.052, 0.185, 0.230), 'tube')
    front_y = desk_y - 0.0125
    mesh.box((tower_x, front_y + 0.003, tower_z), (0.046, 0.006, 0.214), 'dark_tube')
    for bay_z in (tower_z + 0.062, tower_z + 0.030):
        mesh.box((tower_x, front_y + 0.007, bay_z), (0.034, 0.004, 0.012), 'silver')
    mesh.box((tower_x, front_y + 0.007, tower_z - 0.055),
             (0.010, 0.004, 0.010), 'screen_ink')


def build_lab(width, depth, height):
    """Return (mesh, blocker boxes) for the old science computer lab."""
    mesh, blockers = build_classroom(
        width, depth, height, variant='classic', details=False, computer_lab=True)
    for desk_x, desk_y, _desk_width, _desk_depth in desk_positions(width, depth, ()):
        for side in (-1, 1):
            computer_station(
                mesh,
                desk_x + side * STATION_OFFSET,
                desk_x + side * TOWER_OFFSET,
                desk_y,
            )
    return mesh, blockers
