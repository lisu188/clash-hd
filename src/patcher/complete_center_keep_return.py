"""Repaint the map as its own renderer when the player leaves a Keep.

A Keep opens as a small window on the map, without a canvas. While it is open its own
redraw routine 0x440BB0 is the active renderer, and it still is during the one repaint
that takes the window away. The HD painter serves only the map renderer 0x40AD40, so
its native fallback ran. It drew parts of the frame again in the wrong place and
wiped all but the last 24 rows of the action buttons.

The castle click layer already claims the map for one repaint. That code becomes a
subroutine here, and both ways out call it.
"""

from . import complete_center_castle_click as click
from .complete_center_battle_info import _branch

controls = click.controls
LEAVE = 0x4411F4
CLAIM = click.CODE                              # Repaint as the map, then hand the renderer back.
TAIL = CLAIM + len(click.map_return()) - 5      # Its jump back into the castle's way out.
CASTLE = TAIL + 1


def subroutine():
    """End the shared part with RET and give the castle a two-branch entry behind it."""
    return b"\xc3" + _branch(CASTLE, CLAIM) + _branch(CASTLE + 5, controls.CONTINUE, 0xE9)


def return_edits():
    code = subroutine()
    if TAIL + len(code) > click.LIMIT:
        raise ValueError("the shared map repaint leaves its section")
    former = _branch(TAIL, controls.CONTINUE, 0xE9)
    yield "keep-return", (
        (TAIL, former + bytes(len(code) - len(former)), code,
         "Return from the shared repaint and let the castle continue behind it."),
        (controls.RESTORE, _branch(controls.RESTORE, CLAIM), _branch(controls.RESTORE, CASTLE),
         "Leave a castle through its own entry."),
        # EAX is the repaint argument 1 already. The native code reloads EAX and pops ECX.
        (LEAVE, _branch(LEAVE, controls.REPAINT), _branch(LEAVE, CLAIM),
         "Remove the Keep window with a full map repaint."),
    )
