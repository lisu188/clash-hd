"""Center right-button unit and wall details for the 1080p tactical grid only."""

import struct

CODE, END = 0x62FB00, 0x62FC00
UNIT, WALL = 0x41A690, 0x431940
UNIT_CALLS = (0x42CC12, 0x42CDBB)
WALL_CALL = 0x42CD1F


def _branch(site, target, opcode=0xE8):
    return struct.pack("<Bi", opcode, target - site - 5)


def _place(entry, target, width, height):
    # Only the screen position (EAX, EDX) changes. Tail-call the original
    # handler so EBX/ECX still identify the unit or grid cell, and the handler
    # retains its return PC, right-button release loop and stack cleanup.
    origin = struct.pack("<BIBI", 0xB8, (1920 - width) // 2, 0xBA, (1080 - height) // 2)
    return origin + _branch(entry + len(origin), target, 0xE9)


def coordinate_edits():
    # Unit details save a 201x116 primary rectangle. The wall panel uses
    # battle FRAME sprite 12 and restores the same area from the field.
    unit = _place(CODE, UNIT, 201, 116)
    wall_entry = CODE + len(unit)
    code = unit + _place(wall_entry, WALL, 188, 75)
    if CODE + len(code) > END:
        raise ValueError("battle detail adapters exceed tactical padding")
    return (
        *((site, _branch(site, UNIT), _branch(site, CODE), "Center tactical unit details and their saved background.")
          for site in UNIT_CALLS),
        (WALL_CALL, _branch(WALL_CALL, WALL), _branch(WALL_CALL, wall_entry),
         "Center tactical wall details and restore the displayed field rectangle on release."),
        (CODE, bytes(len(code)), code, "Keep right-button inspection local to the tactical grid."),
    )
