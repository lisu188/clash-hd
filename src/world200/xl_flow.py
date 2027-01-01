"""Bounded native session flow for the experimental Standard/XL menu build.

This module installs no map, file or picker policy. The authenticated builder
provides a layout switch, an XL constructor and a loader for a frozen file pair.
All entry points use the original Watcom register convention. See XL_FLOW.md.
"""

from __future__ import annotations

import struct

from src.patcher import complete_center_pages as pages
from .native_end import LETTERS
from .native_start import _Body, _body
from . import xl_notice

INITIALIZE, PLAY, SCENARIO, CAMPAIGN = 0x40B640, 0x40B660, 0x44D250, 0x460370
GAME, SELECTED_MAP, NATIVE_PENDING = 0x5202E4, 0x5441D8, 0x511B64
PALETTE, MINIMAP, MISSION = 0x5202F4, 0x52334C, 140017
UNLOAD, DESTROY_MINIMAP, RESET_RULES = 0x40B020, 0x40D430, 0x451E20
EPILOGUE = 0x40BAAF

# Whole instruction spans from the authenticated 81804ba8 Complete HD parent.
# No direct CLI startup is changed: the integrated launcher enters the menu.
SITES = {
    0x447BF1: "8b15783d5400",                     # main menu after palette/cursor
    0x44819C: "e89f34fcff",                       # New Game: initialize
    0x448217: "e834500000e83f34fcff",             # setup, PlayGame
    0x449B5C: "e8df1afcff",                       # secondary New: initialize
    0x449BD8: "e873360000e87e1afcff",             # secondary setup, PlayGame
    0x448B61: "e8da2afcff",                       # main Load: initialize
    0x448B6F: "e81cb9ffffe8e72afcff",             # load, PlayGame
    0x44A4F3: "e84811fcff",                       # secondary Load: initialize
    0x44A4FA: "e8919fffffe85c11fcff",             # load, PlayGame
    0x4603B2: "e889b2faff",                       # campaign: initialize
    0x4603DF: "e87cb2faff",                       # campaign: PlayGame
    0x40BAB6: "e885fbffff",                       # recursive reload entry
    0x40BACC: "8d4301e89c480500",                 # recursive next mission
}
REQUIRED = ("xl_mode", "xl_switch_layout", "xl_create_game", "xl_load_pair")
ERROR_TEXTS = (
    "Nie można otworzyć gry.\nPowrót do menu głównego.",
    "The game could not be opened.\nReturning to the main menu.",
    "Das Spiel konnte nicht geöffnet werden.\nZurück zum Hauptmenü.",
)


def _store(a: _Body, address: int, value: int) -> None:
    a.ptr("c705", address)
    a.u32(value)


def _result(a: _Body, value: int) -> None:
    a.emit("61")
    a.imm("b8", value)
    a.emit("c3")


def _cancel(a: _Body, s) -> None:
    for name in ("pending_slot", "pending_mode"):
        _store(a, s[name], -1)
    a.emit("c3")


def _queue(a: _Body, s) -> None:
    # Validate both unsigned ranges before changing either part of a request.
    a.emit("83f809")
    a.branch("0f87", "fail")
    a.emit("83fa01")
    a.branch("0f87", "fail")
    a.ptr("a3", s["pending_slot"])
    a.ptr("8915", s["pending_mode"])
    a.emit("b801000000 c3")
    a.label("fail")
    a.emit("31c0 c3")


def _release(a: _Body, s) -> None:
    a.emit("60")
    a.ptr("833d", s["phase"])
    a.emit("00")
    a.branch("0f84", "done")
    # Consume ownership before calling destructors, making repeated recovery safe.
    _store(a, s["phase"], 0)
    _store(a, s["ready"], 0)
    a.transfer(DESTROY_MINIMAP)  # The native routine guards a null surface.
    _store(a, MINIMAP, 0)       # Neither native destructor clears this pointer.
    a.transfer(UNLOAD)
    _store(a, PALETTE, 0)
    a.transfer(RESET_RULES)
    a.label("done")
    a.emit("61 c3")


