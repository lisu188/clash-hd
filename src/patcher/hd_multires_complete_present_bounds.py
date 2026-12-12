"""Apply the native map-to-primary rectangle guard after the Peasants list repair."""
from __future__ import annotations

import struct

from . import hd_multires_complete_peasants_list as parent
from . import native_present_bounds as native

pe, primary = parent.pe, parent.primary
PROFILE, RESOLUTIONS = parent.PROFILE, parent.RESOLUTIONS
REVISION = "hd_multires_complete_present_bounds_v1"
STAGE = parent.STAGE.removesuffix("-validation") + "-presentbounds-validation"
SOURCE = "src/patcher/hd_multires_complete_present_bounds.py"
EMITTER = "src/patcher/native_present_bounds.py"
GROUP = "native-map-present-bounds"
CALLS = (0x4188EB, 0x418914, 0x418952, 0x41898D, 0x418A73)


def stage(profile=PROFILE):
    parent.stage(profile)
    return STAGE


def source_hashes(profile=PROFILE):
    sources = parent.source_hashes(profile)
    for path in (SOURCE, EMITTER):
        sources[path] = pe._sha(primary.issuer._read(path))
    return dict(sorted(sources.items()))


def _finish(original, image, previous, previous_probe):
    repairs = primary.repairs
    sources = source_hashes()
    pe._require(pe._sha(original) == repairs.ORIGINAL_SHA256 and
                previous["stage"] == parent.STAGE and previous["recipe_revision"] == parent.REVISION and
                pe._sha(image) == previous["candidate_sha256"] and previous["source_hashes"] == parent.source_hashes() and
                pe._sha(previous_probe.encode()) == previous["probe_sha256"], "reconstructed Peasants list predecessor required")
    view = pe.inspect_pe(image)
    original_view = pe.inspect_pe(original)
    for data, layout in ((original, original_view), (image, view)):
        at = layout.file_offset(native.BLIT - layout.image_base, native.BLIT_SIZE)
        pe._require(pe._sha(data[at:at + native.BLIT_SIZE]) == native.BLIT_SHA256, "native rectangle blitter differs")
    start = original_view.file_offset(native.FULL_START - original_view.image_base, native.FULL_END - native.FULL_START)
    code = original[start:start + native.FULL_END - native.FULL_START]
    original_calls = tuple(native.FULL_START + i for i in range(len(code) - 4)
                           if code[i] == 0xE8 and native.FULL_START + i + 5 + struct.unpack_from("<i", code, i + 1)[0] == native.BLIT)
    pe._require(original_calls == CALLS, "original five map presentation sites differ")
    bundle = native.emit_guard(view.image_base + view.image_size)
    hooks = []
    for va in CALLS:
        at = view.file_offset(va - view.image_base, 5)
        old = b"\xe8" + struct.pack("<i", native.BLIT - va - 5)
        new = b"\xe8" + struct.pack("<i", bundle.base_va - va - 5)
        pe._require(image[at:at + 5] == old, "predecessor map presentation call differs")
        hooks.append(pe.HookPatch(at, va - view.image_base, va, old, new, "clip native presentation",
                                  (pe.CodeRelocation(1, "rel32", bundle.base_va, "enter native rectangle guard"),)))
    output, changes, added = primary.tail._append(image, bundle, hooks, ())
    final = pe.inspect_pe(output)
    edits = repairs.records.byte_records(original, output, final)
    pe._require(repairs.records.apply_records(original, edits, expected_base_sha256=repairs.ORIGINAL_SHA256,
                                              view=final) == output, "final original-to-image replay differs")
    layer = dict(group=GROUP, stage=STAGE, input_sha256=pe._sha(image), output_sha256=pe._sha(output),
                 code_sha256=pe._sha(bundle.code), code_bytes=len(bundle.code), highlow_fields_added=added,
                 new_state_bytes=0, guard_va=bundle.base_va, guarded_calls=CALLS, native_blitter_sha256=native.BLIT_SHA256,
                 patch_records=[dict(edit.metadata(), group=GROUP, stage=STAGE) for edit in changes],
                 rationale="Clip each native full-map identity copy to both actual surface dimensions and skip empty or inverted rectangles.")
    meta = {k: previous[k] for k in ("profile", "resolution", "base_sha256", "original_sha256",
        "bounded_small_world_integrated", "small_world_input_enabled", "bounded_world", "expanded_battle_installed")}
    meta.update(schema=REVISION, stage=STAGE, recipe_revision=REVISION, candidate_sha256=pe._sha(output),
                candidate_bytes=len(output), source_hashes=sources, predecessor=previous,
                predecessor_candidate_sha256=previous["candidate_sha256"], predecessor_probe_sha256=previous["probe_sha256"],
                present_bounds=layer, patch_records=edits, validation_stage_only=True, launcher_registered=False,
                runtime_executed=False, runtime_verified=False, manual_input_proof=False,
                installation_ready=False, promotion_ready=False)
    inherited_reads = repairs._inherited_reads(final, previous["probe_contract"])
    probe, contract = repairs.parent.render_probe(output, meta, inherited_reads)
    old, suffix = contract["acceptance_marker"], " revision=" + repairs.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "final probe revision marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode()))
    pe._require(source_hashes() == sources, "presentation sources changed during construction")
    return output, meta, probe


def build_candidate(original, resolution, *, profile=PROFILE):
    stage(profile)
    return _finish(original, *parent.build_candidate(original, resolution, profile=profile))
