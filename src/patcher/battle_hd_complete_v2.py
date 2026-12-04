"""Use physical tactical presentation and input in the 1080p Complete HD game."""

import struct
from . import battle_hd_complete as parent

pe = parent.pe
RESOLUTION = parent.RESOLUTION
RESOLUTIONS = parent.RESOLUTIONS
BASE_SHA256 = parent.BASE_SHA256
CANDIDATE_SHA256 = "3e206a7d58c7db4e66005131c60c68b978ae844e501d7db07744e87e698b3aff"
STAGE = parent.STAGE.removesuffix("-validation") + "-nativepresent-validation"
REVISION = "complete_hd_tactical_native_present_1080_v2"
SOURCE = "src/patcher/battle_hd_complete_v2.py"
SITES = (
    (0x42F2F5, 0xE8, 0x51BA00, 0x460EA0, "present the complete physical tactical surface"),
    (0x42E4ED, 0xE8, 0x51BAA0, 0x42CB50, "route physical coordinates into the verified tactical grid"),
    (0x42E501, 0xE9, 0x51BAF0, 0x419DC0, "hit-test the physical native battle descriptors"),
)


def source_hashes():
    root = parent.framed.previous.tactical.edge.ROOT
    return parent.source_hashes() | {SOURCE: pe._sha((root / SOURCE).read_bytes())}


def restore_native(original, image):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._identity(image, parent.CANDIDATE_SHA256, "complete tactical predecessor")
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    out = bytearray(image)
    changes = []
    for va, centered_opcode, centered, native, reason in SITES:
        rva = va - view.image_base
        at = view.file_offset(rva, 5)
        old = bytes([centered_opcode]) + struct.pack("<i", centered - va - 5)
        new = b"\xe8" + struct.pack("<i", native - va - 5)
        pe._require(
            image[at : at + 5] == old and original[at : at + 5] == new,
            "centered tactical call or native preimage differs",
        )
        pe._require(
            not any(r < rva + 5 and rva < r + 4 for r in relocations),
            "relative tactical call overlaps a HIGHLOW relocation",
        )
        out[at : at + 5] = new
        changes.append(
            dict(
                pe.ByteEdit(at, rva, va, old, new, reason).metadata(),
                stage=STAGE,
                group="physical-tactical-dispatch",
            )
        )
    result = bytes(out)
    pe._identity(result, CANDIDATE_SHA256, "physical tactical stage")
    return result, changes


def reissue(original, image, ancestry):
    output, changes = restore_native(original, image)
    pe._require(
        ancestry["stage"] == parent.STAGE and ancestry["candidate_sha256"] == parent.CANDIDATE_SHA256,
        "wrong tactical predecessor",
    )
    view = pe.inspect_pe(output)
    records = parent.framed.records.byte_records(original, output, view)
    pe._require(
        parent.framed.records.apply_records(original, records, expected_base_sha256=BASE_SHA256, view=view)
        == output,
        "physical tactical candidate replay differs",
    )
    for row in records:
        row.update(
            candidate_stage=STAGE,
            group="complete-hd-physical-tactical",
            rationale="Preserve Complete HD and use the physical tactical field for drawing and hit testing.",
        )
    meta = ancestry | dict(
        stage=STAGE,
        recipe_revision=REVISION,
        schema="clash95_complete_hd_physical_tactical_v2",
        candidate_sha256=pe._sha(output),
        predecessor_candidate_sha256=parent.CANDIDATE_SHA256,
        predecessor_probe_sha256=ancestry["probe_sha256"],
        completehd_facility_parent_sha256=parent.install.PARENT_SHA256,
        patch_records=records,
        stage_edits=changes,
        source_hashes=source_hashes(),
    )
    generic = parent.bounds.predecessor.parent
    reads = parent.bounds.predecessor._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.render_probe(output, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "physical tactical probe marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode()))
    return output, meta, probe


def build_candidate(original, resolution):
    pe._require(resolution == RESOLUTION, "native tactical presentation supports only canonical 1920x1080")
    sources = source_hashes()
    image, ancestry, probe = parent.build_candidate(original, resolution)
    pe._require(pe._sha(probe.encode()) == ancestry["probe_sha256"], "complete tactical probe differs")
    result = reissue(original, image, ancestry)
    pe._require(result[1]["source_hashes"] == sources, "physical tactical sources changed")
    return result