def _menu(a: _Body, s) -> None:
    a.emit("60")
    for address in (s["ready"], s["next_mission"], NATIVE_PENDING, 0x511B58):
        _store(a, address, 0 if address == s["ready"] else -1)
    for address in (0x5202F8, 0x5202FC, 0x520300, 0x520304):
        _store(a, address, 0)
    a.transfer(s["cancel_load"])
    a.ptr("a1", GAME)
    a.emit("85c0")
    a.branch("0f84", "done")
    # The pending-load branch skips 40BA83. Restore the retained menu explicitly.
    a.transfer(pages.STEP["put-back"])
    a.ptr("a1", GAME)
    a.imm("c780", MISSION)
    a.u32(-1)
    a.label("done")
    a.emit("61 c3")


def _recover(a: _Body, s) -> None:
    a.emit("60")
    a.transfer(s["release_partial"])
    a.transfer(s["finish_menu"])
    _store(a, s["error"], 1)
    _store(a, s["notice_pending"], 1)
    _result(a, 0)


def _menu_notice(a: _Body, s) -> None:
    # Start/load callers have already faded out. The native menu must reload
    # its palette and present its cursor before the error scroll can be seen.
    a.emit("9c 60")
    a.ptr("833d", s["notice_pending"])
    a.emit("01")
    a.branch("0f85", "done")
    _store(a, s["notice_pending"], 0)
    a.ptr("0fb605", 0x511130)
    a.emit("83f802 7602 31c0")
    a.imm("69c0", 128)
    a.ptr("05", s["error_text"])
    a.transfer(s["menu_message"])
    a.label("done")
    a.emit("61 9d c3")


def _initialize(a: _Body, s) -> None:
    a.emit("60 83f801")
    a.branch("0f87", "fail")
    a.ptr("833d", s["phase"])
    a.emit("00")
    a.branch("0f85", "fail")
    a.transfer(s["switch_layout"])
    a.emit("85c0")
    a.branch("0f84", "fail")
    _store(a, s["ready"], 0)
    _store(a, s["error"], 0)
    _store(a, s["notice_pending"], 0)
    _store(a, s["new_failed"], 0)
    # Native PlayGame frees these but leaves their addresses in the globals.
    _store(a, PALETTE, 0)
    _store(a, MINIMAP, 0)
    a.transfer(INITIALIZE)
    _store(a, s["phase"], 1)
    _result(a, 1)
    a.label("fail")
    _result(a, 0)


def _load(a: _Body, s) -> None:
    a.emit("60 83f809")
    a.branch("0f87", "fail")
    a.ptr("3b05", s["pending_slot"])
    a.branch("0f85", "fail")
    a.ptr("a1", s["pending_mode"])
    a.emit("83f801")
    a.branch("0f87", "fail")
    a.transfer(s["initialize"])
    a.emit("85c0")
    a.branch("0f84", "fail")
    a.ptr("a1", s["pending_slot"])
    a.ptr("8b15", s["pending_mode"])
    _store(a, s["phase"], 2)
    a.transfer(s["load_pair"])
    a.emit("85c0")
    a.branch("0f84", "fail")
    a.transfer(s["cancel_load"])
    _store(a, NATIVE_PENDING, -1)
    _result(a, 1)
    a.label("fail")
    a.transfer(s["recover"])
    _result(a, 0)


