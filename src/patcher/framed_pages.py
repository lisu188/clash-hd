"""Start the Framed single-player builds at the centered main menu."""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import struct
from types import ModuleType, SimpleNamespace

from src.display_plan import pages_preset_stage

from . import complete_center_pages as pages, complete_center_window_places as places
from . import framed_custom as maps, framed_solo as parent, menu_start, pe_extension as pe

PRESETS = parent.PRESETS
PRESET_REVISION = "modalwidgets_castle_canvas_haze_system_commands_groups_entry_edges_encounter_tactical_turn_wasd_campaign_e_solo_pages_v14"
REVISION = "framed_custom_relative_loadrows_focus_cursor_castle_canvas_haze_system_commands_groups_entry_edges_encounter_tactical_turn_wasd_campaign_e_solo_pages_v18"
SUFFIX = parent.SUFFIX.removesuffix("-validation") + "-pages-validation"
GROUP = "centered-pages-and-films"


def extra_sources():
    sources = parent.extra_sources()
    pe._identity(Path(places.__file__).read_bytes(), "680547c325077981213417e55ab34a5adeaac1a74a599e21199b03f073753327",
                 "centered windows")
    for path in (Path(__file__), Path(menu_start.__file__), Path(places.__file__)):
        sources["src/patcher/" + path.name] = pe._sha(path.read_bytes())
    return sources


def geometry(w, h, storage):
    left, top = (w - 640) // 2, (h - 480) // 2
    return SimpleNamespace(width=w, height=h, window=(left, top, w-left, h-top), menu_picture=storage + 0xB28)


def emit_pages(start, g):
    """Use one screen origin for films, menu surfaces, text and input."""
    left, top = g.window[:2]
    size = dict(W=g.width, H=g.height)
    shift = dict(DX=left, DY=top)
    frames = dict(KEEP=(left + 200, top + 100), HARBOUR=(left + 100, top + 100),
                  FILM_FRAME=(left + 80, top + 80), FILM=(left + 100, top + 100))
    code = bytearray()
    labels = {}
    steps = maps._at(places.steps, CODE=start, LIMIT=start + 512, **shift, **frames)
    for name, at, body in steps():
        pe._require(at == start + len(code), "window step address differs")
        labels[name] = at
        code.extend(body)
    call = maps._at(places._call, STEP=labels)
    rows = [*menu_start.STARTUP,
            (0x519A00, struct.pack("<4i", 0, 0, 640, 480), struct.pack("<4i", *g.window),
             "Center full-screen films selected after startup at their original size.")]
    for emit in (places.windows, places.films):
        for purpose, edits in maps._at(emit, _call=call, **shift, **size, **frames)():
            rows.extend((*row, purpose) for row in edits)

    # Map construction replaces the 640x480 menu picture. Keep its pointer
    # in the private RW section and put it back before drawing the next page.
    # The Framed menu already handles its own shaded cursor in emit_shade.
    page_labels = {}
    for name, make, _ in pages.PARTS:
        if name != "shaded":
            page_labels[name] = start + len(code)
            code.extend(maps._at(make, SMALL=g.menu_picture, **size, **shift)(page_labels[name]))
    page = maps._at(pages.page_edits, STEP=pages.STEP | page_labels, steps=lambda: (),
                    POINTER=maps.PADDING, COPY=maps._code(left, top)[1], **size, **shift)
    for group, edits in page():
        if group != "window-pointer":
            rows.extend(edits)
    pe._require(len(code) <= 512, "page adapters exceed reserved space")
    return bytes(code), rows


def _pages(start, g, _image, info):
    code, rows = emit_pages(start, g)
    info.update(page_controls=len(rows), movie_rect=g.window, menu_picture_va=g.menu_picture)
    return code, rows


