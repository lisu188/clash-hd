"""One-shot adventure map commands for Framed presets and custom resolutions."""

from pathlib import Path
import struct

from src.display_plan import is_custom_size, pages_preset_stage, shortcuts_preset_stage

from . import framed_pages as parent, framed_solo, map_shortcuts as keys, pe_extension as pe

PRESETS = parent.PRESETS
PRESET_REVISION = parent.PRESET_REVISION.removesuffix("_v14") + "_keys_v15"
REVISION = parent.REVISION.removesuffix("_v18") + "_keys_v19"
SUFFIX = parent.SUFFIX.removesuffix("-validation") + "-keys-validation"
SOURCE = "src/patcher/framed_shortcuts.py"


def extra_sources():
    return parent.extra_sources() | {SOURCE: pe._sha(Path(__file__).read_bytes()),
                                     keys.SOURCE: pe._sha(Path(keys.__file__).read_bytes())}


def _install(image, digest, meta, records):
    # hd_multires_bounded aligns its helper inside an append to .hdwgt.
    # Claim only the verified zero fill before the helper. Later menu and
    # backdrop extensions live after it and need no further enlargement.
    view = pe.inspect_pe(image)
    section = view.sections[-2]
    append, = (r for r in records if r.get("group") == "hd-multires-bounded" and r["old_hex"] == "")
    base, limit = append["va"], meta["bounded_world"]["helper"]["va"]
    offset = append["offset"]
    pe._require(section.name.rstrip(b"\0") == b".hdwgt" and section.characteristics == pe.RX_CODE
                and view.image_base + section.rva <= base < limit < view.image_base + section.rva + section.raw_size
                and view.file_offset(base - view.image_base, limit - base) == offset
                and append["rva"] == base - view.image_base
                and image[offset:offset + limit - base] == bytes(limit - base)
                and bytes.fromhex(append["new_hex"])[:limit - base] == bytes(limit - base),
                "missing Framed keyboard padding")
    state = meta["backdrop"]["end_turn_state_va"]
    pe._require(state == meta["backdrop"]["storage_va"] + 0xB24, "unexpected Framed keyboard state")
    site = keys.end.controls.KEY_RESULT
    at = view.file_offset(site - view.image_base, 5)
    previous = site + 5 + struct.unpack_from("<i", image, at + 1)[0]
    return keys.install(image, digest, base=base, limit=limit, state=state, previous=previous, complete=False)


def _build(original, resolution, *, preset):
    pe._identity(original, pe.ORIGINAL_SHA256, "retail executable")
    sources = extra_sources()
    build = parent.build_preset if preset else parent.build_candidate
    image, meta, script = build(original, resolution)
    source_key = "source_hashes" if preset else "source_sha256"
    digest_key = "candidate_sha256" if preset else "output_sha256"
    records = meta["patch_records" if preset else "edits"]
    if not preset:
        del sources["tools/build_framed_candidate.py"]
    pe._require(meta["schema"] == parent.REVISION and meta["resolution"] == resolution
                and meta["original_sha256"] == pe.ORIGINAL_SHA256 and meta["validation_stage_only"] is True
                and meta[source_key] == {k: v for k, v in sources.items() if k not in (SOURCE, keys.SOURCE)},
                "unexpected Framed menu predecessor")
    pe._identity(script.encode("ascii"), meta["probe_sha256"], "Framed menu probe")
    stage = meta["stage"].removesuffix("-validation") + "-keys-validation"
    if preset:
        pe._require(meta["stage"] == pages_preset_stage() and stage == shortcuts_preset_stage()
                    and meta["recipe_revision"] == parent.PRESET_REVISION, "Framed preset stage differs")
        meta["recipe_revision"] = PRESET_REVISION
    else:
        pe._require(stage.endswith(SUFFIX), "Framed custom stage differs")
    final, edits = _install(image, meta[digest_key], meta, records)
    # The probe inventory has one final destination per call. The edit
    # history retains both the E-only call and the exact replacement.
    replacements = {edit.va: edit.metadata() for edit in edits[1:]}
    for hook in meta["hooks"]:
        if (row := replacements.pop(hook["va"], None)) is not None:
            pe._require(hook["new_hex"] == row["old_hex"] and hook["offset"] == row["offset"]
                        and hook["rva"] == row["rva"], "Framed keyboard call differs")
            hook.update(new_hex=row["new_hex"], purpose=row["purpose"])
    pe._require(not replacements and len({h["va"] for h in meta["hooks"]}) == len(meta["hooks"]),
                "missing or duplicate Framed keyboard call")
    records.extend(dict(edit.metadata(), stage=stage, group=keys.GROUP) for edit in edits)
    probe = framed_solo._probe(final, meta["hooks"], records, stage, resolution)
    meta.update(stage=stage, schema=REVISION, predecessor_candidate_sha256=meta[digest_key],
                predecessor_probe_sha256=meta["probe_sha256"], probe_sha256=pe._sha(probe.encode("ascii")))
    meta[digest_key], meta[source_key] = pe._sha(final), sources
    for name, digest in sources.items():
        pe._identity((parent.maps.ROOT / name).read_bytes(), digest, name)
    return final, meta, probe


def build_candidate(original, resolution):
    pe._require(is_custom_size(resolution), "reserved Framed size")
    return _build(original, resolution, preset=False)


def build_preset(original, resolution):
    pe._require(resolution in PRESETS, "unsupported castle preset")
    return _build(original, resolution, preset=True)
