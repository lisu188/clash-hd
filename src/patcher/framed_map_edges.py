"""Center small worlds and dissolve their boundary into the unused map surface."""
from __future__ import annotations

import struct

from . import four_sided_frame, framed_bounded_input as gate, framed_camera as camera
from . import framed_custom as maps, partial_tile_clip as clip, pe_extension as pe

SOURCE = "src/patcher/framed_map_edges.py"
FADE = 32
# Tile lookups after the map and army pixel guards. The physical cursor,
# minimap, button hit tests and floating inspection windows stay screen-relative.
LOOKUPS = ((0x407F5D, 0x407F83), (0x408057, 0x40807D), (0x4084E0, 0x4084FE),
           (0x4239AF, 0x4239D5), (0x4256EC, 0x425712), (0x42A398, 0x42A3CE),
           (0x42A43B, 0x42A461))


def _world(a):
    a.emit("e800000000")
    pc = a.base + len(a.code)
    a.emit("588b80")
    a.u32(clip.GAME_DATA_GLOBAL - pc)


def _axis(a, axis, size, border):
    name = "xy"[axis]
    a.label("pad." + name)
    _world(a)
    a.emit("85c0")
    a.branch("0f84", "zero")
    a.emit("8b80")
    a.u32(camera.MAP_DIMENSIONS[axis])
    a.emit("4883f863")                         # dimension in [1,100]
    a.branch("0f87", "zero")
    a.emit("40c1e005f7d805")                  # (interior - 64 * dimension) / 2
    a.u32(size // 2 - border)
    a.branch("0f88", "zero")
    a.emit("c3")

    a.label("paint." + name)
    a.branch("e8", "pad." + name)
    a.emit("52 8b55" + ("cc" if not axis else "c8"))
    a.branch("e9", "project." + name)
    a.label("present." + name)
    a.branch("e8", "pad." + name)
    a.emit("52 8b55" + ("1c" if not axis else "10"))
    a.label("project." + name)
    a.emit("c1e20601d05a83c0" + f"{border:02x}")
    a.emit("3d")
    a.u32(size - border - 1)
    a.emit("7e05b8")                           # clip outside-world fill cells
    a.u32(size - border - 1)
    a.emit("c3")

    a.label("guard." + name)
    a.branch("e8", "pad." + name)
    a.emit("f7d8" + ("01d8" if not axis else "01d0"))
    a.emit("83e8" + f"{border:02x}" + "c1f806")
    # Negative cells from the leading margin must fail the existing upper
    # bound check. Only a locked (scroll zero) axis can have a leading margin.
    a.emit("7905b800000100c3")
    a.label("lookup." + name)
    a.branch("e8", "pad." + name)
    a.emit("29c289d0c1fa1fc3")


def _band(a):
    # ESI first map pixel, EBX outward stride, EDX along the edge,
    # ECX length and EAX available depth. Copy only already visible colors,
    # never consult the game tile array or the exploration bits. An integer
    # threshold works with every palette and scales down for thin margins.
    a.label("band")
    a.emit("85c0")
    a.branch("0f84", "band.done")
    a.emit("6051 83f8" + f"{FADE:02x}" + "7e05b8")
    a.u32(FADE)
    a.emit("89c5ba")
    a.u32(0x71C53E29)                         # fixed seed prevents shimmer
    a.label("band.line")
    a.emit("89f789e9c1e10881e980000000")
    a.label("band.dot")
    a.emit("01df69d20d66190081c25ff36e3c")    # deterministic noise
    a.emit("89d0c1e8180fafc539c8")
    a.branch("0f83", "band.next")
    a.emit("89d0c1e80d83e0070fafc3f7d88a04068807")
    a.label("band.next")
    a.emit("81e900010000")
    a.branch("0f8f", "band.dot")
    a.emit("03742418ff0c24")
    a.branch("0f85", "band.line")
    a.emit("83c40461")
    a.label("band.done")
    a.emit("c3")


def _margins(a, layout):
    # The frame painter has authenticated the map and installed its memory
    # target. Retain its status and registers. Stack locals hold the interior
    # address, left/right/top/bottom margins, terrain height and first row.
    w, h = layout.width, layout.height
    a.label("margins")
    a.emit("c7451c01000000 9c60fc8b75fc89e583ec1c")
    a.emit("85f6")
    a.branch("0f84", "done")
    a.emit("813e")
    a.u32(w | h << 16)
    a.branch("0f85", "done")
    a.emit("8b760485f6")
    a.branch("0f84", "done")
    a.emit("89f005")
    a.u32(w * h)
    a.branch("0f82", "done")
    a.emit("81c6")
    a.u32(16 * w + 32)
    a.emit("8975fc")
    _world(a)
    a.emit("85c0")
    a.branch("0f84", "done")
    a.emit("89c7")
    for i, (name, inner, lo, hi) in enumerate((("x", w-64, "f8", "f4"), ("y", h-32, "f0", "ec"))):
        a.emit("8b97")
        a.u32(camera.MAP_DIMENSIONS[i])
        a.emit("4a83fa63")
        a.branch("0f87", "done")
        a.emit("42")
        a.branch("e8", "pad." + name)
        a.emit("8945" + lo)
        # At maximum scroll a partial final cell can leave a narrower gap.
        if inner % 64:
            a.emit("85c0")
            a.branch("0f85", "end." + name)
            a.emit("2b97")
            a.u32(camera.MAP_SCROLL[i])
            a.emit("83fa" + f"{inner // 64:02x}" + "7505b8")
            a.u32(inner % 64)
            a.label("end." + name)
        a.emit("8945" + hi)
    a.emit("8b45f40b45ec")
    a.branch("0f84", "done")
    a.emit("ba")
    a.u32(h - 32)
    a.emit("2b55f02b55ec8955e8")
    # Clear exactly the four unused strips. The frame, gameplay pixels and
    # bottom caption stay intact even when both axes are smaller than the view.
    a.emit("31dbb001")
    a.label("row")
    a.emit("89f73b5df0")
    a.branch("0f8c", "blank")
    a.emit("8b4df0034de839cb")
    a.branch("0f8d", "blank")
    a.emit("8b4df8f3aa8dbe")
    a.u32(w - 64)
    a.emit("8b4df429cf")
    a.branch("e9", "fill")
    a.label("blank")
    a.emit("b9")
    a.u32(w - 64)
    a.label("fill")
    a.emit("f3aa81c6")
    a.u32(w)
    a.emit("4381fb")
    a.u32(h - 32)
    a.branch("0f8c", "row")
    # Horizontal fades first. The vertical pass samples them too, so both
    # axes taper at a corner without an abrupt square cut.
    a.emit("6975f0")
    a.u32(w)
    a.emit("0375fc8975e4")
    for slot, step, address in (("f8", -1, "0375f8"), ("f4", 1, "2b75f4")):
        a.emit("8b75e4" + address)
        if step == 1:
            a.emit("81c6")
            a.u32(w - 65)
        a.emit("8b45" + slot + "8b4de8ba")
        a.u32(w)
        a.emit("bb")
        a.u32(step)
        a.branch("e8", "band")
    for slot, step in (("f0", -w), ("ec", w)):
        a.emit("8b75e4")
        if step == w:
            a.emit("8b45e84869c0")
            a.u32(w)
            a.emit("01c6")
        a.emit("8b45" + slot + "ba01000000b9")
        a.u32(w - 64)
        a.emit("bb")
        a.u32(step)
        a.branch("e8", "band")
    # Restore the native overlay last, just as the game's tile tail does.
    a.emit("55b820000000ba10000000bb")
    a.u32(w - 33)
    a.emit("b9")
    a.u32(h - 17)
    a.native_transfer("minimap")
    a.emit("5d")
    a.label("done")
    a.emit("89ec619dc3")


def _emit(start, layout):
    a = clip._Assembler(start)
    a.label("zero")
    a.emit("31c0c3")
    _axis(a, 0, layout.width, 32)
    _axis(a, 1, layout.height, 16)
    a.label("present")
    a.branch("e8", "present.y")
    a.emit("89c3")
    a.branch("e9", "present.x")

    # The animated tile scan has a separate pair of limits. Never refresh
    # cells in the margin after the full painter has finished its fade.
    a.label("scan.x")
    a.emit("83c2" + f"{layout.full_tiles[0]:02x}" + "3b90")
    a.u32(camera.MAP_DIMENSIONS[0])
    a.emit("7e068b90")
    a.u32(camera.MAP_DIMENSIONS[0])
    a.emit("39d3c3")
    a.label("scan.y")
    a.emit("5289c2")
    _world(a)
    a.emit("8b80")
    a.u32(camera.MAP_DIMENSIONS[1])
    a.emit("83c2" + f"{layout.full_tiles[1]:02x}" + "39d07e0289d05a39c7c3")
    _margins(a, layout)
    _band(a)
    pe._require([r.kind for r in a.relocations] == ["rel32"], "map edge code must be relative")
    return a.finish(), {k: start + v for k, v in a.labels.items()}


def _clear(start, caller, fill):
    # Only the single-tile refresh can revisit padding after the frame pass.
    # Its validated cell prologue saves the caller above PUSHAD. Leave that
    # margin intact and keep the normal minimap, panel and presentation tail.
    a = clip._Assembler(start)
    a.emit("50e800000000")
    pc = a.base + len(a.code)
    a.emit("5805")
    a.u32(caller - pc)
    a.emit("3b4520587503c20800e9")
    a.u32(fill - (a.base + len(a.code) + 4))
    return a.finish()


def _frame_success(original, parent, layout, base):
    # The frame painter varies with the sprite draw plan. Bind the primary
    # copy at its own address and leave the presentation copy untouched.
    frame = four_sided_frame.emit_frame_helper(
        original, base_va=base, width=layout.width, height=layout.height)
    status = bytes.fromhex("c7451c01000000")
    site = frame.entries["reject"] - 5 - len(status)  # JMP restore after success
    pe._require(maps.entry._read(parent, base, len(frame.code)) == frame.code
                and frame.code.startswith(status, site - base),
                "unexpected map frame painter")
    return site, status


def emit(start, parent, layout, entries, army, bounded, *, original):
    code, labels = _emit(start, layout)
    calls, controls = [], []

    def hook(va, old, target, reason):
        calls.append((va, old, labels[target], reason))

    def locate(name, signature, length):
        va = entries[name]
        data = maps.entry._read(parent, va, length)
        pe._require(data.count(signature) == 1, "unexpected map projection in " + name)
        return va + data.index(signature)

    for i, (axis, local, border) in enumerate((("x", "cc", 32), ("y", "c8", 16))):
        old = bytes.fromhex("8b45" + local + "c1e00605") + struct.pack("<I", border)
        hook(locate("cell", old, 512), old, "paint." + axis, "center map tiles on " + axis)
        for pair in LOOKUPS:
            hook(pair[i], bytes.fromhex("89d0c1fa1f"), "lookup." + axis, "map cursor to world " + axis)
        if layout.full_tiles[i] < layout.ceil_tiles[i]:
            # Equality can still leave an exposed partial strip. Select the
            # bounded painter (JG instead of JNS) with zero scroll here too.
            va = bounded["admit.max" + str(i)] - 13
            prefix = b"\x2d" + struct.pack("<I", layout.full_tiles[i]) + bytes.fromhex("0f8907000000")
            pe._require(maps.entry._read(parent, va - 5, len(prefix)) == prefix, "map size guard changed")
            controls.append((va + 1, b"\x89", b"\x8f", "center exact tile count on " + axis))

    for inventory, prefix in ((entries, "framed_input."), (army, "input.private.")):
        va = inventory[prefix + "pixel_guard.minimap_clear"]
        expected = gate.world_gate(layout, va, inventory[prefix + "pixel_guard.deny"], small_world=True)
        pe._require(maps.entry._read(parent, va, len(expected)) == expected, "map input guard changed")
        for i, axis in enumerate("xy"):
            offset = (i + 1) * gate.AXIS_BYTES - 22
            hook(va + offset, expected[offset:offset+8], "guard." + axis, "reject empty map margin on " + axis)
    rect = bytes.fromhex("8b451cc1e00683c0208b5d10c1e30683c310")
    for name in ("edge_composed", "cell_composed"):
        hook(locate(name, rect, 152), rect, "present", "align incremental " + name)
    nx, ny = layout.full_tiles
    hook(0x407021, bytes((0x83, 0xC2, nx, 0x39, 0xD3)), "scan.x", "limit animated map columns")
    hook(0x406FE7, bytes((0x83, 0xC0, ny, 0x39, 0xC7)), "scan.y", "limit animated map rows")
    hook(*_frame_success(original, parent, layout, entries["draw_frame"]),
         "margins", "fade unused map margins before HUD")
    # Authenticate both sides of the incremental call and the exact stack
    # contract before distinguishing it from the full loader's clear.
    cell = entries["cell"]
    pe._require(maps.entry._read(parent, cell, 6) == bytes.fromhex("6089e583ec40"),
                "unexpected cell stack layout")
    caller = entries["cell_composed"] + 0x28
    prefix = bytes.fromhex("8b451c8b5d1031f655")
    expected = prefix + maps._branch(0xE8, caller, cell) + bytes.fromhex("5d8945fc")
    pe._require(maps.entry._read(parent, caller - len(prefix), len(expected)) == expected,
                "unexpected incremental map caller")
    clear = bytes.fromhex("8b45fc8b55f08b4de88b5dec556a01ff75e4")
    site = locate("cell", clear, 640) + len(clear)
    target = start + len(code)
    calls.append((site, maps._branch(0xE8, site, entries["fill"]), target,
                  "preserve the fade on out-of-world incremental paints"))
    code += _clear(target, caller + 5, entries["fill"])
    return code, calls, controls
