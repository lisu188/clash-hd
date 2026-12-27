"""Place help panels by the pointer and keep the active map commands on their bar."""
from __future__ import annotations

from pathlib import Path
import struct

from . import complete_center_battle_info as details, complete_center_dialogs as dialog
from . import complete_center_group_preview as group
from . import complete_center_keep_return as keep, complete_center_map_focus as focus
from . import complete_center_map_menu as menu, framed_custom as maps, pe_extension as pe

SOURCE = "src/patcher/framed_map_commands.py"
PINS = (
    (group, "fa4d30d1609f64919f9135415105e17b8ccdf7ed732891f77bf5cf545c490d4c"),
    (details, "99a88d0e75537a75bb1baf7250c570f67e84a6a73a0529dd5981bd16355afb2d"),
    (dialog, "5ea52049fadf2c16fa7d7ec808df472c274c4c5c9fcf1d6c8c539584b84c3aca"),
    (keep, "358b63114165ee18b8cb892ec98e80f3caf112e71ebea0af7ef242bfad34eee1"),
    (focus, "603615633253143300d2d921bf7ea753d083837b3639fbfdf15a1fbaf9eccacd"),
    (menu, "9deadae62628c8bf92257962556377f70db7b6df668e06a85388c738a1395e75"),
)


def sources():
    result = {SOURCE: pe._sha(Path(__file__).read_bytes())}
    for module, digest in PINS:
        path = Path(module.__file__)
        pe._identity(path.read_bytes(), digest, path.name)
        result["src/patcher/" + path.name] = digest
    return result


def painter_site(parent, panel):
    # The owned painter starts with a bounded-map redirect. Its non-banner
    # arm still passes the ordinary six-button table to the drawing routine.
    site = panel + 0x65
    before = b"\x55\xb8" + struct.pack("<I", maps.native.clip.COMMAND_DESCRIPTORS) + b"\x31\xd2"
    expected = before + menu._branch(site, menu.DRAW_GROUP) + b"\x5d\xe9"
    pe._require(maps.entry._read(parent, site - len(before), len(expected)) == expected,
                "unexpected action bar painter")
    return site


def _dialogs(start, width, height):
    # Keep localized sprite sizes and the three original stack layouts.
    # The separate 1080p wide-message detour has no owner in this recipe.
    rows = maps._at(dialog.coordinate_edits, CODE=start, LIMIT=start + dialog.LIMIT - dialog.CODE)()
    (code,) = (new for va, _, new, _ in rows if va == start)
    old_height = maps._literal("9cf7d805", 1080) + b"\xd1\xf8"
    pe._require(code.count(old_height) == 3, "unexpected dialog centers")
    code = code.replace(old_height, maps._literal("9cf7d805", height) + b"\xd1\xf8")
    limits = {640: width, 480: height, 639: width-1, 479: height-1,
              -639: 1-width, -479: 1-height}
    edits, hooks = [], []
    for site, old, new, purpose in rows:
        if site in (start, 0x63244B):
            continue
        if old == dialog.ALLOC_SIZE:
            target = site + 5 + struct.unpack("<i", new[1:])[0]
            hooks.append((site, old, target, purpose))
        else:
            value, = struct.unpack("<i", old[-4:])
            pe._require(value in limits and new[:-4] == old[:-4], "unexpected dialog extent")
            edits.append((site, old, old[:-4] + struct.pack("<i", limits[value]), purpose))
    return code, hooks, edits


