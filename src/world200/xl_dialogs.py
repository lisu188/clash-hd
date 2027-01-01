"""Separate browsing from playing in the shared Standard and XL dialogs.

The existing ten rows keep their own selection and edit cursor. A confirmed
load freezes the precise pair before the original handler can request an
exit. No label read, cancel or view change can select a different world.
"""
from __future__ import annotations

from . import native_end, xl_files
from .native_start import _Body, _hook
from .patch_plan import PatchPlan

MAIN, PLAY, SAVE, SECONDARY = range(4)
MENU_ROW, GAME_ROW = 0x5441E0, 0x543D18
GAME_WRITING, GAME_RETURN = 0x543D1C, 0x543D20
MENU_ACCEPTED, MENU_DONE, GAME_DONE = 0x544190, 0x543D78, 0x543D14
ROW_TEXT, CURSOR = 0x543D28, 0x543D24
ERRORS = (
    ("Nie można wczytać gry.\nWybierz inny zapis.",
     "Cannot load this game.\nChoose another save.",
     "Spiel nicht lesbar.\nAnderen Spielstand wählen."),
    ("Nie zapisano gry.\nSpróbuj ponownie.",
     "Game not saved.\nPlease try again.",
     "Spiel nicht gespeichert.\nBitte erneut versuchen."),
)


def _store(a: _Body, addr: int, value: int):
    a.ptr("c705", addr)
    a.u32(value)


def _reset(a: _Body, s):
    a.transfer(s["xl_cancel_load"])
    _store(a, s["xl_frozen_valid"], 0)


def _begin(a: _Body, s):
    # EAX=dialog. The layout left by a previous game must not leak into
    # the main menu. An active game's Save and Load both start on its type.
    a.emit("60")
    a.ptr("a3", s["xl_dialog"])
    _reset(a, s)
    a.emit("31d2 48 83f801")
    a.branch("0f87", "menu")
    a.ptr("8b15", s["xl_mode"])
    _store(a, GAME_ROW, -1)
    _store(a, GAME_RETURN, -1)
    a.branch("e9", "set")
    a.label("menu")
    _store(a, MENU_ROW, -1)
    _store(a, MENU_ACCEPTED, 0)
    a.label("set")
    a.ptr("8915", s["xl_view"])
    a.emit("61 c3")


def _choose(a: _Body, s):
    """EAX=type. Return one only for a change that needs repainting."""
    a.emit("60 83f801")
    a.branch("0f87", "fail")
    a.ptr("833d", s["xl_dialog"])
    a.emit("02")
    a.branch("0f84", "fail")
    a.ptr("3b05", s["xl_view"])
    a.branch("0f84", "fail")
    a.ptr("a3", s["xl_view"])
    _reset(a, s)
    a.ptr("833d", s["xl_dialog"])
    a.emit("01")
    a.branch("0f85", "menu")
    _store(a, GAME_ROW, -1)
    _store(a, GAME_RETURN, -1)
    a.branch("e9", "done")
    a.label("menu")
    _store(a, MENU_ROW, -1)
    _store(a, MENU_ACCEPTED, 0)
    a.label("done")
    a.result()


def _message(a: _Body, texts):
    a.emit("60")
    a.ptr("0fb605", native_end.LANGUAGE)
    a.emit("83f802 7602 31c0")
    a.imm("69c0", native_end.TEXT_BYTES)
    a.ptr("05", texts)
    a.imm("ba", native_end.SCROLL)
    a.transfer(native_end.MESSAGE)
    a.emit("61")


def _confirm(a: _Body, s):
    """Both native OK handlers call this before setting their close flag."""
    a.emit("60")
    _reset(a, s)
    a.emit("83f809")
    a.branch("0f87", "fail")
    a.ptr("833d", s["xl_dialog"])
    a.emit("02")
    a.branch("0f84", "fail")
    a.ptr("8b15", s["xl_view"])
    a.transfer(s["xl_freeze"])
    a.emit("85c0")
    a.branch("0f84", "error")
    a.emit("8b44241c")
    a.transfer(s["xl_queue_load"])
    a.emit("85c0")
    a.branch("0f85", "accepted")
    a.label("error")
    _reset(a, s)
    _message(a, s["xl_load_message"])
    a.branch("e9", "fail")
    a.label("accepted")
    a.result()


