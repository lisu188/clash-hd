"""Generate the repaired 1280x720 Framed map after the native tactical battle payload."""

from dataclasses import replace
from pathlib import Path
import struct

from . import battle_hd_edge_input as tactical
from . import framed_all_presets_candidate as records
from . import framed_input, framed_minimap, framed_presentation, framed_recipe
from . import hd_multires_bounded as bounded
from . import hd_multires_classic_bounded as allocation
from . import hd_multires_minimap_bounds as bounds
from . import hd_multires_minimap_relocation as minimap_reloc
from . import initial_map_paint, partial_tile_clip as clip, partial_tile_hooks, pe_extension as pe
from .framed_viewport import FramedViewport

STAGE = tactical.STAGE.removesuffix("-validation") + "-framedmap-validation"
REVISION = "expanded_battle_framed_map_v1"
RESOLUTIONS = tactical.RESOLUTIONS
BASE_SHA256 = tactical.BASE_SHA256
PARENT_SHA256 = "d4c95f68f21396f4b818d3e8f077944a6715c424b870e04b6a1810b00c03af98"
LAYOUT_SHA256 = "a8cc0936c436da28ad9bc886ffaca4e17b454d6e6de1ca4c93312c62a2c9002a"
CANDIDATE_SHA256 = "03d198d4e8d28c087f948467169b04e0a65a0334d1ed87d46d64840bf6a04ecc"
SOURCE = "src/patcher/battle_hd_framed.py"
MAP_GROUPS = {
    "selected-unit-command-panel-right-bottom",
    "terrain-tooltip-bottom-center",
    "frame-restore-bands",
    "right-bottom-compose-proof",
}
# The dedicated battle versions dispatch by owner, then take the scalar map path.
SHARED_MOUSE = {0x5FE61, 0x60211}
RETURN_SITES = (("unit", 0x41B2CD, 0x344, 0x334), ("building", 0x41BD66, 0x340, 0x330))


def source_hashes():
    return (
        tactical.source_hashes()
        | bounds.predecessor.source_hashes("framed")
        | {
            bounds.SOURCE: pe._sha(Path(bounds.__file__).read_bytes()),
            SOURCE: pe._sha(Path(__file__).read_bytes()),
        }
    )


def _map_scalar(original, parent, donor, profile):
    scalar = framed_recipe.patcher
    expected = {p.offset: p for p in scalar.select_patches_for(scalar.DEFAULT_STAGE, profile)}
    view = pe.inspect_pe(parent)
    out = bytearray(parent)
    edits = []
    for row in donor.patches:
        if row.offset in SHARED_MOUSE or (row.group not in MAP_GROUPS and row.offset not in expected):
            continue
        previous = expected[row.offset].new if row.offset in expected else row.old
        current = parent[row.offset : row.offset + len(row.old)]
        pe._require(
            original[row.offset : row.offset + len(row.old)] == row.old and current in (previous, row.new),
            f"map scalar preimage differs at {row.offset:x}",
        )
        if current == row.new:
            continue
        rva, va = records._address(view, row.offset)
        edit = pe.ByteEdit(row.offset, rva, va, current, row.new, row.note)
        out[row.offset : row.offset + len(current)] = row.new
        edits.append(dict(edit.metadata(), group=row.group, stage=STAGE))
    return bytes(out), edits


def _map_code(original, donor, base_va):
    layout = FramedViewport(1280, 720)
    dimensions = dict(width=layout.width, height=layout.height)
    primary = initial_map_paint.emit_hook_bundle(
        original, donor.image, base_va=base_va, layout=layout, **dimensions
    )
    frame = framed_presentation.emit_framed_presentation(
        original, base_va=base_va + len(primary.code), **dimensions
    )
    mouse = framed_input.emit_input_bundle(original, base_va=frame.base_va + len(frame.code), **dimensions)
    minimap = framed_minimap.emit_minimap_bundle(
        original,
        base_va=mouse.base_va + len(mouse.code),
        clipped_vtable_va=primary.entries["clipped_vtable"],
        **dimensions,
    )
    code = bytearray(primary.code)
    relocations = list(primary.relocations)
    entries = dict(primary.entries)
    for prefix, addition in (
        ("frame_presentation", frame),
        ("framed_input", mouse),
        ("framed_minimap", minimap),
    ):
        pe._require(base_va + len(code) == addition.base_va, "noncontiguous framed code")
        relocations.extend(replace(r, offset=r.offset + len(code)) for r in addition.relocations)
        entries.update({prefix + "." + name: va for name, va in addition.entries.items()})
        code.extend(addition.code)
    hooks = []
    removed = []
    for site in primary.hook_sites + frame.hook_sites + minimap.hook_sites:
        rel = pe.CodeRelocation(1, "rel32", site.entry_va, site.name)
        jump = b"\xe9" + struct.pack("<i", site.entry_va - site.va - 5)
        hooks.append(
            pe.HookPatch(
                site.offset,
                site.rva,
                site.va,
                site.old_bytes,
                jump.ljust(len(site.old_bytes), b"\x90"),
                site.name,
                (rel,),
            )
        )
        removed.extend(va - 0x400000 for va in site.removed_highlow_vas)
    for site in mouse.hook_sites + mouse.scalar_patches:
        hooks.append(
            pe.HookPatch(
                site.offset, site.rva, site.va, site.old_bytes, site.new_bytes, site.name, site.relocations
            )
        )
        removed.extend(va - 0x400000 for va in site.removed_highlow_vas)
    return replace(primary, code=bytes(code), entries=entries, relocations=tuple(relocations)), hooks, removed


