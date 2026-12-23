"""Open the last small windows and the short films in the middle of the 1920x1080 screen.

Most windows were centred before. Six still opened at their 640x480 place, at the upper
left and partly over the frame: the Keep, the harbour, the question about an own trap, the
message about a find, the question for a new castle's name and a queen's whim. They move by
the distance between a 640x480 picture in the middle of the screen and the screen's corner.

The short films had the same fault and a second one. The game plays them on a grey map: it
recolours the picture and then changes the palette. Both stopped after 640x480 pixels, so
the rest of the map kept its old colour numbers and shone in wrong colours meanwhile.

A third fault is older than the HD builds. The player copies 256 colours from behind every
film's header, but the 24-bit films (the logo, the introduction) have a header without
colours. When that short block was the last one in its piece of memory, the game crashed
at the start. The block gets room for the colours.
"""

import struct

from . import complete_center_map_menu as menu
from .complete_center_battle_info import _branch

W, H = 1920, 1080
DX, DY = (W - 640) // 2, (H - 480) // 2
CODE, LIMIT = 0x5AA090, menu.LIMIT                      # Behind the map menu's own code.
COPY, KEEP_COPY, TEXT, ALLOCATE, PLAY = 0x4024E0, 0x402850, 0x40C150, 0x461C00, 0x461D90
NEW = 0x4730FB                                          # The game's operator new, size in EAX.
DRAW = {"ebp": b"\xff\x65\x34", "esi": b"\xff\x66\x34"}   # jmp [register + 0x34], the sprite routine

KEEP = 200 + DX, 100 + DY                               # The Keep's window, and its three buttons.
KEEP_BUTTONS = {0x516330: (210, 303), 0x516365: (382, 303), 0x51639A: (215, 122)}
HARBOUR = 100 + DX, 100 + DY
FILM_FRAME, FILM = (80 + DX, 80 + DY), (100 + DX, 100 + DY)
COLOURS = 256 * 4


def _ebx(value):
    return b"\xbb" + struct.pack("<I", value)             # mov ebx, value


def _argument(offset, value):
    return b"\xc7\x44\x24" + struct.pack("<BI", offset, value)     # mov dword [esp + offset], value


def steps():
    """Yield name, address and code of every step. A step stands in for one call.

    It corrects one argument, nearly always a position, and jumps on. So the called routine
    gets the same stack as before and returns to the window by itself.
    """
    parts = [
        ("save", _ebx(DX), COPY),                         # Copy a part of the screen from here on.
        ("restore", _argument(12, DX), COPY),             # Copy it back to here.
        ("text", b"\x81\x44\x24\x04" + struct.pack("<I", DX), TEXT),      # add dword [esp + 4], DX
        ("harbour", _argument(0x28, HARBOUR[1]), ALLOCATE),               # One register held both x and y.
        ("keep", _argument(12, KEEP[0]) + _argument(16, KEEP[1]), KEEP_COPY),
        ("film-frame", _ebx(FILM_FRAME[0]) + DRAW["ebp"], None),
        ("film", _ebx(FILM[0]), PLAY),
        ("film-restore", _argument(12, FILM_FRAME[0]) + _argument(16, FILM_FRAME[1]), COPY),
        ("film-header", b"\x05" + struct.pack("<I", COLOURS), NEW),       # add eax, COLOURS
    ]
    for register, right in (("ebp", "8d4e06"), ("esi", "83c106")):        # lea ecx, [esi + 6]; add ecx, 6
        parts.append(("left-" + register, _ebx(DX) + DRAW[register], None))
        parts.append(("right-" + register, bytes.fromhex(right + "81c3") + struct.pack("<I", DX) + DRAW[register], None))
    at = CODE
    for name, code, target in parts:
        if target:
            code += _branch(at + len(code), target, 0xE9)
        yield name, at, code
        at += len(code)
    if CODE < menu.PANEL + len(menu.current_group()) or at > LIMIT:
        raise ValueError("the window steps leave their room")


STEP = {name: at for name, at, _ in steps()}


def _number(site, opcode, old, new):
    head = bytes.fromhex(opcode)
    return site, head + struct.pack("<i", old), head + struct.pack("<i", new)


def _call(site, old, name):
    """Go to a step instead: of a routine at `old`, or of the instructions in `old`."""
    old = _branch(site, old) if isinstance(old, int) else bytes.fromhex(old)
    return site, old, _branch(site, STEP[name]) + b"\x90" * (len(old) - 5)


