"""Install checked tactical changes above the twelve-section Complete HD parent."""

import struct
from . import battle_hd_core as core
from . import battle_hd_hud as hud
from . import battle_hd_complete_rebase as rebased
from . import pe_extension as pe

RX_RESERVATION = 0x20000
STATE_SIZE = 8
PARENT_SHA256 = "48e2aa4635896b87f3b66101213cc67c0e971a46dbb8136a7411d04104b64216"
FACILITY_PARENT_SHA256 = "603733877f6f92d6fbdf82b71db00f711789b783137422705c22af84e0b0cac6"
FACILITY_LIST_PARENT_SHA256 = "936269f1940a29b7e4ed911c0e07c19ef5fbb70ff1e4f610a7690450f66e3abe"
FACILITY_PRESENT_PARENT_SHA256 = "88f661ea30bee4019c6b2a1d10166ac1395e53c7841793cf3b0d3bd9c0062bf0"
SHARED_MOUSE = {0x460A61: 0x4E9810, 0x460E11: 0x4E99C0}

# Each declared VA is a direct rel32 instruction operand in the tactical donor.
# All remaining native writes are verified scalars, descriptor data or identical bytes.
TRANSFERS = (
    0x460A62,
    0x460E12,
    0x42F53E,
    0x430031,
    0x4300EF,
    0x43024A,
    0x430345,
    0x43098D,
    0x430808,
    0x42FE07,
    0x42FE4C,
    0x42FE94,
    0x42FE9F,
    0x430426,
    0x430431,
    0x43053B,
    0x4305A5,
    0x430620,
    0x430688,
    0x426E21,
    0x42C0F1,
    0x42C841,
    0x42CA82,
    0x42C871,
    0x42CB59,
    0x42FFB1,
    0x42FFE1,
    0x430B21,
    0x430BA4,
    0x430C21,
    0x42E8C5,
    0x42EB6D,
    0x430FDF,
    0x430F40,
    0x42F4DD,
    0x42F4E2,
    0x4454A8,
    0x4454E8,
    0x445543,
    0x44557A,
    0x43112F,
    0x4311C0,
    0x4311E2,
    0x43123A,
    0x4312A9,
    0x4317F8,
)
DISPLACED = {0x42C872, 0x42CA82, 0x42CB5A, 0x42E8C5, 0x42E8CB, 0x42EB70, 0x42F4E2, 0x460A62, 0x460A71}


def native_edits(original, parent, donor, view, base):
    edits = []
    seen = set()
    rows = (*core.PATCH_SPECS, *hud.HUD_PATCH_RECORDS)
    for group, offset, old_hex, _, _ in rows:
        if offset >= len(original):
            continue
        old = bytes.fromhex(old_hex)
        end = offset + len(old)
        source = original[offset:end]
        before = parent[offset:end]
        after = bytearray(donor[offset:end])
        segment = next(s for s in view.sections if s.raw_offset <= offset < s.raw_offset + s.raw_size)
        rva = segment.rva + offset - segment.raw_offset
        va = view.image_base + rva
        pe._require(
            old == source and view.file_offset(rva, len(old)) == offset, "native retail preimage differs"
        )
        if va in SHARED_MOUSE:
            target = va + 5 + struct.unpack_from("<i", before, 1)[0]
            pe._require(before[:1] == b"\xe9" and target == SHARED_MOUSE[va], "shared mouse owner differs")
        else:
            pe._require(before == original[offset:end] or before == after, "Complete HD owns a tactical site")
        for field in TRANSFERS:
            if not va <= field < va + len(old):
                continue
            at = field - va
            pe._require(
                at >= 1 and at + 4 <= len(after) and after[at - 1] in (0xE8, 0xE9),
                "tactical native transfer opcode differs",
            )
            target = field + 4 + struct.unpack_from("<i", after, at)[0]
            pe._require(
                rebased.OLD_BASE <= target < rebased.OLD_BASE + rebased.CODE_BYTES,
                "native transfer leaves the donor battle code",
            )
            struct.pack_into("<i", after, at, target + base - rebased.OLD_BASE - field - 4)
            seen.add(field)
        if before != after:
            edits.append(pe.ByteEdit(offset, rva, va, before, bytes(after), group))
    pe._require(seen == set(TRANSFERS), "missing native tactical transfer")
    return edits


