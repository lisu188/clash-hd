"""Write the long startup check texts of the 1080p recipe in whole ranges.

Every step of the recipe renders a check text of about 30 MB. The reviewed
function in ``hd_multires_candidate`` formats it four bytes at a time, which
takes most of a first build. The version here formats a whole range at once.
Its result counts only if it is identical to a known result of the reviewed
function. For anything else the reviewed function runs.
"""

from __future__ import annotations

import bisect
from contextlib import contextmanager
import hashlib
import json
import struct

import probe_digests

_MASK = "0x00000000`ffffffff"
_PER_LINE, _LINE = 24, 3200


def digest(result: tuple[str, dict]) -> str:
    text, record = result
    state = hashlib.sha256(text.encode("ascii"))
    state.update(json.dumps(record, sort_keys=True).encode("ascii"))
    return state.hexdigest()


def render(reviewed, image: bytes, metadata: dict, inherited: str) -> tuple[str, dict]:
    """The same steps as ``render_probe`` in the module ``reviewed``."""
    pe = reviewed.pe
    view = pe.inspect_pe(image)
    _, fields = pe._old_relocations(image, view)

    def read(rva, size):
        # A range outside the file is unusual here and raises ValueError.
        at = rva if 0 <= rva and rva + size <= view.headers_size else view.file_offset(rva, size)
        return image[at:at + size]

    ranges = [(0, view.headers_size)]
    ranges += [(s.rva, s.rva + s.raw_size) for s in view.sections
               if s.characteristics & 0x20000000 and s.raw_size]
    sections, sizes = tuple(ranges), {}
    for match in reviewed._READ.finditer(inherited):
        size = {"by": 1, "wo": 2, "dwo": 4}[match.group(1)]
        rva = int(match.group(2), 16) - view.image_base
        read(rva, size)
        if not (any(a <= rva and rva + size <= b for a, b in sections)
                or any(rva + size <= a + n for a in range(rva - 3, rva + 1) for n in sizes.get(a, ()))):
            ranges.append((rva, rva + size))
            sizes.setdefault(rva, []).append(size)
    base_field = view.optional_offset + 28
    ordered = sorted(set(fields) | {base_field})
    expanded = []
    for start, end in ranges:
        index = bisect.bisect_right(ordered, start - 4)
        while index < len(ordered) and ordered[index] < end:
            start, end = min(start, ordered[index]), max(end, ordered[index] + 4)
            index += 1
        expanded.append((start, end))
    merged = []
    for start, end in sorted(set(expanded)):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    if any(base_field < field + 4 and field < base_field + 4 for field in fields):
        raise ValueError("ImageBase overlaps HIGHLOW")

    conditions = []
    for start, end in merged:
        at, block = start, read(start, end - start)
        for stop in ordered[bisect.bisect_left(ordered, start):bisect.bisect_left(ordered, end)] + [end]:
            if at < stop:
                data = block[at - start:stop - start]
                whole = len(data) // 4
                conditions += [f"((dwo(@$t19+0x{rva:x}) & {_MASK}) == 0x00000000`{value:08x})" for rva, value in
                               zip(range(at, at + 4 * whole, 4), struct.unpack_from(f"<{whole}I", data))]
                at += 4 * whole
                for size, reader in ((2, "wo"), (1, "by")):
                    if stop - at >= size:
                        value = int.from_bytes(data[at - stop:][:size], "little")
                        conditions.append(f"({reader}(@$t19+0x{at:x}) == 0x{value:x})")
                        at += size
            if stop != end:
                value = int.from_bytes(block[at - start:at - start + 4], "little")
                expected = (f"0x00000000`{value:08x}" if at == base_field else
                            f"((0x00000000`{value:08x}+@$t19-0x{view.image_base:x}) & {_MASK})")
                conditions.append(f"((dwo(@$t19+0x{at:x}) & {_MASK}) == {expected})")
                at += 4
    if (max(map(len, conditions)) + 4) * _PER_LINE > _LINE:
        raise ValueError("a line would need the reviewed length rule")

    lines = [".expr /s masm", "r @$t18=0", "r @$t19=0",
             ".if (@$ptrsize == 0n4) { r @$t19=dwo(@$peb+0n8) }",
             f".if ((@$t19 < 0x10000) | ((@$t19 & 0xffff) != 0) | (@$t19 > 0x{0x7ffe0000-view.image_size:08x})) {{ r @$t19=0 }}",
             ".echo HDMULTI_SCOPE initial_image_bytes_only runtime_verified=false"]
    chunks = 0
    for first in range(0, len(conditions), _PER_LINE):
        lines.append(f".if ((@$t19 != 0) & (@$t18 == 0n{chunks})) {{ .if ("
                     + " & ".join(conditions[first:first + _PER_LINE])
                     + f") {{ r @$t18=0n{chunks+1} }} .else {{ .echo HDMULTI_CHUNK_{chunks}_BAD }} }}")
        chunks += 1
    marker = (f"HDMULTI_LOADED_BYTES_OK profile={metadata['profile']} resolution={metadata['resolution']} "
              f"stage={metadata['stage']} candidate_sha256={reviewed.sha256(image)} revision={reviewed.REVISION}")
    lines += [f".if ((@$t19 != 0) & (@$t18 == 0n{chunks})) {{ .echo {marker} }} .else {{ .echo HDMULTI_INCOMPLETE }}",
              ".echo HDMULTI_STOP initial byte verification supplies no route input or endurance acceptance"]
    return "\r\n".join(lines) + "\r\n", dict(
        acceptance_marker=marker, required_chunks=chunks, comparison_count=len(conditions),
        relocation_aware=True, initial_breakpoint_required=True,
        checked_ranges=[dict(rva=a, bytes=b-a) for a, b in merged], startup_zero_ranges=[],
        checked_bytes=sum(b-a for a, b in merged), runtime_observation_protocol=False)


@contextmanager
def quick():
    """Use the fast version for the steps of the recipe that it is known to reproduce."""
    from src.patcher import hd_multires_candidate as reviewed
    original = reviewed.render_probe

    def render_probe(image, metadata, inherited):
        try:
            result = render(reviewed, image, metadata, inherited)
        except (ValueError, KeyError, struct.error):
            result = None
        if result is not None and digest(result) in probe_digests.KNOWN:
            return result
        return original(image, metadata, inherited)

    reviewed.render_probe = render_probe
    try:
        yield
    finally:
        reviewed.render_probe = original
