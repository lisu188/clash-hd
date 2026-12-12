"""Place castle ambient sprites and its Back widget on the owned 1080p primary."""
from pathlib import Path
import struct

from . import battle_hd_complete_castle_load_rows as previous
from . import framed_modal_canvas as canvas
from . import ordinary_castle_entry_matrix as native
from .partial_tile_clip import _Assembler

pe = previous.pe
BASE_SHA256 = previous.BASE_SHA256
RESOLUTION = previous.RESOLUTION
STAGE = previous.STAGE.removesuffix("-validation") + "-castleoverlays-validation"
REVISION = "complete_hd_tactical_castle_overlays_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_castle_overlays.py"
GROUP = "center-natural-castle-overlays"
RATIONALE = "Place native castle animation, cursor intersection and Back activation at the displayed castle origin."
PARENT_PROBE = "288b458ee3519f230fe6593290390a516d6515a5025773a3460f35898cdb59d2"
CANDIDATE_SHA256 = "707fabb9b2e38f14bd167948ba592676e6cd8aafcb44d8e217cc997dbb751381"
PROBE_SHA256 = "5d27ac9555fd9170b7cb7598d2c9fe7e84d8e7c176b1e92579856e4f3f081854"
CODE, RX_END = 0x5C7C80, 0x5C7E00
SPRITE, BACK_POLL, WIDGETS = 0x421740, 0x422516, 0x419DC0
BACK, IS_ACTIVE, STATE = 0x513D98, 0x576628, 0x596000
BACK_ACTION = 0x420840
ORIGIN = (640, 300)
PROLOGUE = bytes.fromhex("56575583ec0c")


def source_hashes():
    return previous.source_hashes() | {SOURCE: pe._sha(Path(__file__).read_bytes())}


def _branch(op, va, target):
    return bytes([op]) + struct.pack("<i", target-va-5)


def emit():
    a = _Assembler(CODE)
    entries = {}

    def label(name):
        a.label(name)
        entries[name] = CODE+len(a.code)

    def transfer(op, target):
        a.code.extend(_branch(op, CODE+len(a.code), target))

    def anchor():
        a.emit("e800000000")
        base = CODE+len(a.code)
        a.emit("5f")  # EDI holds the relocated instruction address.
        return base

    def disp(target, base):
        a.code.extend(struct.pack("<i", target-base))

    label("sprite")
    a.emit("9c60")
    a.branch("e8", "primary")
    a.emit("85c0")
    a.branch("0f84", "sprite_body")
    # The ambient layer loads screen X into EAX and Y into EDX. Translate
    # before the cursor intersection and the drawing callback consume them.
    for saved, limit in ((28, 640), (20, 480)):
        a.emit("817c24" + bytes([saved]).hex())
        a.u32(limit)
        a.branch("0f83", "sprite_body")
    for saved, offset in ((28, ORIGIN[0]), (20, ORIGIN[1])):
        a.emit("814424" + bytes([saved]).hex())
        a.u32(offset)
    a.label("sprite_body")
    a.emit("619d")
    a.code.extend(PROLOGUE)
    transfer(0xE9, SPRITE+len(PROLOGUE))

    label("back")
    a.emit("9c60")
    a.branch("e8", "primary")
    a.emit("85c0")
    a.branch("0f84", "back_original")
    base = anchor()
    a.emit("8d87"); disp(BACK, base)
    a.emit("3944241c")
    a.branch("0f85", "back_original")
    a.emit("83381f")
    a.branch("0f85", "back_original")
    a.emit("817804b0010000")
    a.branch("0f85", "back_original")
    a.emit("8d97"); disp(BACK_ACTION, base)
    a.emit("395020")
    a.branch("0f85", "back_original")
    # The original poll uses the same descriptor for bounds, hover repaint,
    # and the pressed/release action on primary. Keep its identity and flags.
    a.emit("c700"); a.u32(31+ORIGIN[0])
    a.emit("c74004"); a.u32(432+ORIGIN[1])
    a.emit("619d")
    transfer(0xE8, WIDGETS)
    a.emit("9c60")
    base = anchor()
    a.emit("8d87"); disp(BACK, base)
    a.emit("c7001f000000c74004b0010000619dc3")
    a.label("back_original")
    a.emit("619d")
    transfer(0xE9, WIDGETS)

    label("primary")
    base = anchor()
    a.emit("8d87"); disp(canvas.PRIMARY, base)
    a.emit("3987"); disp(canvas.RENDER, base)
    a.branch("0f85", "inactive")
    a.emit("83bf"); disp(STATE+canvas.STATE["fault"], base); a.emit("00")
    a.branch("0f85", "inactive")
    transfer(0xE9, IS_ACTIVE)  # Actual canvas validator also checks the owning thread.
    a.label("inactive")
    a.emit("31c0c3")
    return a.finish(), entries


