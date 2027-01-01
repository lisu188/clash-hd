"""Checked World200 edits for one pinned 1920x1080 Complete HD parent.

The native, X-major planes live in the tail of the game's own allocation.
Nothing in the fixed record prefix moves. Code and generated scenario data
get separate RX and RW sections. Only the local builder sees parent bytes
or the completed image and its full change records.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct
from typing import Callable, Iterable

from src.patcher.pe_extension import _old_relocations, _relocation_blocks, inspect_pe
from src.world200.generator import GeneratedWorld, generate_world, validate_world

PARENT_SHA256 = "81804ba80e41eff45c5cb6ff0f6607306b1bddbf0494d85c3a45c27d2c2ce2ef"
STAGE = "complete-hd-map-keys-1920x1080-world200-validation"
GAME_DATA = 0x5202E4
FIXED_BYTES = 586398
TERRAIN = 0x90000
OCCUPANCY = 0x120000
TRAPS = 0x134000
FOG = 0x13E000
ROUTES = 0x150000
ROUTE_BYTES = 0x2000
GAME_BYTES = 0x550000
CODE_BYTES = 0x40000
DATA_LIMIT = 0x400000
Body = Callable[[int], bytes]


def _check(valid: bool, message: str) -> None:
    if not valid:
        raise ValueError(message)


def _align(n: int, alignment: int) -> int:
    _check(type(alignment) is int and 0 < alignment <= 4096 and
           not alignment & (alignment - 1), "invalid World200 alignment")
    return (n + alignment - 1) & -alignment


def _jump(va: int, destination: int) -> bytes:
    return b"\xe9" + struct.pack("<i", destination - (va + 5))


def _fields(offsets: Iterable[int], size: int) -> tuple[int, ...]:
    result = tuple(offsets)
    _check(all(type(offset) is int and 0 <= offset <= size - 4 for offset in result),
           "World200 HIGHLOW field outside replacement")
    ordered = sorted(result)
    _check(all(a + 4 <= b for a, b in zip(ordered, ordered[1:])),
           "overlapping World200 HIGHLOW fields")
    return tuple(ordered)


@dataclass(frozen=True)
class Edit:
    va: int
    offset: int
    before: bytes
    after: bytes
    reason: str
    fixups: tuple[int, ...]


class PatchPlan:
    """Compose only explicitly reviewed, non-overlapping World200 sites."""

    def __init__(self, parent: bytes, *, world: GeneratedWorld | None = None,
                 resume_slot: int | None = None):
        _check(type(parent) is bytes and hashlib.sha256(parent).hexdigest() == PARENT_SHA256,
               "unsupported World200 parent SHA-256")
        _check(resume_slot is None or type(resume_slot) is int and 0 <= resume_slot <= 10,
               "invalid World200 resume slot")
        self.world = generate_world(13) if world is None else world
        validate_world(self.world)
        self.resume_slot = resume_slot
        self.parent = parent
        self.pe = pe = inspect_pe(parent)
        self._table = pe.sections[-1].header_offset + 40
        _check(self._table + 80 <= pe.headers_size and
               parent[self._table:self._table + 80] == bytes(80),
               "World200 section header slots are occupied")
        self.code_va = pe.image_base + pe.image_size
        self.data_va = self.code_va + CODE_BYTES
        self._old = frozenset(pe.image_base + x for x in _old_relocations(parent, pe)[1])
        self._code = bytearray()
        self._data = bytearray()
        self._zero_end = 0
        self._code_fields: list[int] = []
        self._changed: set[int] = set()
        self.edits: list[Edit] = []
        self.symbols: dict[str, int] = {}

    def read(self, va: int, size: int) -> bytes:
        offset = self.pe.file_offset(va - self.pe.image_base, size)
        return self.parent[offset:offset + size]

    def _preimage(self, va: int, before: bytes, reason: str) -> int:
        _check(type(va) is int and type(before) is bytes and before and
               isinstance(reason, str) and reason.strip(), "invalid World200 patch")
        _check(self.read(va, len(before)) == before, f"wrong World200 old bytes at {va:08X}")
        _check(self._changed.isdisjoint(range(va, va + len(before))),
               f"overlapping World200 edit at {va:08X}")
        end = va + len(before)
        _check(all(a not in self._old for a in range(va - 3, va)) and
               all(a not in self._old for a in range(end - 3, end)),
               f"split HIGHLOW field at {va:08X}")
        _check(any(s.characteristics & 0x20000000 and
                   self.pe.image_base + s.rva <= va and
                   end <= self.pe.image_base + s.rva + s.raw_size for s in self.pe.sections),
               f"World200 edit outside executable sections at {va:08X}")
        return self.pe.file_offset(va - self.pe.image_base, len(before))

    def edit(self, va: int, before: bytes, after: bytes, reason: str, *,
             fixups: Iterable[int] | None = None) -> None:
        offset = self._preimage(va, before, reason)
        _check(type(after) is bytes and len(after) == len(before) and after != before,
               f"invalid World200 replacement at {va:08X}")
        if fixups is None:
            fixups = tuple(n for n in range(len(before)) if va + n in self._old)
            _check(all(before[n:n + 4] == after[n:n + 4] for n in fixups),
                   f"changed pointer needs explicit World200 fixups at {va:08X}")
        fields = _fields(fixups, len(after))
        self.edits.append(Edit(va, offset, before, after, reason, fields))
        self._changed.update(range(va, va + len(before)))

    def data(self, name: str, payload: bytes, *, reserve: int = 0,
             alignment: int = 16) -> int:
        _check(type(name) is str and name and name not in self.symbols and
               type(payload) is bytes and type(reserve) is int and reserve >= 0 and
               (payload or reserve), "invalid World200 data symbol")
        start = _align(len(self._data), alignment)
        _check(start + len(payload) + reserve <= DATA_LIMIT, "World200 data overflow")
        self._data.extend(bytes(start - len(self._data)))
        self._data.extend(payload)
        self._data.extend(bytes(reserve))
        self.symbols[name] = self.data_va + start
        return self.symbols[name]

    def scratch(self, name: str, size: int) -> int:
        """Bounded, zero-filled RW memory after all possible serialized data.

        Keep the initial 4 MiB available to data() in any installer order.
        No scratch byte or intervening gap is appended to the file. Plans
        that do not request scratch retain their exact prior PE layout.
        """
        _check(type(name) is str and name and name not in self.symbols and
               type(size) is int and size > 0, "invalid World200 scratch symbol")
        start = _align(self._zero_end or DATA_LIMIT, 16)
        _check(start + size <= DATA_LIMIT + 8 * 1024 * 1024, "World200 scratch overflow")
        self._zero_end = start + size
        self.symbols[name] = self.data_va + start
        return self.symbols[name]

    def code(self, name: str, body: Body, *, fixups: Iterable[int] = (),
             alignment: int = 16) -> int:
        _check(type(name) is str and name and name not in self.symbols,
               "invalid World200 code symbol")
        start = _align(len(self._code), alignment)
        va = self.code_va + start
        blob = body(va)
        _check(type(blob) is bytes and blob and start + len(blob) <= CODE_BYTES,
               "invalid or oversized World200 code")
        fields = _fields(fixups, len(blob))
        self._code.extend(b"\xcc" * (start - len(self._code)))
        self._code.extend(blob)
        self._code_fields.extend(va + n for n in fields)
        self.symbols[name] = va
        return va

    def hook(self, va: int, before: bytes, body: Body, reason: str, *,
             fixups: Iterable[int] = (), resume: bool = True) -> int:
        self._preimage(va, before, reason)
        _check(len(before) >= 5 and type(resume) is bool,
               f"invalid World200 hook span at {va:08X}")

        def assemble(address: int) -> bytes:
            blob = body(address)
            _check(type(blob) is bytes and blob, "empty World200 hook")
            if resume:
                return blob + _jump(address + len(blob), va + len(before))
            return blob

        address = self.code(f"hook_{va:08x}", assemble, fixups=fixups)
        self.edit(va, before, _jump(va, address) + b"\x90" * (len(before) - 5),
                  reason, fixups=())
        return address

    def build(self) -> bytes:
        """Relocate replaced fields and verify the resulting mapped image."""
        _check(bool(self.edits), "empty World200 plan")
        pe = self.pe
        patched = bytearray(self.parent)
        locations = self._old.difference(self._changed)
        fields = [a - pe.image_base for a in locations]
        for edit in self.edits:
            patched[edit.offset:edit.offset + len(edit.before)] = edit.after
            fields.extend(edit.va + n - pe.image_base for n in edit.fixups)
        fields.extend(a - pe.image_base for a in self._code_fields)
        relocations = _relocation_blocks(fields)
        reloc_offset = _align(len(self._code), 4)
        code = bytes(self._code).ljust(reloc_offset, b"\xcc") + relocations
        code_size = _align(len(code), pe.file_alignment)
        data = bytes(self._data) or b"\0"
        data_size = _align(len(data), pe.file_alignment)
        mapped = self._zero_end or len(data)
        _check(code_size <= CODE_BYTES, "World200 code and relocations overflow")
        layout = (
            (b".w2code", CODE_BYTES, pe.image_size, code_size, code, 0x60000020),
            (b".w2data", mapped, pe.image_size + CODE_BYTES, data_size, data, 0xC0000040),
        )
        for n, (name, virtual, rva, size, content, flags) in enumerate(layout):
            struct.pack_into("<8sIIIIIIHHI", patched, self._table + 40 * n, name, virtual,
                             rva, size, len(patched), 0, 0, 0, 0, flags)
            patched.extend(content.ljust(size, b"\0"))
        opt = pe.optional_offset
        initialized, = struct.unpack_from("<I", self.parent, opt + 8)
        struct.pack_into("<H", patched, pe.pe_offset + 6, len(pe.sections) + 2)
        struct.pack_into("<II", patched, opt + 4, pe.size_of_code + code_size,
                         initialized + data_size)
        struct.pack_into("<I", patched, opt + 56,
                         pe.image_size + CODE_BYTES + _align(max(mapped, data_size), pe.section_alignment))
        struct.pack_into("<II", patched, opt + 136, pe.image_size + reloc_offset, len(relocations))
        result = bytes(patched)
        view = inspect_pe(result)
        _check(sorted(_old_relocations(result, view)[1]) == sorted(fields),
               "World200 HIGHLOW table did not round-trip")
        for va in self._code_fields + [edit.va + n for edit in self.edits for n in edit.fixups]:
            pointer, = struct.unpack_from("<I", result, view.file_offset(va - pe.image_base, 4))
            _check(view.contains_memory(pointer - pe.image_base),
                   f"World200 HIGHLOW at {va:08X} points outside the game")
        return result

    def records(self, result: bytes) -> list[dict]:
        """Every source edit, header edit and appended section for a local manifest."""
        _check(result == self.build(), "World200 candidate differs from the patch plan")
        records = []

        def record(offset: int, rva: int, size: int, group: str, reason: str) -> None:
            records.append(dict(stage=STAGE, group=group, reason=reason,
                                file_offset=offset, rva=rva, va=self.pe.image_base + rva,
                                old_hex=self.parent[offset:offset + size].hex(),
                                new_hex=result[offset:offset + size].hex()))

        for edit in self.edits:
            record(edit.offset, edit.va - self.pe.image_base, len(edit.after),
                   "world200-native", edit.reason)
        for offset, size in ((self.pe.pe_offset + 6, 2), (self.pe.optional_offset + 4, 8),
                             (self.pe.optional_offset + 56, 4), (self.pe.optional_offset + 136, 8),
                             (self._table, 80)):
            record(offset, offset, size, "world200-pe", "Map the two World200 sections and HIGHLOW table")
        for section in inspect_pe(result).sections[-2:]:
            record(section.raw_offset, section.rva, section.raw_size, "world200-sections",
                   "World200 code and relocations" if section.name.startswith(b".w2code")
                   else "World200 generated inputs and private state")
        return records