def _check_map_contract(image, donor, view):
    ranges = {
        (va, len(bytes.fromhex(value)))
        for collection in (clip.NATIVE_BYTES, framed_presentation.NATIVE_SPANS)
        for va, value in collection.items()
    }
    ranges.update((va, len(data)) for va, data in partial_tile_hooks.NATIVE_SURROUNDINGS.items())
    ranges.update((va, size) for va, size, _ in framed_input.NATIVE_CONTRACTS)
    ranges.update(
        (
            (0x419D80, 64),
            (clip.COMMAND_DESCRIPTORS, 322),
            (0x422880, 0x300),
            (0x40A400, 80),
            (0x40A600, 0x1F0),
            (framed_presentation.NATIVE_ENTRY, framed_presentation.NATIVE_FRAME_SIZE),
        )
    )
    for va, size in ranges:
        offset = view.file_offset(va - view.image_base, size)
        pe._require(
            image[offset : offset + size] == donor.image[offset : offset + size],
            f"Framed map ABI differs at {va:x}",
        )
    return len(ranges)


def emit_return_bundle(base_va, entries):
    """Emit the two invocation-local epilogues and the shared, draw-only map return."""
    layout = FramedViewport(1280, 720)
    a = clip._Assembler(base_va)

    def transfer(opcode, target, purpose):
        a.emit(opcode)
        pos = len(a.code)
        a.relocations.append(clip.Relocation(pos, "rel32", target, purpose))
        a.u32(target - (a.base + pos + 4))

    for label, va, frame_size, shown_offset in RETURN_SITES:
        native = b"\x81\xc4" + struct.pack("<I", frame_size)
        a.label(label)
        a.emit("9c6083bc24")
        a.u32(shown_offset + 36)
        a.emit("01")
        a.branch("0f85", label + "_resume")
        a.branch("e8", "recompose")
        a.label(label + "_resume")
        a.emit("619d" + native.hex())
        transfer("e9", va + len(native), label + " result return")
    a.label("recompose")
    a.emit("833d")
    a.absolute(0x532048, "native battle object")
    a.emit("00")
    a.branch("0f85", "done")
    transfer("e8", entries["composition_guard"], "ordinary map and resource admission")
    a.label("after_guard")
    a.emit("83f801")
    a.branch("0f85", "done")
    transfer("e8", entries["draw_frame"], "rebuild original FRAME artwork")
    a.label("after_frame")
    a.emit("83f801")
    a.branch("0f85", "done")
    transfer("e8", entries["compose_panel"], "rebuild active adventure command sprites")
    a.label("after_panel")
    a.emit("83f801")
    a.branch("0f85", "done")
    for band in (*layout.frame_bands, layout.action_bar):
        for opcode, value in zip(("b8", "bb", "b9", "ba"), band.as_tuple()):
            a.emit(opcode)
            a.u32(value)
        transfer("e8", entries["present_map_rect"], "present repaired band without overwriting active tooltip")
        a.emit("83f801")
        a.branch("0f85", "done")
    a.label("published")
    a.emit("90")
    a.label("done")
    a.emit("c3")
    return clip.AdapterBundle(
        a.base,
        a.finish(),
        {name: a.base + pos for name, pos in a.labels.items()},
        tuple(a.relocations),
        1280,
        720,
    )


