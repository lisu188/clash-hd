"""Barracks dirty-slot repair above the authenticated bounded Complete HD image.

The original executable is the only input. The existing slot emitter verifies
the native producer, ABI, call bytes and runtime ownership before copying its
dirty rectangle. This stage leaves the published v1 image reproducible.
"""
from __future__ import annotations

from . import hd_multires_candidate as multires
from . import hd_multires_issuer as issuer

SOURCE = "src/patcher/hd_multires_complete_slots.py"
RETURN_SOURCE = "src/patcher/hd_multires_return_frame.py"
STAGE = multires.STABLE_STAGE + "-completehd-modalslots-hd-multires-validation"
REVISION = "hd_multires_complete_slots_v1"
RESOLUTIONS = multires.RESOLUTIONS
PROFILE = "completehd"
SLOT_SITE = 0x432C0B


def source_hashes() -> dict[str, str]:
    sources = multires.source_hashes(PROFILE)
    outer = issuer._snapshot(issuer._read(issuer.SOURCE))
    with issuer._private_modules(outer) as modules:
        snapshots = modules["src/patcher/owned_modal_all_presets_emit.py"]._sources()
    return dict(sorted((sources | {name: issuer._sha(data) for name, data in snapshots.items()}
                        | {name: issuer._sha(issuer._read(name)) for name in (SOURCE, RETURN_SOURCE)}).items()))


def _descriptor_reads(view, ranges):
    """Recreate inherited literal reads outside the final verifier's RX/header scan."""
    scanned = [(0, view.headers_size)] + [(s.rva, s.rva + s.raw_size) for s in view.sections
                                          if s.characteristics & 0x20000000 and s.raw_size]
    reads = []
    for row in ranges:
        start, end = row["rva"], row["rva"] + row["bytes"]
        if any(lo <= start and end <= hi for lo, hi in scanned):
            continue
        view.file_offset(start, end - start)
        while start < end:
            size = 4 if end - start >= 4 else 2 if end - start >= 2 else 1
            reader = {4: "dwo", 2: "wo", 1: "by"}[size]
            reads.append(f"{reader}({view.image_base + start:08x})")
            start += size
    return "\n".join(reads)


