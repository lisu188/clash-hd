"""Finish the non-playable 24 pixels below the last full 1080p map row."""

import struct

from .framed_camera import GAME_DATA_GLOBAL, MAP_DIMENSIONS, MAP_SCROLL
from .framed_viewport import FramedViewport
from .partial_tile_clip import MAP_SURFACE_GLOBAL, _Assembler

HOOK, GUARD = 0x5637D3, 0x5633C5
CODE, LIMIT = 0x62F900, 0x62FB00
VIEW = FramedViewport(1920, 1080)


def _call(site, target):
    return struct.pack("<Bi", 0xE8, target - site - 5)


def coordinate_edits():
    """Decorate the cleared strip on the backing surface before command and army composition."""
    a = _Assembler(CODE)
    # Keep the existing owner, surface, overlay and player checks as the
    # authority. Both callers and the guard see the original register values.
    a.code.extend(_call(CODE, GUARD))
    a.emit("9c 60 fc 83f801")  # preserve guard result, flags and DF
    a.branch("0f85", "done")
    a.emit("e800000000")
    pc = CODE + len(a.code)
    a.emit("5d 8b95")  # EBP = relocated PC, EDX = admitted game
    a.u32(GAME_DATA_GLOBAL - pc)

    # Admit only a full-width native world and a legal camera at its
    # southern limit. A partial cell one row inland contains real terrain.
    for axis, tiles in enumerate(VIEW.full_tiles):
        a.emit("8b82")
        a.u32(MAP_DIMENSIONS[axis])
        a.emit("2d")
        a.u32(tiles)
        a.emit("3d")
        a.u32(100 - tiles)
        a.branch("0f87", "done")  # unsigned, including underflow
        a.emit("3982")
        a.u32(MAP_SCROLL[axis])
        a.branch("0f87" if axis == 0 else "0f85", "done")

    # The right frame is already on this surface. Transpose a 24 x 416
    # strip of its woodwork into four repeats, ending before the command
    # bar. No sprite is embedded and no terrain or footer pixel is sampled.
    width = VIEW.width
    top = VIEW.terrain.top + 64 * VIEW.full_tiles[1]
    span = VIEW.terrain.width - 3 * 64
    repeat = span // 4
    a.emit("8b85")
    a.u32(MAP_SURFACE_GLOBAL - pc)
    a.emit("8b4004 8db0")  # EAX = indexed buffer, ESI = first source column
    a.u32(32 * width + VIEW.terrain.right + 1)
    a.emit("8db8")
    a.u32(top * width + VIEW.terrain.left)
    a.emit("ba")
    a.u32(VIEW.terrain.bottom + 1 - top)
    a.label("row")
    a.emit("56 89f3 b9")  # save source column, EBX = strided read pointer
    a.u32(repeat)
    a.label("column")
    a.emit("8a03 aa 81c3")
    a.u32(width)
    a.emit("49")
    a.branch("0f85", "column")
    a.emit("8db7")
    a.u32(-repeat)
    a.emit("b9")
    a.u32((span - repeat) // 4)
    a.emit("f3a5 5e 46 81c7")  # forward copy, next column and destination row
    a.u32(width - span)
    a.emit("4a")
    a.branch("0f85", "row")
    a.label("done")
    a.emit("61 9d c3")
    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("Southern frame adapter exceeds the reserved padding")
    return (
        (HOOK, _call(HOOK, GUARD), _call(HOOK, CODE),
         "Run the existing map composition guard before finishing the southern edge."),
        (CODE, bytes(len(code)), code,
         "Use live frame artwork only below the last complete world row and before the command bar."),
    )
