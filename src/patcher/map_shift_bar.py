"""A second, momentary action bar for the human 1920×1080 adventure map.

The map has its own widget poll and its own offscreen command draw. Keep the
shared widget dispatcher, keyboard reader, menu groups and terrain input intact.
All artwork is generated here in the adventure map's indexed colour space.
"""

from . import complete_center_backdrop as bg, complete_center_map_menu as menu


POLL_CALL, POLL, ORDINARY = 0x40A46F, 0x419DC0, 0x511D40
GUARD, DEVICE = 0x5633C5, 0x511230
KEYS, DISABLED = 0x5451CC, 0x545140
X, Y, SCALE, BUTTONS = 0x544CFC, 0x544D00, 0x54512C, 0x544D04
BAR, PITCH = menu.BAR, 1920
ORIGIN = BAR.top * PITCH + BAR.left
WIDTH, HEIGHT = menu.CELL
TILE = WIDTH * HEIGHT
BADGE = 4 * PITCH + 4
PLAIN, MARKED, DISABLED_TILE, OFF, ON, QUEUED, HOVER_OFF, HOVER_ON, RESERVED = range(9)
# Byte offsets in a private, process-local record.
PREVIOUS, CLAIMED, SHIFT, LAST = range(4)
HINT, LANGUAGE, CAPTION_TEXT = 4, 0x511130, 0x526F10
SHOW, CLEAR, RESTORE, COMPARE = 0x4229A0, 0x422B50, 0x406980, 0x476330
# Same language order and caption style as the map's own widget table.
HINTS = (
    ("Wybierz cala armie", "Select a whole army", "Ganze Armee auswaehlen"),
    ("Zwiad od jutra (1 oddzial)", "Autoscout next turn (1 unit)", "Ab morgen erkunden (1 Trupp)"),
    ("Zakoncz zwiad", "Stop Autoscout", "Erkundung beenden"),
    ("Najpierw anuluj trase", "Finish or cancel route first", "Erst die Route abbrechen"),
    ("Wrog! Wznow zwiad", "Enemy spotted! Resume scouting", "Feind! Wieder erkunden"),
    ("Pulapka! Wznow zwiad", "Trap! Resume scouting", "Falle! Wieder erkunden"),
    *((
        f"Zwiad od jutra ({n} {'oddzialy' if n < 5 else 'oddzialow'})",
        f"Autoscout next turn ({n} units)",
        f"Ab morgen erkunden ({n} Trupps)",
    ) for n in range(2, 11)),
)


# Original brass compass and unrolled chart, generated for this feature.
# One character per pixel. The space leaves the grain of the button visible.
_INK = dict(zip(
    " .:;123456789acdefghijkpqruvwxzACDEFGHJK",
    (0, 1, 31, 34, 59, 61, 195, 193, 192, 208, 209, 164, 162, 160, 151, 159, 224, 77, 76, 138,
     139, 140, 141, 117, 114, 80, 113, 202, 252, 251, 248, 247, 244, 237, 236, 235, 174, 175, 153, 154),
    strict=True,
))
_COMPASS = (
    "                           ....            ",
    "                         .4gf7a4           ",
    "                         .a. .4a.          ",
    "                        .4a.  .7.          ",
    "                   .....4C64  .a.          ",
    "               .49a7a99544.145a.           ",
    "              4fgca77565543....            ",
    "             6fg94...d...467.              ",
    "    ..      .ceG:hihghhhh:354        ...   ",
    "  .394.    .77D:ukidgfhhh.z453      .483.  ",
    " ..w121..rvD6K:qjihh8hh.Azh:65..Gr.K11112. ",
    "  .174;897Gaa2jiihhhh.Azxhhh361977c74173.. ",
    "  .3745777;f8:hhhhhh.Azxhhhh285G77776365.  ",
    " ..56379a9;74ddhhh.ga4.:hddh:75D7a8E85561. ",
    " ..655aaaa;F4fg8hh.742.h8gfr;6519E9a75561. ",
    " .36479E991F5hhhhfg..:hhhhhhD44;aHH997463. ",
    " .3747EaEH266:hhgfqphhhhhiih85w17aaH97364. ",
    " .6638aa99266Digfqhh8hhiiijH5441799Ea94642.",
    ".26547aaaa1367gqphhhgdhijj;553456E8a774562.",
    ".1G357a99751467vhhhhgphiiH553316H9997751G1 ",
    ".4r41cKa7a6134gcr;hhchpv8553335679dJr925G3.",
    "21612:H9v:H5146fgfac996455134179991 :121531",
    ".111.      ..35968776543w423.v;:q.     211.",
    "  ..         .3e65433w11ww1.            .. ",
    "               .354433ww12                 ",
    "                 .22222                    ",
)