def _run(a: _Body, s) -> None:
    a.emit("60")
    a.ptr("833d", s["running"])
    a.emit("00")
    a.branch("0f85", "done")
    _store(a, s["running"], 1)
    a.label("play")
    a.ptr("833d", s["phase"])
    a.emit("02")
    a.branch("0f85", "fail")
    _store(a, s["next_mission"], -1)
    _store(a, s["ready"], 1)
    a.transfer(PLAY)
    # Every supported native exit has released its world before returning here.
    for address in (s["phase"], s["ready"], PALETTE, MINIMAP):
        _store(a, address, 0)
    a.ptr("a1", NATIVE_PENDING)
    a.emit("83f8ff")
    a.branch("0f84", "campaign")
    a.transfer(s["load"])
    a.emit("85c0")
    a.branch("0f85", "play")
    a.branch("e9", "exit")
    a.label("campaign")
    a.ptr("a1", s["next_mission"])
    a.emit("83f8ff")
    a.branch("0f84", "exit")
    a.emit("83f813")
    a.branch("0f87", "fail")
    # The campaign Play adapter returns without recursion while running is set.
    a.transfer(CAMPAIGN)
    a.ptr("833d", s["phase"])
    a.emit("02")
    a.branch("0f84", "play")
    a.branch("e9", "exit")  # The campaign initializer already recovered.
    a.label("fail")
    a.transfer(s["recover"])
    a.label("exit")
    a.transfer(s["cancel_load"])
    _store(a, s["running"], 0)
    a.label("done")
    _result(a, 0)  # PlayGame's original result is zero, not a success Boolean.


def _new_prepare(a: _Body, s, *, standard_only=False) -> None:
    a.emit("60")
    _store(a, s["new_failed"], 0)
    a.transfer(s["cancel_load"])
    a.ptr("a1", SELECTED_MAP)
    a.emit("83f813" if standard_only else "83f815")
    a.branch("0f87", "fail")
    a.emit("83f814 0f93c0 0fb6c0")
    a.transfer(s["initialize"])
    a.emit("85c0")
    a.branch("0f85", "done")
    a.label("fail")
    _store(a, s["new_failed"], 1)
    a.transfer(s["recover"])
    a.label("done")
    a.emit("61 c3")


def _new_game(a: _Body, s) -> None:
    a.emit("60")
    a.ptr("833d", s["phase"])
    a.emit("01")
    a.branch("0f85", "done")  # The prepare step already recovered and reported.
    a.emit("83f815")
    a.branch("0f87", "fail")
    a.ptr("3b05", SELECTED_MAP)
    a.branch("0f85", "fail")
    _store(a, s["phase"], 2)
    a.emit("83f814")
    a.branch("0f83", "xl")
    a.ptr("833d", s["mode"])
    a.emit("00")
    a.branch("0f85", "fail")
    a.transfer(SCENARIO)
    # Standard returns the first active record's offset; zero is a valid result.
    a.branch("e9", "success")
    a.label("xl")
    a.ptr("833d", s["mode"])
    a.emit("01")
    a.branch("0f85", "fail")
    a.transfer(s["create_game"])
    a.emit("85c0")
    a.branch("0f84", "fail")
    a.label("success")
    _store(a, s["new_failed"], 0)
    a.emit("8b44241c")
    a.ptr("a3", s["last_map"])
    a.transfer(s["run"])
    a.branch("e9", "done")
    a.label("fail")
    _store(a, s["new_failed"], 1)
    a.transfer(s["recover"])
    a.label("done")
    _result(a, 0)  # Match the displaced final PlayGame call, including failures.


def _load_and_play(a: _Body, s) -> None:
    a.emit("60")
    a.transfer(s["load"])
    a.emit("85c0")
    a.branch("0f84", "done")
    a.transfer(s["run"])
    a.label("done")
    _result(a, 0)


def _campaign_init(a: _Body, s) -> None:
    a.emit("60 31c0")
    a.transfer(s["initialize"])
    a.emit("85c0")
    a.branch("0f84", "fail")
    a.emit("61")
    a.transfer(0x4603B7, "e9")
    a.label("fail")
    a.transfer(s["recover"])
    a.emit("61")
    a.transfer(0x4603E4, "e9")  # The campaign's own balanced epilogue.


def _campaign_play(a: _Body, s) -> None:
    _store(a, s["phase"], 2)
    a.ptr("833d", s["running"])
    a.emit("00")
    a.branch("0f85", "done")
    a.transfer(s["run"])
    a.label("done")
    a.emit("c3")


