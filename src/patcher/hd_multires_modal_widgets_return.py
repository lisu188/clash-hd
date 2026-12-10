"""Versioned Modal Widgets map-frame return above the minimap-repaired multires image."""
from __future__ import annotations

from dataclasses import replace
import struct

from . import framed_all_presets_candidate as records
from . import framed_modal_canvas as canvas
from . import hd_multires_candidate as multires
from . import hd_multires_classic_bounded as tail
from . import hd_multires_repairs as previous
from . import hd_multires_return_frame as repaint
from . import partial_tile_clip as clip
from . import pe_extension as pe
from .framed_viewport import FramedViewport

PROFILE = "modalwidgets"
REVISION = "hd_multires_modal_widgets_return_v1"
STAGE = multires.STABLE_STAGE + "-modalwidgets-hd-multires-return-frame-validation"
SOURCE = "src/patcher/hd_multires_modal_widgets_return.py"
RETURN_SOURCE = "src/patcher/hd_multires_return_frame.py"
RESOLUTIONS = multires.RESOLUTIONS


def source_hashes():
    return dict(sorted((previous.source_hashes(PROFILE) | {
        name: multires.sha256(multires._source(name)) for name in (SOURCE, RETURN_SOURCE)}).items()))


def _owner(parent):
    v1 = parent["predecessor"]
    pe._require(v1["stage"] == multires.stage(PROFILE) and v1["recipe_revision"] == multires.REVISION,
                "expected bounded Modal Widgets v1 ancestry")
    current = v1["predecessor"]["predecessor"]
    for kind in ("widgets", "text", "primary", "slots"):
        pe._require(current["layer_kind"] == kind, "authenticated Modal Widgets layer order differs")
        current = current["base_candidate"]
    owner = current["predecessor"]["base_candidate"]
    pe._require(owner["modal_state_offsets"] == canvas.STATE, "owned canvas state layout differs")
    return owner


def _install(base, parent):
    view = pe.inspect_pe(base)
    pe._require(len(view.sections) == 15 and view.sections[-1].name.rstrip(b"\0") == b".hdwgt"
                and view.sections[-1].characteristics == pe.RX_CODE, "expected the authenticated widget RX tail")
    width, height = map(int, parent["resolution"].split("x"))
    owner = _owner(parent)
    empty = clip.AdapterBundle(view.image_base + view.image_size, b"", {}, (), width, height)
    code, operands, contract = repaint.emit(empty, owner, pe, clip, canvas, FramedViewport(width, height))
    bundle = replace(empty, code=code, relocations=operands)
    # This checked tail allocator extends the final RX section, retains the
    # previous relocation directory, and merges every declared absolute field.
    appended, edits, added = tail._append(base, bundle, (), ())
    final = pe.inspect_pe(appended)
    _, fields = pe._old_relocations(appended, final)
    source = repaint.RETURN_SITE - final.image_base
    fixup = source + 2
    old = repaint.NATIVE_COMPARE
    new = b"\xff\x25" + struct.pack("<I", contract["pointer_va"]) + b"\x90"
    hook = pe.HookPatch(final.file_offset(source, len(old)), source, repaint.RETURN_SITE, old, new,
        "redraw Modal Widgets map frame after owned castle release",
        (pe.CodeRelocation(2, "abs32", contract["pointer_va"], "post-redraw continuation pointer"),))
    hooks, hook_fields, _, _ = pe._prepare_hooks(appended, final, (hook,), (fixup,), fields, bundle.base_va, len(code))
    pe._require(hook_fields == [fixup] and contract["pointer_va"] - final.image_base in fields
                and struct.unpack_from("<I", appended, final.file_offset(contract["pointer_va"] - final.image_base, 4))[0]
                == contract["entry_va"], "retained pointer relocation differs")
    image = appended[:hook.offset] + hook.new + appended[hook.offset + len(hook.old):]
    return image, dict(contract, group="modal-widgets-return-frame", stage=STAGE, input_sha256=multires.sha256(base),
        output_sha256=multires.sha256(image), added_highlow_count=added, modal_state_va=owner["state_va"],
        extension_records=[e.metadata() for e in edits], patch_records=[e.metadata() for e in hooks])


def build_candidate(original: bytes, resolution: str) -> tuple[bytes, dict, str]:
    if type(resolution) is not str or resolution not in RESOLUTIONS:
        raise ValueError("supported bounded Modal Widgets resolution required")
    if type(original) is not bytes or multires.sha256(original) != multires.ORIGINAL_SHA256:
        raise ValueError("unknown original executable SHA-256")
    sources = source_hashes()
    base, parent, inherited = previous.build_candidate(original, resolution, profile=PROFILE)
    pe._require(parent["profile"] == PROFILE and parent["stage"] == previous.stage(PROFILE)
                and parent["recipe_revision"] == previous.REVISION and parent["resolution"] == resolution
                and parent["candidate_sha256"] == multires.sha256(base)
                and parent["probe_sha256"] == multires.sha256(inherited.encode()), "repair predecessor differs")
    image, contract = _install(base, parent)
    view = pe.inspect_pe(image)
    patches = records.byte_records(original, image, view)
    pe._require(records.apply_records(original, patches, expected_base_sha256=multires.ORIGINAL_SHA256, view=view)
                == image, "original-to-final replay differs")
    metadata = dict(schema="clash95_hd_multires_modal_widgets_return_v1", stage=STAGE, recipe_revision=REVISION,
        profile=PROFILE, resolution=resolution, original_sha256=multires.ORIGINAL_SHA256, base_sha256=multires.ORIGINAL_SHA256,
        candidate_sha256=multires.sha256(image), candidate_bytes=len(image), source_hashes=sources,
        predecessor=parent, predecessor_candidate_sha256=parent["candidate_sha256"], predecessor_probe_sha256=parent["probe_sha256"],
        patch_records=patches, return_frame=contract, modal_state_va=contract["modal_state_va"],
        bounded_small_world_integrated=parent["bounded_small_world_integrated"], bounded_world=parent["bounded_world"],
        small_world_input_enabled=parent["small_world_input_enabled"], expanded_battle_installed=False,
        validation_stage_only=True, launcher_registered=False, runtime_verified=False, runtime_executed=False,
        installation_ready=False, manual_input_proof=False, promotion_ready=False)
    reads = previous._inherited_reads(view, parent["probe_contract"])
    probe, checked = multires.render_probe(image, metadata, reads)
    old = checked["acceptance_marker"]
    suffix = " revision=" + multires.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "unexpected final probe marker")
    checked["acceptance_marker"] = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, checked["acceptance_marker"])
    metadata.update(probe_contract=checked, probe_sha256=multires.sha256(probe.encode()))
    pe._require(sources == source_hashes(), "source changed during candidate construction")
    return image, metadata, probe
