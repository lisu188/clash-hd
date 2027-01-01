"""Shade the map behind castle rooms and parchment dialogs in the live palette."""
from __future__ import annotations

from pathlib import Path
import struct
from types import SimpleNamespace

from . import campaign_label, complete_center_backdrop as bg, complete_center_trim as trim, complete_center_turn as turn
from . import framed_custom as maps, framed_map_commands as commands, framed_map_edges as edges
from . import framed_system_menu as menus, framed_tactical as tactical, pe_extension as pe
from . import map_end_turn, map_wasd as wasd

SOURCE = "src/patcher/framed_backdrop.py"
CODE_RESERVE = 0x3000
PINS = (
    *tactical.PINS,
    (turn, "111cdf8c5c217b49336e49595668c200f4ea2a2572a46cb8329148837b1181dc"),
    (bg, "c2d593ee322d719f034171aa7fdb05d6e82e4388fa95d20c90dab2ec1c6d589d"),
    (trim, "491490819f7ca6de6a331a7f850b4462cc0ac8ada6100cdc9b63a78183edbe32"),
)


def sources():
    result = {**menus.sources(), **commands.sources(), SOURCE: pe._sha(Path(__file__).read_bytes()),
              "src/patcher/campaign_label.py": pe._sha(Path(campaign_label.__file__).read_bytes()),
              edges.SOURCE: pe._sha(Path(edges.__file__).read_bytes()),
              map_end_turn.SOURCE: pe._sha(Path(map_end_turn.__file__).read_bytes()),
              wasd.SOURCE: pe._sha(Path(wasd.__file__).read_bytes()),
              tactical.SOURCE: pe._sha(Path(tactical.__file__).read_bytes())}
    for module, digest in PINS:
        path = Path(module.__file__)
        pe._identity(path.read_bytes(), digest, path.name)
        result["src/patcher/" + path.name] = digest
    return result


def geometry(layout, state, storage):
    w, h = layout.width, layout.height
    pe._require(800 <= w <= 3840 and 600 <= h <= 2160 and not (w | h) & 1,
                "invalid backdrop dimensions")
    x, y = (w - 640) // 2, (h - 480) // 2
    return SimpleNamespace(
        width=w, height=h, pixels=w * h, window=(x, y, w-x, h-y),
        frame=(x-34, y-18, w-x+34, h-y+18),
        margins=((0, 0, w, y), (0, y, x, h-y), (w-x, y, w, h-y), (0, h-y, w, h)),
        physical=state + 4, physical_pixels=state + 64, phase=state,
        source=storage + 0x200, target=storage + 0x600, table=storage + 0xA00,
        active=storage + 0xB00, ready=storage + 0xB04, header=storage + 0xB08, buffer=storage + 0xB0C,
        build_menu=storage + 0xB10, encounter=storage + 0xB14, paint=storage + 0xC00, dim=storage + 0xD00,
        left=storage + 0xB18, side=storage + 0xB1C, field=storage + 0xB20, end_key=storage + 0xB24,
        menu_picture=storage + 0xB28,
        snapshot=storage + 4096, shaded=storage + 4096 + w*h, end=storage + 4096 + 2*w*h)


def strips(g):
    """Use only the live frame. Avoid the map caption on narrow screens."""
    left, top, right, bottom = g.frame
    for sy, dy in ((0, top), (g.height - 16, bottom - 16)):
        if sy and g.window[0] + 155 < 608:
            # All layouts have at least 235 clear pixels left of the caption.
            yield 0, sy, left, dy, 224, 16
            for x in range(224, 676, 57):
                yield 167, sy, left + x, dy, min(57, 676 - x), 16
        else:
            yield 0, sy, left, dy, 351, 16
            yield 283, sy, left + 351, dy, 325, 16
        yield g.width - 32, sy, right - 32, dy, 32, 16
    for sx, dx in ((0, left), (g.width - 32, right - 32)):
        yield sx, 16, dx, top + 16, 32, 139
        yield sx, 119, dx, top + 155, 32, 345


