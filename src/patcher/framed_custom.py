"""Experimental Framed successor for custom sizes with a centered startup Load list."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import struct

from src.display_plan import parse_dimensions
from .framed_viewport import FramedViewport
from . import castle_tables
from . import native_present_bounds as native
from . import pe_extension as pe

ROOT = Path(__file__).resolve().parents[2]
SOURCE = "src/patcher/framed_custom.py"
NATIVE = "src/patcher/native_present_bounds.py"
NATIVE_SHA256 = "dd9e2802c5a705512f741c6f3afe9ddcf217fed4f1c2ed228ffbf680a142061d"
SUFFIX = "-nativepresent-relative-loadrows-focus-cursor-castle-validation"
REVISION = "framed_custom_relative_loadrows_focus_cursor_castle_v3"
GROUP = "framed-relative-mouse-and-centered-load"
MOUSE, PADDING = 0x460A61, 0x4E9810
RESTORE, CURSOR = 0x4024E0, 0x460BB0


def extra_sources():
    pe._identity((ROOT / NATIVE).read_bytes(), NATIVE_SHA256, "native map presentation guard")
    return {**native.PINNED, NATIVE: NATIVE_SHA256, SOURCE: pe._sha(Path(__file__).read_bytes()),
            castle_tables.SOURCE: pe._sha(Path(castle_tables.__file__).read_bytes())}


# Same calling convention as the pinned CompleteHD startup list. This version
# takes the actual menu origin and leaves the 1080p constructor unchanged.
def _literal(encoding, value):
    return bytes.fromhex(encoding) + struct.pack("<I", value)


def _branch(opcode, va, target):
    return bytes([opcode]) + struct.pack("<i", target - va - 5)


def _code(dx, dy):
    dirty = bytearray(b"\x9c")
    # EDX/ECX are inclusive x endpoints, EBX and the stacked argument are y endpoints.
    # The caller reloads every modified register before using it again.
    for instruction, offset in (("81c2", dx), ("81c1", dx), ("81c3", dy), ("81442408", dy)):
        dirty.extend(_literal(instruction, offset))
    dirty.extend(b"\x9d")
    dirty.extend(_branch(0xE9, PADDING + len(dirty), CURSOR))
    copy_va = PADDING + len(dirty)
    copy = bytearray(b"\x9c")
    # The source device retains its 640x480 menu at (0,0). Leave its source
    # rectangle alone. Add the offset to the two stacked destination coordinates.
    copy.extend(_literal("81442410", dx))
    copy.extend(_literal("81442414", dy))
    copy.extend(b"\x9d")
    copy.extend(_branch(0xE9, copy_va + len(copy), RESTORE))
    return bytes(dirty + copy), copy_va


def coordinate_edits(dx, dy, mouse):
    """Reuse the released absolute mouse helper for the two row adapters."""
    code, copy = _code(dx, dy)
    pe._require(len(code) <= len(mouse) == 90, "unexpected space for Load row adapters")
    edits = [(PADDING, mouse, code.ljust(len(mouse), b"\0"), "cursor and native-source copy adapters")]
    for va, native, target, label in ((0x44A19B, CURSOR, PADDING, "startup row cursor protection"),
                                       (0x44A1BA, RESTORE, copy, "startup row background copy")):
        edits.append((va, _branch(0xE8, va, native), _branch(0xE8, va, target), label))
    for va, opcode, native, shift, label in (
        (0x44A1D9, "81c6", 155, dy, "label baseline"),
        (0x44A1E0, "68", 410, dx, "label right"),
        (0x44A1E5, "68", 244, dx, "label left"),
        (0x448A7D, "3d", 244, dx, "row hit left"),
        (0x448A88, "3d", 410, dx, "row hit right"),
        (0x448A97, "81ea", 155, dy, "row hit top"),
    ):
        edits.append((va, _literal(opcode, native), _literal(opcode, native + shift), label))
    # Signed division accepts the 21 pixels above the first row as row zero.
    # Unsigned division sends underflow past the existing 0..9 range check.
    edits.append((0x448AA4, bytes.fromhex("c1fa1ff7f9"), bytes.fromhex("31d2f7f190"), "exclude pixels above row zero"))
    return edits


# Keep these emitters independent of the source-bound 1080p recipe. Tests compare
# their native camera and minimap instructions byte for byte at that geometry.
NATIVE_TILES = (9, 7)
LOAD, NEXT_PLAYER, END_TURN, SAVE = 0x40B764, 0x40ABEB, 0x40AAB0, 0x444428
GAME, LIVE, PLAYER = 0x5202E4, 0x222E8, 0x22307
DIMENSIONS, SCROLL = (0x222E0, 0x222E4), (LIVE, LIVE + 4)
MINIMAP, REDRAW, DONE = 0x40DC94, 0x40DCE7, 0x40DCF1
PRESENT_CALLS = (0x4188EB, 0x418914, 0x418952, 0x41898D, 0x418A73)


def _camera(entry, tiles):
    """Match the native 9 by 7 focus at entry and invert it at save and handoff."""
    shift = tuple(wide // 2 - old // 2 for old, wide in zip(NATIVE_TILES, tiles))
    a = native.clip._Assembler(entry)
    edits = []

    def hook(site, old, target, purpose):
        call = struct.pack("<Bi", 0xE8, target - site - 5)
        edits.append((site, old, call.ljust(len(old), b"\x90"), purpose))

    def convert(name, counts, direction):
        # ESI = game data, EDI = first of two consecutive destination DWORDs.
        # The native routine already copied X. Both dimensions must be valid
        # before converting either coordinate, including on small worlds.
        for dim in DIMENSIONS:
            a.emit("8b86")
            a.u32(dim)
            a.emit("48 83f863")                 # unsigned (dimension - 1) <= 99
            a.branch("0f87", "done")
        for i, dim in enumerate(DIMENSIONS):
            axis = name + str(i)
            delta = direction * shift[i]
            a.emit("8b96")
            a.u32(dim)
            a.emit(f"83ea{counts[i]:02x}")      # EDX = last valid origin
            a.branch("0f89", axis + "_max")
            a.emit("31d2")
            a.label(axis + "_max")
            a.emit(f"8b47{i * 4:02x}")         # EAX = copied coordinate
            # Saturate before adding the signed displacement. Neither
            # INT_MIN nor INT_MAX may wrap around to the opposite edge.
            a.emit(f"83f8{(-delta) & 255:02x}")
            a.branch("0f8e", axis + "_zero")
            a.emit("83f864")
            a.branch("0f8d", axis + "_last")
            a.emit(f"83c0{delta & 255:02x} 39d0")
            a.branch("0f8e", axis + "_store")
            a.label(axis + "_last")
            a.emit("89d0")
            a.branch("e9", axis + "_store")
            a.label(axis + "_zero")
            a.emit("31c0")
            a.label(axis + "_store")
            a.emit(f"8947{i * 4:02x}")
        a.branch("e9", "done")

    # PlayGame and nextPlayer have the same final Y copy. Keep the live
    # origin in HD coordinates for every draw, hit test and minimap update.
    restore = bytes.fromhex("8990ec220200")
    hook(LOAD, restore, entry, "Center the original player view when entering or loading a map.")
    hook(NEXT_PLAYER, restore, entry, "Center the returning player's native camera once.")
    a.code.extend(restore)
    a.emit("9c 60 89c6 8db8")
    a.u32(LIVE)
    convert("restore", tiles, -1)

    # Encode only the outgoing player's camera. A later restore must not
    # apply the offset twice. Leave other players and the active view alone.
    end = bytes.fromhex("89820b230200")
    hook(END_TURN, end, entry + len(a.code), "Keep the outgoing player's view in native tiles.")
    a.code.extend(end)
    a.emit("9c 60 8dba")
    a.u32(PLAYER)
    a.emit("e800000000")                       # position-independent game data lookup
    pc = entry + len(a.code)
    a.emit("5e 8bb6")
    a.u32(GAME - pc)
    a.branch("e9", "encode")

    save = bytes.fromhex("8994060b230200")
    hook(SAVE, save, entry + len(a.code), "Save a native camera so reloading preserves the same focus.")
    a.code.extend(save)
    a.emit("9c 60 8dbc06")                     # EDI = ESI + EAX + player camera
    a.u32(PLAYER)
    a.label("encode")
    convert("outgoing", NATIVE_TILES, 1)
    a.label("done")
    a.emit("61 9d c3")
    code = a.finish()
    pe._require(len(code) <= 512, "camera adapter exceeds its bound")
    return code, edits


def _focus(entry, viewport):
    # The native routine already checked the minimap and translated the mouse
    # to world tiles (EBX, EAX) using its current scale. ESI is the game data.
    # Do both axes before writing either one. Invalid or unchanged tiles return
    # through the original epilogue without an unnecessary map redraw.
    a = native.clip._Assembler(entry)
    a.emit("9c 60")
    for axis, tiles in enumerate(viewport):
        suffix = str(axis)
        a.emit("8b96")
        a.u32(DIMENSIONS[axis])
        a.emit("4a 83fa63")                       # unsigned (dimension - 1) <= 99
        a.branch("0f87", "ignore")
        a.emit("39d3" if axis == 0 else "39d0")
        a.branch("0f87", "ignore")               # unsigned tile > last index
        a.emit(f"83ea{tiles - 1:02x}")
        a.branch("0f89", "max" + suffix)
        a.emit("31d2")                            # shorter than one full viewport
        a.label("max" + suffix)
        a.emit(("83eb" if axis == 0 else "83e8") + f"{tiles // 2:02x}")
        a.branch("0f89", "low" + suffix)
        a.emit("31db" if axis == 0 else "31c0")
        a.label("low" + suffix)
        a.emit("39d3" if axis == 0 else "39d0")
        a.branch("0f86", "high" + suffix)
        a.emit("89d3" if axis == 0 else "89d0")
        a.label("high" + suffix)
    a.emit("3b9e")
    a.u32(SCROLL[0])
    a.branch("0f85", "move")
    a.emit("3b86")
    a.u32(SCROLL[1])
    a.branch("0f84", "ignore")
    a.label("move")
    a.emit("899e")
    a.u32(SCROLL[0])
    a.emit("8986")
    a.u32(SCROLL[1])
    a.emit("61 9d")
    a.code.extend(_branch(0xE9, entry + len(a.code), REDRAW))
    a.label("ignore")
    a.emit("61 9d")
    a.code.extend(_branch(0xE9, entry + len(a.code), DONE))
    return a.finish()


def _navigation(image, layout, stage):
    """Install the existing live surface guard and relative camera code together."""
    view = pe.inspect_pe(image)
    start = view.file_offset(native.BLIT - view.image_base, native.BLIT_SIZE)
    pe._identity(image[start:start + native.BLIT_SIZE], native.BLIT_SHA256, "unchanged native rectangle blitter")
    guard = native.emit_guard(view.image_base + view.image_size)
    camera_va = guard.base_va + len(guard.code)
    camera, sites = _camera(camera_va, layout.full_tiles)
    focus_va = camera_va + len(camera)
    focus = _focus(focus_va, layout.full_tiles)
    sites.append((MINIMAP, bytes.fromhex("3b9ee8220200"), _branch(0xE9, MINIMAP, focus_va) + b"\x90",
                  "center the minimap tile and clamp both axes"))
    for va in PRESENT_CALLS:
        sites.append((va, _branch(0xE8, va, native.BLIT), _branch(0xE8, va, guard.base_va),
                      "bound native map copies by the active surfaces"))
    bundle = replace(guard, code=guard.code + camera + focus,
                     entries={**guard.entries, "camera": camera_va, "focus": focus_va})
    hooks = []
    for va, old, new, purpose in sites:
        rva = va - view.image_base
        offset = view.file_offset(rva, len(old))
        target = va + 5 + struct.unpack_from("<i", new, 1)[0]
        pe._require(guard.base_va <= target < guard.base_va + len(bundle.code), "adapter target out of bounds")
        hooks.append(pe.HookPatch(offset, rva, va, old, new, purpose, (pe.CodeRelocation(1, "rel32", target, purpose),)))
    return native.append_section(image, bundle, tuple(hooks), {"stage": stage})


def _pointer_edits(width, height, switch):
    # The inherited switch chooses 640x480 for temporary cursor shapes.
    # A single poll at that size can move the pointer to the opposite side
    # of the map. Retain the native sprite margins and select the HD path
    # for every shape, as in CompleteHD. Check the target as well as the jump.
    expected = (bytes.fromhex("81faa0965100740c68e0010000b980020000eb0a")
                + _literal("68", height) + _literal("b9", width))
    pe._require(switch == expected, "cursor viewport switch differs")
    return (
        (0x4E99C6, b"\x74", b"\xeb", "Keep full mouse bounds when changing cursor shapes."),
        (0x40ACEB, _literal("bb", 240), _literal("bb", height // 2), "Center the new turn pointer vertically."),
        (0x40ACFD, _literal("ba", 320), _literal("ba", width // 2), "Center the new turn pointer horizontally."),
    )


def _edits(original, image, patches, dx, dy):
    view = pe.inspect_pe(image)
    pe._require(view.image_base == 0x400000, "expected the pinned PE image base")
    mouse = [row for row in patches if row["group"] == "mouse-dynamic-origin"]
    pe._require(len(mouse) == 2, "expected two dynamic mouse patches")

    def prior(va, length):
        offset = view.file_offset(va - view.image_base, length)
        matches = [row for row in mouse if row["offset"] == offset]
        pe._require(len(matches) == 1, "mouse patch site differs")
        old, new = (bytes.fromhex(matches[0][key]) for key in ("old_hex", "new_hex"))
        pe._require(len(old) == len(new) == length and original[offset:offset + length] == old,
                    "mouse preimage differs")
        return old, new

    # Framed inherited a screen-position adapter. Keep the retail integration of
    # signed DirectInput motion samples, including its original address relocations.
    retail, absolute = prior(MOUSE, 38)
    _, helper = prior(PADDING, 90)
    rows = [(MOUSE, absolute, retail, "restore native relative motion and speed")]
    rows.extend(coordinate_edits(dx, dy, helper))
    switch = view.file_offset(0x4E99C0 - view.image_base, 30)
    rows.extend(_pointer_edits(640 + 2 * dx, 480 + 2 * dy, image[switch:switch + 30]))
    fields = pe._old_relocations(image, view)[1]
    result = []
    for va, old, new, purpose in rows:
        rva = va - view.image_base
        offset = view.file_offset(rva, len(old))
        overlap = sorted(p for p in fields if p < rva + len(old) and rva < p + 4)
        pe._require(overlap == ([rva + 1, rva + 16] if va == MOUSE else []),
                    "unexpected relocation in custom controls")
        pe._require(len(old) == len(new) and image[offset:offset + len(old)] == old,
                    f"custom controls preimage differs at {va:#x}")
        result.append(pe.ByteEdit(offset, rva, va, old, new, purpose))
    return result


def _probe(image, hooks, edits, stage, resolution):
    """Verify installed controls, map calls, section headers and both payloads."""
    view = pe.inspect_pe(image)
    spans = [(view.image_base, image[:view.headers_size])]
    for section in view.sections[-2:]:
        spans.append((view.image_base + section.rva, image[section.raw_offset:section.raw_offset + section.raw_size]))
    spans += [(h["va"], bytes.fromhex(h["new_hex"])) for h in hooks]
    spans += [(e.va, e.new) for e in edits]
    lines = []
    for va, data in spans:
        for i in range(0, len(data), 64):
            checks = " | ".join(f"(by({va+i+j:08x}) != {b:x})" for j, b in enumerate(data[i:i+64]))
            lines.append(".if (" + checks + ") { .echo CUSTOM_CONTROLS_FAIL; q }")
    lines.append(f".echo CUSTOM_CONTROLS_PASS candidate_sha256={pe._sha(image)} stage={stage} resolution={resolution}")
    return "\n".join(lines) + "\n"


def build_candidate(original: bytes, resolution: str):
    pe._identity(original, pe.ORIGINAL_SHA256, "original")
    sources = extra_sources()
    layout = FramedViewport(*parse_dimensions(resolution))
    parent, base, _, inherited = native.predecessor(original, "framed", resolution)
    pe._require(pe._sha(parent) == base["output_sha256"] and base["original_sha256"] == pe.ORIGINAL_SHA256
                and base["resolution"] == resolution and base["minimap_viewport"] is True
                and base["validation_stage_only"] is True and tuple(base["layout_contract"]["full_tiles"]) == layout.full_tiles,
                "unexpected Framed predecessor")
    dx, dy = (layout.width - 640) // 2, (layout.height - 480) // 2
    stage = base["stage"].removesuffix("-validation") + SUFFIX
    image, bounds = _navigation(parent, layout, stage)
    pe._require(pe._sha(image) == bounds["candidate_sha256"] and base["output_sha256"] == bounds["base_candidate_sha256"],
                "unexpected native guard identity")
    changes = _edits(original, image, base["selected_patches"], dx, dy)
    output = bytearray(image)
    for edit in changes:
        pe._require(output[edit.offset:edit.offset + len(edit.old)] == edit.old, "overlapping custom edits")
        output[edit.offset:edit.offset + len(edit.new)] = edit.new
    output = bytes(output)
    output, lifted, castle = castle_tables._install(
        original, output, layout.width, layout.height, pe._sha(output))
    count = len(castle_tables.SITES)
    hooks = base["hooks"] + bounds["hooks"] + [entry.metadata() for entry in lifted[:count]]
    # The RX section and headers are already checked by the probe. Also verify the
    # restored data at the former adapter positions, outside executable memory.
    probe = _probe(output, hooks, changes + lifted[count:2 * count], stage, resolution)
    closure = {**inherited, **sources}
    for path, digest in closure.items():
        pe._identity((ROOT / path).read_bytes(), digest, path)
    del closure["tools/build_framed_candidate.py"]
    edits = [dict(e, stage=base["stage"], group="framed") for e in base["edits"]]
    edits += [dict(e, stage=bounds["stage"], group="bounded-map-and-centered-camera") for e in bounds["edits"]]
    edits += [dict(e.metadata(), stage=stage, group=GROUP) for e in changes]
    edits += [dict(e.metadata(), stage=stage, group=castle_tables.REVISION) for e in lifted]
    metadata = dict(schema=REVISION, stage=stage, resolution=resolution, original_sha256=pe.ORIGINAL_SHA256,
                    castle_tables=castle,
                    source_sha256=closure, output_sha256=pe._sha(output), probe_sha256=pe._sha(probe.encode()),
                    parent_sha256=pe._sha(image), framed_sha256=base["output_sha256"],
                    selected_patches=base["selected_patches"], edits=edits, hooks=hooks,
                    layout_contract=base["layout_contract"], minimap_viewport=True, native_offset=(dx, dy),
                    navigation_entries=bounds["entry_vas"], navigation_highlow_count=bounds["new_highlow_count"],
                    validation_stage_only=True, runtime_executed=False, manual_input_proof=False,
                    promotion_ready=False, installation_ready=False)
    return output, metadata, probe