def _near_pointer(start, width, height):
    # The pinned 1080p emitter consumes signed, shifted pointer samples.
    # Its inset is 32px on the sides, 16px at the top and 80px at the bottom.
    # Derive the guards and last safe origins from those same margins.
    targets, building, code = maps._at(focus._details, CANVAS=(width, height))(start)
    for op, old, new, following in (
            ("3d", 1919, width-1, "0f87"), ("81fa", 1079, height-1, "0f87"),
            ("81fb", 1856, width-64, "0f87"), ("81ff", 984, height-96, "0f87"),
            ("be", 1888, width-32, "29de"), ("be", 1000, height-80, "29fe")):
        operand = maps._literal(op, old) + bytes.fromhex(following)
        # 1919 also occurs in the building sprite-width guard at 1920px.
        if op == "3d":
            operand = b"\xd3\xfa" + operand
        pe._require(code.count(operand) == 1, "unexpected pointer guard")
        code = code.replace(operand, operand[:-6] + struct.pack("<I", new) + operand[-2:])
    hooks = []
    for site in (*focus.UNIT_CALLS, *details.UNIT_CALLS, details.WALL_CALL):
        dest = details.WALL if site == details.WALL_CALL else details.UNIT
        hooks.append((site, menu._branch(site, dest), targets[dest],
                      "place unit and wall details near the click"))
    hooks.append((focus.BUILDING, bytes.fromhex("894c2410894c2420"), building,
                  "use one pointer-relative rectangle to capture, draw and restore building details"))
    edits = [(site, maps._literal("b8", old), maps._literal("b8", new),
              "center the interactive construction dialog")
             for site, old, new in ((0x420316, 640, width), (0x42033D, 480, height))]
    return code, hooks, edits


def portrait_entry(parent, army):
    # The arm that draws a permanent selection can move with the PE layout.
    # Its fallback retains the native backing-store coordinates for a preview.
    entries = army["army_entry_vas"]
    selected = entries["draw.native_suffix_hook"]
    native = selected + group.NATIVE - group.SELECTED
    head = (b"\x9c\x60" + menu._branch(selected + 2, entries["draw.draw_army"])
            + bytes.fromhex("85c0 0f8407000000 619d") + menu._branch(selected + 17, 0x423715, 0xE9)
            + b"\x61\x9d")
    tail = maps._literal("ba", 35) + menu._branch(native + 5, group.PORTRAITS + 5, 0xE9)
    pe._require(len(head) == native - selected
                and maps.entry._read(parent, selected, len(head + tail)) == head + tail,
                "unexpected army portrait owner")
    return selected


def _preview(start, size, selected, placement):
    # Multi-squad right-click has its own renderer. Only the inspection
    # caller uses the temporary native strip. The selected army keeps its row.
    native = selected + group.NATIVE - group.SELECTED
    rows = maps._at(group.coordinate_edits, CODE=start, LIMIT=start + group.LIMIT - group.CODE,
                    SELECTED=selected, NATIVE=native, PLACE=placement)()
    (code,) = (new for va, _, new, _ in rows if va == start)
    old = struct.pack("<HH", 1920, 1080)
    pe._require(code.count(old) == 2, "unexpected army surface checks")
    code = code.replace(old, struct.pack("<HH", *size))
    calls, edits = [], []
    for site, before, after, why in rows:
        if site == start:
            continue
        if site == group.WAIT:
            edits.append((site, before, after, why))
        else:
            pe._require(site in (group.PORTRAITS, group.PRESENT) and after[:1] == before[:1]
                        and len(before) == len(after) == 5, "unexpected army preview hook")
            calls.append((site, before, site + 5 + struct.unpack("<i", after[1:])[0], why))
    return code, calls, edits


MAP_ENTRY, MAP_PANEL = 0x40B7AE, 0x40A400
RESTORE_CAPTION, PRIMARY = 0x422AC0, 0x51D4C0


