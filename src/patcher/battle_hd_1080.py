"""Isolated source construction for the 1920x1080 Framed tactical candidate."""

from dataclasses import replace
import struct
from . import battle_hd_1080_core as core, battle_hd_1080_hud as hud
from . import battle_hd_framed as previous
from . import (
    framed_all_presets_candidate as records,
    framed_recipe,
    partial_tile_clip as clip,
    pe_extension as pe,
)
from .framed_viewport import FramedViewport

RESOLUTION = core.RESOLUTION
RESOLUTIONS = (RESOLUTION,)
REVISION = "expanded_battle_framed_1080_v1"
STAGE = previous.STAGE.removesuffix("-validation") + "-1080-validation"
BASE_SHA256 = previous.BASE_SHA256
CANDIDATE_SHA256 = "60b4b8f5c878e0ea79d85d86a9e61a3d2e044e25a7f81217cc600d808aefc4c2"
FILES = (
    "src/patcher/battle_hd_1080_core.py",
    "src/patcher/battle_hd_1080_hud.py",
    "src/patcher/battle_hd_1080.py",
    "src/patcher/framed_battle_viewport.py",
)


def source_hashes():
    return previous.source_hashes() | {
        path: pe._sha((previous.tactical.edge.ROOT / path).read_bytes()) for path in FILES
    }


def _map_scalar(original, parent, out, donor, view):
    p = framed_recipe.patcher
    old = {
        r.offset: r
        for r in p.select_patches_for(p.DEFAULT_STAGE + "-castlecenter-all", p.parse_resolution("1280x720"))
    }
    confirmed = []
    castle = set(p.STAGE_GROUPS[p.DEFAULT_STAGE + "-castlecenter-all"]) - set(p.STAGE_GROUPS[p.DEFAULT_STAGE])
    for row in donor.patches:
        if row.offset in previous.SHARED_MOUSE or (
            row.group not in previous.MAP_GROUPS | castle and row.offset not in old
        ):
            continue
        begin = row.offset
        end = begin + len(row.old)
        expected = old[begin].new if begin in old else row.old
        pe._require(
            original[begin:end] == row.old and (out[begin:end] == row.new or parent[begin:end] == expected),
            "different map precursor at " + hex(begin),
        )
        if out[begin:end] != row.new:
            rva, va = records._address(view, begin)
            confirmed.append(pe.ByteEdit(begin, rva, va, bytes(out[begin:end]), row.new, row.note))
            out[begin:end] = row.new
    return confirmed


def _frozen_map(original):
    with records._producer(records._sources()) as modules:
        builder = modules["tools/build_framed_candidate.py"]
        image, meta, _ = builder.build_candidate(original, RESOLUTION, minimap_viewport=True)
    pe._require(
        meta["code_va"] == 0x562000
        and meta["code_bytes"] == 12545
        and len(meta["relocations"]) == 369
        and len(meta["hooks"]) == 13
        and meta["extension_payload_sha256"]
        == "2f2b168808a69561ca83fd513dc57a4636a21d3d79d76defcbf418d8e8a961eb",
        "frozen Framed 1080 payload differs",
    )
    return image, meta


def _map_payload(image, meta, base):
    original = meta["code_va"]
    size = meta["code_bytes"]
    view = pe.inspect_pe(image)
    offset = view.file_offset(original - view.image_base, size)
    code = bytearray(image[offset : offset + size])
    pe._identity(bytes(code), meta["extension_payload_sha256"], "Framed source code")

    def translate(target):
        return target + base - original if original <= target < original + size else target

    def relocate(data, at, record, old_base, new_base):
        dest = record["target"]
        new = translate(dest)
        kind = record["kind"]
        val = dest if kind == "abs32" else dest - old_base - at - 4
        pe._require(
            kind in ("abs32", "rel32") and struct.unpack_from("<I", data, at)[0] == val & 0xFFFFFFFF,
            "Framed operand differs",
        )
        val = new if kind == "abs32" else new - new_base - at - 4
        struct.pack_into("<I", data, at, val & 0xFFFFFFFF)
        return clip.Relocation(at, kind, new, record["purpose"])

    fields = [relocate(code, r["offset"], r, original, base) for r in meta["relocations"]]
    hooks = []
    for item in meta["hooks"]:
        data = bytearray.fromhex(item["new_hex"])
        va = item["va"]
        rel = tuple(
            relocate(data, r["offset"], r, va, va) for r in meta["hook_relocations"] if r["hook_va"] == va
        )
        hooks.append(
            pe.HookPatch(
                item["offset"],
                item["rva"],
                va,
                bytes.fromhex(item["old_hex"]),
                bytes(data),
                item["purpose"],
                rel,
            )
        )
    entries = {k: translate(v) for k, v in meta["entry_vas"].items()}
    return (
        clip.AdapterBundle(base, bytes(code), entries, tuple(fields), 1920, 1080),
        hooks,
        [r["rva"] for r in meta["removed_highlow"]],
    )


