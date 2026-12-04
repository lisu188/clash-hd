"""Opt-in HD repair bundles built from the exact published multires predecessors."""
from __future__ import annotations

from . import framed_all_presets_candidate as records
from . import hd_multires_candidate as parent
from . import hd_multires_minimap_relocation as minimap
from . import pe_extension as pe

PROFILES, RESOLUTIONS, ORIGINAL_SHA256 = parent.PROFILES, parent.RESOLUTIONS, parent.ORIGINAL_SHA256
REVISION = "hd_multires_repairs_v1"
SOURCE = "src/patcher/hd_multires_repairs.py"
RELOCATION_SOURCE = "src/patcher/hd_multires_minimap_relocation.py"


def stage(profile):
    return parent.stage(profile).removesuffix("-validation") + "-repairs-validation"


def source_hashes(profile):
    if profile == "completehd":
        from . import hd_multires_complete_slots as slots
        sources = slots.source_hashes()
    else:
        sources = parent.source_hashes(profile)
    return dict(sorted((sources | {name: parent.sha256(parent._source(name))
                                   for name in (SOURCE, RELOCATION_SOURCE)}).items()))


def _inherited_reads(view, contract):
    """Keep data and startup-zero observations in addition to the fresh RX/header checks."""
    automatic = [(0, view.headers_size)] + [(s.rva, s.rva + s.raw_size) for s in view.sections
                                            if s.characteristics & 0x20000000 and s.raw_size]
    reads = []
    for row in contract["checked_ranges"]:
        start, end = row["rva"], row["rva"] + row["bytes"]
        if any(lo <= start and end <= hi for lo, hi in automatic):
            continue
        while start < end:
            size = 4 if end - start >= 4 else 2 if end - start >= 2 else 1
            reader = {4: "dwo", 2: "wo", 1: "by"}[size]
            reads.append(f"{reader}({view.image_base + start:08x})")
            start += size
    return "\n".join(reads)


def build_candidate(original: bytes, resolution: str, *, profile: str):
    selected_stage = stage(profile)
    sources = source_hashes(profile)
    if profile == "completehd":
        from . import hd_multires_complete_slots as slots
        image, metadata, previous_probe = slots.build_relocated_layers(original, resolution, stage=selected_stage)
        previous = metadata["predecessor"]
        metadata.pop("initial_probe_pending")
    else:
        base, previous, previous_probe = parent.build_candidate(original, resolution, profile=profile)
        image, relocation = minimap.repair_authenticated(base, previous, stage=selected_stage)
        metadata = {key: previous[key] for key in ("profile", "resolution", "base_sha256", "original_sha256",
            "bounded_small_world_integrated", "small_world_input_enabled", "bounded_world",
            "expanded_battle_installed", "validation_stage_only", "runtime_verified", "runtime_executed",
            "manual_input_proof", "promotion_ready", "installation_ready")}
        metadata.update(predecessor=previous, minimap_relocation=relocation)
    if previous["probe_sha256"] != parent.sha256(previous_probe.encode()):
        raise ValueError("predecessor probe digest differs")
    view = pe.inspect_pe(image)
    patches = metadata.get("patch_records")
    if patches is None:
        patches = records.byte_records(original, image, view)
    if records.apply_records(original, patches, expected_base_sha256=ORIGINAL_SHA256, view=view) != image:
        raise ValueError("repair bundle does not replay from the original")
    metadata.update(schema="clash95_hd_multires_repairs_v1", recipe_revision=REVISION, stage=selected_stage,
                    candidate_sha256=parent.sha256(image), candidate_bytes=len(image), source_hashes=sources,
                    predecessor_candidate_sha256=previous["candidate_sha256"], predecessor_probe_sha256=previous["probe_sha256"],
                    patch_records=patches, launcher_registered=True)
    reads = _inherited_reads(view, previous["probe_contract"])
    probe, contract = parent.render_probe(image, metadata, reads)
    marker = contract["acceptance_marker"]
    old_suffix = " revision=" + parent.REVISION
    if not marker.endswith(old_suffix) or probe.count(marker) != 1:
        raise ValueError("unexpected loaded-byte success marker")
    contract["acceptance_marker"] = marker.removesuffix(old_suffix) + " revision=" + REVISION
    probe = probe.replace(marker, contract["acceptance_marker"])
    metadata.update(probe_contract=contract, probe_sha256=parent.sha256(probe.encode()))
    if source_hashes(profile) != sources:
        raise ValueError("repair sources changed during construction")
    return image, metadata, probe
