"""XL-only outcome scrolls at the original free-game ending decisions.

Keep native elimination, survivor checks, turn handoff and menu-return timing.
Standard games and campaigns retain their original presentation paths.
"""

from __future__ import annotations

from .native_end import HIDE_POINTER, LANGUAGE, LETTERS, MESSAGE, SCROLL, TEXT_BYTES
from .native_start import _Body, _body

GAME, MISSION = 0x5202E4, 140017
PLAYER, STRIDE, HUMAN = 140024, 1423, 27
STOP_MUSIC = 0x4418E0
SITES = {0x4510F3: "e898fe0000", 0x451187: "e804fe0000"}
REQUIRED = ("xl_mode", "xl_ready")
TEXTS = {
    "continue": (
        "Klęska!\nTwoje panowanie\ndobiegło końca.\nGra toczy się dalej.",
        "Eliminated!\nYour reign\nhas come to an end.\nThe match continues.",
        "Ausgeschieden!\nDeine Herrschaft\nist zu Ende.\nDas Spiel geht weiter."),
    "eliminated": (
        "Klęska!\nTwoje panowanie\ndobiegło końca.",
        "Eliminated!\nYour reign\nhas come to an end.",
        "Ausgeschieden!\nDeine Herrschaft\nist zu Ende."),
    "defeat": (
        "Klęska!\nTwoje panowanie\ndobiegło końca.\nPowrót do menu głównego.",
        "Defeat!\nYour reign\nhas come to an end.\nReturning to the main menu.",
        "Niederlage!\nDeine Herrschaft\nist zu Ende.\nZurück zum Hauptmenü."),
    "victory": (
        "Zwycięstwo!\nTwoi wrogowie\nzostali pokonani.\nPowrót do menu głównego.",
        "Victory!\nAll your enemies\nare defeated.\nReturning to the main menu.",
        "Sieg!\nAlle deine Feinde\nsind besiegt.\nZurück zum Hauptmenü."),
}


def texts(name: str) -> bytes:
    rows = [text.translate(LETTERS).encode("latin-1") for text in TEXTS[name]]
    if len(rows) != 3 or any(len(row) >= TEXT_BYTES for row in rows):
        raise ValueError("XL outcome requires three bounded localized texts")
    return b"".join(row.ljust(TEXT_BYTES, b"\0") for row in rows)


def _ending(a: _Body, s, *, victory: bool) -> None:
    a.emit("9c 60")
    for name in ("xl_mode", "xl_ready"):
        a.ptr("833d", s[name])
        a.emit("01")
        a.branch("0f85", "native")
    a.ptr("8b35", GAME)
    a.emit("85f6")
    a.branch("0f84", "native")
    a.imm("83be", MISSION)
    a.emit("ff")
    a.branch("0f85", "native")
    if victory:
        a.ptr("b8", s["victory"])
    else:
        # Native elimination has already cleared the defeated player's active bit.
        a.imm("8dbe", PLAYER)
        a.emit("31c9 31d2")
        a.imm("bb", 5)
        a.label("seat")
        a.emit("833f00")
        a.branch("0f84", "next")
        a.emit("42 837f1b00")
        a.branch("0f84", "next")
        a.emit("41")
        a.label("next")
        a.imm("81c7", STRIDE)
        a.emit("4b")
        a.branch("0f85", "seat")
        a.ptr("b8", s["defeat"])
        a.emit("85c9")
        a.branch("0f84", "announce")
        a.ptr("b8", s["eliminated"])
        a.emit("83fa02")
        a.branch("0f82", "announce")
        a.ptr("b8", s["continue"])
    a.label("announce")
    a.ptr("0fb615", LANGUAGE)
    a.emit("83fa02 7602 31d2")  # Unknown language uses Polish.
    a.imm("69d2", TEXT_BYTES)
    a.emit("01d0")
    a.imm("ba", SCROLL)
    # Keep the pointer available during the native modal's dismissal loop.
    a.transfer(MESSAGE)
    a.emit("61 9d")
    a.transfer(HIDE_POINTER)
    a.transfer(STOP_MUSIC)
    # Return through the existing survivor scan or the existing victory epilogue.
    a.transfer(0x4511C0 if victory else 0x451107, "e9")
    a.label("native")
    a.emit("61 9d")
    a.transfer(HIDE_POINTER)
    a.transfer(0x45118C if victory else 0x4510F8, "e9")


def install(plan) -> dict[str, int]:
    """Install after the live-session flow, without changing its lifetime."""
    for name in REQUIRED:
        address = plan.symbols.get(name)
        if type(address) is not int or not 0x400000 <= address <= 0xFFFFFFFB:
            raise ValueError(f"missing or invalid XL ending dependency: {name}")
    for va, expected in SITES.items():
        if plan.read(va, len(bytes.fromhex(expected))) != bytes.fromhex(expected):
            raise ValueError(f"wrong XL ending old bytes at {va:08X}")
    s = {name: plan.symbols[name] for name in REQUIRED}
    for name in TEXTS:
        s[name] = plan.data("xl_end_" + name + "_text", texts(name))
    for va, victory in ((0x4510F3, False), (0x451187, True)):
        body, fixups = _body(lambda a, victory=victory: _ending(a, s, victory=victory))
        plan.hook(va, bytes.fromhex(SITES[va]), body,
                  "Show XL free-game outcomes without changing native survivor or menu timing",
                  fixups=fixups, resume=False)
    return {"xl_end_" + name + "_text": s[name] for name in TEXTS}
