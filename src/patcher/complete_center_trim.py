"""Frame rectangular 640x480 castle views from the player's current map.

All reads of artwork come from the unshaded map snapshot. The horizontal
rails avoid both the footer label and its repeating seam. The vertical posts
repeat a plain section between the two carvings. The window itself, including
its controls and the return button, is outside every destination.
"""

from . import complete_center_backdrop as bg

CODE, LIMIT = 0x5A9800, bg.LIMIT
FINISH = 0x5A9619
STORE_READY = bytes.fromhex("c78504eb240001000000")
PAINT, DIM = bg.STATE + 0xC00, bg.STATE + 0xD00
WINDOW = (640, 300, 1280, 780)
FRAME = (606, 282, 1314, 798)
PITCH = 1920
SHADOW = 6


def strips():
    """Source x, y, destination x, y, width, height. All lengths are pixels."""
    left, top, right, bottom = FRAME
    # Copy both corners at native size. Extend the 576-pixel plain rail
    # by 68 pixels in its middle, far from the bottom center caption.
    for sy, dy in ((0, top), (1064, bottom - 16)):
        yield 0, sy, left, dy, 351, 16
        yield 283, sy, left + 351, dy, 325, 16
        yield 1888, sy, right - 32, dy, 32, 16
    # Join in the plain area above the first stud, repeating 36 rows.
    for sx, dx in ((0, left), (1888, right - 32)):
        yield sx, 16, dx, top + 16, 32, 139
        yield sx, 119, dx, top + 155, 32, 345


def ring(rect, depth):
    left, top, right, bottom = rect
    width, height = right - left, bottom - top
    yield left - depth, top - depth, width + 2 * depth, depth
    yield left - depth, bottom, width + 2 * depth, depth
    yield left - depth, top, depth, height
    yield right, top, depth, height


def _lookup(a, label, source, table, *, darken):
    # RGB distance in the destination palette. Lowest index wins on ties.
    a.ref("8db5", source)
    a.emit("83ec10 31db")
    a.label(label)
    for channel in range(3):
        a.emit(f"0fb646{channel:02x}")
        if darken:
            a.emit("6bc003 c1e802")  # Three quarters of the current light.
        a.emit(f"894424{channel * 4:02x}")
    a.emit("c744240c ffffff7f 31c9")
    a.ref("8dbd", bg.TARGET)
    a.label(label + ".match")
    a.emit("31c0")
    for channel in range(3):
        a.emit(f"0fb657{channel:02x} 2b5424{channel * 4:02x} 0fafd2 01d0")
    a.emit("3b44240c")
    a.branch("0f83", label + ".next")
    a.emit("8944240c")
    a.ref("888c1d", table)
    a.label(label + ".next")
    a.emit("83c704 41 81f900010000")
    a.branch("0f82", label + ".match")
    a.emit("83c604 43 81fb00010000")
    a.branch("0f82", label)
    a.emit("83c410")


def _rectangle(a, label, rect, source=None):
    x, y, width, height = rect
    if not (width > 0 and height > 0 and 0 <= x <= PITCH - width and 0 <= y <= 1080 - height
            and (x + width <= WINDOW[0] or x >= WINDOW[2] or y + height <= WINDOW[1] or y >= WINDOW[3])):
        raise ValueError("trim overlaps the canvas or exceeds the physical surface")
    start = bg.SHADED + y * PITCH + x
    a.ref("8dbd", start)
    if source is not None:
        sx, sy = source
        if not (0 <= sx <= PITCH - width and 0 <= sy <= 1080 - height and
                (sy + height <= 16 or sy >= 1064 or sx + width <= 32 or sx >= 1888)):
            raise ValueError("trim source is outside the map rails")
        if sy + height > 1064 and sx < 1122 and sx + width > 798:
            raise ValueError("trim cannot sample the map caption")
        a.ref("8db5", bg.SNAPSHOT + sy * PITCH + sx)
    else:
        a.emit("89fe")
    a.emit("ba")
    a.u32(height)
    a.label(label + ".row")
    a.emit("b9")
    a.u32(width)
    a.label(label + ".pixel")
    a.emit("ac d7 aa 49")  # LODSB, XLATB, STOSB, DEC ECX
    a.branch("0f85", label + ".pixel")
    for op in ("81c6", "81c7"):
        a.emit(op)
        a.u32(PITCH - width)
    a.emit("4a")
    a.branch("0f85", label + ".row")


def emit():
    a = bg._Code(CODE)
    # Enter exactly once per translated palette, before the cache is marked
    # ready. Callers already saved flags and registers, and restored DF to 0.
    a.check(bg.ACTIVE, 1, "ready")
    _lookup(a, "paint", bg.SOURCE, PAINT, darken=False)
    _lookup(a, "dim", bg.TARGET, DIM, darken=True)
    a.ref("8d9d", DIM)
    # Darken overlapping, progressively narrower bands. The two-pixel
    # inner seam separates bright skies and dark interiors from the frame.
    bands = ((FRAME, SHADOW), (FRAME, 3), (FRAME, 1), (WINDOW, 2), (WINDOW, 2), (WINDOW, 1))
    for index, (rect, depth) in enumerate(bands):
        for part, dest in enumerate(ring(rect, depth)):
            _rectangle(a, f"shade.{index}.{part}", dest)
    a.ref("8d9d", PAINT)
    for index, (sx, sy, x, y, width, height) in enumerate(strips()):
        _rectangle(a, f"frame.{index}", (x, y, width, height), (sx, sy))
    a.label("ready")
    a.store(bg.READY, 1)
    a.emit("c3")
    code = a.finish()
    if CODE + len(code) > LIMIT or a.relocations:
        raise ValueError("window frame must be bounded and position-independent")
    return code


def trim_edits():
    code = emit()
    previous, labels = bg.emit()
    start = FINISH - bg.CODE
    if (bg.CODE + len(previous) > CODE or labels["translated"] != FINISH + len(STORE_READY)
            or previous[start:] != STORE_READY + b"\xc3" or not bg.BUFFER + 4 <= PAINT < DIM < bg.SNAPSHOT
            or PAINT + 256 > DIM or DIM + 256 > bg.SNAPSHOT):
        raise ValueError("unexpected backdrop code or lookup table boundary")
    hook = bg._branch(FINISH, CODE, 0xE8) + b"\x90" * (len(STORE_READY) - 5)
    return (
        (CODE, bytes(len(code)), code, "Draw a palette-matched frame outside the borrowed castle canvas."),
        (FINISH, STORE_READY, hook, "Decorate the first rendering of each castle palette before caching it."),
    )
