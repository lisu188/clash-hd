"""Keep the six active Framed castle adapters out of the game's data tables.

The original barracks enumerates all forty unit records. Five must stay
empty. The final castle-menu hint pointers must also keep their original
values. These profiles still use the early HD mouse and panel adapters, so
move their code instead of removing the hooks as the newer 1080p UI can.
"""
from pathlib import Path
import struct

from . import patch_clash95_hd as scalar
from . import pe_extension as pe

SOURCE = "src/patcher/castle_tables.py"
SCALAR_SHA256 = "38021e9a4d21bc9a8bf0c2f9b66379595509446b5177d6f91bab6f677b5e8106"
REVISION = "castle_table_adapters_v1"
TABLES = ((0x512568, 40 * 88), (0x513E08, 130))
# Each row binds the call site, the old adapter, its exact size, HIGHLOW
# operands and the relative branches that must keep their native destinations.
POINTER = (4, 17, 30, 46, 59, 72)
SITES = (
    (0x435DF5, 0x5131C5, 84, POINTER, ((36, 0x419DC0), (79, 0x435DFA))),
    (0x435B90, 0x513220, 47, (4, 17, 30, 38), ((42, 0x435B96),)),
    (0x435BB3, 0x513260, 40, (5, 18, 31), ()),
    (0x435A17, 0x51328A, 80, POINTER, ((36, 0x435580),)),
    (0x4352B3, 0x5132E0, 64, (2, 45), ((38, 0x4024E0), (49, 0x4352B8))),
    (0x435DA5, 0x513E80, 64, (2, 23, 49), ((42, 0x4024E0), (53, 0x435DAA))),
)
# The old MOV operands have already become relative jumps in the parent.
DISPLACED = (0x435B92, 0x4352B4, 0x435DA6)


def _branch_delta(data, pos, address):
    pe._require(data[pos] in (0xE8, 0xE9), "unexpected castle branch")
    return address + pos + 5 + struct.unpack_from("<i", data, pos + 1)[0]


def _relocate(body, source, target, relative):
    code = bytearray(body)
    for pos, destination in relative:
        pe._require(_branch_delta(body, pos, source) == destination, "castle adapter branch differs")
        struct.pack_into("<i", code, pos + 1, destination - target - pos - 5)
    return bytes(code)


def _legacy_patches(width, height):
    pe._identity(Path(scalar.__file__).read_bytes(), SCALAR_SHA256, "castle adapter source")
    return {p.offset: p for p in scalar.generate_patches(scalar.ResolutionProfile(width, height))
            if p.group in ("castle-ui-centered-input", "right-bottom-compose-proof")}


def _plan(original, parent, view, width, height):
    """Use only the six versions emitted by the pinned resolution patcher."""
    selected = _legacy_patches(width, height)
    base = view.image_base
    entry = base + view.image_size
    payload, hooks, data, absolute = bytearray(), [], [], []

    def patch(va, length):
        offset = view.file_offset(va - base, length)
        row = selected.get(offset)
        pe._require(row is not None, "missing scalar castle adapter")
        old, new = bytes.fromhex(row.old_hex), bytes.fromhex(row.new_hex)
        pe._require(len(new) == len(old) == length and original[offset:offset + length] == old
                    and parent[offset:offset + length] == new, f"castle preimage differs at {va:#x}")
        return offset, old, new

    for hook, va, length, fields, branches in SITES:
        target = entry + len(payload)
        offset, old, body = patch(va, length)
        pe._require(old == bytes(length), "nonempty castle table reservation")
        data.append(pe.ByteEdit(offset, va - base, va, body, old, "restore original castle data"))
        for pos in fields:
            address = struct.unpack_from("<I", body, pos)[0]
            pe._require(address in (0x54512C, 0x544CFC, 0x544D00, 0x51D4C0, 0x5202E0, 0x544CD8)
                        and view.contains_memory(address - base), "unknown castle adapter operand")
            absolute.append(target - base + pos)
        payload.extend(_relocate(body, va, target, branches))
        site, _, call = patch(hook, 6 if hook == 0x435B90 else 5)
        pe._require(_branch_delta(call, 0, hook) == va, "wrong incoming castle instruction")
        new = call[:1] + struct.pack("<i", target - hook - 5) + call[5:]
        purpose = "call the castle adapter outside the unit and menu tables"
        hooks.append(pe.HookPatch(site, hook - base, hook, call, new, purpose,
                                  (pe.CodeRelocation(1, "rel32", target, purpose),)))
    return bytes(payload), hooks, data, absolute


