"""Align castle and Peasants right-click help and the Barracks slot edges at 1080p."""

import struct

from . import battle_hd_complete_startup_slots as startup


def coordinate_edits():
    dx, dy = startup.ORIGIN
    edits = []
    # The castle overview (422502) and Peasants (42B386) pass these two
    # tables to 44E350. It compares the physical pointer against inclusive
    # signed words. Preserve all three language pointers and the sentinel.
    # The Barracks and Recruit help tables are already in screen space.
    for panel, base, rectangles in (
        ("castle", 0x513D08, (
            (5, 6, 30, 29), (37, 6, 279, 24),
            (32, 28, 92, 64), (93, 27, 154, 63), (155, 26, 216, 62), (217, 25, 279, 61),
        )),
        ("Peasants", 0x514A88, (
            (199, 9, 438, 69), (531, 1, 619, 76), (261, 82, 378, 110),
            (136, 169, 268, 235), (350, 175, 511, 228), (171, 267, 486, 376),
            (516, 242, 608, 310), (516, 327, 607, 396),
        )),
    ):
        for index, (left, top, right, bottom) in enumerate(rectangles):
            old = struct.pack("<4h", left, top, right, bottom)
            new = struct.pack("<4h", left + dx, top + dy, right + dx, bottom + dy)
            edits.append((base + 20 * index, old, new,
                          f"Place {panel} right-click help target {index + 1} over its visible label."))

    # The inherited Barracks copier at 5C8000 publishes exactly 33 x 65
    # pixels per slot. The input and cursor tests both use inclusive edges.
    edits.append((0x433868, bytes.fromhex("83fe21"), bytes.fromhex("83fe20"),
                  "Stop Barracks grid input on the last copied column."))
    edits.append((0x432BAF, startup._literal("05", 63), startup._literal("05", 64),
                  "Protect the cursor through the last copied Barracks row."))
    return tuple(edits)
