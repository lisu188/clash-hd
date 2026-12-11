"""Place the 1080p startup Load list on the physical center of its native menu."""
import struct
from pathlib import Path

from . import battle_hd_complete_castle_panel as parent

pe = parent.pe
RESOLUTION = parent.RESOLUTION
BASE_SHA256 = parent.BASE_SHA256
STAGE = parent.STAGE.removesuffix("-validation") + "-loadrows-validation"
REVISION = "complete_hd_tactical_startup_load_rows_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_startup_slots.py"
GROUP = "center-startup-save-slot-rows"
ORIGIN = ((1920 - 640) // 2, (1080 - 480) // 2)
PADDING = 0x643760
PARENT_DISPATCH = 0x643750
RESTORE = 0x4024E0
CURSOR = 0x460BB0
RATIONALE = "Read the native startup Load row backing and restore, label and select the centered physical row."


def source_hashes():
    return parent.source_hashes() | {SOURCE: pe._sha(Path(__file__).read_bytes())}


def _literal(encoding, value):
    return bytes.fromhex(encoding) + struct.pack("<I", value)


def _branch(opcode, va, target):
    return bytes([opcode]) + struct.pack("<i", target - va - 5)


def _code():
    dx, dy = ORIGIN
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


def coordinate_edits():
    dx, dy = ORIGIN
    code, copy = _code()
    edits = [(PADDING, bytes(len(code)), code, "cursor and native-source copy adapters")]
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


def _install(original, image, ancestry):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._identity(image, parent.CANDIDATE_SHA256, "castle-panel tactical parent")
    pe._require(ancestry["stage"] == parent.STAGE and ancestry["recipe_revision"] == parent.REVISION
                and ancestry["resolution"] == RESOLUTION and ancestry["candidate_sha256"] == parent.CANDIDATE_SHA256
                and ancestry["castle_return_panel"]["dispatch"] == PARENT_DISPATCH, "tactical parent metadata differs")
    view = pe.inspect_pe(image)
    rx = view.sections[-2]
    dispatch_offset = view.file_offset(PARENT_DISPATCH - view.image_base, 10)
    expected = _branch(0xE8, PARENT_DISPATCH, parent.RECOMPOSE) + _branch(0xE9, PARENT_DISPATCH + 5, parent.FRAME_PRESENTER)
    size = len(_code()[0])
    pe._require(rx.name.rstrip(b"\0") == b".hdbtl" and rx.characteristics == pe.RX_CODE
                and image[dispatch_offset:dispatch_offset + 10] == expected
                and PARENT_DISPATCH + 10 <= PADDING
                and PADDING + size <= view.image_base + rx.rva + min(rx.raw_size, rx.virtual_size)
                and view.relocation_rva + view.relocation_size <= PADDING - view.image_base,
                "owned post-castle RX padding differs")
    _, relocations = pe._old_relocations(image, view)
    result, edits = bytearray(image), []
    for va, old, new, purpose in coordinate_edits():
        rva = va - view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(len(old) == len(new) and image[at:at + len(old)] == old and
                    all(rva + len(old) <= loc or loc + 4 <= rva for loc in relocations),
                    f"startup row owner or expected bytes differ at {va:#x}")
        edits.append(pe.ByteEdit(at, rva, va, old, new, purpose))
        result[at:at + len(old)] = new
    return bytes(result), edits


def issue(original, image, ancestry, parent_probe):
    sources = source_hashes()
    pe._require(ancestry["source_hashes"] == parent.source_hashes()
                and ancestry["probe_sha256"] == pe._sha(parent_probe.encode("ascii")) == parent.PROBE_SHA256,
                "source-issued castle-panel predecessor required")
    final, edits = _install(original, image, ancestry)
    view = pe.inspect_pe(final)
    generic = parent.previous.mouse.repairs
    rows = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, rows, expected_base_sha256=BASE_SHA256, view=view) == final,
                "original-to-final replay differs")
    for row in rows:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_complete_hd_startup_load_rows_v1",
                candidate_sha256=pe._sha(final), candidate_bytes=len(final), source_hashes=sources,
                predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
                patch_records=rows, stage_edits=[dict(e.metadata(), stage=STAGE, group=GROUP) for e in edits],
                startup_slot_list=dict(origin=ORIGIN, native_row_top=155, row_pitch=22, rows=10,
                                       native_source_preserved=True))
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode("ascii")))
    pe._require(source_hashes() == sources, "startup Load sources changed while issuing")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "startup Load row correction requires 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
