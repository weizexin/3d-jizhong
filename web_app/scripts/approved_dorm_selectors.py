"""Local merge-in name selectors chosen by the user.

These constants and classify() only map a name to its local merge group.
The parent agent will use the existing full asset merge path for translation
and validation.
"""

GROUP_A_PREFIX = "60 男生宿舍三区A座 ·"
GROUP_B_PREFIXES = (
    "59 男生宿舍三区B座 ·",
    "O6 · 男生宿舍三区B座",
)
STAFF_NORTH_PREFIX = "49 职工宿舍 ·"
STAFF_MID_PREFIX = "职工宿舍片区相邻楼（中段） ·"
STAFF_SOUTH_PREFIX = "职工宿舍片区相邻楼（南段） ·"


def classify(name):
    """Map a name to its local merge group, or None if unmatched."""
    if name.startswith(GROUP_A_PREFIX):
        return "a"
    if any(name.startswith(prefix) for prefix in GROUP_B_PREFIXES):
        return "b"
    if name.startswith(STAFF_NORTH_PREFIX):
        return "staff_north"
    if name.startswith(STAFF_MID_PREFIX):
        return "staff_mid"
    if name.startswith(STAFF_SOUTH_PREFIX):
        return "staff_south"
    return None
