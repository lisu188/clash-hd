"""Correct the inherited minimap dirty-rectangle detour's PE32 base relocations.

Only the original-bound hd_multires_v1 successors in the retained standalone
restart receipt are accepted. The caller supplies its freshly issued parent
and owns successor stage/probe construction. All changes remain in memory.
"""
from __future__ import annotations

import hashlib
import struct

from . import hd_multires_candidate as multires
from . import partial_tile_clip as clip
from . import pe_extension as pe

GROUP = "minimap-right-clip-relocations"
HOOK_RVA = 0xD560
CAVE_RVA = 0xE9980
DISPLACED = HOOK_RVA + 4
ABSOLUTE_FIELDS = (CAVE_RVA + 4, CAVE_RVA + 11, CAVE_RVA + 18)
# Frozen v1 identities from reports/hd-multires-standalone-restart-20261103.json.
PARENT_SHA256 = {
    "classic/1024x768": "a3615a011c994dd0a4c8faa04ee3c522ec8ab7039feb46222be666b51c3cc101",
    "classic/1280x720": "a654db0f586d2eea05a9aef1117b60399be150251ae5e3725c2145785533fde1",
    "classic/1280x960": "a32deb3347ebb4c386466380437c0f934ccc086e758ca425dc501516a95842a5",
    "classic/1366x768": "639cdc82dc42a224c5c22de586bf6f6ad0e978c36d4cce732ca3315934691062",
    "classic/1920x1080": "130b3101e583b988ef39e6c5b6e7eca809b0c13aaf3701047a0f57e6e332515e",
    "classic/2560x1440": "ae8986279bd081a38919b1dd12b46b3029d5c367ea23c51a84e349c8460a9412",
    "classic/3440x1440": "2e1bb49eb77591037362600d2fb24d58446d0480ead0520e63be1ac7fda9f75f",
    "classic/3840x2160": "a71969b3c4384964d54534f0c2d369d239b50348390a06bde1fda1b77738df89",
    "framed/1024x768": "62c078fd39fc56591999e358127971edd8d187ce2694a2cd7b98423a87b36d7f",
    "framed/1280x720": "9ef6ad1c79d5f1c172814589c71fe8c20cb57fe6b76f2368bfdf9b7a46e548ff",
    "framed/1280x960": "9dfd1a9f8a8d5e0a18fa6b9360d2f03d74043b4297d6de2a0305396b602c0a68",
    "framed/1366x768": "d1dd19548a0f3dcf78230b0f441d14ef57084d2dddc440f8c3e0d81ed4f7b542",
    "framed/1920x1080": "3510e0a23fd41f95283806cee9cb761a31e4ea7b3ab4eb4f4c1fe52e6fd27e02",
    "framed/2560x1440": "0a1b3c3edc95791f26338ef4ec6531b7bb081f548ef6cdd868a6823525e12b8d",
    "framed/3440x1440": "fb35e60aea1c65665e4918eb4f45384b538b34a811a5f217253e9b465527b82c",
    "framed/3840x2160": "565cdcd6e2851bbfbc2bbbced3e1cecb767138a4fc914c977bcb78fd26b666cc",
    "completehd/1024x768": "8a0dc89bae84b6818d19337f298ac8c5f075780ee75d9d7a0e7a652c0c668412",
    "completehd/1280x720": "582307253c706ef0cb80fb314e77fd66cd28c8c712110bd86741a4e313faac00",
    "completehd/1280x960": "0822053052bfd837bdc9e122beebff85eecb2c69011c5693c10efe44c638edf7",
    "completehd/1366x768": "78fd72cff0e4da4ae951bb49682fd0659053a4457e841b4d5045466c01ab5c83",
    "completehd/1920x1080": "9af7c78a1bf6f033ed3e1bf3ce783cba40601ad1bed78ce0647832bc4dd24fa0",
    "completehd/2560x1440": "a35cec7063d5c8f9735735b030d5cf499322e17bb91aac64223a309ffb5c9fe0",
    "completehd/3440x1440": "522e2f3fe2fa57697ef1faeb2f7e616254bb25177d8aa1c216a00d00a1f9b57c",
    "completehd/3840x2160": "17e31c0eb09b44cbbbe3cd0388610bb3ce581f35264c3284f45f1722b1b4015f",
    "modalwidgets/1024x768": "ad8a47bcb39e7be51e3333d1ce51617821cd843791f7a27826b2c3fb3b195818",
    "modalwidgets/1280x720": "f4f1e67686db77ccb78d921d8856118c5d7d438ba03182f5f8dacb6ae6743b2c",
    "modalwidgets/1280x960": "4b123445ad5a979adeb22374bc06b8a3042dcb0a148cfca2bc996cbccee682c2",
    "modalwidgets/1366x768": "3f630d94f39f58ee0a2453c471e9e4412ffa08f4556c79929403bad05ee3df16",
    "modalwidgets/1920x1080": "10e68bce1b07c4d8eaa2ae20b92c77f57239c2f19a5de7ba6f32be014360483f",
    "modalwidgets/2560x1440": "b9f59802c27f3d40eb4ebfe3fc7433ed892221e0a41ae80365d09774f1258df8",
    "modalwidgets/3440x1440": "5702113d84b9b749f7376457911fb5d7dd1dfb45863af99a996609ae0aee7630",
    "modalwidgets/3840x2160": "e6d5c5e8f9f30c40677fbdc94f9a36868afc488dde3abf9ee888fcc4e2f32f43",
}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _relocate_table(parent, stage):
    view = pe.inspect_pe(parent)
    old_table, old_fields = pe._old_relocations(parent, view)
    for rva, old in ((HOOK_RVA, clip.MINIMAP_CLIP_HOOK), (CAVE_RVA, clip.MINIMAP_CLIP_CAVE)):
        offset = view.file_offset(rva, len(old))
        _require(parent[offset:offset + len(old)] == old, "minimap detour old bytes differ")
        nearby = [f for f in old_fields if f < rva + len(old) and rva < f + 4]
        _require(nearby == ([DISPLACED] if rva == HOOK_RVA else []), "unexpected minimap relocations")
    new_fields = tuple(sorted((set(old_fields) - {DISPLACED}) | set(ABSOLUTE_FIELDS)))
    new_table = pe._relocation_blocks(new_fields)
    table_at = view.file_offset(view.relocation_rva, len(old_table))
    owner = view.sections[-1]
    _require(owner.raw_offset + owner.raw_size == len(parent) and owner.raw_offset <= table_at
             and owner.characteristics == pe.RX_CODE, "expected final code section to own the v1 relocation table")
    # The canonical v1 constructors placed the merged table at the end of used
    # bytes in this section. Do not consume any neighboring non-padding data.
    after_old = table_at + len(old_table)
    _require(not any(parent[after_old:]), "relocation table is not followed solely by section padding")
    required = table_at - owner.raw_offset + len(new_table)
    raw_size = max(owner.raw_size, pe._align(required, view.file_alignment))
    virtual_size = max(owner.virtual_size, required)
    image_size = pe._align(owner.rva + max(raw_size, virtual_size), view.section_alignment)
    edits = []

    def header(offset, old_value, new_value, purpose):
        if old_value != new_value:
            edits.append(pe.ByteEdit(offset, offset, view.image_base + offset,
                                     struct.pack("<I", old_value), struct.pack("<I", new_value), purpose))

    header(view.optional_offset + 140, len(old_table), len(new_table), "update base relocation directory length")
    header(owner.header_offset + 8, owner.virtual_size, virtual_size, "map the complete relocation table")
    header(owner.header_offset + 16, owner.raw_size, raw_size, "extend relocation storage to file alignment")
    header(view.optional_offset + 4, view.size_of_code, view.size_of_code + raw_size - owner.raw_size,
           "account for final code section file growth")
    header(view.optional_offset + 56, view.image_size, image_size, "cover the extended final section")
    # Verify both the old table and the exact padding being repurposed. Most
    # images already have sufficient padding; 1080p Complete HD grows one block.
    consumed = min(len(parent) - table_at, max(len(new_table), len(old_table)))
    replaced = old_table + bytes(consumed - len(old_table))
    tail = new_table + bytes(max(0, consumed - len(new_table)))
    if raw_size > owner.raw_size:
        tail += bytes(owner.raw_offset + raw_size - (table_at + len(tail)))
    edits.append(pe.ByteEdit(table_at, view.relocation_rva, view.image_base + view.relocation_rva,
                             replaced, tail, "move the displaced minimap HIGHLOW and add the two data operands"))
    result = bytearray(parent)
    for edit in edits:
        _require(result[edit.offset:edit.offset + len(edit.old)] == edit.old, "relocation repair old bytes differ")
        result[edit.offset:edit.offset + len(edit.old)] = edit.new
    image = bytes(result)
    parsed = pe.inspect_pe(image)
    _require(pe._old_relocations(image, parsed) == (new_table, new_fields), "relocation table verification failed")
    records = [dict(edit.metadata(), group=GROUP, stage=stage, rationale=edit.purpose) for edit in edits]
    return image, records