def install(parent, code, fields, edits):
    pe._require(
        isinstance(parent, bytes)
        and pe._sha(parent)
        in (
            PARENT_SHA256,
            FACILITY_PARENT_SHA256,
            FACILITY_LIST_PARENT_SHA256,
            FACILITY_PRESENT_PARENT_SHA256,
        ),
        "unknown Complete HD tactical allocation parent",
    )
    view = pe.inspect_pe(parent)
    base = view.image_base + view.image_size
    slot = view.sections[-1].header_offset + 40
    pe._require(
        len(view.sections) == 12
        and slot == 0x348
        and parent[slot : slot + 80] == bytes(80)
        and view.section_alignment == 4096
        and view.file_alignment == 512,
        "unexpected PE allocation",
    )
    _, old_fields = pe._old_relocations(parent, view)
    removed = {r for r in old_fields for edit in edits if edit.rva < r + 4 and r < edit.rva + len(edit.old)}
    pe._require({view.image_base + r for r in removed} == DISPLACED, "displaced original relocations differ")
    pe._require(
        all(any(e.rva <= r and r + 4 <= e.rva + len(e.old) for e in edits) for r in removed),
        "partial displacement of native relocation",
    )
    new_fields = set()
    previous_end = 0
    for field in sorted(fields, key=lambda row: row.offset):
        pe._require(previous_end <= field.offset < len(code) - 3, "overlapping or invalid tactical operand")
        previous_end = field.offset + 4
        expected = field.target if field.kind == "abs32" else field.target - base - previous_end
        pe._require(
            field.kind in ("abs32", "rel32")
            and struct.unpack_from("<I", code, field.offset)[0] == expected & 0xFFFFFFFF,
            "emitted tactical operand differs",
        )
        if field.kind == "abs32":
            new_fields.add(view.image_size + field.offset)
    combined = (set(old_fields) - removed) | new_fields
    table = pe._relocation_blocks(sorted(combined))
    table_start = pe._align(len(code), 4)
    rx = code + bytes(table_start - len(code)) + table
    rx = rx.ljust(pe._align(len(rx), view.file_alignment), b"\0")
    pe._require(len(rx) <= RX_RESERVATION, "code and relocations exceed the tactical section")
    state_rva = view.image_size + RX_RESERVATION
    state_raw = len(parent) + len(rx)

    def header(name, size, rva, raw_size, raw_at, flags):
        return struct.pack("<8sIIIIIIHHI", name, size, rva, raw_size, raw_at, 0, 0, 0, 0, flags)

    section_headers = header(b".hdbtl", RX_RESERVATION, view.image_size, len(rx), len(parent), pe.RX_CODE)
    section_headers += header(b".hdbstat", STATE_SIZE, state_rva, view.file_alignment, state_raw, 0xC0000040)
    old_initialized = struct.unpack_from("<I", parent, view.optional_offset + 8)[0]
    headers = (
        (view.pe_offset + 6, struct.pack("<H", 14), "two additional sections"),
        (
            view.optional_offset + 4,
            struct.pack("<I", view.size_of_code + len(rx)),
            "tactical executable code size",
        ),
        (
            view.optional_offset + 8,
            struct.pack("<I", old_initialized + view.file_alignment),
            "tactical writable state size",
        ),
        (
            view.optional_offset + 56,
            struct.pack("<I", state_rva + view.section_alignment),
            "tactical image extent",
        ),
        (
            view.optional_offset + 136,
            struct.pack("<II", view.image_size + table_start, len(table)),
            "updated HIGHLOW directory",
        ),
        (slot, section_headers, "separate tactical RX and RW section headers"),
    )
    edits = list(edits)
    for offset, raw, purpose in headers:
        edits.append(
            pe.ByteEdit(
                offset, offset, view.image_base + offset, parent[offset : offset + len(raw)], raw, purpose
            )
        )
    edits.sort(key=lambda e: e.offset)
    target = bytearray(parent)
    end = 0
    for e in edits:
        pe._require(
            e.offset >= end
            and parent[e.offset : e.offset + len(e.old)] == e.old
            and len(e.old) == len(e.new),
            "invalid frozen-parent tactical edit",
        )
        end = e.offset + len(e.old)
        target[e.offset : end] = e.new
    target.extend(rx)
    target.extend(bytes(view.file_alignment))
    result = bytes(target)
    final = pe.inspect_pe(result)
    pe._require(
        final.sections[:-2] == view.sections and set(pe._old_relocations(result, final)[1]) == combined,
        "Complete HD section or relocation inventory changed unexpectedly",
    )
    # Each complete modal, map, army and slot section remains byte-identical.
    for s in view.sections[7:]:
        begin, end = s.raw_offset, s.raw_offset + s.raw_size
        pe._require(result[begin:end] == parent[begin:end], "historical Complete HD section changed")
    return (
        result,
        edits,
        dict(
            code_va=base,
            code_bytes=len(code),
            state_va=view.image_base + state_rva,
            state_bytes=STATE_SIZE,
            removed_highlow=sorted(removed),
            added_highlow=sorted(new_fields),
            retained_parent_sections=[s.name.rstrip(b"\0").decode() for s in view.sections[7:]],
        ),
    )
