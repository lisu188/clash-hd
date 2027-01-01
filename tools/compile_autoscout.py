"""Rebuild Autoscout's original x86 code with the MSVC x86 compiler.

Run with --compiler <absolute path to cl.exe> and either --check or --write.
This developer tool never links or executes the object. The launcher only
needs the generated Python module. Pass state and callbacks to the C entry
points as arguments so the code can move without any absolute addresses.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile


PATCHER = Path(__file__).resolve().parents[1] / "src" / "patcher"
FLAGS = ("/nologo", "/TC", "/c", "/O1", "/GS-", "/Zl", "/Gy-", "/Gd",
         "/W4", "/WX", "/arch:IA32", "/X", "/utf-8")
HEADER = struct.Struct("<HHIIIHH")
SECTION = struct.Struct("<8sIIIIIIHHI")
SYMBOL = struct.Struct("<8sIhHBB")
RELOCATION = struct.Struct("<IIH")
MAX_OBJECT_BYTES = 4 << 20


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _name(raw: bytes, strings: bytes) -> str:
    if raw.startswith(bytes(4)):
        offset, = struct.unpack_from("<I", raw, 4)
        _require(4 <= offset < len(strings), "invalid COFF name offset")
        end = strings.find(b"\0", offset)
        _require(end > offset, "empty or unterminated COFF name")
        raw = strings[offset:end]
    else:
        raw = raw.rstrip(b"\0")
    _require(raw and b"\0" not in raw and raw.isascii(), "invalid COFF symbol name")
    return raw.decode("ascii")


def parse_coff(data: bytes) -> tuple[bytes, dict[str, int]]:
    """Accept one x86 text section with only internal, relative function calls."""
    _require(HEADER.size <= len(data) <= MAX_OBJECT_BYTES, "invalid COFF size")
    arch, count, _, symbols, total, optional, flags = HEADER.unpack_from(data)
    _require(arch == 0x14C and 1 <= count <= 96 and not optional and not flags,
             "expected an x86 COFF object")
    first = HEADER.size + count * SECTION.size
    table = symbols + total * SYMBOL.size
    _require(first <= symbols and total > 0 and table + 4 <= len(data),
             "invalid COFF section or symbol table")
    length, = struct.unpack_from("<I", data, table)
    _require(length >= 4 and table + length == len(data), "invalid COFF string table")
    strings = data[table:]

    spans = []
    sections = {}
    text = None
    for i in range(1, count + 1):
        row = SECTION.unpack_from(data, HEADER.size + (i - 1) * SECTION.size)
        raw, phys, va, size, offset, rel, lines, nrel, nlines, attrs = row
        name = raw.rstrip(b"\0")
        _require(not (phys or va or lines or nlines or attrs & 0x01000000),
                 "unsupported COFF section layout")
        for start, n in ((offset, size), (rel, nrel * RELOCATION.size)):
            _require((not start and not n) or (n > 0 and first <= start <= symbols - n),
                     "invalid COFF section extent")
            if n:
                spans.append((start, start + n))
        if name in (b".text", b".text$mn"):
            _require(text is None and size and attrs & ~0x00F00000 == 0x60000020,
                     "expected a single read-only executable code section")
            text = i
        else:
            # Only compiler bookkeeping may be omitted from the emitted image.
            _require((name in (b".drectve", b".chks64") and attrs & 0x800 or
                      name in (b".debug$S", b".debug$F", b".debug$T") and attrs & 0x02000000)
                     and not attrs & 0xA0000020, f"unexpected COFF section {name!r}")
        sections[i] = (offset, size, rel, nrel)
    spans.sort()
    _require(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])), "overlapping COFF sections")
    _require(text is not None, "missing x86 code")
    offset, size, rel, nrel = sections[text]
    code = bytearray(data[offset:offset + size])

    functions, entries = {}, {}
    index = 0
    while index < total:
        raw, value, section, kind, storage, aux = SYMBOL.unpack_from(data, symbols + index * SYMBOL.size)
        name = _name(raw, strings)
        _require(index + aux < total, "truncated COFF auxiliary symbols")
        _require(section == -1 or section in sections, f"undefined or invalid symbol {name}")
        _require(storage in (2, 3), f"unsupported COFF symbol {name}")
        if section == text and kind == 0x20:
            _require(value < size, f"function {name} lies outside the code")
            functions[index] = value
        if storage == 2:
            _require(index in functions and re.fullmatch(r"_[A-Za-z_][A-Za-z0-9_]*", name)
                     and name[1:] not in entries, f"invalid or duplicate public function {name}")
            entries[name[1:]] = value
        index += 1 + aux
    _require(entries, "expected public cdecl functions")

    # COFF REL32 operands contain the addend. Their reference point is
    # the byte after the four-byte operand. Ignore debug-only relocations.
    fields = sorted(RELOCATION.unpack_from(data, rel + i * RELOCATION.size) for i in range(nrel))
    end = 0
    for at, target, kind in fields:
        _require(kind == 0x14 and target in functions, "expected an internal x86 REL32 relocation")
        _require(end <= at <= size - 4, "overlapping or truncated x86 relocation")
        end = at + 4
        addend, = struct.unpack_from("<i", code, at)
        destination = functions[target] + addend
        _require(0 <= destination < size, "relative target outside the code")
        struct.pack_into("<i", code, at, destination - end)
    return bytes(code), dict(sorted(entries.items()))


def compile_source(compiler: Path, source: bytes) -> bytes:
    """Build from an isolated LF snapshot, independent of the caller's CL flags."""
    _require(compiler.is_absolute() and compiler.name.lower() == "cl.exe" and compiler.is_file(),
             "--compiler must be an absolute path to the MSVC x86 cl.exe")
    _require(not re.search(rb"(?m)^\s*#\s*(include|import|using)\b", source),
             "Autoscout must be a self-contained C file")
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("CL", "_CL_", "INCLUDE")}
    with tempfile.TemporaryDirectory(prefix="autoscout-") as directory:
        path = Path(directory)
        (path / "autoscout.c").write_bytes(source)
        subprocess.run([str(compiler), *FLAGS, "/Foautoscout.obj", "autoscout.c"],
                       cwd=path, env=env, check=True, timeout=60)
        with (path / "autoscout.obj").open("rb") as stream:
            return stream.read(MAX_OBJECT_BYTES + 1)


def generate(compiler: Path, source: bytes) -> bytes:
    source = source.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    code, entries = parse_coff(compile_source(compiler, source))
    lines = ['"""Generated from autoscout.c by tools/compile_autoscout.py."""', "",
             f'SOURCE_SHA256 = "{hashlib.sha256(source).hexdigest()}"', "ENTRIES = {"]
    lines.extend(f'    "{name}": {value},' for name, value in entries.items())
    lines.extend(["}", "TEXT = bytes.fromhex("])
    lines.extend(f'    "{code[i:i + 48].hex()}"' for i in range(0, len(code), 48))
    return "\n".join([*lines, ")", ""]).encode("ascii")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=PATCHER / "autoscout.c")
    parser.add_argument("--output", type=Path, default=PATCHER / "autoscout_native.py")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="compare without writing")
    mode.add_argument("--write", action="store_true", help="replace the generated module")
    args = parser.parse_args(argv)
    try:
        _require(args.source.suffix == ".c" and args.output.suffix == ".py",
                 "expected a .c source and a .py output")
        generated = generate(args.compiler, args.source.read_bytes())
        if args.write:
            args.output.write_bytes(generated)
        elif args.output.read_bytes() != generated:
            parser.error(f"{args.output} differs from regenerated x86 code")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    print(("Wrote" if args.write else "Verified"), args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
