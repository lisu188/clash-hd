"""Append two XL maps to the original main-menu New Game picker.

Keep the original row drawing, fonts, player controls and start button. The
shared secondary picker stays Standard-only. This installer exposes no recipe.
"""

from __future__ import annotations

from .native_start import _Body, _body

SELECTED, SCROLL, NAME_EDIT = 0x5441D8, 0x5441DC, 0x544198
NAMES, DRAW, PRESS = 0x5183D8, 0x449330, 0x419ED0
CONTROLLERS, PLAYER_NAMES, ACCEPTED = 0x544188, 0x5441A0, 0x544190
REQUIRED = ("xl_last_map", "xl_new_failed")
XL_NAMES = ("Valdoren XL", "Kharadan XL")
ROWS, STANDARD_COUNT, COUNT = 11, 20, 22

# Whole instruction spans from the authenticated 81804ba8 Complete HD parent.
SITES = {
    0x447EE9: "892dd8415400a398415400b810100000892ddc415400",
    0x44814B: "b8d84c5400",                  # main picker closes
    0x44957D: "8915d8415400",                # secondary picker opens
    0x449396: "83f9147d30",                  # row count and skip branch
    0x4493AD: "a1dc41540001f06bc00d05d8835100",  # selected row's name
    0x448112: "a3d8415400",                  # main inline selection
    0x449483: "a3d8415400",                  # shared callback selection
    0x449793: "a3d8415400",                  # secondary inline selection
    0x4494B0: "52e81a0afdff",                # scroll down
    0x4494E0: "52e8ea09fdff",                # scroll up
}


def _store(a: _Body, address: int, value: int) -> None:
    a.ptr("c705", address)
    a.u32(value)


def _limit(a: _Body, active: int, *, count: bool) -> None:
    """Set EAX to the shared picker's current row count or maximum scroll."""
    a.imm("b8", STANDARD_COUNT if count else STANDARD_COUNT - ROWS)
    a.ptr("833d", active)
    a.emit("01")
    a.branch("0f85", "limit")
    a.imm("b8", COUNT if count else COUNT - ROWS)
    a.label("limit")


def _open(a: _Body, s) -> None:
    a.emit("9c 60 fc")
    # Native opening has just reset controllers and assigned random names.
    # Restore a failed XL attempt once, independently of the remembered map.
    a.ptr("833d", s["new_failed"])
    a.emit("01")
    a.branch("0f85", "defaults")
    a.ptr("833d", s["retry_valid"])
    a.emit("01")
    a.branch("0f85", "defaults")
    for source, target, size in ((s["retry"], CONTROLLERS, 5),
                                 (s["retry"] + 5, PLAYER_NAMES, 55)):
        a.ptr("be", source)
        a.ptr("bf", target)
        a.copy(size)
    a.label("defaults")
    _store(a, s["retry_valid"], 0)
    _store(a, s["new_failed"], 0)
    a.ptr("a1", s["last_map"])
    a.emit("83f815")
    a.branch("0f86", "valid")
    a.imm("b8", STANDARD_COUNT)
    a.label("valid")
    a.ptr("a3", SELECTED)
    a.emit("83f814")
    a.branch("0f83", "xl")
    a.emit("83e80a")
    a.branch("0f89", "top")
    a.emit("31c0")
    a.branch("e9", "top")
    a.label("xl")
    a.imm("b8", COUNT - ROWS)
    a.label("top")
    a.ptr("a3", SCROLL)
    _store(a, s["active"], 1)
    a.emit("61 9d c3")


def _remember(a: _Body, s) -> None:
    a.emit("9c 60 fc")
    _store(a, s["retry_valid"], 0)
    a.ptr("833d", ACCEPTED)
    a.emit("01")
    a.branch("0f85", "done")
    a.ptr("a1", SELECTED)
    a.emit("83e814 83f801")
    a.branch("0f87", "done")
    for source, target, size in ((CONTROLLERS, s["retry"], 5),
                                 (PLAYER_NAMES, s["retry"] + 5, 55)):
        a.ptr("be", source)
        a.ptr("bf", target)
        a.copy(size)
    _store(a, s["retry_valid"], 1)
    a.label("done")
    a.emit("61 9d c3")


def _name(a: _Body, s) -> None:
    a.emit("83f814")
    a.branch("0f82", "standard")
    a.emit("83f815")
    a.branch("0f87", "invalid")
    a.ptr("833d", s["active"])
    a.emit("01")
    a.branch("0f85", "invalid")
    a.emit("83e814 6bc00d")
    a.ptr("05", s["names"])
    a.emit("c3")
    a.label("standard")
    a.emit("6bc00d")
    a.ptr("05", NAMES)
    a.emit("c3")
    a.label("invalid")
    a.ptr("b8", s["empty"])
    a.emit("c3")