def _install(image, layout, info, emit, padding=None):
    # The existing backdrop reserves a whole number of pages of read-only
    # executable memory. Back only the extra file blocks we actually need.
    view = pe.inspect_pe(image)
    section, state = view.sections[-2:]
    base, storage = view.image_base, info["storage_va"]
    rva = section.rva + section.raw_size
    pe._require(section.name.rstrip(b"\0") == b".hdwgt" and section.characteristics == pe.RX_CODE
                and section.raw_offset + section.raw_size == len(image)
                and base + section.rva + section.virtual_size == storage == base + state.rva
                and state.name == b".hdshade" and state.characteristics == 0xC0000080
                and state.raw_size == 0 and state.virtual_size == info["storage_bytes"]
                and info["end_turn_state_va"] == storage + 0xB24, "unexpected Framed interface layout")
    g = geometry(*layout, storage)
    pe._require(tuple(info["turn_picture"]) == g.window, "menu and handoff origins disagree")
    start, limit = (base + rva, storage) if padding is None else padding
    if padding is not None:
        pe._require(base + section.rva <= start < limit <= base + rva, "invalid Framed RX padding")
    code, rows = emit(start, g, image, info)
    pe._require(code and start + len(code) <= limit, "Framed interface exceeds RX reserve")
    if padding is not None:
        rows.append((start, bytes(len(code)), code, "install interface code in verified RX padding"))
    _, relocations = pe._old_relocations(image, view)
    edits = []
    for va, old, new, why in rows:
        at = va - base
        off = view.file_offset(at, len(old))
        pe._require(len(old) == len(new) and old and old != new and image[off:off+len(old)] == old,
                    f"unexpected menu control at {va:#x}")
        pe._require(all(p not in relocations for p in range(at-3, at+len(old))), "relocated control field")
        edits.append(pe.ByteEdit(off, at, va, old, new, why))
    spans = sorted((e.offset, e.offset + len(e.old)) for e in edits)
    pe._require(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), "overlapping menu controls")
    if padding is None:
        tail = code + bytes(-len(code) % view.file_alignment)
        pe._require(start + len(tail) <= storage, "Framed interface exceeds RX reserve")
        for off, size in ((section.header_offset + 16, section.raw_size), (view.optional_offset + 4, view.size_of_code)):
            edits.append(pe.ByteEdit(off, off, base + off, struct.pack("<I", size),
                                    struct.pack("<I", size + len(tail)), "extend the Framed interface code"))
        edits.append(pe.ByteEdit(len(image), rva, base + rva, b"", tail, "append centered interface adapters"))
    result = bytearray(image)
    for edit in edits:
        stop = edit.offset + len(edit.old)
        pe._require(result[edit.offset:stop] == edit.old and (edit.old or edit.offset == len(result)),
                    "Framed menu preimage differs")
        result[edit.offset:stop] = edit.new
    final = bytes(result)
    after = pe.inspect_pe(final)
    pe._require(after.sections[:-2] == view.sections[:-2] and after.sections[-1] == state
                and after.image_size == view.image_size and pe._old_relocations(final, after)[1] == relocations,
                "Framed menu changed the runtime layout")
    return final, edits


@dataclass(frozen=True)
class FramedExtension:
    """Verify a Framed predecessor, install its extension and preserve rollback data."""
    previous: ModuleType
    suffix: str
    revision: str
    preset_revision: str
    preset_stage: Callable
    sources: Callable
    group: str
    emit: Callable
    padding: Callable | None = None

    def _build(self, original, resolution, *, preset):
        previous = self.previous
        pe._identity(original, pe.ORIGINAL_SHA256, "retail executable")
        sources = self.sources()
        build = previous.build_preset if preset else previous.build_candidate
        image, meta, script = build(original, resolution)
        source_key = "source_hashes" if preset else "source_sha256"
        digest_key = "candidate_sha256" if preset else "output_sha256"
        records = meta["patch_records" if preset else "edits"]
        expected = previous.extra_sources()
        if not preset:
            del sources["tools/build_framed_candidate.py"], expected["tools/build_framed_candidate.py"]
        pe._require(meta["schema"] == previous.REVISION and meta["resolution"] == resolution
                    and meta["original_sha256"] == pe.ORIGINAL_SHA256 and meta["validation_stage_only"] is True
                    and meta[source_key] == expected and expected.items() <= sources.items(), "unexpected Framed predecessor")
        pe._identity(image, meta[digest_key], "Framed predecessor image")
        pe._identity(script.encode("ascii"), meta["probe_sha256"], "Framed predecessor probe")
        prefix = previous.SUFFIX.removesuffix("-validation")
        pe._require(self.suffix.startswith(prefix + "-"), "unexpected interface suffix")
        stage = meta["stage"].removesuffix("-validation") + self.suffix[len(prefix):]
        if preset:
            pe._require(stage == self.preset_stage() and meta["recipe_revision"] == previous.PRESET_REVISION,
                        "Framed preset stage differs")
            meta["recipe_revision"] = self.preset_revision
        else:
            pe._require(stage.endswith(self.suffix), "Framed custom stage differs")
        info = meta["backdrop"]
        padding = self.padding(records, info) if self.padding else None
        final, edits = _install(image, maps.parse_dimensions(resolution), info, self.emit, padding)
        records.extend(dict(edit.metadata(), stage=stage, group=self.group) for edit in edits)
        probe = parent._probe(final, meta["hooks"], records, stage, resolution)
        meta.update(stage=stage, schema=self.revision, predecessor_candidate_sha256=meta[digest_key],
                    predecessor_probe_sha256=meta["probe_sha256"], probe_sha256=pe._sha(probe.encode("ascii")))
        meta[digest_key], meta[source_key] = pe._sha(final), sources
        for name, digest in sources.items():
            pe._identity((maps.ROOT / name).read_bytes(), digest, name)
        return final, meta, probe

    def build_candidate(self, original, resolution):
        pe._require(parent.is_custom_size(resolution), "reserved Framed size")
        return self._build(original, resolution, preset=False)

    def build_preset(self, original, resolution):
        pe._require(resolution in PRESETS, "unsupported castle preset")
        return self._build(original, resolution, preset=True)


_build = FramedExtension(parent, SUFFIX, REVISION, PRESET_REVISION, pages_preset_stage, extra_sources, GROUP, _pages)
build_candidate, build_preset = _build.build_candidate, _build.build_preset
