"""Say how a 200x200 game ended before the program closes.

The standard game plays a short film and returns to its main menu. A 200x200 game has no
menu to return to, and the films need a decoder that current Windows no longer brings. So a
finished game simply vanished, and a defeat looked like a crash. Now a scroll names the
result first and says that the game closes.
"""

from __future__ import annotations

from .native_start import _Body, _hook
from .patch_plan import PatchPlan

LANGUAGE = 0x511130                                     # 0 Polish, 1 English, 2 German.
# The game writes Polish letters in the Mazovia code page and German ones in code page 437.
LETTERS = str.maketrans("ąćęłńóśźżäöüß", "\x86\x8d\x91\x92\xa4\xa2\x9e\xa6\xa7\x84\x94\x81\xe1")
MESSAGE, SCROLL = 0x445360, 2                           # EAX=text, EDX=kind. It waits for a click or a key.
HIDE_POINTER = 0x460F90                                 # The first step of both endings, EAX=pointer.
TEXT_BYTES = 128
# The paper is torn beside the second and third line, so these two stay short. A surrender
# also ends as a defeat. The map may still show the castles then, so no text counts them.
ENDINGS = {
    # name: the call that hides the pointer, its bytes, and the texts by language.
    "victory": (0x451187, "e804fe0000", (
        "Zwycięstwo!\nTwoi wrogowie\nzostali pokonani.\nGra zostanie zamknięta.",
        "Victory!\nAll your enemies\nare defeated.\nThe game will now close.",
        "Sieg!\nAlle deine Feinde\nsind besiegt.\nDas Spiel wird nun beendet.")),
    "defeat": (0x4510F3, "e898fe0000", (
        "Klęska!\nTwoje panowanie\ndobiegło końca.\nGra zostanie zamknięta.",
        "Defeat!\nYour reign\nhas come to an end.\nThe game will now close.",
        "Niederlage!\nDeine Herrschaft\nist zu Ende.\nDas Spiel wird nun beendet.")),
}


def texts(name: str) -> bytes:
    rows = []
    for text in ENDINGS[name][2]:
        row = text.translate(LETTERS).encode("latin-1")
        if len(row) >= TEXT_BYTES:
            raise ValueError("World200 end text is too long")
        rows.append(row.ljust(TEXT_BYTES, b"\0"))
    return b"".join(rows)


def _announce(a: _Body, rows: int) -> None:
    a.emit("60")
    a.ptr("0fb605", LANGUAGE)
    a.emit("83f802 7602 31c0")                          # An unknown language counts as the first.
    a.imm("69c0", TEXT_BYTES)
    a.ptr("05", rows)
    a.imm("ba", SCROLL)
    a.transfer(MESSAGE)
    a.emit("61")
    a.transfer(HIDE_POINTER)


def install(plan: PatchPlan) -> None:
    for name, (site, before, _texts) in ENDINGS.items():
        rows = plan.data(f"world200_{name}_text", texts(name))
        _hook(plan, site, before, lambda a, rows=rows: _announce(a, rows),
              f"Name the {name} on a scroll before the game closes", resume=True)
