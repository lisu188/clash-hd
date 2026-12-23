"""Relative input, DPI resources and the castle-to-map handoff for 1920x1080.

The pointer and resource layout follow the Windows findings on PR #221.
The keyboard path also drops a previous held-key state on failed reads.
"""

import struct

from .complete_center_battle_info import _branch

BASE = 0x400000
KEY_RESULT = 0x47BFFC
RESTORE, REPAINT, CONTINUE = 0x40ADB2, 0x418700, 0x406980
MAP_CODE, KEY_CODE = 0x575960, 0x575970
CODE_HEADER, STATE_HEADER = 0x400288, 0x400378
RESOURCES, TABLES, STATE = 0x561000, 0x960, 0x64E000
MANIFEST = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n'
    '<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">\r\n'
    '  <application xmlns="urn:schemas-microsoft-com:asm.v3">\r\n'
    '    <windowsSettings>\r\n'
    '      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>\r\n'
    '    </windowsSettings>\r\n'
    '  </application>\r\n'
    '</assembly>\r\n'
).encode("ascii")


def _word(value):
    return struct.pack("<I", value)


def _node(identifier, offset):
    # One integer ID, no named entries. Preserve the existing resource timestamp.
    return struct.pack("<IIHHHHII", 0, 0x352B7FC6, 0, 0, 0, 1, identifier, offset)


def resource_edits():
    # Keep both icon payloads and their language entries at their original RVAs.
    # The third type record takes eight bytes of the old type 3 subdirectory.
    directory = (_node(1, 0x80000050)
                 + _node(1, 0x80000000 | (TABLES + 24 + 24))
                 + _node(0, TABLES + 72)
                 + struct.pack("<4I", STATE + 16 - BASE, len(MANIFEST), 0, 0))
    return (
        (RESOURCES + 14, b"\x02\x00", b"\x03\x00", "Include an application manifest beside both icon types."),
        (RESOURCES + 20, _word(0x80000020), _word(0x80000000 | TABLES), "Point at the relocated type 3 directory."),
        (RESOURCES + 32, directory[:8], _word(24) + _word(0x80000000 | (TABLES + 24)),
         "Use RT_MANIFEST, ID 1 and neutral language."),
        (RESOURCES + TABLES, bytes(len(directory)), directory, "Keep icon ID 1 and locate the embedded DPI manifest."),
        (STATE_HEADER, _word(8), _word(16 + len(MANIFEST)), "Include the manifest in the mapped section size."),
        (STATE + 16, bytes(len(MANIFEST)), MANIFEST, "Use per-monitor DPI coordinates on every start."),
    )


def keyboard_adapter():
    # The game reads 256 keys directly into the persistent device record.
    # A refused read can leave all of them untouched. Keep the HRESULT, its
    # sign and the original direction flag across the failed-read cleanup.
    clear = bytes.fromhex(
        "9c 50 51 57"          # save flags, EAX, ECX, EDI
        "8d7b34 31c0"          # EDI = keyboard array, EAX = released
        "b940000000 fc f3ab"   # clear exactly 64 dwords
        "5f 59 58 9d"
    )
    return b"\x85\xc0\x79" + bytes([len(clear)]) + clear + b"\xc3"


def map_adapter():
    # The first full render sees the castle's tooltip bounds. Once the map
    # tooltip owns the bottom strip, render the partial tile row as well.
    # Tail-call the displaced operation with its original return address.
    return (b"\xb8" + _word(1) + _branch(MAP_CODE + 5, REPAINT)
            + _branch(MAP_CODE + 10, CONTINUE, 0xE9))


def control_edits():
    key, redraw = keyboard_adapter(), map_adapter()
    if MAP_CODE + len(redraw) > KEY_CODE:
        raise ValueError("the map adapter overlaps keyboard handling")
    yield "map-return", (
        (CODE_HEADER, _word(MAP_CODE - 0x562000), _word(KEY_CODE + len(key) - 0x562000),
         "Map the two adapters in the existing executable section."),
        (RESTORE, _branch(RESTORE, CONTINUE), _branch(RESTORE, MAP_CODE),
         "Refresh the map once the footer is back at its map position."),
        (MAP_CODE, bytes(len(redraw)), redraw, "Repaint once, then resume normal map updates."),
    )
    read_lost = bytes.fromhex("3d1e000780")
    yield "input-recovery", (
        (0x47BD71, bytes.fromhex("75b8"), b"\x90" * 2, "Keep the created mouse after a refused first Acquire."),
        (0x47BDB9, bytes.fromhex("0f856cffffff"), b"\x90" * 6, "Keep the created keyboard available to retry."),
        (KEY_RESULT, read_lost + b"\x75", _branch(KEY_RESULT, KEY_CODE) + b"\x79",
         "Retry keyboard acquisition only for negative HRESULTs."),
        (KEY_CODE, bytes(len(key)), key, "Release stale keyboard state on every failed read."),
        (0x643744, read_lost, b"\x85\xc0" + b"\x90" * 3, "Preserve mouse packet cleanup and test the HRESULT sign."),
        (0x47C031, b"\x75", b"\x79", "Reacquire the mouse after input loss or a refused acquisition."),
    )
    yield "relative-pointer", (
        (0x62F50A, b"\x74", b"\xeb", "Use the native relative movement path on every screen."),
        (0x40ACEB, b"\xbb" + _word(240), b"\xbb" + _word(540), "Center the new turn pointer vertically."),
        (0x40ACFD, b"\xba" + _word(320), b"\xba" + _word(960), "Center the new turn pointer horizontally."),
        (0x44AA01, bytes.fromhex("8d14d500000000"), bytes.fromhex("8d1452c1e20390"),
         "Scale the mouse slider by the 1920 to 640 width ratio."),
        (0x44AA0D, b"\x83\xc2\x14", b"\x83\xc2\x3c", "Scale the minimum pointer speed by the same ratio."),
        (0x4E99C6, b"\x74", b"\xeb", "Use full bounds for the hourglass and other temporary shapes."),
    )
    yield "bounded-picture", (
        (0x403F50, bytes.fromhex("5131c9668b080fafcb8b400401c88a040225ff00000059c38d80000000008bd2"),
         bytes.fromhex("51 0fb74802 3bd9 7313"  # unsigned row check excludes negative values
                       " 0fb708 3bd1 730c"      # likewise for columns
                       " 0fafcb 034804 0fb60411 59c3 33c059c3"),
         "Return no building outside the picture without reading its pixel buffer."),
    )
    yield "dpi-resource", resource_edits()