def _label(a: _Body, s):
    a.emit("60 fc 89d7")
    a.ptr("8b15", s["xl_view"])
    a.transfer(s["xl_select"])
    a.emit("83f801")
    a.branch("0f85", "empty")
    a.ptr("be", s["xl_marker"])
    a.copy(16)
    a.emit("c60700 61 31c0 c3")
    a.label("empty")
    a.emit("c707 2d2d2d00 61 31c0 c3")


def _any(a: _Body, s):
    a.emit("60 31d2")
    a.label("mode")
    a.emit("31c9")
    a.label("row")
    a.emit("89c8")
    a.transfer(s["xl_select"])
    a.emit("83f801")
    a.branch("0f84", "found")
    a.emit("41 83f90a")
    a.branch("0f82", "row")
    a.emit("42 83fa02")
    a.branch("0f82", "mode")
    a.branch("e9", "fail")
    a.label("found")
    a.result()


def _save(a: _Body, s):
    a.transfer(0x4443E0)
    a.emit("85c0")
    a.transfer(0x4449A4, "0f85")
    _message(a, s["xl_save_message"])
    a.transfer(0x444981, "e9")  # skip close and leave the title editable


def install(plan: PatchPlan) -> None:
    s = plan.symbols
    for name in ("mode", "freeze", "frozen_valid", "queue_load", "cancel_load", "marker", "select"):
        if "xl_" + name not in s:
            raise ValueError(f"missing XL dialog dependency: {name}")
    for name in ("dialog", "view"):
        plan.data("xl_" + name, bytes(4))
    for name, rows in zip(("load", "save"), ERRORS, strict=True):
        encoded = [row.translate(native_end.LETTERS).encode("latin-1") for row in rows]
        if any(len(row) >= native_end.TEXT_BYTES for row in encoded):
            raise ValueError("XL dialog message too long")
        plan.data("xl_" + name + "_message", b"".join(row.ljust(native_end.TEXT_BYTES, b"\0") for row in encoded))
    xl_files.function(plan, "begin_dialog", lambda a: _begin(a, s))
    xl_files.function(plan, "choose_view", lambda a: _choose(a, s))

    def open_game(a):
        a.ptr("890d", GAME_WRITING)
        a.emit("50 8d4101")
        a.transfer(s["xl_begin_dialog"])
        a.emit("58")

    _hook(plan, 0x444DCD, "890d1c3d5400", open_game,
          "Begin on the active type and discard any canceled load", resume=True)
    for va, before, dialog in ((0x448964, "893de0415400", MAIN), (0x44A2E5, "8915e0415400", SECONDARY)):
        def open_menu(a, kind=dialog):
            a.emit("50")
            a.imm("b8", kind)
            a.transfer(s["xl_begin_dialog"])
            a.emit("58")
        _hook(plan, va, before, open_menu, "Initialize the two Load views with no highlighted row", resume=True)

    def cancel(a):
        _reset(a, s)
        a.ptr("8915", GAME_RETURN)

    _hook(plan, 0x444930, "8915203d5400", cancel, "Discard the previous selection on Cancel", resume=True)
    _hook(plan, 0x4446A0, "515283ec64", lambda a: _any(a, s),
          "Offer Load if either set of ten rows has a completed save")
    _hook(plan, 0x4446E0, "565783ec64", lambda a: _label(a, s),
          "Read the selected type's latest private label with a separate terminator")
    _hook(plan, 0x444750, "5283ec6489e2", lambda a: _confirm(a, s),
          "Freeze the selected row before closing either Load dialog")
    _hook(plan, 0x44499F, "e83cfaffff", lambda a: _save(a, s),
          "Report failed writes without closing Save or discarding the edited title")