def install(plan) -> dict[str, int]:
    """Install on a checked PatchPlan after the four REQUIRED symbols exist."""
    for name in REQUIRED:
        address = plan.symbols.get(name)
        if type(address) is not int or not 0x400000 <= address <= 0xFFFFFFFB:
            raise ValueError(f"missing or invalid XL flow dependency: {name}")
    for va, expected in SITES.items():
        if plan.read(va, len(bytes.fromhex(expected))) != bytes.fromhex(expected):
            raise ValueError(f"wrong XL flow old bytes at {va:08X}")
    restoration = pages._call(0x40BA83, "8b98f1220200", pages.STEP["put-back"], "menu")[2]
    if plan.read(0x40BA83, len(restoration)) != restoration:
        raise ValueError("XL flow requires the Complete HD menu restoration")
    s = {name.removeprefix("xl_"): plan.symbols[name] for name in REQUIRED}
    s["menu_message"] = xl_notice.install(plan)
    for name, value in (("pending_slot", -1), ("pending_mode", -1), ("last_map", 20),
                        ("phase", 0), ("ready", 0), ("running", 0),
                        ("next_mission", -1), ("error", 0), ("notice_pending", 0),
                        ("new_failed", 0)):
        s[name] = plan.data("xl_" + name, struct.pack("<I", value & 0xFFFFFFFF))
    rows = [text.translate(LETTERS).encode("latin-1") for text in ERROR_TEXTS]
    if any(len(row) >= 128 for row in rows):
        raise ValueError("XL flow error text is too long")
    s["error_text"] = plan.data("xl_error_text", b"".join(row.ljust(128, b"\0") for row in rows))
    for name, emit in (("cancel_load", _cancel), ("queue_load", _queue),
                       ("release_partial", _release), ("finish_menu", _menu),
                       ("recover", _recover), ("menu_notice", _menu_notice),
                       ("initialize", _initialize),
                       ("load", _load), ("run", _run),
                       ("new_prepare", _new_prepare), ("new_game", _new_game),
                       ("secondary_prepare", lambda a, s: _new_prepare(a, s, standard_only=True)),
                       ("load_and_play", _load_and_play), ("campaign_play", _campaign_play)):
        body, fixups = _body(lambda a, emit=emit: emit(a, s))
        s[name] = plan.code("xl_" + name, body, fixups=fixups)

    def hook(va, emit, *, resume=True):
        body, fixups = _body(emit)
        plan.hook(va, bytes.fromhex(SITES[va]), body,
                  "Route the integrated Standard/XL session through a bounded lifecycle",
                  fixups=fixups, resume=resume)

    for va, name in ((0x44819C, "new_prepare"), (0x448217, "new_game"),
                     (0x449B5C, "secondary_prepare"), (0x449BD8, "new_game"),
                     (0x448B6F, "load_and_play"), (0x44A4FA, "load_and_play"),
                     (0x4603DF, "campaign_play")):
        hook(va, lambda a, name=name: a.transfer(s[name]))

    def notice(a):
        a.transfer(s["menu_notice"])
        a.ptr("8b15", 0x543D78)

    hook(0x447BF1, notice)
    for va in (0x448B61, 0x44A4F3):
        plan.edit(va, bytes.fromhex(SITES[va]), b"\x90" * 5,
                  "Defer load initialization until the frozen request's layout is selected")
    hook(0x4603B2, lambda a: _campaign_init(a, s), resume=False)
    hook(0x40BAB6, lambda a: a.transfer(EPILOGUE, "e9"), resume=False)

    def next_mission(a):
        a.emit("8d4301")
        a.ptr("a3", s["next_mission"])
        a.transfer(EPILOGUE, "e9")

    hook(0x40BACC, next_mission, resume=False)
    return {"xl_" + name: address for name, address in s.items()}