def _entry_caption(start, width, height):
    # The presenter keeps the tooltip rectangle intact during map redraws.
    # After Load the game has already saved its background, but the primary
    # can still be blank until the first tooltip. Restore it at this call
    # only, before the stock panel opens and later selections own the text.
    clip = maps.native.clip
    a = clip._Assembler(start)
    a.emit("9c 60 fc e800000000")  # Save flags and registers, then get the relocated PC.
    anchor = start + len(a.code)
    a.emit("5f")

    def require_pointer(address):
        a.emit("83bf")
        a.u32(address - anchor)
        a.emit("00")
        a.branch("0f84", "panel")

    def require_value(address, value):
        a.emit("81bf")
        a.u32(address - anchor)
        a.u32(value)
        a.branch("0f85", "panel")

    require_pointer(clip.GAME_DATA_GLOBAL)
    require_value(PRIMARY, width | (height << 16))
    require_pointer(PRIMARY + 0xB8)
    a.emit("8b87")
    a.u32(clip.TOOLTIP_SURFACE_GLOBAL - anchor)
    a.emit("85c0")
    a.branch("0f84", "panel")
    a.emit("8138")
    a.u32(314 | (14 << 16))
    a.branch("0f85", "panel")
    for offset in (4, 0xB8):  # pixel data and surface methods
        a.emit("83b8")
        a.u32(offset)
        a.emit("00")
        a.branch("0f84", "panel")
    left = width // 2 - 160
    bounds = (left, height - 14, left + 313, height - 1)
    for slot, value in zip(clip.TOOLTIP_BOUNDS, bounds, strict=True):
        require_value(slot, value)
    a.code.extend(menu._branch(start + len(a.code), RESTORE_CAPTION))
    a.label("panel")
    a.emit("61 9d")
    a.code.extend(menu._branch(start + len(a.code), MAP_PANEL, 0xE9))
    return a.finish()


def emit(start, layout, state, painter, selected):
    """Emit relative adapters for one layout. State is private to the map bar."""
    w, h = layout.width, layout.height
    first, hooks, edits = _dialogs(start, w, h)
    second, extra, extents = _near_pointer(start + len(first), w, h)
    code = first + second
    hooks.extend(extra)
    edits.extend(extents)

    # The standard repaint leaves the temporary renderer in place. Claim
    # the map for that call and preserve the menu's saved owner in ECX.
    claim = start + len(code)
    repaint = maps._at(maps.click.map_return, CODE=claim)()
    pe._require(repaint[-5:] == menu._branch(claim + len(repaint) - 5, maps.controls.CONTINUE, 0xE9),
                "unexpected map repaint return")
    code += repaint[:-5] + b"\xc3"
    target = start + len(code)
    code += b"\x51" + menu._branch(target + 1, claim) + b"\x59\xc3"
    for name, site in menu.FILTERS.items():
        hooks.append((site, menu._branch(site, maps.controls.REPAINT), target,
                      f"repaint under the map renderer for the {name} filter"))
    hooks.append((keep.LEAVE, menu._branch(keep.LEAVE, maps.controls.REPAINT), claim,
                  "restore the complete map when leaving a keep"))

    remember = maps._at(menu._remember, STATE=state)
    for site, opened in ((menu.OPENED, 1), (menu.CLOSED, 0)):
        at = start + len(code)
        code += remember(at, opened)
        hooks.append((site, menu._branch(site, menu.DRAW_GROUP), at,
                      "track the building command group while it is open"))
    at = start + len(code)
    code += maps._at(menu.current_group, STATE=state, PANEL=at)()
    hooks.append((painter, menu._branch(painter, menu.DRAW_GROUP), at,
                  "keep the active group on the action bar across repaints"))
    origin = layout.action_bar.left, layout.action_bar.top
    for group, cells in menu.GROUPS.items():
        for i, index in enumerate(cells):
            edits.append((group + menu.RECORD * i,
                          struct.pack("<2i", *menu.place(index, menu.NATIVE_BAR)),
                          struct.pack("<2i", *menu.place(index, origin)),
                          "move the construction command and its hit target together"))
    # Reuse the placement routine called by the first unit adapter.
    pe._require(second[12] == 0xE8, "missing detail placement call")
    placement = start + len(first) + 17 + struct.unpack_from("<i", second, 13)[0]
    pe._require(start + len(first) <= placement < start + len(first + second),
                "detail placement outside the active adapter")
    preview, calls, rows = _preview(start + len(code), (w, h), selected, placement)
    code += preview
    hooks.extend(calls)
    edits.extend(rows)
    hooks.append((MAP_ENTRY, menu._branch(MAP_ENTRY, MAP_PANEL), start + len(code),
                  "restore the saved map caption before the first hover"))
    code += _entry_caption(start + len(code), w, h)
    pe._require((len(hooks), len(edits)) == (22, 42), "unexpected map command set")
    return code, hooks, edits
