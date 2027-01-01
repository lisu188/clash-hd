"""Experimental custom Framed maps with centered Load rows and owned castle screens."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import FunctionType, SimpleNamespace
import struct

from src.display_plan import CASTLE_PRESETS, castle_preset_stage, parse_dimensions
from .framed_viewport import FramedViewport
from . import battle_hd_complete_army as army_footer
from . import battle_hd_complete_castle_overlays as overlays, battle_hd_complete_startup_slots as slots
from . import complete_center_barracks as barracks, complete_center_building_info as buildings
from . import complete_center_castle_click as click, complete_center_controls as controls
from . import complete_center_context as context, complete_center_court as court
from . import castle_tables, framed_modal_canvas as canvas, hd_multires_return_frame as repaint
from . import hd_multires_bounded as bounded, hd_multires_classic_bounded as tail
from . import hd_multires_minimap_bounds as intersection, hd_multires_minimap_relocation as minimap
from . import complete_hd_all_presets_candidate as complete, modal_widgets_all_presets_candidate as widgets
from . import native_present_bounds as native, ordinary_castle_entry_matrix as entry
from . import pe_extension as pe

ROOT = Path(__file__).resolve().parents[2]
SOURCE = "src/patcher/framed_custom.py"
NATIVE = "src/patcher/native_present_bounds.py"
NATIVE_SHA256 = "dd9e2802c5a705512f741c6f3afe9ddcf217fed4f1c2ed228ffbf680a142061d"
SUFFIX = "-nativepresent-relative-loadrows-focus-cursor-castle-canvas-haze-system-commands-groups-entry-edges-encounter-tactical-turn-wasd-campaign-e-pages-validation"
REVISION = "framed_custom_relative_loadrows_focus_cursor_castle_canvas_haze_system_commands_groups_entry_edges_encounter_tactical_turn_wasd_campaign_e_pages_v17"
PRESETS = CASTLE_PRESETS
PRESET_REVISION = "modalwidgets_castle_canvas_haze_system_commands_groups_entry_edges_encounter_tactical_turn_wasd_campaign_e_pages_v13"
GROUP = "framed-relative-mouse-and-centered-load"
MOUSE, PADDING = 0x460A61, 0x4E9810
RESTORE, CURSOR = 0x4024E0, 0x460BB0


# World200 and 1080p builds verify these exact sources, including legacy saves.
# Require the reviewed emitters and keep per-build geometry private.
FIXED_SOURCES = (
    (army_footer, "196d87f5c70f924e79699791eb991a54833740626a3b33aa7c055b21832a507f"),
    (overlays, "e36cf53cadb908aae1bd0754e15037f8d267a9ff6437d2a2a9fe6ede07627b6b"),
    (slots, "8cfeb958d05470f3c9770cb00d1c9ca1bd4276fa5a3f25d6c001b34c5cc01dbb"),
    (barracks, "ff925960c2ccaaf21e9c39e69ac5b616e609d8ef0ddc99b832f54aafc399a20e"),
    (buildings, "62e6f090822b0d0a478ecc99a33a7c5966db97fd737366fd5ec1fbf6ae1d5f44"),
    (context, "41e3c5ca5e13f0e373f0654fad74a1c6c26cdf4e6a1ce0383f8a652048988c5d"),
    (court, "1f0ce170258737bd3532813f45faf72fac7b4d7c3148d14e9aced002a3a8a97d"),
    (click, "c4b9a9e947a1f7fbc196fcf5a3954a9896c461d5780905863ca6d05c849dba6d"),
    (controls, "d316987fd2d0dae65bfabf5f1e7a8f26ca7c78b3e589478eb004c86dde7e1cf9"),
)


def extra_sources():
    from . import framed_backdrop
    pe._identity((ROOT / NATIVE).read_bytes(), NATIVE_SHA256, "native map presentation guard")
    sources = {name: pe._sha(data) for name, data in widgets._sources().items()}
    mapping = intersection.predecessor.source_hashes("modalwidgets")
    pe._require(all(sources.get(name, digest) == digest for name, digest in mapping.items()),
                "map and castle sources differ")
    sources.update(mapping)
    sources.update(framed_backdrop.sources())
    sources[intersection.SOURCE] = pe._sha(Path(intersection.__file__).read_bytes())
    for component, expected in FIXED_SOURCES:
        path = Path(component.__file__)
        pe._identity(path.read_bytes(), expected, path.name)
        sources["src/patcher/" + path.name] = expected
    return {**sources, **native.PINNED, NATIVE: NATIVE_SHA256, SOURCE: pe._sha(Path(__file__).read_bytes()),
            "src/patcher/hd_multires_classic_bounded.py": pe._sha(Path(tail.__file__).read_bytes()),
            "src/patcher/hd_multires_return_frame.py": pe._sha(Path(repaint.__file__).read_bytes()),
            entry.SOURCE: pe._sha(Path(entry.__file__).read_bytes()),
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


def _castle_layers(original, resolution, hashes):
    """Build the same owned 640x480 screens as Modal Widgets on this exact map."""
    sources = widgets._sources()
    pins = {name: pe._sha(data) for name, data in sources.items()}
    pe._require(pins.items() <= hashes.items(), "custom modal source snapshot changed")
    with complete._producer(complete._sources()) as (army, bound, geometry):
        parent, info, _ = army.build_candidate(original, resolution, minimap_viewport=True)
        complete._audit_final(original, parent, info, resolution, bound, geometry)
        pe._require(all(pins.get(name) == digest for name, digest in info["source_sha256"].items())
                    and pins["tools/build_framed_army_candidate.py"] == info["builder_sha256"],
                    "custom army source mismatch")
    owner = info["base_candidate"]
    framed = owner["base_candidate"]
    context = dict(stage=info["stage"], recipe_revision=info["army_revision"], resolution=resolution,
                   predecessor=info, candidate_sha256=pe._sha(parent), source_hashes=pins,
                   **{name: False for name in complete.FALSE_CLAIMS})
    layers = [owner, info]
    with widgets.adapters._producer(sources) as (modules, bound, _):
        for kind, _, _, _ in widgets.LAYERS:
            image, context, _ = widgets._build_layer(original, parent, context, kind, modules, bound, pins)
            pe._require(context["base_candidate_sha256"] == pe._sha(parent)
                        and complete._undo_edits(image, context, bound) == parent
                        and context["resolution"] == resolution
                        and context["modal_state_va"] == owner["state_va"],
                        f"custom {kind} layer differs from its immediate predecessor")
            layers.append(context)
            parent = image
    return parent, framed, layers


def _active_hooks(layers):
    # The owned primary blit replaces the modal canvas hook at the same site.
    # Retain both writes in the replay log and report the last one as active.
    hooks = {}
    replacements = []
    for layer in layers:
        for hook in layer["hooks"]:
            prior = hooks.get(hook["va"])
            if prior is not None:
                pe._require(prior["new_hex"] == hook["old_hex"] and prior["offset"] == hook["offset"],
                            "unexpected custom hook replacement")
                replacements.append(hook["va"])
            hooks[hook["va"]] = hook
    pe._require(replacements == [0x401E30], "unexpected custom hook chain")
    return list(hooks.values())


def _handoff(image, contract):
    """Keep the original CMP operand relocation for the new indirect jump."""
    view = pe.inspect_pe(image)
    _, fields = pe._old_relocations(image, view)
    site = repaint.RETURN_SITE
    ptr = contract["pointer_va"]
    rva = site - view.image_base
    old = repaint.NATIVE_COMPARE
    new = b"\xff\x25" + struct.pack("<I", ptr) + b"\x90"
    hook = pe.HookPatch(view.file_offset(rva, len(old)), rva, site, old, new,
                        "redraw map after releasing the castle canvas",
                        (pe.CodeRelocation(2, "abs32", ptr, "repaint entry pointer"),))
    section = view.sections[-1]
    edits, added, _, _ = pe._prepare_hooks(image, view, (hook,), (rva + 2,), fields,
                                          view.image_base + section.rva, section.raw_size)
    pe._require(section.name.rstrip(b"\0") == b".hdwgt" and added == [rva + 2]
                and ptr - view.image_base in fields
                and struct.unpack_from("<I", image, view.file_offset(ptr - view.image_base, 4))[0]
                    == contract["entry_va"], "custom repaint handoff is not relocated")
    return edits[0]


def _at(emitter, **geometry):
    """Bind the frozen 1080p emitter to a private set of constants for this build."""
    pe._require(isinstance(emitter, FunctionType) and emitter.__closure__ is None
                and emitter.__defaults__ is None and emitter.__kwdefaults__ is None
                and geometry.keys() <= emitter.__globals__.keys(),
                "unexpected castle emitter signature or geometry")
    return FunctionType(emitter.__code__, emitter.__globals__ | geometry, emitter.__name__)


def _meter_edits(dx, bottom):
    # The Framed painter places sprite 5 at 155 + dx, height - 15. Move
    # the stock AP bar and all four cursor tests by the same amounts.
    rows = []
    for va, opcode, value, shift, name in (
        (0x406A1F, "ba", 343, dx, "cursor left"),
        (0x406A2C, "b9", 503, dx, "cursor right"),
        (0x406A36, "68", 476, bottom, "cursor bottom"),
        (0x406A45, "bb", 468, bottom, "cursor top"),
        (0x406B7C, "68", 468, bottom, "meter top"),
        (0x406B81, "68", 363, dx, "meter left"),
    ):
        rows.append((va, _literal(opcode, value), _literal(opcode, value + shift), "army AP " + name))
    return rows


def _caption(start, painter, layout):
    # Keep the four caller checks and native blit fallback from Complete HD.
    # Only the source rectangle differs. The caption sits inside FRAME 5.
    left = 160 + (layout.width - 640) // 2
    code = _at(army_footer.emit, CODE=start, DRAW_FRAME=painter)()
    for prefix, before, after in (("81fb", 803, left), ("81f9", 1066, layout.height - 14),
                                  ("817c2428", 1116, left + 313), ("817c242c", 1079, layout.height - 1)):
        prior = _literal(prefix, before)
        pe._require(code.count(prior) == 1, "unexpected caption bounds check")
        code = code.replace(prior, _literal(prefix, after))
    return code


def _barracks_rows(at, width, startup, buttons):
    # Modal Widgets owns the lower panel, gold text and two cursor rectangles.
    # Emit only the first cursor hook. End the adapter just before the unused
    # gold and panel helpers, keeping the gold help rectangle in screen space.
    rows = _at(barracks.coordinate_edits, CODE=at, LIMIT=at + barracks.LIMIT - barracks.CODE,
               startup=startup, local_buttons=buttons, CURSOR_RECTS=barracks.CURSOR_RECTS[:1])()
    duplicate = {0x432C66, 0x432F94, 0x432F99, 0x433273}
    hidden = {0x433FA7, 0x433FB1, 0x433FBB}
    table = {va: new for va, _, new, _ in rows}
    pe._require(len(table) == len(rows) == 23 and duplicate | hidden | {at} <= table.keys(),
                "unexpected Barracks adapter layout")
    call = table[0x432C66]
    pe._require(len(call) == 5 and call[0] == 0xE8, "expected Barracks gold call")
    size = 0x432C66 + 5 + struct.unpack_from("<i", call, 1)[0] - at
    pe._require(0 < size < len(table[at]), "invalid Barracks adapter length")
    dx, _ = startup.ORIGIN
    for va, old, new, purpose in rows:
        if va in duplicate:
            continue
        if va == at:
            old, new = old[:size], new[:size]
        if va in hidden:
            pe._require(new == _literal("b8", 1920 + dx), "unexpected hidden button position")
            new = _literal("b8", width + dx)
        yield va, old, new, purpose


def _rooms(original, image, layout, owner, start):
    """Keep local draws on the canvas and move primary controls with it."""
    origin = (layout.width - 640) // 2, (layout.height - 480) // 2
    for va, size in ((overlays.SPRITE, 0xB7), (0x421C40, 0x20), (0x422507, 20),
                     (overlays.BACK, 57), (overlays.BACK_ACTION, 18), (overlays.WIDGETS, 0x9B)):
        pe._require(entry._read(image, va, size) == entry._read(original, va, size),
                    f"castle renderer or widget owner differs at {va:#x}")
    startup = SimpleNamespace(ORIGIN=origin, _branch=slots._branch, _literal=slots._literal,
                              CURSOR=slots.CURSOR, RESTORE=slots.RESTORE)
    buttons = _at(barracks.local_buttons, startup=startup)
    code, entries = _at(overlays.emit, CODE=start, ORIGIN=origin, STATE=owner["state_va"],
                        IS_ACTIVE=owner["modal_entry_vas"]["is_active"])()
    edits = [
        (overlays.SPRITE, overlays.PROLOGUE, _branch(0xE9, overlays.SPRITE, entries["sprite"]) + b"\x90",
         "place castle animations on the visible canvas"),
        (overlays.BACK_POLL, _branch(0xE8, overlays.BACK_POLL, overlays.WIDGETS),
         _branch(0xE8, overlays.BACK_POLL, entries["back"]), "poll the visible castle Back button"),
    ]
    for module in (barracks, court, buildings):
        at = start + len(code)
        if module is barracks:
            component = tuple(_barracks_rows(at, layout.width, startup, buttons))
        elif module is court:
            component = _at(court.coordinate_edits, CODE=at, END=at + court.END - court.CODE,
                            DX=origin[0], DY=origin[1])()
        else:
            component = _at(buildings.coordinate_edits, CODE=at, LIMIT=at + buildings.LIMIT - buildings.CODE,
                            startup=startup, local_buttons=buttons)()
        payload = [row for row in component if row[0] == at]
        pe._require(len(payload) == 1 and payload[0][1] == bytes(len(payload[0][2])),
                    "room adapter did not emit one contiguous payload")
        code += payload[0][2]
        edits.extend(row for row in component if row[0] != at)
    # The native caller still has the menu renderer during this repaint.
    # Preserve it while the map draws its frame, panel and incomplete tiles.
    restore = start + len(code)
    code += _at(click.map_return, CODE=restore)()
    edits.append((controls.RESTORE, _branch(0xE8, controls.RESTORE, controls.CONTINUE),
                  _branch(0xE8, controls.RESTORE, restore), "repaint as map owner before restoring input"))
    edits.extend(_at(context.coordinate_edits, startup=startup)())
    return code, edits


CASTLE_HIT, OLD_HIT, CASTLE_RESULT = 0x422520, 0x51B7A0, 0x422544
# The old jump displaced four absolute operands. Cover the entire instruction
# sequence so rebasing can no longer change the relative jump or its padding.
HIT_FIELDS = (0x422522, 0x422528, 0x42252E, 0x422533)


def _castle_hit(start, layout):
    """Test local coordinates before asking the 640-by-480 building mask for a pixel."""
    a = native.clip._Assembler(start)
    # EAX is the mask. The inherited adapter used EDI for its dispatch table.
    # Read the physical cursor and scale from this image, even after rebasing.
    a.emit("e800000000")
    anchor = start + len(a.code)
    a.emit("5f")
    for opcode, target in (("8b9f", 0x544D00), ("8a8f", 0x54512C),
                           ("8b97", 0x544CFC), ("8987", 0x511230)):
        a.emit(opcode)
        a.code.extend(struct.pack("<i", target - anchor))
    a.emit("d3fb 8bb8b8000000 d3fa")
    for sub, cmp, extent, size in (("81ea", "81fa", layout.width, 640), ("81eb", "81fb", layout.height, 480)):
        a.emit(sub)
        a.u32((extent - size) // 2)
        a.emit(cmp)
        a.u32(size)
        a.branch("0f83", "outside")  # unsigned, so a negative coordinate misses too
    a.emit("ff5710")
    a.branch("e9", "result")
    a.label("outside")
    a.emit("31c0")                  # no building in the shaded margin
    a.label("result")
    a.code.extend(_branch(0xE9, start + len(a.code), CASTLE_RESULT))
    return a.finish()


def _castle_gate(start, admission):
    """Check the native caller through the extra call that takes the map snapshot."""
    gate = bytearray(entry.emit_gate(start, admission)[0])
    rows = dict(click.click_edits())["castle-click"]
    pe._require(len(rows) == 2, "unexpected castle caller checks")
    for address, old, new, _ in rows:
        at = address - click.entry.GATE
        end = at + len(old)
        pe._require(0 <= at < end <= len(gate) and gate[at:end] == old
                    and old[:-1] == new[:-1] and new[-1] == old[-1] + 4,
                    "unexpected castle caller stack check")
        gate[at:end] = new
    return bytes(gate)


def _navigation(original, image, layout, stage, owner):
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
    code, relocations, contract = repaint.emit(bundle, owner, pe, native.clip, canvas, layout)
    # Building_GetInto temporarily switches from the map to the native
    # renderer. Accept that exact call stack without admitting other owners.
    admission = entry.derive_admission(original, image, owner)
    gate_va = guard.base_va + len(code)
    gate = _castle_gate(gate_va, admission)
    old = b"\x0f\x85" + struct.pack("<i", admission.reject - admission.hook - 6)
    sites.append((admission.hook, old, _branch(0xE9, admission.hook, gate_va) + b"\x90",
                  "admit the original castle click to the owned canvas"))
    rooms_va = gate_va + len(gate)
    rooms, room_edits = _rooms(original, image, layout, owner, rooms_va)
    caption_va = rooms_va + len(rooms)
    caption = _caption(caption_va, contract["draw_frame_va"], layout)
    site = army_footer.CAPTURE
    sites.append((site, _branch(0xE8, site, army_footer.BLIT), _branch(0xE8, site, caption_va),
                  "save the map caption background from the painted memory frame"))
    hit_va = caption_va + len(caption)
    hit = _castle_hit(hit_va, layout)
    from . import framed_system_menu
    menu_va = hit_va + len(hit)
    menu, menu_edits = framed_system_menu.emit_controls(menu_va, layout)
    padding = b"\x90" * (CASTLE_RESULT - CASTLE_HIT - 5)
    sites.append((CASTLE_HIT, _branch(0xE9, CASTLE_HIT, OLD_HIT) + padding,
                  _branch(0xE9, CASTLE_HIT, hit_va) + padding,
                  "ignore the shaded margins outside the castle building mask"))
    bundle = replace(bundle, code=code + gate + rooms + caption + hit + menu, relocations=relocations, entries={
        **bundle.entries, "repaint": contract["entry_va"], "castle_entry": gate_va, "rooms": rooms_va,
        "map_caption": caption_va, "castle_hit": hit_va, "menu": menu_va})
    hooks = []
    for va, old, new, purpose in sites:
        rva = va - view.image_base
        offset = view.file_offset(rva, len(old))
        target = va + 5 + struct.unpack_from("<i", new, 1)[0]
        pe._require(guard.base_va <= target < guard.base_va + len(bundle.code), "adapter target out of bounds")
        hooks.append(pe.HookPatch(offset, rva, va, old, new, purpose, (pe.CodeRelocation(1, "rel32", target, purpose),)))
    # Reuse the tail allocator so the internal absolute repaint pointer and
    # every native absolute operand are represented in the HIGHLOW table.
    pe._require(len(view.sections) == 15 and view.sections[-1].name.rstrip(b"\0") == b".hdwgt",
                "expected the owned widget section last")
    removed = tuple(va - view.image_base for va in HIT_FIELDS)
    result, edits, added = tail._append(image, bundle, tuple(hooks), removed)
    metadata = dict(stage=stage, candidate_sha256=pe._sha(result), base_candidate_sha256=pe._sha(image),
                    hooks=[e.metadata() for e in edits[:len(hooks)]], edits=[e.metadata() for e in edits],
                    new_highlow_count=added, removed_highlow_rvas=removed, entry_vas=bundle.entries)
    return result, metadata, _handoff(result, contract), room_edits, menu_edits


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


def _edits(original, image, patches, dx, dy, rooms):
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
    rows.extend(_meter_edits(dx, 2 * dy))
    rows.extend(rooms)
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


def _probe(image, hooks, edits, stage, resolution, clipping):
    """Verify installed controls, map calls, section headers and installed payloads."""
    view = pe.inspect_pe(image)
    spans = [(view.image_base, image[:view.headers_size])]
    for section in view.sections[7:]:
        spans.append((view.image_base + section.rva, image[section.raw_offset:section.raw_offset + section.raw_size]))
    spans += [(h["va"], bytes.fromhex(h["new_hex"])) for h in hooks + clipping]
    # The vertical intersection helper replaces the original cave's trailing
    # padding. Checking the old zeros as well would reject every valid build.
    prefix = minimap.clip.MINIMAP_CLIP_CAVE[:intersection.HELPER_RVA - minimap.CAVE_RVA]
    cave = prefix + intersection.VERTICAL_CLIP
    pe._require(len(cave) == len(minimap.clip.MINIMAP_CLIP_CAVE), "minimap helper extent changed")
    spans.extend(((view.image_base + minimap.HOOK_RVA, minimap.clip.MINIMAP_CLIP_HOOK),
                  (view.image_base + minimap.CAVE_RVA, cave)))
    spans += [(e.va, e.new) for e in edits]
    lines = []
    for va, data in spans:
        if data and va != view.image_base:
            offset = view.file_offset(va - view.image_base, len(data))
            pe._require(image[offset:offset+len(data)] == data, f"stale probe comparison at {va:#x}")
        for i in range(0, len(data), 64):
            checks = " | ".join(f"(by({va+i+j:08x}) != {b:x})" for j, b in enumerate(data[i:i+64]))
            lines.append(".if (" + checks + ") { .echo CUSTOM_CONTROLS_FAIL; q }")
    lines.append(f".echo CUSTOM_CONTROLS_PASS candidate_sha256={pe._sha(image)} stage={stage} resolution={resolution}")
    return "\n".join(lines) + "\n"


def build_candidate(original: bytes, resolution: str):
    return _build(original, resolution, preset=False)


def build_preset(original: bytes, resolution: str):
    pe._require(resolution in PRESETS, "unsupported castle preset")
    return _build(original, resolution, preset=True)


def _build(original, resolution, *, preset):
    from . import framed_backdrop
    pe._identity(original, pe.ORIGINAL_SHA256, "original")
    sources = extra_sources()
    layout = FramedViewport(*parse_dimensions(resolution))
    parent, base, layers = _castle_layers(original, resolution, sources)
    pe._require(pe._sha(parent) == layers[-1]["candidate_sha256"] and base["original_sha256"] == pe.ORIGINAL_SHA256
                and base["resolution"] == resolution and base["minimap_viewport"] is True
                and base["validation_stage_only"] is True and tuple(base["layout_contract"]["full_tiles"]) == layout.full_tiles,
                "unexpected Framed predecessor")
    dx, dy = (layout.width - 640) // 2, (layout.height - 480) // 2
    stage = castle_preset_stage() if preset else base["stage"].removesuffix("-validation") + SUFFIX
    # The army predecessor links the canvas to the Framed paint and input entries.
    # Pin those six guards before adding any new navigation or room code.
    identity = dict(candidate_sha256=pe._sha(parent), resolution=resolution, predecessor=layers[1])
    protected, capability = bounded.integrate(
        parent, identity, profile="modalwidgets", resolution=resolution, selected_stage=stage)
    relocated, relocation_edits = minimap._relocate_table(protected, stage)
    parent, clipping = intersection._edit(relocated, stage)
    pe._require(capability["guard_count"] == 6 and capability["bounded_small_world_integrated"] is True
                and capability["small_world_input_enabled"] is True,
                "incomplete map paint or input guards")
    image, bounds, handoff, rooms, menu = _navigation(original, parent, layout, stage, layers[0])
    pe._require(pe._sha(image) == bounds["candidate_sha256"] and pe._sha(parent) == bounds["base_candidate_sha256"],
                "unexpected native guard identity")
    changes = _edits(original, image, base["selected_patches"], dx, dy, [*rooms, *menu])
    menu_sites = {va for va, *_ in menu}
    room_sites = {va for va, *_ in rooms}
    pe._require(len(menu_sites) == len(menu) and not room_sites & menu_sites, "overlapping menu edits")
    changes.append(handoff)
    output = bytearray(image)
    for edit in changes:
        pe._require(output[edit.offset:edit.offset + len(edit.old)] == edit.old, "overlapping custom edits")
        output[edit.offset:edit.offset + len(edit.new)] = edit.new
    output = bytes(output)
    output, lifted, castle = castle_tables._install(
        original, output, layout.width, layout.height, pe._sha(output))
    output, shade_edits, backdrop = framed_backdrop.install(
        output, layout, layers[0], layers[1], castle["output_sha256"],
        bounded=capability["helper"]["entries"], original=original)
    count = len(castle_tables.SITES)
    hooks = _active_hooks([base, *layers, bounds]) + [handoff.metadata()] + [
        entry.metadata() for entry in lifted[:count]]
    # The inspection redirect supersedes the earlier selected-army draw hook.
    # Preserve both in the reversible edit log and one in the live hook list.
    installed = [e.metadata() for e in shade_edits[:backdrop["hook_count"]]]
    portraits = backdrop["temporary_portraits_va"]
    prior = {h["va"]: h for h in hooks}
    final = {h["va"]: h for h in installed}
    pe._require(len(final) == len(installed) and prior.keys() & final.keys() == {portraits}
                and prior[portraits]["offset"] == final[portraits]["offset"]
                and prior[portraits]["new_hex"] == final[portraits]["old_hex"],
                "unexpected portrait hook replacement")
    hooks = [h for h in hooks if h["va"] != portraits] + installed
    for hook in hooks:
        code = bytes.fromhex(hook["new_hex"])
        pe._require(output[hook["offset"]:hook["offset"] + len(code)] == code, "inactive custom hook")
    # The RX section and headers are already checked by the probe. Also verify the
    # restored data at the former adapter positions, outside executable memory.
    _, fields = pe._old_relocations(output, pe.inspect_pe(output))
    pe._require(minimap.DISPLACED not in fields and set(minimap.ABSOLUTE_FIELDS) <= set(fields)
                and set(capability["added_highlow_rvas"]) <= set(fields), "map relocations lost")
    first_control = backdrop["hook_count"]
    edge_start = first_control - backdrop["edge_hooks"]
    command_start = edge_start - backdrop["command_hooks"]
    edge_control = first_control + backdrop["command_controls"]
    battle_start = command_start - backdrop["battle_hooks"]
    turn_start = battle_start - backdrop["turn_hooks"]
    wasd_start = turn_start - backdrop["wasd_hooks"]
    battle_control = edge_control + backdrop["edge_controls"]
    battle_end = battle_control + backdrop["battle_controls"]
    last_control = battle_end + backdrop["page_controls"]
    controls = shade_edits[first_control:last_control]
    probe = _probe(output, hooks, changes + lifted[count:2 * count] + controls, stage, resolution, clipping)
    closure = {**base["source_sha256"], **sources}
    for path, digest in closure.items():
        pe._identity((ROOT / path).read_bytes(), digest, path)
    if not preset:
        del closure["tools/build_framed_candidate.py"]
    edits = [dict(e, stage=base["stage"], group="framed") for e in base["edits"]]
    for layer in layers:
        edits += [dict(e, stage=layer["stage"], group="owned-castle-and-army") for e in layer["edits"]]
    edits += capability["edits"] + relocation_edits + clipping
    edits += [dict(e, stage=bounds["stage"], group="bounded-map-and-centered-camera") for e in bounds["edits"]]
    encounter = framed_backdrop.menus.ENCOUNTER_SITES
    for edit in changes:
        group = "centered-castle-controls" if edit.va in room_sites else GROUP
        if edit.va in menu_sites:
            group = "centered-encounter" if edit.va in encounter else "centered-system-menu"
        if edit.purpose.startswith("army AP "):
            group = "selected-army-footer"
        edits.append(dict(edit.metadata(), stage=stage, group="castle-return" if edit is handoff else group))
    edits += [dict(e.metadata(), stage=stage, group=castle_tables.REVISION) for e in lifted]
    for index, edit in enumerate(shade_edits):
        group = "centered-encounter" if edit.va in encounter else "framed-castle-backdrop"
        if edit.va == framed_backdrop.campaign_label.SITE:
            group = framed_backdrop.campaign_label.GROUP
        elif battle_end <= index < last_control:
            group = "centered-pages-and-films"
        elif wasd_start - backdrop["end_turn_hooks"] <= index < wasd_start:
            group = framed_backdrop.map_end_turn.GROUP
        elif wasd_start <= index < turn_start:
            group = framed_backdrop.wasd.GROUP
        elif turn_start <= index < battle_start:
            group = "centered-turn-picture"
        elif battle_start <= index < command_start or battle_control <= index < battle_end:
            group = "centered-tactical-window"
        elif command_start <= index < battle_control:
            edge = edge_start <= index < first_control or index >= edge_control
            group = "centered-map-edges" if edge else "framed-map-commands"
        edits.append(dict(edit.metadata(), stage=stage, group=group))
    metadata = dict(schema=REVISION, stage=stage, backdrop=backdrop, resolution=resolution,
                    original_sha256=pe.ORIGINAL_SHA256,
                    castle_tables=castle, modal_state_va=layers[0]["state_va"],
                    source_sha256=closure, output_sha256=pe._sha(output), probe_sha256=pe._sha(probe.encode()),
                    parent_sha256=pe._sha(image), framed_sha256=base["output_sha256"],
                    selected_patches=base["selected_patches"], edits=edits, hooks=hooks,
                    layout_contract=base["layout_contract"], minimap_viewport=True, native_offset=(dx, dy),
                    bounded_world={k: v for k, v in capability.items() if k != "edits"},
                    bounded_small_world_integrated=True, small_world_input_enabled=True,
                    navigation_entries=bounds["entry_vas"], navigation_highlow_count=bounds["new_highlow_count"],
                    navigation_removed_highlow=bounds["removed_highlow_rvas"],
                    validation_stage_only=True, runtime_executed=False, manual_input_proof=False,
                    promotion_ready=False, installation_ready=False)
    if preset:
        # The named launcher's writer binds the builder as well as its sources.
        pe._require(closure == sources, "unexpected preset builder source")
        records = metadata.pop("selected_patches") + metadata.pop("edits")
        metadata.update(profile="modalwidgets", recipe_revision=PRESET_REVISION,
                        source_hashes=metadata.pop("source_sha256"), patch_records=records,
                        candidate_sha256=metadata.pop("output_sha256"), runtime_verified=False)
    return output, metadata, probe