def _rectangle(a, g, name, rect, source=None):
    x, y, w, h = rect
    left, top, right, bottom = g.window
    pe._require(w > 0 and h > 0 and 0 <= x <= g.width - w and 0 <= y <= g.height - h
                and (x + w <= left or x >= right or y + h <= top or y >= bottom),
                "trim outside map margins")
    a.ref("8dbd", g.shaded + y * g.width + x)
    if source is None:
        a.emit("89fe")
    else:
        sx, sy = source
        pe._require(0 <= sx <= g.width - w and 0 <= sy <= g.height - h
                    and (sy + h <= 16 or sx + w <= 32 or sx >= g.width - 32
                         or (sy >= g.height - 16 and sx + w <= left + 155)),
                    "trim must sample clear frame pixels")
        a.ref("8db5", g.snapshot + sy * g.width + sx)
    a.emit("ba")
    a.u32(h)
    a.label(name)
    a.emit("b9")
    a.u32(w)
    a.label(name + ".pixel")
    a.emit("ac d7 aa 49")
    a.branch("0f85", name + ".pixel")
    for op in ("81c6", "81c7"):
        a.emit(op)
        a.u32(g.width - w)
    a.emit("4a")
    a.branch("0f85", name)


def _trim(a, g):
    # Only the castle borrows a rectangular canvas. The three parchment
    # dialogs draw their own contours directly over the shaded map.
    a.check(g.active, 1, "trim.battle")
    lookup = maps._at(trim._lookup, bg=SimpleNamespace(TARGET=g.target))
    lookup(a, "paint", g.source, g.paint, darken=False)
    lookup(a, "dim", g.target, g.dim, darken=True)
    a.ref("8d9d", g.dim)
    for i, depth in enumerate((6, 3, 1, 2, 2, 1)):
        for j, rect in enumerate(trim.ring(g.frame if i < 3 else g.window, depth)):
            _rectangle(a, g, f"shade.{i}.{j}", rect)
    a.ref("8d9d", g.paint)
    for i, (sx, sy, x, y, w, h) in enumerate(strips(g)):
        _rectangle(a, g, f"trim.{i}", (x, y, w, h), (sx, sy))
    a.branch("e9", "trim.ready")
    a.label("trim.battle")
    a.check(g.active, tactical.OWNER, "trim.ready")
    # Combat has its own frame. Soften its outer edge just once per palette.
    lookup(a, "battle.dim", g.target, g.dim, darken=True)
    tactical.shadow(a, g)
    a.label("trim.ready")
    a.store(g.ready, 1)
    a.emit("c3")


def _fade(a, g, valid):
    # EDX is the destination palette of the incoming room. Preserve the native
    # prologue on rejected fades, including fades from unrelated renderers.
    a.label("fade")
    a.save()
    a.check(g.active, 1, "resume")
    a.ref("8db5", bg.PRIMARY)
    for check, branch in (("39f0", "0f85"), ("85d2", "0f84"), ("85db", "0f8e")):
        a.emit(check)
        a.branch(branch, "resume")
    a.native(valid)
    a.emit("83f801")
    a.branch("0f85", "resume")
    for current, saved in ((g.physical, g.header), (g.physical_pixels, g.buffer)):
        a.ref("8b85", current)
        a.ref("3b85", saved)
        a.branch("0f85", "resume")
    a.emit("89d6")
    a.branch("e8", "translate")
    for i, (left, top, right, bottom) in enumerate(g.margins):
        start = top * g.width + left
        w, h = right - left, bottom - top
        a.ref("8db5", g.shaded + start)
        a.ref("8bbd", g.buffer)
        a.emit("81c7")
        a.u32(start)
        if w == g.width:
            a.copy(w * h)
        else:
            a.emit("ba")
            a.u32(h)
            a.label(f"side.{i}")
            a.copy(w)
            for op in ("81c6", "81c7"):
                a.emit(op)
                a.u32(g.width - w)
            a.emit("4a")
            a.branch("0f85", f"side.{i}")
        a.ref("8b85", g.header)
        a.ref("8d95", bg.PRIMARY)
        for opcode, value in (("bb", left), ("b9", top), ("68", top), ("68", left),
                              ("68", bottom - 1), ("68", right - 1)):
            a.emit(opcode)
            a.u32(value)
        a.native(bg.BLIT)
        a.emit("fc")
    a.label("resume")
    a.emit("619d")
    a.code.extend(bg.FADE_HEAD)
    a.native(bg.FADE + len(bg.FADE_HEAD), 0xE9)


