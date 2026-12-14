"""One bottom rail in the 1080p view, including the last world row."""

from . import complete_center_south as south
from .complete_center_battle_info import _branch
from .partial_tile_clip import _Assembler

# After the predecessor has checked surface ownership, world dimensions and
# the camera limit, EAX points to the indexed backing. The HUD is drawn later.
SITE, DONE = 0x62F96A, 0x62F9AF
CODE = 0x62F9C0


def coordinate_edits():
    view = south.VIEW
    pitch = view.width
    top = view.terrain.top + view.full_tiles[1] * 64
    span = view.terrain.width - 3 * 64
    rows = view.terrain.bottom + 1 - top
    if (pitch, top, span, rows) != (1920, 1040, 1664, 24):
        raise ValueError("Unexpected southern map geometry")
    a = _Assembler(CODE)
    # Feather only the non-playable gap into the native black fog. Sample
    # nearby terrain in the same column so entirely black fog stays black.
    # Use a fixed local sequence, independent of the game's RNG and time.
    a.emit("8db0")
    a.u32((top - 8) * pitch + view.terrain.left)
    a.emit("8db8")
    a.u32(top * pitch + view.terrain.left)
    a.emit("bd 71c36d49 ba f8000000")               # seed, initial opacity 248/256
    a.label("row")
    a.emit("b9")
    a.u32(span)
    a.label("column")
    a.emit("69ed fd430300 81c5 c39e2600")           # local 32-bit LCG
    a.emit("89eb c1eb10 83e307 69db")
    a.u32(pitch)
    a.emit("89e8 c1e818 39d0 18c0 22041e aa")      # unsigned high byte < opacity
    a.emit("46 49")
    a.branch("0f85", "column")
    a.emit("81ee")
    a.u32(span)
    a.emit("81c7")
    a.u32(pitch - span)
    a.emit("83ea0a 83fa08")
    a.branch("0f85", "row")
    a.code.extend(_branch(CODE + len(a.code), DONE, 0xE9))
    code = a.finish()
    if CODE + len(code) > south.LIMIT:
        raise ValueError("Southern map edge exceeds reserved padding")
    va, _, source, _ = south.coordinate_edits()[1]
    old = source[SITE - va:DONE - va]
    if len(old) != DONE - SITE or not old.startswith(bytes.fromhex("8db060f70000")):
        raise ValueError("Southern frame predecessor differs")
    return (
        (SITE, old, _branch(SITE, CODE, 0xE9).ljust(len(old), b"\x90"),
         "Remove the second wooden rail below the last map row while retaining the original map guards."),
        (CODE, bytes(len(code)), code,
         "Blend only the 24 non-interactive rows into fog before command, army and footer composition."),
    )
