"""Discard an invalid mouse packet in the experimental Complete HD 1080p input stage."""

import struct
from pathlib import Path

from . import hd_multires_classic_bounded as storage
from . import hd_multires_minimap_bounds as parent
from . import hd_multires_repairs as repairs
from . import partial_tile_clip as clip
from . import pe_extension as pe

PROFILE = "completehd"
RESOLUTION = "1920x1080"
REVISION = "hd_multires_mouse_poll_v1"
STAGE = parent.stage(PROFILE).removesuffix("-validation") + "-mousepoll-validation"
SOURCE = "src/patcher/hd_multires_mouse_poll.py"
PARENT_SHA = "48e2aa4635896b87f3b66101213cc67c0e971a46dbb8136a7411d04104b64216"
CANDIDATE_SHA256 = "a6eaf8e9731fc771fa5c9df07ed98219d9e443a571697d8626b533aaa679b248"
POLL_VA = 0x47BFD0
POLL_SHA = "a14789c5b210ada15278f2f6bd1d08864244f7280b662eb54127383e79aa9074"
RESULT_VA = 0x47C02C
INPUT_LOST_COMPARE = bytes.fromhex("3d1e000780")
GROUP = "discard-failed-directinput-mouse-packet"


def emit(base_va):
    # GetDeviceState returns its signed HRESULT in EAX. On failure it need
    # not have initialized any of the four DWORDs in the caller's DIMOUSESTATE.
    clear = b"".join(bytes.fromhex("c74424") + bytes([offset]) + bytes(4)
                     for offset in (0x50, 0x54, 0x58, 0x5C))
    code = bytes.fromhex("85c079") + bytes([len(clear)]) + clear  # test eax,eax / jns
    # Reconstruct the original comparison so its native branch still decides
    # whether to Acquire. The helper does not consume, synthesize or retry input.
    code += INPUT_LOST_COMPARE + b"\xe9"
    operand = len(code)
    resume = RESULT_VA + len(INPUT_LOST_COMPARE)
    code += struct.pack("<i", resume - (base_va + operand + 4))
    return clip.AdapterBundle(base_va, code, {"read_result": base_va},
                              (clip.Relocation(operand, "rel32", resume, "restore native acquisition branch"),),
                              1920, 1080)


def build_candidate(original, resolution, *, profile):
    pe._identity(original, repairs.ORIGINAL_SHA256, "supported original executable")
    pe._require((profile, resolution) == (PROFILE, RESOLUTION), "mouse polling stage requires Complete HD 1920x1080")
    own_sha = pe._sha(Path(__file__).read_bytes())
    base, inherited, base_probe = parent.build_candidate(original, resolution, profile=profile)
    pe._identity(base, PARENT_SHA, "Complete HD minimap-bounds predecessor")
    pe._require(inherited["probe_sha256"] == pe._sha(base_probe.encode("ascii")), "mouse stage parent probe differs")
    for data in (original, base):
        layout = pe.inspect_pe(data)
        poll = layout.file_offset(POLL_VA - layout.image_base, 154)
        pe._identity(data[poll:poll+154], POLL_SHA, "native mouse polling function")
    view = pe.inspect_pe(base)
    bundle = emit(view.image_base + view.image_size)
    rva = RESULT_VA-view.image_base
    offset = view.file_offset(rva, len(INPUT_LOST_COMPARE))
    pe._require(base[offset:offset+5] == INPUT_LOST_COMPARE, "native acquisition comparison differs")
    jump = b"\xe9" + struct.pack("<i", bundle.base_va - RESULT_VA - 5)
    hook = pe.HookPatch(offset, rva, RESULT_VA, INPUT_LOST_COMPARE, jump, GROUP,
                        (pe.CodeRelocation(1, "rel32", bundle.base_va, GROUP),))
    image, edits, _ = storage._append(base, bundle, (hook,), ())
    pe._identity(image, CANDIDATE_SHA256, "Complete HD 1080p failed-read repair")
    final = pe.inspect_pe(image)
    patches = repairs.records.byte_records(original, image, final)
    pe._require(repairs.records.apply_records(original, patches, expected_base_sha256=repairs.ORIGINAL_SHA256,
                                              view=final) == image, "mouse stage patch records differ")
    metadata = {k: inherited[k] for k in ("profile", "resolution", "base_sha256", "original_sha256",
        "bounded_small_world_integrated", "small_world_input_enabled", "bounded_world", "expanded_battle_installed")}
    metadata.update(schema="clash95_hd_multires_mouse_poll_v1", recipe_revision=REVISION, stage=STAGE,
                    source_hashes=inherited["source_hashes"] | {SOURCE: own_sha}, candidate_sha256=pe._sha(image),
                    candidate_bytes=len(image), predecessor_candidate_sha256=PARENT_SHA,
                    predecessor_probe_sha256=inherited["probe_sha256"], patch_records=patches,
                    input_packet_edits=[dict(edit.metadata(), group=GROUP, stage=STAGE) for edit in edits],
                    input_packet_contract=dict(native_poll_va=POLL_VA, native_poll_sha256=POLL_SHA,
                        result_va=RESULT_VA, packet_bytes=16, failure_test="signed negative HRESULT",
                        rationale="Clear the failed read before native code copies the caller's mouse packet into game state."),
                    validation_stage_only=True, launcher_registered=False, runtime_verified=False,
                    manual_input_proof=False, promotion_ready=False)
    reads = repairs._inherited_reads(final, inherited["probe_contract"])
    probe, contract = repairs.parent.render_probe(image, metadata, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + repairs.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "unexpected mouse-stage probe marker")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    metadata.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode("ascii")))
    pe._require(pe._sha(Path(__file__).read_bytes()) == own_sha, "mouse stage producer changed during construction")
    return image, metadata, probe
