"""Strike the lightning of an angry god into the battlefield of the 1920x1080 screen.

A side that does nothing for some rounds of a battle is punished: the screen turns pale, a
message opens and a bolt comes down. The HD builds show the message in the middle of the
screen, but the bolt kept its 640x480 place and hit the black ground beside the battlefield.

The bolt is nearly as high as the battlefield and now crosses it from the upper edge down. It
stands free between the field's left edge and the message. The game puts the ground behind the
bolt back from a picture without the message, so the two must not overlap as they did at
640x480. The left and upper edge of that part are short numbers without room for the new
place, so one step on the way corrects them.
"""

from . import complete_center_window_places as places
from .complete_center_battle_info import _branch

FIELD = 384, 316, 1408, 764                             # Sixteen by seven cells of 64 pixels.
MESSAGE_LEFT = 789
SIZE = 233, 434                                         # lightn.s32
BOLT = (FIELD[0] + MESSAGE_LEFT - SIZE[0]) // 2, FIELD[1]
CODE = 0x5AA130                                         # Behind the steps of the small windows.


def step():
    code = places._argument(12, BOLT[0]) + places._argument(16, BOLT[1])
    code += _branch(CODE + len(code), places.COPY, 0xE9)
    if max(at + len(new) for _, at, new in places.steps()) > CODE or CODE + len(code) > places.LIMIT:
        raise ValueError("the lightning step leaves its room")
    return code


def lightning_edits():
    code, (x, y) = step(), BOLT
    rows = (
        (CODE, bytes(len(code)), code, "Put the ground behind the bolt back at its new place."),
        (*places._number(0x42C33E, "b9", 16, y), "Draw the bolt from the upper edge of the battlefield."),
        (*places._number(0x42C34B, "bb", 100, x), "Draw the bolt left of the message."),
        (*places._number(0x42C39F, "05", 16, y), "Lower edge of the ground: below the bolt's height."),
        (*places._number(0x42C3B8, "05", 200, x), "Right edge of the ground: behind the bolt's width."),
        (*places._number(0x42C3BD, "b9", 16, y), "Upper edge of the kept ground."),
        (*places._number(0x42C3C2, "bb", 50, x), "Left edge of the kept ground."),
        (0x42C3D9, _branch(0x42C3D9, places.COPY), _branch(0x42C3D9, CODE), "Go through the step."),
    )
    yield "battle-lightning", rows
