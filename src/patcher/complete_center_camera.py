"""Translate the native player camera at map entry and player handoff."""

import struct

from .partial_tile_clip import _Assembler

LOAD, NEXT_PLAYER = 0x40B764, 0x40ABEB
END_TURN, SAVE = 0x40AAB0, 0x444428
CODE, LIMIT = 0x631E00, 0x632000
GAME = 0x5202E4
DIMENSIONS = (0x222E0, 0x222E4)
LIVE, PLAYER = 0x222E8, 0x22307
NATIVE, EXPANDED = (9, 7), (29, 16)
# Pick the tile whose center is nearest the screen center. The HD tile
# at (14, 8) has center (960, 560). Scrolling advances in whole tiles.
SHIFT = tuple(wide // 2 - old // 2 for old, wide in zip(NATIVE, EXPANDED))


def coordinate_edits():
    a = _Assembler(CODE)
    edits = []

    def hook(site, old, target, purpose):
        call = struct.pack("<Bi", 0xE8, target - site - 5)
        edits.append((site, old, call.ljust(len(old), b"\x90"), purpose))

    def convert(name, counts, direction):
        # ESI = game data, EDI = first of two consecutive destination DWORDs.
        # The native routine already copied X. Both dimensions must be valid
        # before converting either coordinate, including on small worlds.
        for dim in DIMENSIONS:
            a.emit("8b86")
            a.u32(dim)
            a.emit("48 83f863")                 # unsigned (dimension - 1) <= 99
            a.branch("0f87", "done")
        for i, dim in enumerate(DIMENSIONS):
            axis = name + str(i)
            delta = direction * SHIFT[i]
            a.emit("8b96")
            a.u32(dim)
            a.emit(f"83ea{counts[i]:02x}")      # EDX = last valid origin
            a.branch("0f89", axis + "_max")
            a.emit("31d2")
            a.label(axis + "_max")
            a.emit(f"8b47{i * 4:02x}")         # EAX = copied coordinate
            # Saturate before adding the signed displacement. Neither
            # INT_MIN nor INT_MAX may wrap around to the opposite edge.
            a.emit(f"83f8{(-delta) & 255:02x}")
            a.branch("0f8e", axis + "_zero")
            a.emit("83f864")
            a.branch("0f8d", axis + "_last")
            a.emit(f"83c0{delta & 255:02x} 39d0")
            a.branch("0f8e", axis + "_store")
            a.label(axis + "_last")
            a.emit("89d0")
            a.branch("e9", axis + "_store")
            a.label(axis + "_zero")
            a.emit("31c0")
            a.label(axis + "_store")
            a.emit(f"8947{i * 4:02x}")
        a.branch("e9", "done")

    # PlayGame and nextPlayer have the same final Y copy. Keep the live
    # origin in HD coordinates for every draw, hit test and minimap update.
    restore = bytes.fromhex("8990ec220200")
    hook(LOAD, restore, CODE, "Center the original player view when entering or loading a map.")
    hook(NEXT_PLAYER, restore, CODE, "Center the returning player's native camera once.")
    a.code.extend(restore)
    a.emit("9c 60 89c6 8db8")
    a.u32(LIVE)
    convert("restore", EXPANDED, -1)

    # Encode only the outgoing player's camera. A later restore must not
    # apply the offset twice. Leave other players and the active view alone.
    end = bytes.fromhex("89820b230200")
    hook(END_TURN, end, CODE + len(a.code), "Keep the outgoing player's view in native tiles.")
    a.code.extend(end)
    a.emit("9c 60 8dba")
    a.u32(PLAYER)
    a.emit("e800000000")                       # position-independent game data lookup
    pc = CODE + len(a.code)
    a.emit("5e 8bb6")
    a.u32(GAME - pc)
    a.branch("e9", "encode")

    save = bytes.fromhex("8994060b230200")
    hook(SAVE, save, CODE + len(a.code), "Save a native camera so reloading preserves the same focus.")
    a.code.extend(save)
    a.emit("9c 60 8dbc06")                     # EDI = ESI + EAX + player camera
    a.u32(PLAYER)
    a.label("encode")
    convert("outgoing", NATIVE, 1)
    a.label("done")
    a.emit("61 9d c3")
    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("Camera adapter exceeds reserved padding")
    return (*edits, (CODE, bytes(len(code)), code, "Translate between the native and 1080p camera origins."))


def banner_edits():
    """Keep the live computer-turn flag on the existing HD command dock.

    The offscreen copy already uses (1696, 1000). The native animation and
    its final blit still draw into the middle of the expanded world.
    """
    left, top = 1696, 1000
    fields = (
        # Flag, crest, centered player name and optional turn number.
        (0x40A638, 400, top), (0x40A645, 416, left),
        (0x40A687, 568, left + 152), (0x40A694, 404, top + 4),
        (0x40A6CE, 436, top + 36), (0x40A6D3, 608, left + 192),
        (0x40A6D8, 416, left), (0x40A71A, 405, top + 5),
        (0x40A71F, 421, left + 5),
        # 004024E0 includes both endpoints. For elapsed ticks t, copy
        # t + 1 rows from the dock to row 1063 - t, ending at row 1063.
        (0x40A765, 400, top - 1), (0x40A773, 400, top),
        (0x40A77A, 416, left), (0x40A78F, 416, left - 1),
        (0x40A794, 400, top), (0x40A79E, 416, left),
        # The still frame uses the same inclusive right and bottom bounds.
        (0x40A7B4, 400, top), (0x40A7B9, 416, left),
        (0x40A7CA, 399, top - 1), (0x40A7E1, 416, left - 1),
        (0x40A7E6, 400, top), (0x40A7F0, 416, left),
    )
    return tuple((site, struct.pack("<I", old), struct.pack("<I", new),
                  "Dock the computer-turn flag without painting over terrain or frame edges.")
                 for site, old, new in fields)