def _return(base, entries):
    source = previous.emit_return_bundle(base, entries)
    out = bytearray(source.code)
    old, new = FramedViewport(1280, 720), FramedViewport(1920, 1080)
    copies = [r.offset - 21 for r in source.relocations if r.target == entries["present_map_rect"]]
    pe._require(len(copies) == 5, "unexpected return rectangles")

    def encoded(rect):
        return b"".join(
            bytes((op,)) + struct.pack("<I", n) for op, n in zip((0xB8, 0xBB, 0xB9, 0xBA), rect.as_tuple())
        )

    for offset, a, b in zip(copies, (*old.frame_bands, old.action_bar), (*new.frame_bands, new.action_bar)):
        pe._require(out[offset : offset + 20] == encoded(a), "return rectangle preimage differs")
        out[offset : offset + 20] = encoded(b)
    return replace(source, code=bytes(out), width=1920, height=1080)


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "original")
    pe._require(resolution == RESOLUTION, "only canonical 1920x1080 is supported")
    sources = source_hashes()
    parent, _, _ = previous.tactical.build_candidate(original, "1280x720")
    pe._identity(parent, previous.PARENT_SHA256, "frozen native-input battle ancestor")
    view = pe.inspect_pe(parent)
    out = bytearray(parent)
    edits = hud.apply(parent, out, view)
    raw, patches = core.build_core()
    off = core.frozen.CORE_CODE_OFFSET
    pe._require(parent[off : off + len(raw)] == core.frozen.CORE_CODE, "frozen core section differs")
    out[off : off + len(raw)] = raw
    for oldrow, newrow in zip(core.frozen.PATCH_SPECS, patches):
        _, at, old, prior, _ = oldrow
        _, _, _, new, note = newrow
        if prior == new:
            continue
        before, after = bytes.fromhex(prior), bytes.fromhex(new)
        pe._require(
            original[at : at + len(before)] == bytes.fromhex(old) and out[at : at + len(before)] == before,
            "native core site differs",
        )
        rva, va = records._address(view, at)
        edits.append(pe.ByteEdit(at, rva, va, before, after, note))
        out[at : at + len(before)] = after
    donor = framed_recipe.canonical_candidate(original, 1920, 1080)
    edits.extend(_map_scalar(original, parent, out, donor, view))
    previous._check_map_contract(out, donor, view)
    map_image, map_meta = _frozen_map(original)
    bundle, hooks, removed = _map_payload(map_image, map_meta, view.image_base + view.image_size)
    frame = hud.emit_frame(bundle.base_va + len(bundle.code))
    finish = _return(frame.base_va + len(frame.code), bundle.entries)
    for label, va, length in (
        ("frame", 0x566110, 7),
        ("stats", 0x5662D0, 7),
        *((name, address, 6) for name, address, *_ in previous.RETURN_SITES),
    ):
        owner = frame if label in ("frame", "stats") else finish
        rva = va - view.image_base
        offset = view.file_offset(rva, length)
        target = owner.entries[label]
        old = parent[offset : offset + length]
        if owner is finish:
            frame_size = next(n for name, _, n, _ in previous.RETURN_SITES if name == label)
            pe._require(old == b"\x81\xc4" + struct.pack("<I", frame_size), "native result epilogue differs")
        else:
            pe._require(old[:1] == b"\xe9" and old[-2:] == b"\x90\x90", "frozen native HUD dispatch differs")
        new = (b"\xe9" + struct.pack("<i", target - va - 5)).ljust(length, b"\x90")
        hooks.append(
            pe.HookPatch(offset, rva, va, old, new, label, (pe.CodeRelocation(1, "rel32", target, label),))
        )
    code = bundle.code
    rel = list(bundle.relocations)
    for addition in (frame, finish):
        pe._require(addition.base_va == bundle.base_va + len(code), "noncontiguous new code")
        rel.extend(replace(r, offset=r.offset + len(code)) for r in addition.relocations)
        code += addition.code
    complete = replace(bundle, code=code, relocations=tuple(rel))
    built, extension, _ = previous.allocation._append(bytes(out), complete, hooks, removed)
    layer = dict(
        schema="clash95_pe_extension_v1",
        framed_validation=True,
        resolution=resolution,
        candidate_sha256=pe._sha(built),
        entry_vas=bundle.entries,
        code_va=bundle.base_va,
        code_bytes=len(bundle.code),
    )
    built, small = previous.bounded.integrate(
        built, layer, profile="framed", resolution=resolution, selected_stage=STAGE
    )
    built, reloc = previous.minimap_reloc._relocate_table(built, STAGE)
    built, bounds = previous.bounds._edit(built, STAGE)
    final = pe.inspect_pe(built)
    digest = pe._sha(built)
    replay = records.byte_records(original, built, final)
    pe._require(
        records.apply_records(original, replay, expected_base_sha256=BASE_SHA256, view=final) == built,
        "1080p replay differs",
    )
    pe._identity(built, CANDIDATE_SHA256, "Full HD tactical stage")
    # The shared replay reader requires its historical format-stage key. Bind
    # every row to this successor without changing that compatibility field.
    spans = [(final.image_base, final.image_base + final.headers_size)]
    for row in replay:
        row["candidate_stage"] = STAGE
        row["group"] = "battle-framed-1080-extension" if row["appended"] else "battle-framed-1080-native"
        row["rationale"] = "Build the source-bound Framed 1080 map, tactical viewport, original HUD and return."
        if row["va"] is not None:
            spans.append((row["va"], row["va"] + len(row["new_hex"]) // 2))
    merged = []
    for lo, hi in sorted(spans):
        if merged and lo <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(hi, merged[-1][1]))
        else:
            merged.append((lo, hi))
    segments = [(final.image_base, final.image_base + final.headers_size)]
    segments.extend(
        (final.image_base + s.rva, final.image_base + s.rva + s.raw_size) for s in final.sections if s.raw_size
    )
    ranges = [
        (max(lo, start), min(hi, end) - max(lo, start))
        for lo, hi in merged
        for start, end in segments
        if max(lo, start) < min(hi, end)
    ]
    marker = f"stage={previous.tactical.edge.STAGE} resolution=1280x720 candidate_sha256={digest} revision={previous.tactical.edge.REVISION}"
    probe = previous.tactical.edge._probe(built, ranges, digest)
    pe._require(probe.count(marker) == 1, "1080p probe marker differs")
    probe = probe.replace(
        marker, f"stage={STAGE} resolution={resolution} candidate_sha256={digest} revision={REVISION}"
    )
    pe._require(sources == source_hashes(), "1080p source snapshot changed")
    return (
        built,
        dict(
            schema="clash95_battle_framed_1080_v1",
            profile="framed",
            resolution=resolution,
            stage=STAGE,
            recipe_revision=REVISION,
            base_sha256=BASE_SHA256,
            original_sha256=BASE_SHA256,
            predecessor_candidate_sha256=previous.PARENT_SHA256,
            candidate_sha256=digest,
            probe_sha256=pe._sha(probe.encode()),
            candidate_bytes=len(built),
            source_hashes=sources,
            patch_records=replay,
            stage_edits=[dict(e.metadata(), stage=STAGE, group="battle-framed-1080-geometry") for e in edits],
            extension_edits=[
                dict(e.metadata(), stage=STAGE, group="battle-framed-1080-helpers") for e in extension
            ],
            map_code_sha256=pe._sha(bundle.code),
            return_observers=finish.entries,
            battle_capacity=[20, 7],
            field_inclusive=list(core.ARENA.as_tuple()),
            minimap_relocation_edits=reloc,
            minimap_bounds_edits=bounds,
            bounded_world=small,
            bounded_small_world_integrated=True,
            expanded_battle_installed=True,
            validation_stage_only=True,
            runtime_verified=False,
            manual_input_proof=False,
            promotion_ready=False,
        ),
        probe,
    )