def _install(original, parent, meta):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._identity(parent, previous.CANDIDATE_SHA256, "combined 1080p castle and rows predecessor")
    pe._require((meta.get("stage"), meta.get("recipe_revision"), meta.get("profile"), meta.get("resolution"),
                 meta.get("candidate_sha256"), meta.get("probe_sha256"), meta.get("modal_state_va"))
                == (previous.STAGE, previous.REVISION, "completehd", RESOLUTION,
                    previous.CANDIDATE_SHA256, PARENT_PROBE, STATE), "castle overlay parent identity differs")
    for va, size in ((SPRITE, 0xB7), (0x421C40, 0x20), (0x422507, 20), (BACK, 57),
                     (BACK_ACTION, 18), (WIDGETS, 0x9B)):
        pe._require(native._read(parent, va, size) == native._read(original, va, size),
                    f"castle renderer or widget owner differs at {va:#x}")
    record = native._read(parent, BACK, 57)
    pe._require(struct.unpack_from("<9I", record) ==
                (31, 432, 1, 0x526E74, 6, 7, 0xFFFFFFFF, 0x419770, BACK_ACTION)
                and record[53:] == bytes.fromhex("ffffffff"), "Back descriptor differs")
    code, entries = emit()
    view = pe.inspect_pe(parent)
    rx = [s for s in view.sections if s.name.rstrip(b"\0") == b".hdarmy"]
    pe._require(len(rx) == 1 and rx[0].characteristics == pe.RX_CODE
                and view.image_base+rx[0].rva+rx[0].raw_size == RX_END
                and CODE+len(code) <= RX_END, "owned army RX padding differs")
    _, relocations = pe._old_relocations(parent, view)
    result, edits = bytearray(parent), []
    for va, old, new in ((SPRITE, PROLOGUE, _branch(0xE9, SPRITE, entries["sprite"])+b"\x90"),
                         (BACK_POLL, _branch(0xE8, BACK_POLL, WIDGETS), _branch(0xE8, BACK_POLL, entries["back"])),
                         (CODE, bytes(len(code)), code)):
        rva = va-view.image_base
        at = view.file_offset(rva, len(old))
        pe._require(parent[at:at+len(old)] == old and
                    all(rva+len(old) <= loc or rva >= loc+4 for loc in relocations),
                    "castle overlay preimage or loader relocation differs")
        edits.append(pe.ByteEdit(at, rva, va, old, new, GROUP))
        result[at:at+len(old)] = new
    result = bytes(result)
    pe._identity(result, CANDIDATE_SHA256, "castle ambient and Back successor")
    return result, edits


def issue(original, parent, ancestry, parent_probe):
    sources = source_hashes()
    pe._require(ancestry.get("source_hashes") == previous.source_hashes()
                and pe._sha(parent_probe.encode("ascii")) == PARENT_PROBE,
                "authenticated predecessor sources and probe required")
    image, edits = _install(original, parent, ancestry)
    view = pe.inspect_pe(image)
    generic = previous.rows.parent.previous.mouse.repairs
    records = generic.records.byte_records(original, image, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                              view=view) == image, "castle overlay replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP, rationale=RATIONALE)
    meta = dict(ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_tactical_castle_overlays_v1",
                candidate_sha256=pe._sha(image), candidate_bytes=len(image), source_hashes=sources,
                predecessor_candidate_sha256=previous.CANDIDATE_SHA256, predecessor_probe_sha256=PARENT_PROBE,
                patch_records=records, stage_edits=[dict(e.metadata(), stage=STAGE, group=GROUP) for e in edits],
                castle_overlays=dict(origin=ORIGIN, sprite_entry=SPRITE, back_poll=BACK_POLL,
                                     back_descriptor=BACK, code=CODE, is_active=IS_ACTIVE))
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(image, meta, reads)
    old, suffix = contract["acceptance_marker"], " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old)==1, "generic probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "canonical castle ambient and Back probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode("ascii")))
    pe._require(sources == source_hashes(), "castle overlay sources changed during construction")
    return image, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "castle overlay repair requires 1920x1080")
    return issue(original, *previous.build_candidate(original, resolution))