def emit(g, code_va, entries):
    class Code(bg._Code):
        snapshot = maps._at(bg._Code.snapshot, HEADER=g.header, BUFFER=g.buffer, SNAPSHOT=g.snapshot,
                            PIXELS=g.pixels, READY=g.ready, SOURCE=g.source)
        restore = maps._at(bg._Code.restore, SNAPSHOT=g.snapshot, BUFFER=g.buffer, PIXELS=g.pixels)

        def copy(self, size):
            # A centered 640-wide canvas can leave odd-width margins.
            super().copy(size)
            if size & 3:
                self.emit(f"b1{size & 3:02x} f3a4")

    clear = b"\x31\xc0\xb9" + struct.pack("<I", g.pixels // 4) + bg.CLEAR[7:]
    a = Code(code_va)
    maps._at(bg._castle, ENTER_NATIVE=entries["try_enter"], LEAVE_NATIVE=entries["try_leave"],
             READY=g.ready, CLEAR=clear, ACTIVE=g.active, PHYSICAL=g.physical, SNAPSHOT=g.snapshot,
             BUFFER=g.buffer, HEADER=g.header, SHADED=g.shaded, PIXELS=g.pixels)(a)
    _fade(a, g, entries["is_active"])
    menus.emit_shade(a, g)
    menus.emit_return(a, g)
    tactical.shade(a, g)
    maps._at(bg._translate, READY=g.ready, TARGET=g.target, SOURCE=g.source, TABLE=g.table,
             SNAPSHOT=g.snapshot, SHADED=g.shaded, PIXELS=g.pixels)(a)
    # The palette cache skips trim on a repeated draw. Decorate once before
    # declaring this palette ready, just as on the 1080p path.
    finish = a.labels["translated"] - 10
    store = b"\xc7\x85" + struct.pack("<II", g.ready - bg.BASE, 1)
    pe._require(a.code[finish:] == store + b"\xc3", "unexpected palette cache sequence")
    a.code[finish:finish + 10] = maps._branch(0xE8, code_va + finish, code_va + len(a.code)) + b"\x90" * 5
    _trim(a, g)
    code = a.finish()
    pe._require(len(code) <= CODE_RESERVE and not a.relocations, "unbounded castle backdrop")
    return code, {name: a.address(name) for name in ("enter", "margin", "fade", "leave", "show_menu", "resume_map",
                                                    "show_encounter", "close_encounter",
                                                    "tactical_enter", "tactical_setup", "tactical_frame", "tactical_leave")}, clear


def turn_adapter(start, g):
    """Expand a packed turn picture in place, even when it overlaps the canvas."""
    left, top, _, bottom = g.window
    w, h = turn.PICTURE_W, turn.PICTURE_H
    # The first expanded row starts beyond the first packed row, and
    # destination rows advance faster. Copying bottom up protects all unread
    # rows, including the ones that occupy the new top margin.
    pe._require(top * g.width >= w and 2 * left + w == g.width and top + h == bottom
                and bottom + top == g.height, "invalid player turn canvas")
    a = bg._Code(start)

    def repeat(count, op):
        a.emit("b9")
        a.u32(count)
        a.emit("f3" + op)

    a.emit("9c 60")
    a.branch("e8", "pixels")
    a.branch("0f82", "done")
    a.emit("fc 31c0 89f3 8dbe")           # cld, zero matte, keep base, point at last row
    a.u32((bottom - 1) * g.width)
    a.emit("81c6")
    a.u32((h - 1) * w)
    a.emit("ba")
    a.u32(h)
    a.label("row")
    repeat(left, "aa")                    # byte margins can be odd
    repeat(w // 4, "a5")
    repeat(left, "aa")
    for op, stride in (("81ee", w), ("81ef", g.width)):
        a.emit(op)
        a.u32(2 * stride)
    a.emit("4a")
    a.branch("0f85", "row")
    for offset in (0, bottom * g.width):
        a.emit("8dbb")
        a.u32(offset)
        repeat(top * g.width // 4, "ab")
        if top * g.width % 4:
            a.emit("66 ab")               # even widths leave at most one word
    a.label("done")
    old = bytes.fromhex("b806000000")
    a.emit("61 9d" + old.hex() + "c3")     # replay mov eax,6 before the fade

    caption = start + len(a.code)
    a.emit("9c 60")
    a.branch("e8", "pixels")
    a.branch("0f82", "draw")
    a.emit("c744242c")                     # right bound and baseline on the caller's stack
    a.u32(g.width - 1)
    a.emit("c7442430")
    a.u32(top + 370)
    a.label("draw")
    a.emit("61 9d")
    a.native(turn.DRAW_CAPTION, 0xE9)

    a.label("pixels")
    tactical._load(a, 6, turn.SURFACE)      # ESI, relative to the loaded image
    a.emit("85f6")
    a.branch("0f84", "skip")
    a.emit("813e")
    a.u32(g.width | g.height << 16)
    a.branch("0f85", "skip")
    a.emit("8b7604 85f6")
    a.branch("0f84", "skip")
    a.emit("89f2 81c2")
    a.u32(g.pixels)
    a.emit("c3")                           # carry also rejects a wrapping buffer
    a.label("skip")
    a.emit("f9 c3")
    return a.finish(), [
        (turn.SITE, old, start, "Expand the packed turn picture and clear the previous map."),
        *((site, maps._branch(0xE8, site, turn.DRAW_CAPTION), caption,
           "Center the turn caption on the expanded surface.") for site in turn.CAPTION_CALLS),
    ]


def install(parent, layout, owner, army, expected, *, bounded, original):
    """Append relative code and one RW zero-fill section. Keep all HIGHLOWs intact."""
    pe._identity(parent, expected, "verified castle controls")
    view = pe.inspect_pe(parent)
    base, last = view.image_base, view.sections[-1]
    slot = last.header_offset + 40
    gap = view.image_size - last.rva - last.raw_size
    pe._require(base == bg.BASE and len(view.sections) == 15
                and (view.section_alignment, view.file_alignment) == (4096, 512)
                and last.name.rstrip(b"\0") == b".hdwgt" and last.characteristics == pe.RX_CODE
                and last.raw_offset + last.raw_size == len(parent) and 0 <= gap < 4096
                and slot + 40 <= view.headers_size and parent[slot:slot + 40] == bytes(40),
                "unexpected layout for map backdrop")
    state, entries = owner["state_va"], owner["modal_entry_vas"]
    modal, data = view.sections[8:10]
    pe._require(modal.name == b".hdmodal" and modal.characteristics == pe.RX_CODE
                and data.name == b".hdstate" and state == base + data.rva
                and data.characteristics == 0xC0000040 and data.virtual_size >= 128
                and all(base + modal.rva <= entries[key] < base + modal.rva + modal.raw_size
                        for key in ("try_enter", "try_leave", "is_active", "root_entry",
                                    "leave_before_map", "mirror")), "missing castle owner")
    start = base + view.image_size
    storage = start + CODE_RESERVE
    g = geometry(layout, state, storage)
    code, labels, clear = emit(g, start, entries)
    panel = owner["base_candidate"]["entry_vas"]["compose_panel"]
    painter = commands.painter_site(parent, panel)
    pe._require(g.buffer + 4 <= g.build_menu and g.build_menu + 4 <= g.encounter
                and g.encounter + 4 <= g.left and g.left + 4 <= g.side and g.side + 4 <= g.field
                and g.field + 4 <= g.end_key and g.end_key + 1 <= g.menu_picture
                and g.menu_picture + 4 <= g.paint, "invalid menu slots")
    selected = commands.portrait_entry(parent, army)
    adapters, calls, controls = commands.emit(start + len(code), layout, g.build_menu, painter, selected)
    code += adapters
    extra, projections, limits = edges.emit(start + len(code), parent, layout, owner["base_candidate"]["entry_vas"],
                                           army["army_entry_vas"], bounded, original=original)
    code += extra
    battle, combat, positions = tactical.emit(start + len(code), g, labels)
    code += battle
    picture, turn_calls = turn_adapter(start + len(code), g)
    code += picture
    keyboard, key_calls = wasd.emit(start + len(code))
    code += keyboard
    campaign = campaign_label.hook(start + len(code))
    code += campaign_label.emit(start + len(code))
    shortcut, end_calls = map_end_turn.emit(start + len(code), g.end_key, complete=False)
    code += shortcut
    pages, page_controls = menus.emit_pages(start + len(code), g)
    code += pages
    pe._require(len(code) <= CODE_RESERVE, "map command code exceeds reserved space")
    first, end = entries["mirror"], entries["try_leave"]
    pe._require(0 < end - first < 4096, "unexpected physical mirror extent")
    region = maps.entry._read(parent, first, end - first)
    pe._require(region.count(clear) == 1, "expected one full physical clear")
    hooks = []
    for name, old, va, op in (
            ("enter", None, entries["root_entry"] + 6, 0xE8),
            ("leave", None, entries["leave_before_map"] + 6, 0xE8),
            ("margin", clear, first + region.index(clear), 0xE8),
            ("fade", bg.FADE_HEAD, bg.FADE, 0xE9),
            ("show_menu", bg.COMPARE, bg.MENU, 0xE8),
            ("resume_map", maps._branch(0xE8, menus.RESOURCE_CALL, menus.RESTORE_RESOURCE),
             menus.RESOURCE_CALL, 0xE8),
            *((name, maps._branch(0xE8, va, target), va, 0xE8) for name, va, target in menus.ENCOUNTER_CALLS)):
        if old is None:
            old = maps._branch(op, va, entries["try_" + name])
        target = labels[name]
        new = maps._branch(op, va, target) + b"\x90" * (len(old) - 5)
        why = "map backdrop " + name
        hooks.append(pe.HookPatch(view.file_offset(va - base, len(old)), va - base, va, old, new,
                                  why, (pe.CodeRelocation(1, "rel32", target, why),)))
    for va, old, target, why in (campaign, *end_calls, *key_calls, *turn_calls, *combat, *calls, *projections):
        opcode = 0xE9 if va in tactical.JUMPS or va == commands.group.PORTRAITS else 0xE8
        new = maps._branch(opcode, va, target) + b"\x90" * (len(old) - 5)
        hooks.append(pe.HookPatch(view.file_offset(va - base, len(old)), va - base, va, old, new,
                                  why, (pe.CodeRelocation(1, "rel32", target, why),)))
    table, fields = pe._old_relocations(parent, view)
    edits, added, _, removed = pe._prepare_hooks(parent, view, hooks, (), fields, start, len(code))
    pe._require(not added and not removed, "unexpected backdrop relocations")
    for va, old, new, why in (*controls, *limits, *positions, *page_controls):
        rva = va - base
        off = view.file_offset(rva, len(old))
        pe._require(len(old) == len(new) and old != new and parent[off:off+len(old)] == old,
                    f"unexpected map or page control at {va:#x}")
        pe._require(all(at not in fields for at in range(rva - 3, rva + len(old))),
                    "map command overlaps a relocation")
        edits.append(pe.ByteEdit(off, rva, va, old, new, why))
    spans = sorted((e.offset, e.offset + len(e.old)) for e in edits)
    pe._require(all(end <= start for (_, end), (start, _) in zip(spans, spans[1:])),
                "overlapping map or backdrop edits")
    size = pe._align(g.end - storage, view.section_alignment)
    old_bss, = struct.unpack_from("<I", parent, view.optional_offset + 12)
    header = struct.pack("<8sIIIIIIHHI", b".hdshade", size, storage - base, 0, 0, 0, 0, 0, 0, 0xC0000080)
    tail = bytes(gap) + code + bytes(-len(code) % view.file_alignment)
    for off, value, why in (
            (view.pe_offset + 6, struct.pack("<H", len(view.sections) + 1), "add one section"),
            (last.header_offset + 8, struct.pack("<I", storage - base - last.rva), "reserve backdrop code"),
            (last.header_offset + 16, struct.pack("<I", last.raw_size + len(tail)), "extend RX backing"),
            (view.optional_offset + 4, struct.pack("<I", view.size_of_code + len(tail)), "extend SizeOfCode"),
            (view.optional_offset + 12, struct.pack("<I", old_bss + size), "add uninitialized storage"),
            (view.optional_offset + 56, struct.pack("<I", storage + size - base), "extend SizeOfImage"),
            (slot, header, "reserve two writable, non-executable surfaces for the active size")):
        edits.append(pe.ByteEdit(off, off, base + off, parent[off:off+len(value)], value, why))
    edits.append(pe.ByteEdit(len(parent), last.rva + last.raw_size, start - gap, b"", tail,
                             "append room, menu, map, battle, turn, map keyboard, Campaign and film adapters"))
    result = bytearray(parent)
    for edit in edits:
        stop = edit.offset + len(edit.old)
        pe._require(result[edit.offset:stop] == edit.old and (edit.old or edit.offset == len(result)),
                    "map backdrop preimage differs")
        result[edit.offset:stop] = edit.new
    image = bytes(result)
    after = pe.inspect_pe(image)
    scratch = after.sections[-1]
    pe._require(after.sections[:-2] == view.sections[:-1] and scratch.raw_size == scratch.raw_offset == 0
                and scratch.virtual_size == size and scratch.characteristics == 0xC0000080
                and after.image_base + after.image_size < 0x7FFE0000
                and maps.entry._read(image, start, len(code)) == code
                and pe._old_relocations(image, after) == (table, fields), "unexpected backdrop PE changes")
    return image, edits, dict(code_va=start, storage_va=storage, storage_bytes=size,
                              menu_backdrop="shaded-map", menu_frame=False, encounter_backdrop="shaded-map",
                              hook_count=len(hooks), entries=labels, wasd_hooks=len(key_calls),
                              end_turn_hooks=len(end_calls), end_turn_state_va=g.end_key,
                              command_hooks=len(calls), command_controls=len(controls),
                              turn_hooks=len(turn_calls), turn_picture=g.window,
                              page_controls=len(page_controls), movie_rect=g.window, menu_picture_va=g.menu_picture,
                              battle_hooks=len(combat), battle_controls=len(positions),
                              battle_columns=tactical.capacity(g.width), battle_backdrop="shaded-map",
                              edge_hooks=len(projections), edge_controls=len(limits), fade_pixels=edges.FADE,
                              build_menu_va=g.build_menu, command_painter_va=painter,
                              temporary_portraits_va=commands.group.PORTRAITS,
                              map_owner="castle", original_map_on_leave=True)
