"""Clear the empty end of the unit table, so that the barracks offer only units that exist.

The table at 0x512568 has room for 40 kinds of units, 88 bytes each. The game has 35. The last five
records are empty, and the zero in their first field says so: the list in the barracks takes every
record whose first field is not zero. An early HD build took these zeros for free room and put its
own code there, for a pointer that it moved with the castle and for a strip with the castle's state.
So the barracks offered up to three units that do not exist. The game ended as soon as the list
scrolled to one of them, because it took code for the address of a name.

The Complete HD builds do not need this code. Later layers took every way into the first three
pieces away. The last piece copies to a place beside the castle's own 640x480 picture, so it shows
nothing. The five records become empty again, and the last way in gets its original bytes back.
"""

from .complete_center_battle_info import _branch

TABLE, RECORD, KINDS, ROOM = 0x512568, 0x58, 35, 40
EMPTY = TABLE + KINDS * RECORD, TABLE + ROOM * RECORD       # 0x513170 up to 0x513328
RESTORED = "unit-table"                                     # These edits only bring original bytes back.
LEFTOVERS = (                                               # Address, code of the early build, what it did.
    (0x5131C5, bytes.fromhex(
        "51528a0d2c515400ba80020000d3e22915fc4c5400ba2c010000d3e22915004d54005a59"
        "e8d26bf0ff5051528a0d2c515400ba80020000d3e20115fc4c5400ba2c010000d3e20115"
        "004d54005a5958e9e12bf2ff"), "the castle's hit test with a moved pointer"),
    (0x513220, bytes.fromhex(
        "51528a0d2c515400ba80020000d3e22915fc4c5400ba2c010000d3e22915004d54005a59"
        "52b8c0d45100e94729f2ff"), "the start of the castle's own loop with a moved pointer"),
    (0x513260, bytes.fromhex(
        "5051528a0d2c515400ba80020000d3e20115fc4c5400ba2c010000d3e20115004d54005a"
        "59585ac3000051528a0d2c515400ba80020000d3e22915fc4c5400ba2c010000d3e22915"
        "004d54005a59e8cd22f2ff5051528a0d2c515400ba80020000d3e20115fc4c5400ba2c01"
        "0000d3e20115004d54005a5958c3"), "the way back from that loop and the barracks' hit test"),
    (0x5132E0, bytes.fromhex(
        "60a1e002520068f003000068aa060000686501000089c26851020000bb91010000b92001"
        "0000e8d5f1eeff61bac0d45100e9a21ff2ff"), "the strip with the castle's state"),
)
STRIP_JUMP = 0x4352B3, _branch(0x4352B3, 0x5132E0, 0xE9), bytes.fromhex("bac0d45100")     # mov edx, 0x51D4C0


def table_edits():
    if not all(EMPTY[0] <= at and at + len(code) <= EMPTY[1] for at, code, _what in LEFTOVERS):
        raise ValueError("a piece of the early build lies outside the empty records")
    yield RESTORED, tuple((at, code, bytes(len(code)), f"Clear {what} out of the unit table.") for at, code, what in LEFTOVERS) + (
        (*STRIP_JUMP, "Take back the last jump to the code that stood there."),
    )
