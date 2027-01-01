"""Opt-in fixes for the standard-map Complete HD validation image."""
from __future__ import annotations

from pathlib import Path
import struct

from . import battle_hd_complete_window as parent
from . import complete_center_unit_table as units
from . import hd_multires_repairs as generic
from . import map_end_turn as end_turn
from . import map_wasd as wasd
from . import pe_extension as pe
from . import retail_combat, retail_economy, retail_routes, retail_save

BASE_SHA256 = parent.BASE_SHA256
RESOLUTION, RESOLUTIONS = parent.RESOLUTION, parent.RESOLUTIONS
STAGE = parent.STAGE.removesuffix("-validation") + "-fix4-validation"
REVISION = "complete_hd_retail_fixes_1080_v4"
V2_SHA256 = "ede81a8481f99cf1beca6058852f0b377cf9aefe82c5721abe1cfd24b46d2e5a"
V3_SHA256 = "cf4b3ceb22d1011571f51ae21e4b9a4a78d6f5538acb64ea449295b98d40a3b3"
CANDIDATE_SHA256 = "d967678f7d7d1e6c1e00fdd6096155e63d417a8497766c0b1bc6e52fda088523"
PROBE_SHA256 = "f3fdade10c4fbad25a5c4d8d90e0080ee0c65d325598058266d10084eb710037"
# Reserve space between the battle window and the WASD adapter.
END_TURN_CODE = parent.window.LIMIT - 1024
END_TURN_STATE = parent.window.LEFT + 8
MODULES = (retail_combat, retail_economy, retail_routes, retail_save)
GROUP = "complete-hd-retail-fixes"


def source_hashes():
    paths = [Path(__file__), Path(wasd.__file__), Path(end_turn.__file__), *(Path(m.__file__) for m in MODULES)]
    return parent.source_hashes() | {"src/patcher/" + path.name: pe._sha(path.read_bytes())
                                     for path in paths}


class Plan:
    """Append one RX section with code and a reconstructed HIGHLOW directory."""

    def __init__(self, image):
        pe._identity(image, parent.CANDIDATE_SHA256, "Complete HD tactical window")
        self.image = image
        self.view = view = pe.inspect_pe(image)
        self.start = view.image_base + view.image_size
        self.code = bytearray()
        self.edits = []
        self.original = frozenset(view.image_base + loc for loc in pe._old_relocations(image, view)[1])
        self.fields = set(self.original)
        self.hooks = []

    def relocate(self, va):
        pe._require(va >= self.start and va not in self.fields, "invalid new HIGHLOW field")
        self.fields.add(va)

    def replace(self, va, expected, after, reason):
        self._edit(va, bytes.fromhex(expected), after, reason, False)

    def _edit(self, va, before, after, reason, hook):
        view = self.view
        rva = va - view.image_base
        at = view.file_offset(rva, len(before))
        end = va + len(before)
        pe._require(before and len(after) == len(before) and before != after and reason.strip()
                    and self.image[at:at+len(before)] == before
                    and any(s.characteristics & 0x20000000 and s.rva <= rva
                            and rva + len(before) <= s.rva + s.raw_size for s in view.sections)
                    and all(end <= e.va or e.va + len(e.old) <= va for e in self.edits),
                    f"retail fix preimage, size or overlap at {va:#x}")
        for loc in range(va - 3, end):
            if loc not in self.original:
                continue
            pe._require(va <= loc and loc + 4 <= end, f"split HIGHLOW at {loc:#x}")
            if hook:
                self.fields.remove(loc)
            else:
                # The Y offset operand moves from X to its immediate neighbor.
                i = loc - va
                old, new = (struct.unpack_from("<I", data, i)[0] for data in (before, after))
                pe._require(old == new or (loc, old, new) == (0x4165D1, 0x5269B8, 0x5269B9),
                            f"unexpected changed HIGHLOW at {loc:#x}")
        self.edits.append(pe.ByteEdit(at, rva, va, before, after, reason))

    def hook(self, va, expected, builder, reason):
        before = bytes.fromhex(expected)
        pe._require(len(before) >= 5, "short retail hook")
        self.code.extend(b"\xcc" * (-len(self.code) % 16))
        target = self.start + len(self.code)
        body = builder(target)
        pe._require(type(body) is bytes and body, "empty retail hook")
        self._edit(va, before, (b"\xe9" + struct.pack("<i", target - va - 5)).ljust(len(before), b"\x90"),
                   reason, True)
        self.code.extend(body)
        self.hooks.append(dict(site=va, target=target, size=len(body), reason=reason))

    def finish(self):
        view = self.view
        slot = view.sections[-1].header_offset + 40
        pe._require(self.code and slot + 40 <= view.headers_size and self.image[slot:slot+40] == bytes(40),
                    "no free section header for retail fixes")
        for field in self.fields - self.original:
            pe._require(any(h["target"] <= field <= h["target"] + h["size"] - 4 for h in self.hooks),
                        f"retail HIGHLOW outside code at {field:#x}")
            value, = struct.unpack_from("<I", self.code, field - self.start)
            pe._require(view.contains_memory(value - view.image_base) or self.start <= value < self.start + len(self.code),
                        f"retail HIGHLOW outside image at {field:#x}")
        rvas = sorted(loc - view.image_base for loc in self.fields)
        reloc = pe._relocation_blocks(rvas)
        offset = pe._align(len(self.code), 4)
        blob = bytes(self.code).ljust(offset, b"\xcc") + reloc
        size = pe._align(len(blob), view.file_alignment)
        header = struct.pack("<8sIIIIIIHHI", b".fix95", len(blob), view.image_size, size,
                             len(self.image), 0, 0, 0, 0, 0x60000020)
        opt = view.optional_offset
        edits = list(self.edits)
        for pos, data, why in (
            (view.pe_offset+6, struct.pack("<H", len(view.sections)+1), "Include the fixes section"),
            (opt+4, struct.pack("<I", view.size_of_code+size), "Account for RX bytes"),
            (opt+56, struct.pack("<I", view.image_size+pe._align(size, view.section_alignment)), "Map RX section"),
            (opt+136, struct.pack("<II", view.image_size+offset, len(reloc)), "Publish merged HIGHLOW directory"),
            (slot, header, "Define read-only executable .fix95 at verified EOF"),
        ):
            edits.append(pe.ByteEdit(pos, pos, view.image_base+pos, self.image[pos:pos+len(data)], data, why))
        edits.append(pe.ByteEdit(len(self.image), view.image_size, self.start, b"", blob.ljust(size, b"\0"),
                                 "Append gameplay helpers and merged relocations"))
        result = bytearray(self.image)
        for e in edits:
            pe._require(result[e.offset:e.offset+len(e.old)] == e.old and (e.old or e.offset == len(result)),
                        "retail fixes layout changed")
            result[e.offset:e.offset+len(e.old)] = e.new
        final = bytes(result)
        pe._require(sorted(pe._old_relocations(final, pe.inspect_pe(final))[1]) == rvas,
                    "retail fixes HIGHLOW round trip failed")
        return final, edits


