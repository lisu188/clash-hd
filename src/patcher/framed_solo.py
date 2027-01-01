"""Immediate single-player turns for the Framed presets and custom canvases."""

from pathlib import Path

from src.display_plan import castle_preset_stage, is_custom_size, solo_preset_stage

from . import framed_custom as parent, patch_clash95_hd as patcher, pe_extension as pe, solo_turns as solo

SOURCE = "src/patcher/framed_solo.py"
PRESETS = parent.PRESETS
PRESET_REVISION = "modalwidgets_castle_canvas_haze_system_commands_groups_entry_edges_encounter_tactical_turn_wasd_campaign_e_solo_v13"
REVISION = "framed_custom_relative_loadrows_focus_cursor_castle_canvas_haze_system_commands_groups_entry_edges_encounter_tactical_turn_wasd_campaign_e_solo_v17"
SUFFIX = parent.SUFFIX.removesuffix("-validation") + "-solo-validation"


def extra_sources():
    return {**parent.extra_sources(), SOURCE: pe._sha(Path(__file__).read_bytes()),
            solo.SOURCE: pe._sha(Path(solo.__file__).read_bytes())}


def _install(image, records, backdrop):
    # The backdrop appends a page-aligned payload to .hdwgt. Use only its
    # documented leading zero padding, never the end of another routine.
    view = pe.inspect_pe(image)
    section = view.sections[-2]
    append = records[-1]
    start, limit = append["va"], backdrop["code_va"]
    pe._require(section.name.rstrip(b"\0") == b".hdwgt" and section.characteristics == pe.RX_CODE
                and append["group"] == "framed-castle-backdrop" and append["old_hex"] == ""
                and 0 < limit - start < view.section_alignment and limit % view.section_alignment == 0
                and view.image_base + section.rva <= start < limit < view.image_base + section.rva + section.raw_size
                and view.file_offset(start - view.image_base, limit - start) == append["offset"]
                and image[append["offset"]:] == bytes.fromhex(append["new_hex"])
                and image[append["offset"]:append["offset"] + limit - start] == bytes(limit - start),
                "missing Framed alignment padding")
    return solo.install(image, start, limit)


def _probe(image, hooks, records, stage, resolution):
    # The original probe covers the headers and all appended sections,
    # including the turn code. Check native control edits carrying RVAs at
    # their final values, even if one edit replaced part of another.
    view = pe.inspect_pe(image)
    controls = []
    for row in records:
        if not view.headers_size <= row.get("rva", 0) < view.sections[7].rva:
            continue
        length = len(row["new_hex"]) // 2
        offset = view.file_offset(row["rva"], length)
        pe._require(offset == row["offset"] and row["va"] == view.image_base + row["rva"],
                    "Framed control address differs")
        controls.append(dict(va=row["va"], new_hex=image[offset:offset + length].hex()))
    return parent._probe(image, hooks, (), stage, resolution, controls)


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
    expected = (castle_preset_stage() if preset else
                patcher.DEFAULT_STAGE + "-combinedui-partialtiles-initialpaint-framed" + parent.SUFFIX)
    pe._require(meta["schema"] == parent.REVISION and meta["resolution"] == resolution
                and meta["original_sha256"] == pe.ORIGINAL_SHA256 and meta["validation_stage_only"] is True
                and meta["stage"] == expected
                and meta[source_key] == {k: v for k, v in sources.items() if k not in (SOURCE, solo.SOURCE)},
                "unexpected Framed predecessor")
    pe._identity(image, meta[digest_key], "Framed predecessor")
    pe._identity(script.encode("ascii"), meta["probe_sha256"], "Framed probe")
    stage = meta["stage"].removesuffix("-validation") + "-solo-validation"
    if preset:
        pe._require(stage == solo_preset_stage() and meta["recipe_revision"] == parent.PRESET_REVISION,
                    "Framed preset stage differs")
        meta["recipe_revision"] = PRESET_REVISION
    final, edits = _install(image, records, meta["backdrop"])
    hooks = meta["hooks"] + [edit.metadata() for edit in edits[1:]]
    pe._require(len({item["va"] for item in hooks}) == len(hooks), "duplicate Framed hook")
    probe = _probe(final, hooks, records, stage, resolution)
    records.extend(dict(edit.metadata(), stage=stage, group=solo.GROUP) for edit in edits)
    meta.update(stage=stage, schema=REVISION, hooks=hooks, predecessor_candidate_sha256=meta[digest_key],
                predecessor_probe_sha256=meta["probe_sha256"], probe_sha256=pe._sha(probe.encode("ascii")))
    meta[digest_key], meta[source_key] = pe._sha(final), sources
    for name, digest in sources.items():
        pe._identity((parent.ROOT / name).read_bytes(), digest, name)
    return final, meta, probe


def build_candidate(original, resolution):
    pe._require(is_custom_size(resolution), "reserved Framed size")
    return _build(original, resolution, preset=False)


def build_preset(original, resolution):
    pe._require(resolution in PRESETS, "unsupported castle preset")
    return _build(original, resolution, preset=True)
