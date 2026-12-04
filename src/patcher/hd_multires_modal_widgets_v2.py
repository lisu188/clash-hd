"""Compose the authenticated minimap bounds and Modal Widgets castle-return repairs."""
from __future__ import annotations

import json

from . import hd_multires_minimap_bounds as bounds
from . import hd_multires_modal_widgets_return as widgets

PROFILE = widgets.PROFILE
RESOLUTIONS = widgets.RESOLUTIONS
ORIGINAL_SHA256 = widgets.multires.ORIGINAL_SHA256
REVISION = "hd_multires_modal_widgets_repairs_v2"
STAGE = widgets.multires.STABLE_STAGE + "-modalwidgets-hd-multires-repairs-v2-validation"
SOURCE = "src/patcher/hd_multires_modal_widgets_v2.py"


def stage(profile=PROFILE):
    widgets.pe._require(type(profile) is str and profile == PROFILE, "Modal Widgets is the only supported profile")
    return STAGE


def source_hashes(profile=PROFILE):
    stage(profile)
    return dict(sorted((widgets.source_hashes() | {name: widgets.pe._sha(widgets.multires._source(name))
                                                   for name in (bounds.SOURCE, SOURCE)}).items()))


def _validate_bounds(image, metadata, inherited):
    resolution = metadata["resolution"]
    parent = metadata["predecessor"]
    pe = widgets.pe
    pe._require(resolution in RESOLUTIONS and metadata["schema"] == "clash95_hd_multires_minimap_bounds_v1"
                and metadata["profile"] == PROFILE and metadata["stage"] == bounds.stage(PROFILE)
                and metadata["recipe_revision"] == bounds.REVISION
                and metadata["candidate_sha256"] == pe._sha(image)
                and metadata["probe_sha256"] == pe._sha(inherited.encode())
                and parent["candidate_sha256"] == bounds.PARENT_SHA256[f"{PROFILE}/{resolution}"]
                and metadata["predecessor_candidate_sha256"] == parent["candidate_sha256"]
                and metadata["predecessor_probe_sha256"] == parent["probe_sha256"], "minimap bounds ancestry differs")
    # Reverse exactly the three size-preserving bounds edits and require the
    # published repaired-v1 image, then reapply the frozen bounds producer.
    before = bytearray(image)
    changes = metadata["minimap_intersection"]["patch_records"]
    pe._require(len(changes) == 3, "expected three minimap bounds edits")
    view = pe.inspect_pe(image)
    for row in reversed(changes):
        old, new = bytes.fromhex(row["old_hex"]), bytes.fromhex(row["new_hex"])
        offset = view.file_offset(row["rva"], len(new))
        pe._require(row["va"] == view.image_base + row["rva"] and offset == row["offset"]
                    and len(old) == len(new) > 0 and before[offset:offset+len(new)] == new,
                    "minimap bounds reverse replay differs")
        before[offset:offset + len(old)] = old
    restored, record = bounds.repair_authenticated(bytes(before), parent, stage=metadata["stage"])
    pe._require(restored == image and record == metadata["minimap_intersection"], "minimap bounds reconstruction differs")


def _issue(original, image, parent, inherited, sources):
    _validate_bounds(image, parent, inherited)
    output, returned = widgets._install(image, parent["predecessor"])
    pe = widgets.pe
    pe._require(returned["input_sha256"] == parent["candidate_sha256"] and returned["output_sha256"] == pe._sha(output),
                "map-return layer identity differs")
    returned = dict(returned, stage=STAGE, emitter_revision=widgets.REVISION)
    final = pe.inspect_pe(output)
    # The return layer must preserve the installed minimap instruction bytes.
    for row in parent["minimap_intersection"]["patch_records"]:
        data = bytes.fromhex(row["new_hex"])
        at = final.file_offset(row["rva"], len(data))
        pe._require(output[at:at+len(data)] == data, "map return modified a minimap bounds instruction")
    patches = widgets.records.byte_records(original, output, final)
    pe._require(widgets.records.apply_records(original, patches, expected_base_sha256=ORIGINAL_SHA256,
                                              view=final) == output, "final original-to-image replay differs")
    meta = {key: parent[key] for key in ("profile", "resolution", "base_sha256", "original_sha256",
        "bounded_small_world_integrated", "small_world_input_enabled", "bounded_world", "expanded_battle_installed")}
    meta.update(schema="clash95_hd_multires_modal_widgets_v2", stage=STAGE, recipe_revision=REVISION,
        candidate_sha256=pe._sha(output), candidate_bytes=len(output), source_hashes=sources,
        predecessor=parent, predecessor_candidate_sha256=parent["candidate_sha256"], predecessor_probe_sha256=parent["probe_sha256"],
        minimap_intersection=parent["minimap_intersection"], return_frame=returned, modal_state_va=returned["modal_state_va"],
        patch_records=patches, validation_stage_only=True, launcher_registered=False, runtime_verified=False,
        runtime_executed=False, manual_input_proof=False, installation_ready=False, promotion_ready=False)
    reads = widgets.previous._inherited_reads(final, parent["probe_contract"])
    probe, contract = widgets.multires.render_probe(output, meta, reads)
    old, suffix = contract["acceptance_marker"], " revision=" + widgets.multires.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "unexpected final probe marker")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode()))
    pe._require(sources == source_hashes(), "composition sources changed during construction")
    return output, meta, probe


def build_candidate(original: bytes, resolution: str, *, profile=PROFILE):
    sources = source_hashes(profile)
    parent = bounds.build_candidate(original, resolution, profile=profile)
    return _issue(original, *parent, sources)


def compose_authenticated(original: bytes, image: bytes, metadata: dict, probe: str):
    """Reconstruct supplied bounds bytes, metadata and probe before consuming their ownership data."""
    widgets.pe._require(type(image) is bytes and type(metadata) is dict and type(probe) is str,
                        "bounds image, metadata and probe required")
    sources = source_hashes()
    parent = bounds.build_candidate(original, metadata.get("resolution"), profile=PROFILE)
    # A retained JSON manifest represents the issuer's tuple coordinates as lists.
    # Compare complete canonical manifests so disk and in-memory callers agree.
    canonical = lambda value: json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    widgets.pe._require(parent[0] == image and parent[2] == probe and canonical(parent[1]) == canonical(metadata),
                        "supplied minimap bounds predecessor differs")
    return _issue(original, *parent, sources)
