"""Separate browsing from playing in the shared Standard and XL dialogs.

The existing ten rows keep their own selection and edit cursor. A confirmed
load freezes the precise pair before the original handler can request an
exit. No label read, cancel or view change can select a different world.
"""
from __future__ import annotations

import struct

from . import native_end, xl_files
from .native_start import _Body, _hook
from .patch_plan import PatchPlan

MAIN, PLAY, SAVE, SECONDARY = range(4)
MENU_ROW, GAME_ROW = 0x5441E0, 0x543D18
GAME_WRITING, GAME_RETURN = 0x543D1C, 0x543D20
MENU_ACCEPTED, MENU_DONE, GAME_DONE = 0x544190, 0x543D78, 0x543D14
ROW_TEXT, CURSOR = 0x543D28, 0x543D24
MOUSE, VISIBLE, HIDE, SHOW = 0x544CD8, 0x544D10, 0x460F90, 0x460EA0
DEVICE, SCREEN, BACKING, COPY = 0x511230, 0x51D4C0, 0x5202E0, 0x4024E0
COLOR, CENTER = 0x40BAE0, 0x40BEE0
ROW_GAME, ROW_MENU = 0x444780, 0x44A140
PITCH, LIFT, HEIGHT = 22, 26, 24
TABS = ((244, 348), (353, 410))
DX, DY = 640, 300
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


def _message(a: _Body, s, texts):
    a.emit("60")
    a.ptr("0fb605", native_end.LANGUAGE)
    a.emit("83f802 7602 31c0")
    a.imm("69c0", native_end.TEXT_BYTES)
    a.ptr("05", texts)
    a.ptr("833d", s["xl_dialog"])
    a.emit("00")
    a.branch("0f84", "menu_message")
    a.ptr("833d", s["xl_dialog"])
    a.emit("03")
    a.branch("0f84", "menu_message")
    a.imm("ba", native_end.SCROLL)
    a.transfer(native_end.MESSAGE)
    a.branch("e9", "message_done")
    a.label("menu_message")
    a.transfer(s["xl_menu_message"])
    a.label("message_done")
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
    _message(a, s, s["xl_load_message"])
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
    _message(a, s, s["xl_save_message"])
    a.transfer(0x444981, "e9")  # skip close and leave the title editable


def _panel(a: _Body, left: int, right: int):
    """Crop the two ends of a blank row from this dialog's own backing.

    ESI holds the top of row zero in the 640x480 page. Sample the next
    row including both separators. Only the destination is in HD coordinates.
    """
    half = (right - left + 1) // 2
    for x, start, end in ((left, 235, 235 + half - 1),
                          (left + half, 420 - (right - left - half), 420)):
        a.imm("8d86", DY - LIFT)
        a.emit("50")
        a.imm("68", x + DX)
        a.emit("8d462c 50")  # source bottom = ESI + 44 inclusive
        a.imm("68", end)
        a.imm("bb", start)
        a.emit("8d4e15 31d2")  # source top = ESI + 21, destination = screen
        a.ptr("a1", BACKING)
        a.transfer(COPY)


def _caption(a: _Body, s, left: int, right: int, index: int | None):
    if index is None:
        # A single, noninteractive badge identifies the Save destination.
        a.ptr("a1", s["xl_view"])
        a.ptr("ba", s["xl_caption_0"])
        a.ptr("b9", s["xl_caption_1"])
        a.emit("85c0 7402 89ca 52 b812000000")
    else:
        a.ptr("68", s["xl_caption_" + str(index)])
        a.ptr("833d", s["xl_view"])
        a.emit(f"{index:02x} b812000000 7405 b815000000")
    a.transfer(COLOR)
    a.imm("b8", left + DX)
    a.imm("ba", right + DX)
    a.imm("8d9e", DY - LIFT + 1)
    a.imm("b9", 3)
    a.transfer(CENTER)  # callee consumes the text pointer


def _draw(a: _Body, s):
    a.emit("60")
    a.ptr("ff35", DEVICE)
    a.ptr("ff35", VISIBLE)
    a.emit("833c2400")
    a.branch("0f84", "paint")
    a.ptr("b8", MOUSE)
    a.transfer(HIDE)
    a.label("paint")
    a.ptr("c705", DEVICE)
    a.absolute(SCREEN, "XL dialog drawing surface")
    a.ptr("a1", s["xl_dialog"])
    a.emit("48 83f801")
    a.imm("be", 155)
    a.emit("7705")
    a.imm("be", 137)
    a.emit("83f801")
    a.branch("0f85", "tabs")
    _panel(a, TABS[0][0], TABS[1][1])
    _caption(a, s, TABS[0][0], TABS[1][1], None)
    a.branch("e9", "restore")
    a.label("tabs")
    for i, (left, right) in enumerate(TABS):
        _panel(a, left, right)
        _caption(a, s, left, right, i)
    a.label("restore")
    a.emit("58 85c0")
    a.branch("0f84", "done")
    a.ptr("b8", MOUSE)
    a.transfer(SHOW)
    a.label("done")
    a.ptr("8f05", DEVICE)
    a.emit("61 c3")