def _tile(mode):
    """Use a raised wooden button, a pressed toggle or an empty inset."""
    live = mode in (OFF, ON, HOVER_OFF, HOVER_ON)
    raised = mode in (OFF, HOVER_OFF)
    bright = mode in (HOVER_OFF, HOVER_ON)
    tile = bytearray(TILE)
    for y in range(HEIGHT):
        for x in range(WIDTH):
            edge = min(x, y, WIDTH - 1 - x, HEIGHT - 1 - y)
            high = (x == edge or y == edge) == raised
            # Shallow, uneven diagonal bands like the wood on the map HUD.
            band = (7 * y - x + (x // 13) ** 2 + (y // 6) * 4) % 39
            if not edge:
                colour = 1
            elif edge <= 2:
                colour = (77 if bright else 44 + band % 3) if high else 34 + band % 3
            elif live:
                colour = (47, 48, 49, 49, 49, 50, 51, 53, 51, 49)[band // 4] - bright
            else:
                colour = (35, 36, 36, 37, 36, 35, 35, 34, 35, 36)[band // 4]
            tile[y * WIDTH + x] = colour
    for x in (3, WIDTH - 4):
        for y in (3, HEIGHT - 4):
            tile[y * WIDTH + x] = 1
    if mode == RESERVED:
        return bytes(tile)

    for y, row in enumerate(_COMPASS):
        for x, pixel in enumerate(row):
            if pixel != " ":
                c = _INK[pixel]
                if not live:
                    c = 1 if c in (1, 31) else 34 if c in (59, 61, 138, 139, 140) else 38
                tile[(y + 3) * WIDTH + 8 + x] = c

    symbols = {
        DISABLED_TILE: ("  ##  ", " #  # ", " #  # ", "######", "##  ##", "######"),
        QUEUED: ("#######", " #   # ", "  # #  ", "   #   ", "  # #  ", " #   # ", "#######"),
        ON: ("       ##", "      ## ", "     ##  ", "##  ##   ", " ####    ", "  ##     "),
    }
    key = ON if mode == HOVER_ON else mode
    if key in symbols:
        ink = {ON: 181, QUEUED: 160, DISABLED_TILE: 47}[key]
        for colour, offset in ((1, WIDTH + 1), (1, WIDTH), (ink, 0)):
            for y, row in enumerate(symbols[key]):
                for x, pixel in enumerate(row):
                    if pixel == "#":
                        tile[(6 + y) * WIDTH + 51 + x + offset] = colour
    return bytes(tile)


def _badge():
    # Transparent corners leave the original wood visible. The 9×9 space
    # at (4,4) is clear of the globe and of its hover frame in both states.
    colours = {" ": 0, ".": 31, "o": 162, "*": 159, "+": 138, "^": 249, "v": 41}
    return bytes(colours[p] for row in (
        "  .....  ", " .oo*oo. ", ".o++^++o.", ".o+^^^+o.", ".o+o*o+o.",
        ".o+vvv+o.", ".o++v++o.", " .ooooo. ", "  .....  ",
    ) for p in row)


def _helpers(a, state, status):
    a.label("ordinary")
    # GUARD admits the native map and its temporary clipped vtable. It also
    # validates the own-army portrait row when a multi-squad army is selected.
    for va in (menu.STATE, menu.OVERLAY, bg.PHASE, bg.ACTIVE, 0x532048, 0x51A210, 0x520310, 0x5202E8):
        a.check(va, 0, "reject")
    a.native(GUARD)
    a.emit("83f801")
    a.branch("0f85", "reject")
    a.ref("8b85", bg.MAP)
    a.ref("3b85", DEVICE)
    a.branch("0f85", "reject")
    a.ref("8b95", 0x5202E4)
    a.ref("8b8d", 0x5202EC)
    a.emit("398ac33e0200")                    # current player owns the turn
    a.branch("0f85", "reject")
    a.emit("398ac73e0200")                    # current player owns the visible map
    a.branch("0f85", "reject")
    a.emit("69c98f050000 83bc0a1323020001")  # human controller
    a.branch("0f85", "reject")
    a.emit("b801000000 c3")
    a.label("reject")
    a.emit("31c0 c3")

    a.label("held")
    # The parent clears its 256-byte array after a failed keyboard read.
    # Sample both Shift keys without taking ownership of any other key.
    a.check(DISABLED, 0, "reject")
    # Keep a Shift click on its original page until mouse-up. The poll
    # clears CLAIMED on release and clears SHIFT when the map loses control.
    a.ref("6681bd", state + CLAIMED)
    a.emit("0101")                           # CLAIMED and SHIFT are both set
    a.branch("0f84", "pressed")
    a.ref("8a85", KEYS + 0x2A)
    a.ref("0a85", KEYS + 0x36)
    a.emit("2580000000 c3")
    a.label("pressed")
    a.emit("b880000000 c3")

    a.label("hit")
    a.ref("8a8d", SCALE)
    for va, start, extent in ((X, BAR.left, WIDTH), (Y, BAR.top, HEIGHT)):
        a.ref("8b85", va)
        a.emit("d3f8 2d")                    # same signed shift as the native widget poll
        a.u32(start)
        a.emit(f"83f8{extent:02x}")
        a.branch("0f83", "reject")            # unsigned subtraction also rejects left/top
    a.emit("b801000000 c3")

    a.label("mode")
    a.native(status)
    a.ref("80bd", state + SHIFT)
    a.emit("00")
    a.branch("0f84", "normal")
    a.emit("50")
    a.branch("e8", "held")                  # a repaint can follow a failed keyboard read
    a.emit("85c0 58")
    a.branch("0f84", "normal")
    a.emit("83c002 83f803")
    a.branch("0f82", "mode.done")
    a.emit("83f804")
    a.branch("0f87", "mode.done")
    a.emit("50")
    a.branch("e8", "hit")
    a.emit("85c0 58")
    a.branch("0f84", "mode.done")
    a.emit("83c003")
    a.label("mode.done")
    a.emit("c3")
    a.label("normal")
    a.emit("83f802 0f94c0 0fb6c0 c3")        # only an assigned army gets a badge


def _art(a, tiles, badge):
    # No presentation here. The HD composer owns publication of its own
    # frame. During a poll only the action bar is marked dirty and copied.
    a.label("art")
    a.emit("85c0")
    a.branch("0f84", "art.done")
    a.ref("8bbd", bg.MAP)
    a.emit("8b7f04 81c7")
    a.u32(ORIGIN)
    a.emit("83f801")
    a.branch("0f84", "badge")
    a.emit("83e802 c1e00b")                 # 64×32 bytes per tile
    a.ref("8db405", tiles)
    a.emit("89fb")                          # EBX = action bar destination
    for cell in range(6):
        if cell:
            a.ref("8db5", tiles + (RESERVED - DISABLED_TILE) * TILE)
            a.emit("8dbb")
            a.u32((cell // 3) * HEIGHT * PITCH + (cell % 3) * WIDTH)
        a.branch("e8", "tile")
    a.label("art.done")
    a.emit("c3")
    a.label("tile")
    a.emit("ba20000000")
    a.label("tile.row")
    a.copy(WIDTH)
    a.emit("81c7")
    a.u32(PITCH - WIDTH)
    a.emit("4a")
    a.branch("0f85", "tile.row")
    a.emit("c3")

    a.label("badge")
    a.ref("8db5", badge)
    a.emit("81c7")
    a.u32(BADGE)
    a.emit("ba09000000")
    a.label("badge.row")
    a.emit("b909000000")
    a.label("badge.pixel")
    a.emit("ac 84c0 7402 8807 47 49")       # zero is transparent
    a.branch("0f85", "badge.pixel")
    a.emit("81c7")
    a.u32(PITCH - 9)
    a.emit("4a")
    a.branch("0f85", "badge.row")
    a.emit("c3")


def _caption(a, state, hint, messages):
    """Use the native caption box only while the compass owns its hover."""
    a.label("caption")
    a.ref("83bd", menu.CAPTION)
    a.emit("00")
    a.branch("0f84", "caption.done")
    a.ref("80bd", state + SHIFT)
    a.emit("00")
    a.branch("0f84", "caption.leave")
    a.branch("e8", "hit")
    a.emit("85c0")
    a.branch("0f84", "caption.leave")
    a.native(hint)
    a.emit(f"83f8{len(HINTS):02x}")
    a.branch("0f83", "caption.leave")
    a.ref("0fb695", LANGUAGE)
    a.emit("83fa02")
    a.branch("0f86", "caption.locale")
    a.emit("ba01000000")                    # English fallback
    a.label("caption.locale")
    a.emit("6bc060 c1e205 01d0")            # 3 languages × 32 bytes per message
    a.ref("8d8405", messages)
    a.ref("3b85", state + HINT)
    a.branch("0f85", "caption.show")
    # A full map redraw can replace the caption under a stationary mouse.
    a.emit("50 89c2")
    a.ref("8d85", CAPTION_TEXT)
    a.native(COMPARE)
    a.emit("85c0 58")
    a.branch("0f84", "caption.done")
    a.label("caption.show")
    a.ref("8985", state + HINT)
    a.emit("50 6a03")
    a.native(SHOW)
    a.emit("83c408 c3")
    a.label("caption.leave")
    a.emit("31c0")
    a.ref("8785", state + HINT)
    a.emit("85c0")
    a.branch("0f84", "caption.done")
    # A normal hover may already have written its own caption on release.
    a.emit("50 89c2")
    a.ref("8d85", CAPTION_TEXT)
    a.native(COMPARE)
    a.emit("85c0 58")
    a.branch("0f85", "caption.done")
    a.native(CLEAR)
    a.native(RESTORE)
    a.label("caption.done")
    a.emit("c3")


def _refresh(a, state):
    a.label("refresh")
    a.branch("e8", "caption")
    a.branch("e8", "mode")
    a.ref("3a85", state + LAST)
    a.branch("0f85", "paint")
    a.emit("85c0")
    a.branch("0f84", "return")
    # Setting a selection and changing native hover can redraw just one
    # button outside the full composer. Repair only a missing mark or tile.
    a.ref("8b95", bg.MAP)
    a.emit("8b5204 83f801")
    a.branch("0f85", "check.tiles")
    a.emit("80ba")
    a.u32(ORIGIN + BADGE + PITCH + 4)
    a.emit("9f")
    a.branch("0f84", "return")
    a.branch("e9", "decorate")
    a.label("check.tiles")
    for row in (0, HEIGHT):
        a.emit("80ba")
        a.u32(ORIGIN + (row + 3) * PITCH + 3)
        a.emit("01")                        # see the stamped recess at (3,3)
        a.branch("0f85", "paint")
    a.branch("e9", "return")
    a.label("paint")
    a.ref("8885", state + LAST)
    a.emit("83f802")
    a.branch("0f83", "decorate")
    a.emit("50")
    a.ref("8d85", ORDINARY)
    a.emit("31d2")
    a.native(menu.PANEL)
    a.emit("58")
    a.label("decorate")
    a.branch("e8", "art")
    for opcode, value in (("b8", BAR.left), ("bb", BAR.top), ("b9", BAR.right), ("ba", BAR.bottom)):
        a.emit(opcode)
        a.u32(value)
    a.native(bg.PRESENT)
    a.emit("83f801")
    a.branch("0f84", "return")
    a.ref("c685", state + LAST)
    a.emit("ff")                            # retry after a refused dirty-rectangle copy
    a.label("return")
    a.emit("619d c3")


def _poll(a, state, status, toggle):
    a.save()
    a.ref("8db5", state)
    a.ref("8a9d", BUTTONS)
    a.emit("80e303 88df 861e")               # BL=previous buttons, BH=current
    a.branch("0f85", "owned")
    a.emit(f"c646{CLAIMED:02x}00")           # release ends a press on either page
    a.label("owned")
    a.branch("e8", "ordinary")
    a.emit("85c0")
    a.branch("0f84", "delegate")
    a.branch("e8", "held")
    a.emit("85c0")
    a.branch("0f84", "plain")

    a.emit("31c0 84ff")
    a.branch("0f84", "shifted")
    a.emit(f"c646{CLAIMED:02x}01 80ff01")
    a.branch("0f85", "shifted")
    a.emit("84db")
    a.branch("0f85", "shifted")
    a.branch("e8", "hit")
    a.emit("85c0")
    a.branch("0f84", "shifted")
    a.native(status)
    a.emit("48 83f801")
    a.branch("0f87", "shifted")              # no army or a manually queued order
    a.native(toggle)
    a.label("shifted")
    a.emit(f"31c0 807e{SHIFT:02x}00")
    a.branch("0f85", "handled")
    a.emit(f"c646{SHIFT:02x}01")
    # A single miss makes the original table release its hover, caption and
    # saved pointer through its own leave callbacks, even for a stationary
    # mouse. No original click or hover handler can enter at x=0.
    a.ref("8785", X)
    a.emit("50")
    a.ref("8d85", ORDINARY)
    a.native(POLL)
    a.ref("8f85", X)
    a.label("handled")
    a.emit("8944241c")
    a.branch("e9", "refresh")

    a.label("plain")
    a.emit(f"c646{SHIFT:02x}00 807e{CLAIMED:02x}00")
    a.branch("0f85", "handled")              # Shift released first, still mouse-down
    a.emit("619d")
    a.native(POLL)                           # exact original registers and result
    a.save()
    a.branch("e8", "ordinary")               # native command may have changed owner
    a.emit("85c0")
    a.branch("0f85", "refresh")
    a.branch("e9", "return")

    a.label("delegate")
    a.store(state + HINT, 0)
    a.emit(f"c646{SHIFT:02x}00 807e{CLAIMED:02x}00")
    a.branch("0f84", "native")
    a.emit("619d 31c0 c3")                   # ownership changed before mouse-up
    a.label("native")
    a.emit("619d")
    a.native(POLL, 0xE9)


def _emit(base, state, tiles, badge, status, toggle, hint, messages):
    a = bg._Code(base)
    _poll(a, state, status, toggle)
    a.label("compose")
    a.native(menu.PANEL)                     # preserve Build, Road and Trap
    a.save()
    a.branch("e8", "ordinary")
    a.emit("85c0")
    a.branch("0f84", "return")
    a.branch("e8", "mode")
    a.branch("e8", "art")
    a.branch("e9", "return")
    _helpers(a, state, status)
    _caption(a, state, hint, messages)
    _art(a, tiles, badge)
    _refresh(a, state)
    return a.finish(), a.address("compose")


def install(plan, status, toggle, hint):
    """Install two map calls and the private tiles, hints and mouse latch."""
    state = plan.data("shift_bar_state", bytes((3, 0, 0, 0)) + bytes(4))
    tiles = plan.data("shift_bar_tiles", b"".join(_tile(i) for i in range(DISABLED_TILE, RESERVED + 1)))
    badge = plan.data("shift_bar_badge", _badge())
    messages = plan.data("shift_bar_hints", b"".join(
        text.encode("ascii").ljust(32, b"\0") for row in HINTS for text in row))

    def body(base):
        nonlocal compose
        code, compose = _emit(base, state, tiles, badge, status, toggle, hint, messages)
        return code

    compose = None
    poll = plan.code("shift_bar", body)
    for site, old, target, reason in (
        (POLL_CALL, POLL, poll, "Let Shift own the six human map actions until release."),
        (menu.PAINTER, menu.PANEL, compose, "Repaint the current action page with the map."),
    ):
        plan.edit(site, bg._branch(site, old), bg._branch(site, target), reason)
