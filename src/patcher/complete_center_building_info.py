"""Match castle information-page Back controls to their 1080p backgrounds."""

import struct

from . import battle_hd_complete_startup_slots as startup
from .complete_center_barracks import DRAW_BUTTONS, local_buttons
from .partial_tile_clip import _Assembler

CODE, LIMIT = 0x630E00, 0x631000
POLL_BUTTONS = 0x419DC0
PAGES = (
    # Page, Back descriptor, initial draw, input dispatch
    ("School", 0x515A90, 0x43D9F8, 0x43DA65),
    ("Smiths", 0x515B10, 0x43DBF8, 0x43DC65),
    ("Hospital", 0x515B90, 0x43DDF8, 0x43DE65),
    ("Workshop", 0x515C10, 0x43DFF8, 0x43E065),
)


def coordinate_edits():
    dx, dy = startup.ORIGIN
    # Each page draws Back onto the local 640x480 art before presenting it.
    # Give this draw a local copy. The native row remains in screen space
    # for the cursor, hover state and pressed/released redraws.
    a = _Assembler(CODE)
    a.code.extend(local_buttons(CODE, 1))
    poll = CODE + len(a.code)

    # These pages leave the local surface active while polling. Scope the
    # primary surface to dispatch, including its synchronous Back callback.
    # Native polling preserves EBX and EDX, and returns its result in EAX.
    a.emit("53 52 e800000000")
    pc = CODE + len(a.code)
    a.emit("5b 8d93")  # EBX = runtime PC, EDX = primary
    a.u32(0x51D4C0 - pc)
    a.emit("ffb3")  # save the previous render target
    a.u32(0x511230 - pc)
    a.emit("8993")
    a.u32(0x511230 - pc)
    a.code.extend(startup._branch(0xE8, CODE + len(a.code), POLL_BUTTONS))
    a.emit("8f83")  # restore it even if the callback changed it
    a.u32(0x511230 - pc)
    a.emit("5a 5b c3")
    code = a.finish()
    if CODE + len(code) > LIMIT:
        raise ValueError("building information adapters exceed reserved padding")

    edits = []
    for page, row, draw, dispatch in PAGES:
        edits.append((row, struct.pack("<II", 39, 426), struct.pack("<II", 39 + dx, 426 + dy),
                      f"Move {page} Back input and feedback to the displayed button."))
        edits.append((draw, startup._branch(0xE8, draw, DRAW_BUTTONS), startup._branch(0xE8, draw, CODE),
                      f"Draw {page} Back on the local surface before centering."))
        edits.append((dispatch, startup._branch(0xE8, dispatch, POLL_BUTTONS), startup._branch(0xE8, dispatch, poll),
                      f"Use the primary surface during {page} Back interaction."))
    edits.append((CODE, bytes(len(code)), code, "Adapt only castle information-page draw and input calls."))
    return tuple(edits)