def _select(a: _Body, s) -> None:
    # Unsigned bounds reject negative IDs before touching the selected map.
    a.emit("51 52 89c1")
    _limit(a, s["active"], count=True)
    a.emit("39c1")
    a.branch("0f83", "invalid")
    a.emit("83e80b")
    a.ptr("8b15", SCROLL)
    a.emit("39c2")
    a.branch("0f87", "invalid")
    a.emit("39d1")
    a.branch("0f82", "invalid")
    a.emit("89c8 29d0 83f80a")
    a.branch("0f87", "invalid")
    a.emit("89c8")
    a.ptr("a3", SELECTED)
    a.emit("5a 59 c3")
    a.label("invalid")
    a.imm("b8", -1)
    a.emit("5a 59 c3")


def _scroll(a: _Body, s, down: bool) -> None:
    a.emit("60")
    a.transfer(PRESS)
    _limit(a, s["active"], count=False)
    a.ptr("8b15", SCROLL)
    a.emit("39c2")
    a.branch("0f87", "write")  # Invalid top, including negative: clamp to max.
    if down:
        a.branch("0f84", "write")
        a.emit("8d4201")
    else:
        a.emit("89d0 85c0")
        a.branch("0f84", "write")
        a.emit("48")
    a.label("write")
    a.ptr("a3", SCROLL)
    a.transfer(DRAW)
    a.emit("61 c3")


def install(plan) -> dict[str, int]:
    """Install after xl_flow; leave the original map-name table in place."""
    for name in REQUIRED:
        value = plan.symbols.get(name)
        if type(value) is not int or not 0x400000 <= value <= 0xFFFFFFFB:
            raise ValueError("missing or invalid XL picker dependency: " + name)
    for va, expected in SITES.items():
        if plan.read(va, len(bytes.fromhex(expected))) != bytes.fromhex(expected):
            raise ValueError(f"wrong XL picker old bytes at {va:08X}")
    names = [name.encode("ascii") for name in XL_NAMES]
    if len(names) != 2 or any(len(name) >= 13 for name in names):
        raise ValueError("XL picker requires two bounded map names")
    s = {name.removeprefix("xl_"): plan.symbols[name] for name in REQUIRED}
    s["active"] = plan.data("xl_picker_active", bytes(4))
    s["retry_valid"] = plan.data("xl_picker_retry_valid", bytes(4))
    s["retry"] = plan.data("xl_picker_retry", bytes(60))
    s["names"] = plan.data("xl_picker_names", b"".join(name.ljust(13, b"\0") for name in names))
    s["empty"] = s["names"] + 12
    for name, emit in (("open", _open), ("remember", _remember),
                       ("name", _name), ("select", _select)):
        body, fixups = _body(lambda a, emit=emit: emit(a, s))
        s[name] = plan.code("xl_picker_" + name, body, fixups=fixups)

    def hook(va, emit, *, resume=True):
        body, fixups = _body(emit)
        plan.hook(va, bytes.fromhex(SITES[va]), body,
                  "Extend the main New Game picker while bounding its shared Standard dialog",
                  fixups=fixups, resume=resume)

    def opening(a):
        a.transfer(s["open"])
        a.ptr("a3", NAME_EDIT)
        a.imm("b8", 0x1010)

    hook(0x447EE9, opening)

    def close(a):
        a.transfer(s["remember"])
        _store(a, s["active"], 0)
        a.ptr("b8", 0x544CD8)

    hook(0x44814B, close)

    def secondary(a):
        _store(a, s["active"], 0)
        a.ptr("8915", SELECTED)

    hook(0x44957D, secondary)

    def row_bound(a):
        a.emit("50")
        _limit(a, s["active"], count=True)
        a.emit("39c1 58")
        a.branch("0f83", "skip")
        a.transfer(0x44939B, "e9")
        a.label("skip")
        a.transfer(0x4493CB, "e9")

    hook(0x449396, row_bound, resume=False)

    def row_name(a):
        a.ptr("a1", SCROLL)
        a.emit("01f0")
        a.transfer(s["name"])

    hook(0x4493AD, row_name)

    for va, rejected in ((0x448112, 0x448132), (0x449483, 0x449480),
                         (0x449793, 0x4497B3)):
        def selection(a, rejected=rejected, va=va):
            a.transfer(s["select"])
            a.emit("83f8ff")
            a.branch("0f85", "accepted")
            a.transfer(rejected, "e9")
            a.label("accepted")
            a.transfer(va + 5, "e9")
        hook(va, selection, resume=False)

    for va, down in ((0x4494B0, True), (0x4494E0, False)):
        hook(va, lambda a, down=down: _scroll(a, s, down), resume=False)
    return {"xl_picker_" + name: address for name, address in s.items()
            if "xl_" + name not in REQUIRED}