def windows():
    yield "Centre the message about a find.", (
        _number(0x43FF59, "be", 150, 150 + DY),
        _number(0x43FFA2, "68", 639, 639 + DX),
        _call(0x43FFAB, COPY, "save"),
        _call(0x43FFF0, "31dbff5534", "left-ebp"),
        _call(0x44003A, "8d4e06ff5534", "right-ebp"),
        _number(0x440060, "68", 569, 569 + DX),
        _call(0x44006C, TEXT, "text"),
        _call(0x4400EB, COPY, "restore"),
        _number(0x440147, "bb", 294, 294 + DX),
    )
    yield "Centre the question for a new castle's name.", (
        _number(0x445DA2, "b9", 150, 150 + DY),
        _number(0x445E33, "68", 639, 639 + DX),
        _call(0x445E3C, COPY, "save"),
        _call(0x445E79, "31dbff5634", "left-esi"),
        _call(0x445EBE, "83c106ff5634", "right-esi"),
        _number(0x445EF5, "68", 569, 569 + DX),
        _call(0x445EFC, TEXT, "text"),
        # The empty field is kept at its old place in the game's spare picture.
        _number(0x445F0E, "68", 290, 290 + DY), _number(0x445F13, "b9", 260, 260 + DY),
        _number(0x445F18, "bb", 200, 200 + DX), _number(0x445F1D, "68", 440, 440 + DX),
        _call(0x4461D0, COPY, "restore"),
    )
    yield "Write a new castle's name into the centred field.", (
        _number(0x445A4B, "b9", 440, 440 + DX), _number(0x445A55, "bb", 260, 260 + DY),
        _number(0x445A60, "ba", 200, 200 + DX), _number(0x445A6D, "68", 290, 290 + DY),
        _number(0x445A81, "68", 260, 260 + DY), _number(0x445A86, "68", 200, 200 + DX),
        _number(0x445AC6, "68", 260, 260 + DY), _number(0x445ACB, "68", 440, 440 + DX),
        _number(0x445AD0, "68", 200, 200 + DX),
    )
    yield "Centre a queen's whim.", (
        _number(0x44654D, "b8", 640, W),
        _number(0x44655D, "bf", 150, 150 + DY),
    )
    yield "Centre the question about an own trap.", (
        _number(0x42BA20, "b8", 640, W),
        _number(0x42BA44, "b8", 480, H),
    )
    yield "Centre the harbour.", (
        _number(0x4438D9, "b9", 100, HARBOUR[0]),
        _call(0x4438EF, ALLOCATE, "harbour"),
    )
    yield "Centre the Keep.", (
        _call(0x440DFA, KEEP_COPY, "keep"),
        *(_number(site, "81c1", 148, 148 + DY) for site in (0x440B74, 0x440F7C)),
        *(_number(site, "81c3", 200, 200 + DX) for site in (0x440B7A, 0x440F82)),
        *(_number(site, "81ea", 148, 148 + DY) for site in (0x440FA3, 0x441229)),
        *(_number(site, "8d8e", -200, -200 - DX) for site in (0x440FC9, 0x44124F)),
        *((record, struct.pack("<2i", x, y), struct.pack("<2i", x + DX, y + DY))
          for record, (x, y) in KEEP_BUTTONS.items()),
    )


def films():
    to_grey, back = (0x405121, 0x40512C), ((0x405364, 0x40536D), (0x4053F0, 0x4053F9), (0x40545D, 0x405466))
    yield "Recolour the whole screen for a film.", (
        *(row for bottom, right in (to_grey, *back, (0x46219E, 0x4621A7))
          for row in (_number(bottom, "68", 479, H - 1), _number(right, "68", 639, W - 1))),
        *(_number(site, opcode, 640 * 480, W * H) for site, opcode in (
            (0x40520F, "3d"), (0x405285, "81fe"), (0x40539B, "81fa"), (0x4053CD, "81fb"), (0x40542B, "81fa"))),
        *(row for height, width in ((0x4052C2, 0x4052C7), (0x4054A7, 0x4054AC))
          for row in (_number(height, "bb", 480, H), _number(width, "ba", 640, W))),
    )
    x, y = FILM_FRAME
    yield "Centre a film and its frame.", (
        # Height and width are below 65536 already, so the two masks make room for larger numbers.
        (0x462260, bytes.fromhex("83c24f81e2ffff0000 52 8b942494000000 83c24f81e2ffff0000 b950000000 52 89cb 89c2 31c0"),
         b"\x81\xc2" + struct.pack("<I", y - 1) + bytes.fromhex("52 8b942494000000")             # add edx, y - 1
         + b"\x81\xc2" + struct.pack("<I", x - 1) + bytes.fromhex("52")                          # add edx, x - 1
         + b"\xb9" + struct.pack("<I", y) + _ebx(x) + bytes.fromhex("89c2 31c0 909090")),
        _number(0x4622A9, "b9", 80, y),
        _call(0x4622B6, "89cbff5534", "film-frame"),
        _number(0x4622BF, "b9", 100, FILM[1]),
        _call(0x4622D6, PLAY, "film"),
        _call(0x462313, COPY, "film-restore"),
    )
    yield "Reserve room for the colours behind every film header.", (_call(0x4657C9, NEW, "film-header"),)


def place_edits():
    code = tuple((at, bytes(len(new)), new, f"Correct an argument on the way: {name}.") for name, at, new in steps())
    rows = lambda parts: tuple((*row, purpose) for purpose, part in parts for row in part)
    yield "window-places", (*code, *rows(windows()))
    yield "film-window", rows(films())
