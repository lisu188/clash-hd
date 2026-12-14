"""Lay out the packed player-turn splash on the 1920x1080 map surface."""

import struct

from .partial_tile_clip import _Assembler

SITE, CODE, LIMIT = 0x40A8D6, 0x631C00, 0x632000
SURFACE, DRAW_CAPTION = 0x5202E0, 0x40C150
CAPTION_CALLS = (0x40A985, 0x40A9B2, 0x40A9E2)
WIDTH, HEIGHT = 1920, 1080
PICTURE_W, PICTURE_H = 640, 480
LEFT, TOP = (WIDTH - PICTURE_W) // 2, (HEIGHT - PICTURE_H) // 2


def _call(site, target):
    return struct.pack("<Bi", 0xE8, target - site - 5)


def coordinate_edits():
    a = _Assembler(CODE)
    # The decoder just wrote a tightly packed 640x480 at the start of the
    # map. Its 307200 bytes all fit above row 300, so keep those rows alive
    # until the last source pixel has been copied. Index zero is the matte.
    a.emit("9c 60")                          # pushfd, pushad
    a.branch("e8", "hd_pixels")
    a.branch("0f82", "decoded")
    a.emit("fc 31c0 8dbe")                   # cld, xor eax,eax, lea edi,[esi+...]
    a.u32(TOP * WIDTH)
    a.emit("b9")
    a.u32((HEIGHT - TOP) * WIDTH // 4)
    a.emit("f3ab 89f3 8dbe")                 # clear below top margin, save start in ebx
    a.u32(TOP * WIDTH + LEFT)
    a.emit("ba")
    a.u32(PICTURE_H)
    a.label("row")
    a.emit("b9")
    a.u32(PICTURE_W // 4)
    a.emit("f3a5 81c7")                      # copy one row and skip both side margins
    a.u32(WIDTH - PICTURE_W)
    a.emit("4a")
    a.branch("0f85", "row")
    a.emit("89df b9")
    a.u32(TOP * WIDTH // 4)
    a.emit("f3ab")
    a.label("decoded")
    a.emit("61 9d b806000000 c3")             # replay mov eax,6

    # Three language paths call the same centered text renderer. Adjust the
    # arguments only for the expanded surface. At entry the return address,
    # left, right and y are on the stack, then alignment and format arguments.
    caption = CODE + len(a.code)
    a.emit("9c 60")
    a.branch("e8", "hd_pixels")
    a.branch("0f82", "draw")
    a.emit("c744242c")
    a.u32(WIDTH - 1)
    a.emit("c7442430")
    a.u32(TOP + 370)
    a.label("draw")
    a.emit("61 9d e9")
    a.u32(DRAW_CAPTION - CODE - len(a.code) - 4)

    # Resolve the original map global relative to this relocated code.
    # Return its pixels in ESI with carry clear only for the exact HD frame.
    a.label("hd_pixels")
    a.emit("e800000000")
    pc = CODE + len(a.code)
    a.emit("5e 8bb6")
    a.u32(SURFACE - pc)
    a.emit("85f6")
    a.branch("0f84", "skip")
    a.emit("813e")
    a.u32(WIDTH | (HEIGHT << 16))
    a.branch("0f85", "skip")
    a.emit("8b7604 85f6")
    a.branch("0f84", "skip")
    a.emit("89f2 81c2")
    a.u32(WIDTH * HEIGHT)
    a.emit("c3")                             # add sets carry on address wrap
    a.label("skip")
    a.emit("f9 c3")

    code = a.finish()
    if CODE + len(code) > LIMIT or PICTURE_W * PICTURE_H > TOP * WIDTH:
        raise ValueError("Turn adapter must fit its code and nonoverlapping image ranges")
    return (
        (SITE, bytes.fromhex("b806000000"), _call(SITE, CODE),
         "Center the original packed turn artwork after decoding and before the palette fade."),
        *((site, _call(site, DRAW_CAPTION), _call(site, caption),
           "Center the player name and turn caption only on the HD map.") for site in CAPTION_CALLS),
        (CODE, bytes(len(code)), code, "Copy 480 native rows with the HD stride and clear every margin."),
    )
