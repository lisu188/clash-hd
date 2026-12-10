"""Play the edge-anchored 1280x720 battle with the later native mouse fixes."""
from pathlib import Path
from . import battle_hd_edge_controls as edge
from . import framed_all_presets_candidate as records
from . import pe_extension as pe

STAGE = edge.STAGE.removesuffix("-validation") + "-nativeinput-validation"
REVISION = "expanded_battle_edge_native_input_v1"
RESOLUTIONS = (edge.RESOLUTION,)
BASE_SHA256 = pe.ORIGINAL_SHA256
FROZEN_EDGE_SHA = "26fa4f69095f8d47480b325e22c70bffb3f6c098760de04164ebd09fb93038e3"


def source_hashes():
    return edge._sources() | {"src/patcher/battle_hd_edge_input.py": edge.sha(Path(__file__).read_bytes()),
                              "src/patcher/framed_all_presets_candidate.py":
                                  edge.sha(Path(records.__file__).read_bytes())}


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "original")
    sources = source_hashes()
    before, previous, _ = edge.build_candidate(original, resolution)
    pe._identity(before, FROZEN_EDGE_SHA, "edge-anchored battle")
    output = bytearray(before)
    view = pe.inspect_pe(before)
    edits = []
    for restoration in edge.PREDECESSOR_RESTORATIONS:
        # Reverse only the four deliberate current-to-frozen restorations.
        edit = pe.ByteEdit(restoration.offset, restoration.rva, restoration.va, restoration.new, restoration.old,
                           "restore current battle native input" if restoration.va < 0x500000
                           else "install current battle native input helper")
        pe._require(view.file_offset(edit.rva, len(edit.old)) == edit.offset and
                    view.image_base + edit.rva == edit.va and
                    output[edit.offset:edit.offset+len(edit.old)] == edit.old, "battle input preimage differs")
        output[edit.offset:edit.offset+len(edit.new)] = edit.new
        edits.append(dict(edit.metadata(), group="battle-edge-native-input", stage=STAGE))
    image = bytes(output)
    patches = records.byte_records(original, image, view)
    pe._require(records.apply_records(original, patches, expected_base_sha256=BASE_SHA256, view=view) == image,
                "battle candidate did not replay from the original")
    digest = edge.sha(image)
    spans = previous["loaded_probe_spans"] + [(e.va, len(e.old)) for e in edge.PREDECESSOR_RESTORATIONS]
    probe = edge._probe(image, spans, digest)
    old = f"stage={edge.STAGE} resolution={resolution} candidate_sha256={digest} revision={edge.REVISION}"
    pe._require(probe.count(old) == 1, "unexpected inherited success marker")
    probe = probe.replace(old, f"stage={STAGE} resolution={resolution} candidate_sha256={digest} revision={REVISION}")
    pe._require(source_hashes() == sources, "battle sources changed during construction")
    return image, dict(schema="clash95_battle_edge_native_input_v1", profile="classic", stage=STAGE,
                       recipe_revision=REVISION, original_sha256=BASE_SHA256, base_sha256=BASE_SHA256,
                       predecessor_stage=edge.STAGE, predecessor_candidate_sha256=FROZEN_EDGE_SHA,
                       input_donor_candidate_sha256=edge.CURRENT_BASE_SHA256, resolution=resolution,
                       candidate_sha256=digest, candidate_bytes=len(image), source_hashes=sources,
                       probe_sha256=edge.sha(probe.encode()), patch_records=patches, input_edits=edits,
                       bounded_small_world_integrated=False, expanded_battle_installed=True,
                       battle_capacity=[17, 7], validation_stage_only=True,
                       runtime_verified=False, manual_input_proof=False, promotion_ready=False), probe
