"""Publish the owned Complete HD castle canvas to the entire DirectDraw primary."""
from __future__ import annotations

from . import hd_multires_classic_bounded as tail
from . import hd_multires_issuer as issuer
from . import hd_multires_minimap_bounds as bounds
from . import hd_multires_repairs as repairs
from . import partial_tile_clip as clip
from . import pe_extension as pe

SOURCE = "src/patcher/hd_multires_complete_primary.py"
PROFILE = "completehd"
RESOLUTIONS = repairs.RESOLUTIONS
REVISION = "hd_multires_complete_primary_v1"
STAGE = bounds.stage(PROFILE).removesuffix("-validation") + "-castle-primary-validation"
FULL_BLIT = 0x401E30
GROUP = "owned-castle-full-primary-publication"


def stage(profile=PROFILE):
    pe._require(profile == PROFILE, "Complete HD profile required")
    return STAGE


def source_hashes(profile=PROFILE):
    stage(profile)
    names = (bounds.SOURCE, "src/patcher/hd_multires_classic_bounded.py", SOURCE)
    return dict(sorted((repairs.source_hashes(profile) |
                        {name: issuer._sha(issuer._read(name)) for name in names}).items()))


def _full_only(bundle, expected_fallback):
    """Keep the original full-blit routine, including its cursor and fallback paths."""
    end = bundle.entries["placeholder"] - bundle.base_va
    pe._require(bundle.entries["full_blit"] == bundle.base_va and 5 < end < len(bundle.code)
                and bundle.code[end-5] == 0xE9, "frozen full-blit boundary differs")
    relocs = tuple(row for row in bundle.relocations if row.offset < end)
    pe._require(relocs[-1].kind == "rel32" and relocs[-1].offset == end-4
                and relocs[-1].target == expected_fallback, "inherited fallback target differs")
    # Local branches were assembled within this contiguous prefix. All named
    # external targets must belong to the inherited image.
    pe._require(all(row.target < bundle.base_va for row in relocs), "external full-blit operand escaped parent")
    result = clip.AdapterBundle(bundle.base_va, bundle.code[:end], {"full_blit": bundle.base_va},
                                relocs, bundle.width, bundle.height)
    clip.absolute_relocation_offsets(result)
    hooks = tuple(row for row in bundle.hook_sites if row.va == FULL_BLIT)
    pe._require(len(hooks) == 1 and len(hooks[0].old) == len(hooks[0].new) == 5,
                "expected one native full-blit hook")
    hook, = hooks
    relocations = tuple(pe.CodeRelocation(r.offset, r.kind, r.target, r.purpose) for r in hook.relocations)
    return result, (pe.HookPatch(hook.offset, hook.rva, hook.va, hook.old, hook.new, hook.purpose, relocations),)


def _install(original, image, metadata):
    # The source emitter reads the castle canvas descriptor from the original
    # all-presets ancestry. Its candidate hash, stage and revision are those
    # of the actual minimap-bounds predecessor.
    patched = metadata["predecessor"]
    bounded = patched["predecessor"]
    complete = bounded["predecessor"]
    owner = complete["predecessor"]["base_candidate"]
    resolution = metadata["resolution"]
    pe._require(metadata["stage"] == bounds.stage(PROFILE) and metadata["profile"] == PROFILE
                and metadata["recipe_revision"] == bounds.REVISION and metadata["candidate_sha256"] == pe._sha(image)
                and patched["candidate_sha256"] == bounds.PARENT_SHA256[f"{PROFILE}/{resolution}"]
                and patched["modal_state_va"] == owner["state_va"] and owner["resolution"] == resolution,
                "authenticated bounds parent and owned canvas required")
    context = dict(metadata, base_candidate=complete)
    width, height = map(int, resolution.split("x"))
    view = pe.inspect_pe(image)
    outer = issuer._snapshot(issuer._read(issuer.SOURCE))
    with issuer._private_modules(outer) as modules:
        emitter = modules["src/patcher/owned_modal_all_presets_emit.py"]
        with emitter._producer(emitter._sources()) as (producers, _, __):
            bundle = emitter._emit(producers, "primary", original, image, context,
                                   base_va=view.image_base + view.image_size, width=width, height=height)
            pe._require(bundle.candidate_sha256 == metadata["candidate_sha256"]
                        and bundle.modal_state_va == owner["state_va"]
                        and bundle.modal_entry_vas == owner["modal_entry_vas"], "primary canvas identity differs")
            routine, hooks = _full_only(bundle, owner["modal_entry_vas"]["full_blit"])
            output, edits, added = tail._append(image, routine, hooks, ())
    issuer._recheck(outer)
    contract = dict(group=GROUP, stage=STAGE, input_sha256=pe._sha(image), output_sha256=pe._sha(output),
                    entry_va=routine.base_va, inherited_full_blit_va=owner["modal_entry_vas"]["full_blit"],
                    state_va=owner["state_va"], code_bytes=len(routine.code), code_sha256=pe._sha(routine.code),
                    highlow_fields_added=added, new_state_bytes=0, hook_va=FULL_BLIT,
                    patch_records=[dict(edit.metadata(), group=GROUP, stage=STAGE) for edit in edits],
                    rationale="Publish the complete owned physical mirror while retaining the native cursor lifecycle.")
    return output, contract


def build_candidate(original: bytes, resolution: str, *, profile=PROFILE):
    stage(profile)
    pe._require(type(original) is bytes and pe._sha(original) == repairs.ORIGINAL_SHA256
                and resolution in RESOLUTIONS, "exact original and supported Complete HD resolution required")
    sources = source_hashes()
    image, parent, previous_probe = bounds.build_candidate(original, resolution, profile=profile)
    pe._require(pe._sha(previous_probe.encode()) == parent["probe_sha256"], "parent probe differs")
    output, primary = _install(original, image, parent)
    final = pe.inspect_pe(output)
    patches = repairs.records.byte_records(original, output, final)
    pe._require(repairs.records.apply_records(original, patches, expected_base_sha256=repairs.ORIGINAL_SHA256,
                                              view=final) == output, "final original-to-image replay differs")
    meta = {key: parent[key] for key in ("profile", "resolution", "base_sha256", "original_sha256",
        "bounded_small_world_integrated", "small_world_input_enabled", "bounded_world", "expanded_battle_installed")}
    meta.update(schema=REVISION, stage=STAGE, recipe_revision=REVISION, candidate_sha256=pe._sha(output),
                candidate_bytes=len(output), source_hashes=sources, predecessor=parent,
                predecessor_candidate_sha256=parent["candidate_sha256"], predecessor_probe_sha256=parent["probe_sha256"],
                castle_primary=primary, patch_records=patches, validation_stage_only=True, launcher_registered=False,
                runtime_verified=False, runtime_executed=False, manual_input_proof=False,
                installation_ready=False, promotion_ready=False)
    inherited_reads = repairs._inherited_reads(final, parent["probe_contract"])
    probe, contract = repairs.parent.render_probe(output, meta, inherited_reads)
    old, suffix = contract["acceptance_marker"], " revision=" + repairs.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "final probe revision marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode()))
    pe._require(source_hashes() == sources, "castle primary sources changed during construction")
    return output, meta, probe
