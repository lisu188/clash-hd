"""Dim the adventure map while the centered Lead / Auto prompt owns the screen."""

from . import complete_center_pages as cursor, complete_center_window as window

bg = window.bg
CODE = window.LIMIT - 512
TOKEN = window.LEFT + 4
SHOW, CLOSE = 0x41C94D, 0x41CFE5


def emit():
    a = bg._Code(CODE)
    a.label("show_choice")
    a.native(cursor.HIDE)
    a.save()
    # The caller saved its renderer at ESP+0xe4. CALL, PUSHFD and PUSHAD
    # add 40 bytes. A battle or another modal must never supply the map.
    a.ref("8d85", bg.MAP_OWNER)
    a.emit("398424 0c010000")
    a.branch("0f85", "shown")
    a.branch("e8", "map")
    a.emit("85c0")
    a.branch("0f84", "shown")
    a.ref("8985", TOKEN)
    a.store(bg.ACTIVE, 2)  # palette translation without a castle frame
    a.snapshot()
    a.ref("8db5", bg.SOURCE)
    a.native(bg.emit()[1]["translate"])
    a.ref("8db5", bg.SHADED)
    a.ref("8bbd", bg.BUFFER)
    a.copy(bg.PIXELS)
    a.ref("8b85", bg.HEADER)
    a.native(bg.PUBLISH)
    a.emit("fc")
    a.restore()
    a.store(bg.READY, 0)
    a.store(bg.ACTIVE, 0)
    a.label("shown")
    a.emit("619dc3")

    # Native dismissal only restores the parchment rectangle. Present the
    # current map before SHOW takes the new backing for the mouse pointer.
    a.label("close_choice")
    a.save()
    a.ref("8d85", bg.MAP_OWNER)
    a.ref("3985", bg.RENDERER)
    a.branch("0f85", "closed")
    a.branch("e8", "map")
    a.emit("85c0")
    a.branch("0f84", "closed")
    a.ref("3b85", TOKEN)
    a.branch("0f85", "closed")
    a.emit("8b5004")
    a.ref("3b95", bg.BUFFER)
    a.branch("0f85", "closed")
    a.native(bg.PUBLISH)
    a.label("closed")
    a.store(TOKEN, 0)
    a.emit("619d")
    a.native(cursor.SHOW, 0xE9)

    a.label("map")
    a.check(bg.ACTIVE, 0, "invalid")
    a.check(window.BOARD, 0, "invalid")
    window._surface(a, "invalid")
    a.emit("c3")
    a.label("invalid")
    a.emit("31c0c3")
    code = a.finish()
    if (window.CODE + len(window.emit()[0]) > CODE or CODE + len(code) > window.LIMIT
            or a.relocations or TOKEN + 4 > window.trim.PAINT):
        raise ValueError("unexpected battle prompt code or storage extent")
    return code, {name: a.address(name) for name in a.labels}


def edits():
    code, entries = emit()
    return (
        (CODE, bytes(len(code)), code, "Shade just the current map while choosing how to fight."),
        (SHOW, bg._branch(SHOW, cursor.HIDE), bg._branch(SHOW, entries["show_choice"]),
         "Hide the pointer before showing the shaded map under Lead and Auto."),
        (CLOSE, bg._branch(CLOSE, cursor.SHOW), bg._branch(CLOSE, entries["close_choice"]),
         "Restore the live map on dismissal before the pointer returns."),
    )
