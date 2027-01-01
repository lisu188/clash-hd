"""Direct a unit on the centered 1920x1080 board through the hidden test mouse."""

import struct
import time

BOARD, SELECTED = 0x532048, 0x511B58


def turn_banner(g, side):
    """The live side changes each turn. The board's +0x344 holds the original attacker."""
    return bool(g.word(BOARD)) and g.word(0x5202EC) == side and g.word(0x5199D8) == 0x4617A0


def immediate_turn(g, side):
    """Only the new 1080p call and one active human permit a direct handoff."""
    from src.patcher import battle_hd_complete_solo as recipe

    _, calls = recipe.solo.emit(recipe.CODE)
    site, _, target, _ = next(call for call in calls if call[0] == recipe.solo.BATTLE_CALL)
    if g.word(site + 1) != target - site - 5:
        return False
    game = g.word(recipe.solo.GAME)
    if not game:
        return False
    humans = []
    for index in range(5):
        slot = game + 0x222F8 + index * 0x58F
        active = g.word(slot)
        if not active:
            continue
        human = g.word(slot + 27)
        if active != 1 or human not in (0, 1):
            return False
        if human:
            humans.append(index)
    return humans == [side]


def wait_for_turn(g, side, timeout):
    """Require the original card in older builds and shared games, then wait for orders."""
    if not immediate_turn(g, side):
        if not g.until(lambda: turn_banner(g, side), timeout):
            return False
        g.press(1, 0.2, 1.5)
        timeout = 6
    return g.until(lambda: g.word(BOARD) and g.word(0x5202EC) == side
                   and g.word(0x5199D8) == 0x42E8B0 and not g.word(0x532068), timeout)


def cell(g, column, row):
    """Use the native grid, including its narrower variants. The sidebar is outside it."""
    board = g.word(BOARD)
    if not board or g.word(0x5199D8) != 0x42E8B0 or g.word(0x51D4C0) != (1080 << 16 | 1920):
        raise ValueError("a live 1920x1080 battle is required")
    cols, rows = g.word(board + 0x324), g.word(board + 0x320)
    if not (0 <= column < cols <= 20 and 0 <= row < rows <= 7):
        raise ValueError(f"cell {(column, row)} outside the supported board {(cols, rows)}")
    return 896 - 32 * cols + 32 + 64 * column, 540 - 32 * rows + 32 + 64 * row


def fighters(g):
    board = g.word(BOARD)
    if not board:
        return []
    out = []
    for k in range(22):
        data = g.raw(board + 0x354 + 0x1F * k, 10)
        kind = struct.unpack_from("<h", data)[0]
        if kind != -1:
            out.append(dict(k=k, kind=kind, side=data[2], at=(data[4], data[6]), ap=data[8], left=data[9]))
    return out


def move(g, unit, target):
    """Select and order one fighter. A move elsewhere must fail even if AP was spent."""
    board = g.word(BOARD)
    start, end = cell(g, *unit["at"]), cell(g, *target)
    if start == end or not g.aim(*start)[1] or g.word(BOARD) != board or cell(g, *unit["at"]) != start:
        return False, None
    g.press(1, 0.15, 0.8)
    if g.word(BOARD) != board or g.word(SELECTED) != unit["k"] or not g.aim(*end)[1]:
        return False, None
    time.sleep(0.4)
    if g.word(BOARD) != board or g.word(SELECTED) != unit["k"] or cell(g, *target) != end:
        return False, None
    g.press(1, 0.15, 3.0)
    if g.word(BOARD) != board:
        return False, None
    after = next((q for q in fighters(g) if q["k"] == unit["k"]), None)
    reached = (after is not None and after["side"] == unit["side"] and
               after["kind"] == unit["kind"] and after["at"] == target)
    return reached, after
