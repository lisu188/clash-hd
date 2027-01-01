"""Keep the localized corner tabs on both 1080p shortcut builds."""

from pathlib import Path

from . import complete_center_menu as menu, map_tabs as tabs, pe_extension as pe
from .complete_map_shortcuts import ShortcutBuild

CODE = 0x5AC000
HIT_FIELDS = (0x512348, 0x51234C, 0x512354, 0x512358)
RATIONALE = "Show System and Map at left and End Turn at right without moving the minimap."


class TabBuild(ShortcutBuild):
    def source_hashes(self):
        paths = (Path(__file__), Path(tabs.__file__))
        return super().source_hashes() | {
            "src/patcher/" + path.name: pe._sha(path.read_bytes()) for path in paths}

    def install(self, image):
        pe._identity(image, self.parent.CANDIDATE_SHA256, "map tab predecessor")
        view = pe.inspect_pe(image)
        _, relocations = pe._old_relocations(image, view)
        code, rows = tabs.emit(CODE, tabs.bg.STATE, 1920, menu.CODE)
        rows.append((CODE, bytes(len(code)), code, "compose, draw and release the map tabs"))
        hooks, fields = [], []
        for va, old, new, purpose in rows:
            rva = va - view.image_base
            at = view.file_offset(rva, len(old))
            if va not in HIT_FIELDS:
                hooks.append(pe.HookPatch(at, rva, va, old, new, purpose))
                continue
            # The only data edits are four 16-bit fields in the game's hit table.
            pe._require(len(old) == len(new) == 2 and old != new and image[at:at + 2] == old
                        and not any(r < rva + 2 and r + 4 > rva for r in relocations),
                        "map tab hit field differs or overlaps a relocation")
            fields.append(pe.ByteEdit(at, rva, va, old, new, purpose))
        pe._require(tuple(e.va for e in fields) == HIT_FIELDS, "missing map tab hit field")
        edits, added, _, removed = pe._prepare_hooks(image, view, hooks, (), relocations, 0, 0)
        pe._require(not added and not removed, "unexpected map tab relocation")
        output = bytearray(image)
        edits.extend(fields)
        for edit in edits:
            output[edit.offset:edit.offset + len(edit.old)] = edit.new
        final = bytes(output)
        pe._identity(final, self.candidate_sha256, "map tab candidate")
        return final, edits

    def issue(self, original, image, ancestry, parent_probe):
        # The inherited issuer authenticates the parent, rebuilds the executable
        # from retail records and verifies the probe. Label this layer explicitly.
        final, meta, probe = super().issue(original, image, ancestry, parent_probe)
        meta["schema"] = "clash95_map_tabs_v1"
        for record in meta["patch_records"]:
            record.update(group=tabs.GROUP, rationale=RATIONALE)
        for edit in meta["stage_edits"]:
            edit["group"] = tabs.GROUP
        return final, meta, probe
