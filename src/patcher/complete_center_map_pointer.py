"""Keep alternate world-map pointer sprites in the full 1080p input area."""

import struct

from .complete_center_camera import EXPANDED as HD_VIEW, NATIVE as NATIVE_VIEW
from .partial_tile_clip import _Assembler

HOOK, CODE, LIMIT = 0x62F430, 0x62F440, 0x62F500
NATIVE, HD = 0x4E99C0, 0x62F421
OWNER, MAP_DRAW = 0x5199D8, 0x40AD40
SURFACE, CASTLE_PHASE = 0x5202E0, 0x596000
FIRST, WAIT, LAST, STRIDE = 0x5196A0, 0x519808, 0x519920, 40


def _jump(site, target):
    return struct.pack("<Bi", 0xE9, target - site - 5)


def coordinate_edits():
    # The tactical cursor router has already handled both battle owners.
    # Its fallback gives 1080p bounds to the usual magnifier but resets the
    # sword to (609,450). Check even the magnifier here because the old
    # fallback compares its original fixed address after a rebase.
    a = _Assembler(CODE)
    a.emit("60 e800000000")  # pushad, then obtain a relocation-independent PC
    pc = CODE + len(a.code)
    a.emit("5f")             # edi = pc

    def relative(op, address):
        a.emit(op)
        a.u32(address - pc)

    def reject(op="0f85"):
        a.branch(op, "fallback")

    relative("8d87", MAP_DRAW)
    relative("3987", OWNER)
    reject()
    relative("83bf", CASTLE_PHASE)
    a.emit("00")
    reject()
    relative("8b87", SURFACE)
    a.emit("3d00000100")
    reject("0f82")
    a.emit("3d0000f07f")
    reject("0f87")
    a.emit("8138")
    a.u32(1920 | (1080 << 16))
    reject()

    # EDX is the active descriptor. Only the four map pointers starting at
    # FIRST and the eight starting at WAIT are eligible. The five intervening
    # descriptors and every non-aligned address keep the original dispatch.
    relative("8d8f", FIRST)
    a.emit("89d0 29c8 3d")
    a.u32(LAST - FIRST)
    reject("0f87")
    a.emit("31d2 b9")
    a.u32(STRIDE)
    a.emit("f7f1 85d2")
    reject()
    a.emit("83e804 83f8")
    a.emit(f"{(WAIT - FIRST) // STRIDE - 4:02x}")
    reject("0f82")

    for label, target in (("expanded", HD), ("fallback", NATIVE)):
        a.label(label)
        a.emit("61")
        a.code.extend(_jump(CODE + len(a.code), target))
    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("Map pointer adapter exceeds the space before the battle mouse helper")
    return (
        (HOOK, _jump(HOOK, NATIVE), _jump(HOOK, CODE),
         "Check the world-map pointer after battle cursor routing."),
        (CODE, bytes(len(code)), code,
         "Use the full 1080p area for map cursors while preserving native sprite margins."),
    )


def movement_edits():
    """Follow a moving unit only when it leaves the expanded view."""
    # The first pair tests the two endpoints. The second pair tests a
    # path step before the native visibility check and camera adjustment.
    # Preserve the signed lower bounds and the exclusive upper bounds.
    sites = (
        (0x410403, "8d47", 0), (0x410418, "8d7d", 1),
        (0x41079A, "83c3", 0), (0x4107B3, "8d47", 1),
    )
    return tuple(
        (site, bytes.fromhex(op) + bytes([NATIVE_VIEW[axis]]),
         bytes.fromhex(op) + bytes([HD_VIEW[axis]]),
         "Keep the camera steady for movement inside the visible map.")
        for site, op, axis in sites
    )