def _build(original: bytes, resolution: str, *, stage: str, relocate: bool) -> tuple[bytes, dict, str]:
    if type(resolution) is not str or resolution not in RESOLUTIONS:
        raise ValueError("supported bounded Complete HD resolution required")
    if type(original) is not bytes or issuer._sha(original) != multires.ORIGINAL_SHA256:
        raise ValueError("unknown original executable SHA-256")
    sources = source_hashes()
    if relocate:
        from . import hd_multires_minimap_relocation as minimap
        from . import hd_multires_return_frame as repaint
        relocation_source = "src/patcher/hd_multires_minimap_relocation.py"
        sources[relocation_source] = issuer._sha(issuer._read(relocation_source))
    base, parent, parent_probe = multires.build_candidate(original, resolution, profile=PROFILE)
    issuer._require(parent["profile"] == PROFILE and parent["stage"] == multires.stage(PROFILE)
                    and parent["recipe_revision"] == multires.REVISION and parent["resolution"] == resolution
                    and parent["candidate_sha256"] == issuer._sha(base)
                    and parent["probe_sha256"] == issuer._sha(parent_probe.encode())
                    and parent["bounded_small_world_integrated"] is True, "bounded Complete HD parent differs")
    # The frozen emitter reads an owned-canvas descriptor one level below
    # its Complete HD context. The bounded parent adds a provenance wrapper.
    # Only the ancestry lookup is projected. Image hash and stage stay bound
    # to the actual bounded bytes supplied to the emitter.
    context = dict(parent, predecessor=parent["predecessor"]["predecessor"])
    relocation = None
    if relocate:
        intermediate_stage = multires.STABLE_STAGE + "-completehd-minimapreloc-hd-multires-validation"
        issuer._require(type(stage) is str and stage.startswith(multires.STABLE_STAGE + "-")
                        and stage.endswith("-validation")
                        and stage not in (parent["stage"], STAGE, intermediate_stage), "distinct validation stage required")
        base, relocation = minimap.repair_authenticated(base, parent, stage=intermediate_stage)
        context.update(candidate_sha256=relocation["candidate_sha256"], stage=intermediate_stage,
                       recipe_revision="hd_multires_minimap_relocation_v1", source_hashes=sources)
    owner = context["predecessor"]["base_candidate"]
    width, height = map(int, resolution.split("x"))
    outer = issuer._snapshot(issuer._read(issuer.SOURCE))
    with issuer._private_modules(outer) as modules:
        emitter = modules["src/patcher/owned_modal_all_presets_emit.py"]
        with emitter._producer(emitter._sources()) as (producers, pe, geometry):
            extension = producers["src/patcher/pe_modal_slots_extension.py"]
            code_va = extension.allocation_layout(base).code_va
            bundle = emitter._emit(producers, "slots", original, base, context,
                                   base_va=code_va, width=width, height=height)
            code, relocations = bundle.code, bundle.relocations
            if relocate:
                # The private slots module uses the bound canvas/geometry/assembler
                # from the same frozen predecessor snapshots as its existing code.
                frozen = producers["src/patcher/framed_modal_slots.py"]
                code, relocations, return_contract = repaint.emit(bundle, owner, pe, frozen.clip,
                    frozen.modal, geometry.FramedViewport(width, height))
            binding = dict(original_sha256=parent["original_sha256"], base_stage=context["stage"],
                           stage=stage, resolution=resolution, base_candidate_sha256=context["candidate_sha256"],
                           recipe_revision=REVISION)
            result = extension._extend_verified_image(base, code=code, code_va=code_va,
                relocations=relocations, hooks=bundle.hook_sites, binding=binding)
            image = result.image
            if relocate:
                image, return_contract = repaint.install_handoff(image, return_contract, pe, stage=stage)
            issuer._require([hook.va for hook in bundle.hook_sites] == [SLOT_SITE]
                            and bundle.modal_state_va == owner["state_va"]
                            and bundle.modal_active_va == owner["modal_entry_vas"]["is_active"]
                            and bundle.candidate_sha256 == context["candidate_sha256"],
                            "slot adapter or ownership binding differs")
            view = pe.inspect_pe(image)
            records = modules["src/patcher/framed_all_presets_candidate.py"]
            patches = records.byte_records(original, image, view)
            issuer._require(records.apply_records(original, patches, expected_base_sha256=parent["base_sha256"],
                                                  view=view) == image, "full original-to-final replay differs")

        metadata = dict(schema="clash95_hd_multires_complete_slots_v1", profile=PROFILE,
            stage=stage, recipe_revision=REVISION, resolution=resolution, base_sha256=parent["base_sha256"],
            original_sha256=parent["original_sha256"], candidate_sha256=issuer._sha(image), candidate_bytes=len(image),
            predecessor_candidate_sha256=parent["candidate_sha256"], predecessor_probe_sha256=parent["probe_sha256"],
            predecessor=parent, source_hashes=sources, patch_records=patches, slot_extension=result.metadata,
            slot_entries=bundle.entries, slot_contract=bundle.source_contract, modal_state_va=owner["state_va"],
            bounded_small_world_integrated=True, small_world_input_enabled=parent["small_world_input_enabled"],
            bounded_world=parent["bounded_world"], expanded_battle_installed=False, validation_stage_only=True,
            launcher_registered=False, installation_ready=False, runtime_verified=False, runtime_executed=False,
            manual_input_proof=False, promotion_ready=False)
        if relocate:
            metadata["minimap_relocation"] = relocation
            metadata["return_frame"] = return_contract
            metadata["initial_probe_pending"] = True
            issuer._recheck(outer)
            issuer._require(source_hashes() | {relocation_source: issuer._sha(issuer._read(relocation_source))} == sources,
                            "combined successor sources changed during construction")
            return image, metadata, parent_probe
        reads = _descriptor_reads(view, parent["probe_contract"]["checked_ranges"])
        probe, contract = modules["src/patcher/hd_multires_candidate.py"].render_probe(image, metadata, reads)
        # The frozen generic probe emits its historical revision in the sole
        # success marker. Bind our own revision without changing any byte test.
        old = contract["acceptance_marker"]
        suffix = " revision=" + multires.REVISION
        issuer._require(old.endswith(suffix) and probe.count(old) == 1, "unexpected final probe marker")
        marker = old.removesuffix(suffix) + " revision=" + REVISION
        probe = probe.replace(old, marker)
        metadata.update(probe_contract=dict(contract, acceptance_marker=marker),
                        probe_sha256=issuer._sha(probe.encode()))
    issuer._recheck(outer)
    issuer._require(source_hashes() == sources, "slot successor sources changed during construction")
    return image, metadata, probe


def build_candidate(original: bytes, resolution: str) -> tuple[bytes, dict, str]:
    """Issue a slots-only validation candidate and its own loaded-byte probe."""
    return _build(original, resolution, stage=STAGE, relocate=False)


def build_relocated_layers(original: bytes, resolution: str, *, stage: str) -> tuple[bytes, dict, str]:
    """Rebuild v1, repair minimap relocations, barracks slots and the castle return.

    The third result is the original v1 probe. The caller must issue a fresh
    final-image probe before runtime. No layer accepts external image metadata.
    """
    return _build(original, resolution, stage=stage, relocate=True)