def _hit(a: _Body, s, top: int, dx: int, redraw: int, select: int, miss: int):
    # X is already inside the native horizontal bounds. EDX is the
    # pointer Y after the native shift. Never round a separator to a row.
    a.imm("81ea", top)
    a.imm("81fa", 10 * PITCH - 1)
    a.branch("0f87", "above")
    a.emit("89d0 31d2")
    a.imm("b9", PITCH)
    a.emit("f7f1 83fa15")
    a.transfer(miss, "0f84")
    a.transfer(select, "e9")
    a.label("above")
    a.emit(f"83c2{LIFT:02x} 83fa{HEIGHT:02x}")
    a.transfer(miss, "0f83")
    a.imm("3d", dx + TABS[0][1])
    a.branch("0f86", "standard")
    a.imm("3d", dx + TABS[1][0])
    a.transfer(miss, "0f82")
    a.imm("b8", 1)
    a.branch("e9", "choose")
    a.label("standard")
    a.emit("31c0")
    a.label("choose")
    a.transfer(s["xl_choose_view"])
    a.emit("85c0")
    a.transfer(miss, "0f84")
    a.emit("31d2")
    a.label("next")
    a.emit("89d0 42")
    a.transfer(redraw)
    a.emit("83fa0a")
    a.branch("0f82", "next")
    a.transfer(s["xl_draw_views"])
    a.transfer(miss, "e9")


def _literal_title(a: _Body):
    # An edited title is a literal string, including any percent signs.
    # Enter the same centered renderer after the variadic formatting step.
    a.emit("53 51 52 8b44240c 8b542410 8b5c2414 8b4c2418 ff74241c")
    a.transfer(CENTER)
    a.emit("5a 59 5b")


def _controls(plan: PatchPlan):
    s = plan.symbols
    for index, name in enumerate((b"Standard", b"XL")):
        plan.data("xl_caption_" + str(index), name + b"\0")
    xl_files.function(plan, "draw_views", lambda a: _draw(a, s))

    def paint(a):
        a.transfer(s["xl_draw_views"])
        a.imm("b9", 0x27)

    for va in (0x444EAD, 0x4489DD, 0x44A35D):
        _hook(plan, va, "b927000000", paint,
              "Draw the type selector or Save badge above the original ten rows", resume=True)
    for va, top, dx, row, select, miss, click in (
            (0x444F9C, 137 + DY, DX, ROW_GAME, 0x444FBF, 0x445036, 0x44501C),
            (0x444A0F, 137, 0, ROW_GAME, 0x444A32, 0x444AA0, 0x444A8D),
            (0x448A97, 155 + DY, DX, ROW_MENU, 0x448AB2, 0x448AEE, 0x448AD4),
            (0x44A40E, 155, 0, ROW_MENU, 0x44A424, 0x44A45E, 0x44A444)):
        prior = top + (5 if row == ROW_GAME else 0)
        def hit(a, y=top, shift=dx, draw=row, picked=select, end=miss):
            _hit(a, s, y, shift, draw, picked, end)

        def select_only(a, draw=row, end=miss):
            a.transfer(draw)
            a.transfer(end, "e9")

        _hook(plan, va, "81ea" + struct.pack("<I", prior).hex(), hit,
              "Route each tab or exact painted row and ignore the separators")
        _hook(plan, click, "e8" + struct.pack("<i", row - click - 5).hex(), select_only,
              "A selection change cannot double-click through to another save")
    for va, end in ((0x445165, 0x4451A8), (0x444B5C, 0x444B9F)):
        def delete(a, consume=end):
            a.ptr("8b3d", CURSOR)
            a.ptr("80bf", ROW_TEXT)
            a.emit("00")
            a.transfer(consume, "0f84")
        _hook(plan, va, "8b3d243d5400", delete,
              "Do not move text past the end of a title on Delete", resume=True)
    for va, before in ((0x444866, "e8e578fcff"), (0x44A1EA, "e8611ffcff")):
        _hook(plan, va, before, _literal_title, "Render save names literally in both lists", resume=True)


def install(plan: PatchPlan) -> None:
    s = plan.symbols
    for name in ("mode", "freeze", "frozen_valid", "queue_load", "cancel_load", "marker", "select", "menu_message"):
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
    _controls(plan)