def _finish_map_return(original, image, entries):
    pe._identity(image, LAYOUT_SHA256, "authenticated map/battle layout before final repaint")
    view = pe.inspect_pe(image)
    helper = emit_return_bundle(view.image_base + view.image_size, entries)
    hooks = []
    for label, va, frame_size, _ in RETURN_SITES:
        native = b"\x81\xc4" + struct.pack("<I", frame_size)
        offset = view.file_offset(va - view.image_base, len(native))
        pe._require(
            original[offset : offset + 12] == native + bytes.fromhex("5d5f5e595bc3")
            and image[offset : offset + 12] == original[offset : offset + 12],
            "unexpected battle caller epilogue",
        )
        entry = helper.entries[label]
        replacement = b"\xe9" + struct.pack("<i", entry - va - 5) + b"\x90"
        hooks.append(
            pe.HookPatch(
                offset,
                va - view.image_base,
                va,
                native,
                replacement,
                label + " tactical result epilogue",
                (pe.CodeRelocation(1, "rel32", entry, label + " result repaint"),),
            )
        )
    result, edits, _ = allocation._append(image, helper, hooks, ())
    return result, helper.entries, [e.metadata() for e in edits]


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "original")
    pe._require(resolution in RESOLUTIONS, "only canonical 1280x720 is supported")
    sources = source_hashes()
    parent, parent_meta, _ = tactical.build_candidate(original, resolution)
    pe._identity(parent, PARENT_SHA256, "playable native-input predecessor")
    view = pe.inspect_pe(parent)
    donor = framed_recipe.canonical_candidate(original, 1280, 720)
    output, scalar_edits = _map_scalar(
        original, parent, donor, framed_recipe.patcher.parse_resolution(resolution)
    )
    native_ranges = _check_map_contract(output, donor, view)
    bundle, hooks, removed = _map_code(original, donor, view.image_base + view.image_size)
    output, extension_edits, _ = allocation._append(output, bundle, hooks, removed)
    layer = dict(
        schema="clash95_pe_extension_v1",
        framed_validation=True,
        resolution=resolution,
        candidate_sha256=pe._sha(output),
        entry_vas=bundle.entries,
        code_va=bundle.base_va,
        code_bytes=len(bundle.code),
    )
    output, small = bounded.integrate(
        output, layer, profile="framed", resolution=resolution, selected_stage=STAGE
    )
    output, relocation_edits = minimap_reloc._relocate_table(output, STAGE)
    output, bounds_edits = bounds._edit(output, STAGE)
    output, return_points, return_edits = _finish_map_return(original, output, bundle.entries)
    after = pe.inspect_pe(output)
    protected = next(s for s in view.sections if s.name.rstrip(b"\0") == b".btlhd")
    section = slice(protected.raw_offset, protected.raw_offset + protected.raw_size)
    pe._require(output[section] == parent[section], "native tactical section changed")
    for restoration in tactical.edge.PREDECESSOR_RESTORATIONS:
        pe._require(
            output[restoration.offset : restoration.offset + len(restoration.old)] == restoration.old,
            "native tactical mouse hooks or helpers changed",
        )
    patches = records.byte_records(original, output, after)
    pe._require(
        records.apply_records(original, patches, expected_base_sha256=BASE_SHA256, view=after) == output,
        "original-to-final replay differs",
    )
    pe._identity(output, CANDIDATE_SHA256, "composed Framed map, native battle and return")
    digest = CANDIDATE_SHA256
    ranges = [
        (after.image_base, after.image_base + after.headers_size),
        (0x511D40, 0x511D40 + 322),
        (0x514B78, 0x514B78 + 322),
        (0x4191F0, 0x419E40),
        (0x42E160, 0x42E3B7),
    ]
    for edit in patches:
        if edit["va"] is not None:
            ranges.append((edit["va"], edit["va"] + len(edit["new_hex"]) // 2))
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    segments = [(after.image_base, after.image_base + after.headers_size)]
    segments += [
        (after.image_base + s.rva, after.image_base + s.rva + s.raw_size) for s in after.sections if s.raw_size
    ]
    spans = [
        (max(start, lo), min(end, hi) - max(start, lo))
        for start, end in merged
        for lo, hi in segments
        if max(start, lo) < min(end, hi)
    ]
    probe = tactical.edge._probe(output, spans, digest)
    inherited = f"stage={tactical.edge.STAGE} resolution={resolution} candidate_sha256={digest} revision={tactical.edge.REVISION}"
    pe._require(probe.count(inherited) == 1, "unexpected probe marker")
    probe = probe.replace(
        inherited, f"stage={STAGE} resolution={resolution} candidate_sha256={digest} revision={REVISION}"
    )
    pe._require(sources == source_hashes(), "source snapshot changed")
    return (
        output,
        dict(
            schema="clash95_battle_framed_map_v1",
            profile="framed",
            stage=STAGE,
            recipe_revision=REVISION,
            resolution=resolution,
            base_sha256=BASE_SHA256,
            original_sha256=BASE_SHA256,
            candidate_sha256=digest,
            candidate_bytes=len(output),
            predecessor_candidate_sha256=PARENT_SHA256,
            predecessor_stage=parent_meta["stage"],
            source_hashes=sources,
            probe_sha256=pe._sha(probe.encode()),
            patch_records=patches,
            map_scalar_edits=scalar_edits,
            framed_hooks=[h.purpose for h in hooks],
            authenticated_native_map_ranges=native_ranges,
            map_code_sha256=pe._sha(bundle.code),
            map_entry_vas=bundle.entries,
            return_observers=return_points,
            return_edits=return_edits,
            map_extension_edits=[e.metadata() for e in extension_edits],
            bounded_world=small,
            minimap_relocation_edits=relocation_edits,
            minimap_bounds_edits=bounds_edits,
            bounded_small_world_integrated=True,
            small_world_input_enabled=True,
            expanded_battle_installed=True,
            battle_capacity=[17, 7],
            validation_stage_only=True,
            runtime_verified=False,
            manual_input_proof=False,
            promotion_ready=False,
        ),
        probe,
    )