def _install(original, parent, width, height, expected_sha256):
    """The calling builder first constructs and checks its own predecessor."""
    pe._identity(original, pe.ORIGINAL_SHA256, "original")
    pe._identity(parent, expected_sha256, "castle predecessor")
    view = pe.inspect_pe(parent)
    section = view.sections[-1]
    base = view.image_base
    # Some layouts already occupy every section slot. Start after the old
    # virtual extent and keep the original relocation directory byte-for-byte.
    within = view.image_size - section.rva
    # The 802x602 widget fixture reserves 128 KiB for its last RX section.
    # Preserve the entire reservation, including all 62,464 zero-filled bytes.
    fixture = ((width, height) == (802, 602)
               and expected_sha256 == "e1740caadaeec15817707bab8e7eee0894251d5228c658ce2f637a1435abc70b"
               and section.name.rstrip(b"\0") == b".hdwgt" and within == section.virtual_size == 0x20000
               and section.raw_size == 68608)
    pe._require(base == 0x400000 and (view.section_alignment, view.file_alignment) == (4096, 512)
                and section.characteristics == pe.RX_CODE and section.raw_offset + section.raw_size == len(parent)
                and within >= section.memory_size and (fixture or 0 <= within - section.raw_size < 4096),
                "unexpected castle adapter section layout")
    code, hooks, data, absolute = _plan(original, parent, view, width, height)
    old_table, fields = pe._old_relocations(parent, view)
    remove = {va - base for va in DISPLACED}
    edits, added, branches, removed = pe._prepare_hooks(
        parent, view, hooks, tuple(remove), fields, base + view.image_size, len(code))
    pe._require(not added and len(absolute) == 24, "unexpected castle relocation count")
    pe._require(not any(e.rva < rva + 4 and rva < e.rva + len(e.old)
                        for e in data for rva in fields), "castle data overlaps a HIGHLOW field")
    edits.extend(data)
    updated = sorted((set(fields) - remove) | set(absolute))
    pe._require(len(updated) == len(fields) + len(absolute) - len(remove), "repeat castle relocation")
    table = pe._relocation_blocks(tuple(updated))
    table_pos = pe._align(len(code), 4)
    payload = code + bytes(table_pos - len(code)) + table
    size = pe._align(within + len(payload), view.file_alignment)
    virtual = pe._align(within + len(payload), view.section_alignment)
    pe._require(base + section.rva + virtual < 0x7FFE0000, "castle adapter outside PE32 user space")
    for off, new, purpose in (
        (section.header_offset + 8, struct.pack("<I", virtual), "extend castle code virtual size"),
        (section.header_offset + 16, struct.pack("<I", size), "extend castle code raw size"),
        (view.optional_offset + 4, struct.pack("<I", view.size_of_code + size - section.raw_size), "SizeOfCode"),
        (view.optional_offset + 56, struct.pack("<I", section.rva + virtual), "SizeOfImage"),
        (view.optional_offset + 136, struct.pack("<II", view.image_size + table_pos, len(table)),
         "replace HIGHLOW directory for moved castle controls"),
    ):
        edits.append(pe.ByteEdit(off, off, base + off, parent[off:off + len(new)], new, purpose))
    tail = bytes(within - section.raw_size) + payload + bytes(size - within - len(payload))
    tail_rva = section.rva + section.raw_size
    edits.append(pe.ByteEdit(len(parent), tail_rva, base + tail_rva, b"", tail, "append castle controls and HIGHLOW table"))
    output = bytearray(parent)
    for edit in edits:
        end = edit.offset + len(edit.old)
        pe._require(output[edit.offset:end] == edit.old and (edit.old or edit.offset == len(output)),
                    "overlapping castle edits or wrong append offset")
        output[edit.offset:end] = edit.new
    image = bytes(output)
    after = pe.inspect_pe(image)
    new_table, final = pe._old_relocations(image, after)
    prior = view.file_offset(view.relocation_rva, len(old_table))
    pe._require(after.sections[:-1] == view.sections[:-1] and sorted(final) == updated
                and new_table == table and image[prior:prior + len(old_table)] == old_table,
                "castle adapter section or relocations changed")
    for va, length in TABLES:
        start = after.file_offset(va - base, length)
        pe._require(image[start:start + length] == original[start:start + length],
                    "castle table differs from the original")
    record = dict(revision=REVISION, code_va=base + view.image_size, code_size=len(code),
                  moved_branches=branches, removed_highlow=removed, new_highlow_rvas=absolute,
                  input_sha256=expected_sha256, output_sha256=pe._sha(image))
    return image, edits, record
