"""Show adventure notices on the same shaded map as the battle choice."""

from . import complete_center_choice as choice

bg, cursor = choice.bg, choice.cursor
# Leave the Solo and End Turn adapters at the end of the section intact.
CODE = 0x5ACC00
# First HIDE, final SHOW and the saved renderer relative to ESP before HIDE.
SITES = (
    (0x4453C8, 0x4458A8, 0x04),
    (0x4464FA, 0x44689E, 0xB4),
    (0x446963, 0x446C64, 0xAC),
    (0x446FAA, 0x4472D6, 0xB8),
)


def emit():
    a = bg._Code(CODE)
    entries = choice.emit()[1]
    for show, _, saved in SITES:
        # The existing prompt reads the previous renderer at caller ESP+0xe4.
        # Allow for our return address. LEA leaves the cursor flags intact.
        pad = 0xE4 - 4 - saved
        if not 0 < pad < 256 or pad % 4:
            raise ValueError("unexpected notice stack layout")
        a.label(f"show_{show:x}")
        a.emit("8da424")
        a.u32(-pad & 0xFFFFFFFF)
        a.branch("e8", "open_notice")
        a.emit("8da424")
        a.u32(pad)
        a.emit("c3")

    a.label("open_notice")
    a.save()
    a.check(choice.TOKEN, 0, "nested")
    a.emit("619d")
    a.native(entries["show_choice"], 0xE9)
    a.label("nested")
    a.emit("619d")
    a.native(cursor.HIDE, 0xE9)

    # Nested dialogs return to their parent. Leave its snapshot intact.
    a.label("close_notice")
    a.save()
    a.ref("8d85", bg.MAP_OWNER)
    a.ref("3985", bg.RENDERER)
    a.branch("0f85", "resume")
    a.emit("619d")
    a.native(entries["close_choice"], 0xE9)
    a.label("resume")
    a.emit("619d")
    a.native(cursor.SHOW, 0xE9)

    code = a.finish()
    if (choice.window.CODE + len(choice.window.emit()[0]) > CODE
            or CODE + len(code) > choice.CODE - 1024 or a.relocations):
        raise ValueError("unexpected notice adapter extent")
    return code, {name: a.address(name) for name in a.labels}


def edits():
    code, entries = emit()
    yield CODE, bytes(len(code)), code, "Adapt the four notice layouts to the shaded map."
    for show, close, _ in SITES:
        yield (show, bg._branch(show, cursor.HIDE), bg._branch(show, entries[f"show_{show:x}"]),
               "Shade a live adventure map before drawing the original parchment.")
        yield (close, bg._branch(close, cursor.SHOW), bg._branch(close, entries["close_notice"]),
               "Present the current map before restoring the pointer.")