def repair_authenticated(parent: bytes, metadata: dict, *, stage: str) -> tuple[bytes, dict]:
    """Apply the relocation-only successor to one hash-pinned, caller-authenticated v1 parent."""
    _require(type(parent) is bytes and type(metadata) is dict, "authenticated v1 image and metadata required")
    profile, resolution = metadata.get("profile"), metadata.get("resolution")
    cell = f"{profile}/{resolution}"
    digest = hashlib.sha256(parent).hexdigest()
    _require(PARENT_SHA256.get(cell) == digest == metadata.get("candidate_sha256")
             and metadata.get("schema") == "clash95_hd_multires_candidate_v1"
             and metadata.get("original_sha256") == clip.ORIGINAL_SHA256
             and metadata.get("base_sha256") == clip.ORIGINAL_SHA256
             and metadata.get("recipe_revision") == "hd_multires_v1"
             and metadata.get("stage") == multires.stage(profile), "not the selected exact v1 predecessor")
    _require(type(stage) is str and stage.endswith("-validation")
             and stage != metadata["stage"] and stage.startswith(multires.STABLE_STAGE + f"-{profile}-"),
             "a distinct validation stage is required for the repaired image")
    image, edits = _relocate_table(parent, stage)
    return image, dict(group=GROUP, stage=stage, profile=profile, resolution=resolution,
                       predecessor_stage=metadata["stage"], base_sha256=clip.ORIGINAL_SHA256,
                       predecessor_candidate_sha256=digest, candidate_sha256=hashlib.sha256(image).hexdigest(),
                       removed_highlow_rvas=[DISPLACED], added_highlow_rvas=list(ABSOLUTE_FIELDS),
                       patch_records=edits, validation_stage_only=True, runtime_verified=False,
                       promotion_ready=False)
