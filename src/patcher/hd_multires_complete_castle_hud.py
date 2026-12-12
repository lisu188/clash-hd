"""Publish the ordinary command panel and cursor-aware borders after castle release."""
from __future__ import annotations

import struct

from . import hd_multires_complete_present_bounds as parent
from . import partial_tile_clip as clip
from .framed_viewport import FramedViewport

pe, primary = parent.pe, parent.primary
PROFILE, RESOLUTIONS = parent.PROFILE, parent.RESOLUTIONS
REVISION = "hd_multires_complete_castle_hud_v1"
STAGE = parent.STAGE.removesuffix("-validation") + "-castlehud-validation"
SOURCE = "src/patcher/hd_multires_complete_castle_hud.py"
GROUP = "ordinary-castle-return-hud"


def stage(profile=PROFILE):
    parent.stage(profile)
    return STAGE


def source_hashes(profile=PROFILE):
    sources = parent.source_hashes(profile) | {SOURCE: pe._sha(primary.issuer._read(SOURCE))}
    return dict(sorted(sources.items()))


def emit(base_va, layout, entries):
    """Keep the original band admission and then publish the five native HUD rectangles."""
    asm = clip._Assembler(base_va)

    def call(name):
        asm.emit("e8")
        offset = len(asm.code)
        target = entries[name]
        asm.relocations.append(clip.Relocation(offset, "rel32", target, name))
        asm.u32(target - base_va - offset - 4)

    call("present_bands")
    asm.label("after_bands")
    asm.emit("9c6083f801")
    asm.branch("0f85", "done")
    call("compose_panel")
    asm.emit("83f801")
    asm.branch("0f85", "done")
    for rectangle in (*layout.frame_bands, layout.action_bar):
        for opcode, coordinate in zip(("b8", "bb", "b9", "ba"), rectangle.as_tuple()):
            asm.emit(opcode)
            asm.u32(coordinate)
        call("present_map_rect")
        asm.emit("83f801")
        asm.branch("0f85", "done")
    asm.label("published")
    asm.emit("90")
    asm.label("done")
    asm.emit("619dc3")
    return clip.AdapterBundle(base_va, asm.finish(), {k: base_va + v for k, v in asm.labels.items()},
                              tuple(asm.relocations), layout.width, layout.height)


def _finish(original, image, previous, previous_probe):
    repairs = primary.repairs
    sources = source_hashes()
    pe._require(pe._sha(original) == repairs.ORIGINAL_SHA256 and
                previous["stage"] == parent.STAGE and previous["recipe_revision"] == parent.REVISION and
                previous["candidate_sha256"] == pe._sha(image) and previous["source_hashes"] == parent.source_hashes() and
                previous["probe_sha256"] == pe._sha(previous_probe.encode()), "reconstructed map-bounds parent required")
    owner = previous
    for _ in range(5):
        owner = owner["predecessor"]
    frame = owner["return_frame"]
    engine = owner["predecessor"]["predecessor"]["predecessor"]["base_candidate"]["base_candidate"]["entry_vas"]
    entries = dict(present_bands=frame["present_bands_va"], compose_panel=engine["compose_panel"],
                   present_map_rect=engine["present_map_rect"])
    pe._require(frame["draw_frame_va"] == engine["draw_frame"] and
                entries["present_bands"] == engine["frame_presentation.present_frame_bands"],
                "ordinary map compositor ownership differs")
    view = pe.inspect_pe(image)
    layout = FramedViewport(*map(int, previous["resolution"].split("x")))
    bundle = emit(view.image_base + view.image_size, layout, entries)
    site = frame["after_present_va"] - 5
    pe._require(all(any(section.name.rstrip(b"\0") == name and section.characteristics == pe.RX_CODE and
                        section.rva <= va - view.image_base < section.rva + section.raw_size
                        for section in view.sections) for name, va in
                    [(b".hdslots", site)] + [(b".hdcode", va) for va in entries.values()]),
                "castle hook or ordinary HUD entry outside its owned executable section")
    at = view.file_offset(site - view.image_base, 5)
    old = b"\xe8" + struct.pack("<i", entries["present_bands"] - site - 5)
    new = b"\xe8" + struct.pack("<i", bundle.base_va - site - 5)
    pe._require(image[at:at + 5] == old, "released-map presentation call differs")
    hook = pe.HookPatch(at, site - view.image_base, site, old, new, GROUP,
                        (pe.CodeRelocation(1, "rel32", bundle.base_va, GROUP),))
    output, changes, added = primary.tail._append(image, bundle, (hook,), ())
    final = pe.inspect_pe(output)
    edits = repairs.records.byte_records(original, output, final)
    pe._require(added == 0 and repairs.records.apply_records(original, edits, expected_base_sha256=repairs.ORIGINAL_SHA256,
                                                             view=final) == output, "final original-to-image replay differs")
    layer = dict(group=GROUP, stage=STAGE, input_sha256=pe._sha(image), output_sha256=pe._sha(output),
                 code_sha256=pe._sha(bundle.code), code_bytes=len(bundle.code), highlow_fields_added=added,
                 new_state_bytes=0, hook_va=site, entry_va=bundle.base_va, observers=bundle.entries,
                 rectangles_inclusive=[list(rect.as_tuple()) for rect in (*layout.frame_bands, layout.action_bar)],
                 inherited_entries=entries, patch_records=[dict(edit.metadata(), group=GROUP, stage=STAGE) for edit in changes],
                 rationale="Publish the four cursor-aware map borders and six active command sprites after releasing the castle.")
    meta = {k: previous[k] for k in ("profile", "resolution", "base_sha256", "original_sha256",
        "bounded_small_world_integrated", "small_world_input_enabled", "bounded_world", "expanded_battle_installed")}
    meta.update(schema=REVISION, stage=STAGE, recipe_revision=REVISION, candidate_sha256=pe._sha(output),
                candidate_bytes=len(output), source_hashes=sources, predecessor=previous, castle_hud=layer,
                predecessor_candidate_sha256=previous["candidate_sha256"], predecessor_probe_sha256=previous["probe_sha256"],
                patch_records=edits, validation_stage_only=True, launcher_registered=False, runtime_executed=False,
                runtime_verified=False, manual_input_proof=False, installation_ready=False, promotion_ready=False)
    reads = repairs._inherited_reads(final, previous["probe_contract"])
    probe, contract = repairs.parent.render_probe(output, meta, reads)
    old_marker = contract["acceptance_marker"]
    suffix = " revision=" + repairs.parent.REVISION
    pe._require(old_marker.endswith(suffix) and probe.count(old_marker) == 1, "final probe revision marker differs")
    marker = old_marker.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old_marker, marker)
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode()))
    pe._require(sources == source_hashes(), "castle HUD sources changed during construction")
    return output, meta, probe


def build_candidate(original, resolution, *, profile=PROFILE):
    stage(profile)
    return _finish(original, *parent.build_candidate(original, resolution, profile=profile))