def _install(image):
    plan = Plan(image)
    for module in MODULES:
        module.build(plan)
    final, edits = plan.finish()
    return final, edits, plan.hooks


def _unit_table(image, view):
    # The barracks inspect every slot, including the five reserved records.
    size = units.ROOM * units.RECORD
    offset = view.file_offset(units.TABLE - view.image_base, size)
    return image[offset:offset+size]


def issue(original, image, ancestry, parent_probe):
    pe._identity(original, BASE_SHA256, "retail executable")
    sources = source_hashes()
    pe._require((ancestry.get("stage"), ancestry.get("recipe_revision"), ancestry.get("resolution"),
                 ancestry.get("profile"), ancestry.get("candidate_sha256"), ancestry.get("probe_sha256"))
                == (parent.STAGE, parent.REVISION, RESOLUTION, "completehd",
                    parent.CANDIDATE_SHA256, parent.PROBE_SHA256)
                and ancestry.get("source_hashes") == parent.source_hashes()
                and pe._sha(parent_probe.encode("ascii")) == parent.PROBE_SHA256,
                "authenticated Complete HD parent required")
    repaired, edits, hooks = _install(image)
    pe._identity(repaired, V2_SHA256, "retail gameplay and save repairs")
    limit = parent.window.LIMIT
    panned, keys = wasd.install(repaired, limit - 80, limit)
    pe._identity(panned, V3_SHA256, "retail fixes with WASD")
    pe._require(parent.window.CODE + len(parent.window.emit()[0]) <= END_TURN_CODE
                and END_TURN_STATE + 1 <= parent.window.trim.PAINT, "End Turn overlaps battle window")
    final, turn = end_turn.install_complete(panned, END_TURN_CODE, limit - 80, END_TURN_STATE)
    pe._identity(final, CANDIDATE_SHA256, "retail fixes candidate")
    view = pe.inspect_pe(final)
    pe._require(_unit_table(final, view) == _unit_table(original, pe.inspect_pe(original)),
                "retail fixes changed the original unit table")
    records = generic.records.byte_records(original, final, view)
    pe._require(generic.records.apply_records(original, records, expected_base_sha256=BASE_SHA256,
                                             view=view) == final, "retail fixes replay differs")
    for row in records:
        row.update(candidate_stage=STAGE, group=GROUP,
                   rationale="Complete HD with WASD map scrolling, E for End Turn, gameplay fixes and save repairs")
    meta = dict(ancestry, stage=STAGE, recipe_revision=REVISION, schema="clash95_retail_fixes_v4",
                candidate_sha256=CANDIDATE_SHA256, candidate_bytes=len(final), source_hashes=sources,
                predecessor_candidate_sha256=parent.CANDIDATE_SHA256, predecessor_probe_sha256=parent.PROBE_SHA256,
                retail_hooks=hooks, patch_records=records, validation_stage_only=True,
                runtime_verified=False, manual_input_proof=False,
                promotion_ready=False, stage_edits=[dict(e.metadata(), stage=STAGE, group=GROUP) for e in edits])
    meta["stage_edits"].extend(dict(e.metadata(), stage=STAGE, group=wasd.GROUP) for e in keys)
    meta["stage_edits"].extend(dict(e.metadata(), stage=STAGE, group=end_turn.GROUP) for e in turn)
    reads = generic._inherited_reads(view, ancestry["probe_contract"])
    probe, contract = generic.parent.render_probe(final, meta, reads)
    old = contract["acceptance_marker"]
    suffix = " revision=" + generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "unexpected retail probe marker")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    pe._identity(probe.encode("ascii"), PROBE_SHA256, "retail fixes probe")
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=PROBE_SHA256)
    pe._require(sources == source_hashes(), "retail fix sources changed during construction")
    return final, meta, probe


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "retail fixes require Complete HD at 1920x1080")
    return issue(original, *parent.build_candidate(original, resolution))
