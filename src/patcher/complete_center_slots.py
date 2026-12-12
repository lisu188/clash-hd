"""Center the in-game Save/Load scroll on the Complete HD 1080p primary."""

from . import battle_hd_complete_startup_slots as startup


def coordinate_edits():
    dx, dy = startup.ORIGIN
    # Row drawing uses the same register and stack layout as the startup
    # Load list. The predecessor already installed both adapters. The cursor
    # covers the shifted rectangle and the copy shifts only its destination.
    _, copy = startup._code()
    edits = []
    for va, native, target, purpose in (
        (0x444807, startup.CURSOR, startup.PADDING, "protect the centered slot row under the cursor"),
        (0x444826, startup.RESTORE, copy, "restore a centered slot row from the native backing"),
    ):
        edits.append((va, startup._branch(0xE8, va, native), startup._branch(0xE8, va, target), purpose))

    # Leave the first draw at (181, 51) on the offscreen backing. Only the
    # second draw targets the primary. The two 53-byte control descriptors
    # are copied locally and drive both drawing and hit testing.
    for va, opcode, native, shift, purpose in (
        (0x444E82, "bb", 181, dx, "scroll left"),
        (0x444E75, "b9", 51, dy, "scroll top"),
        (0x517E00, "", 222, dx, "Back button left"),
        (0x517E04, "", 363, dy, "Back button top"),
        (0x517E35, "", 277, dx, "Save/Load button left"),
        (0x517E39, "", 362, dy, "Save/Load button top"),
        (0x444856, "05", 137, dy, "row label baseline"),
        (0x44485C, "68", 410, dx, "row label right"),
        (0x444861, "68", 244, dx, "row label left"),
        (0x444F7E, "3d", 244, dx, "row hit left"),
        (0x444F89, "3d", 410, dx, "row hit right"),
        (0x444F9C, "81ea", 142, dy, "row hit top"),
    ):
        edits.append((va, startup._literal(opcode, native), startup._literal(opcode, native + shift), purpose))

    # Signed division rounds the 21 pixels above the list toward row zero.
    # With unsigned division these pixels fail the existing row <= 9 test.
    edits.append((0x444FA9, bytes.fromhex("c1fa1ff7f9"), bytes.fromhex("31d2f7f190"),
                  "exclude clicks above the first slot"))
    return tuple(edits)
