"""Publication rules shared by the working tree, index and history checks."""
from __future__ import annotations

import re


SUFFIXES = tuple("." + ext for ext in """
exe dll obj lib exp sys ocx msi msp cab zip rar 7z tar gz bz2 xz iso img cue bin vhd vhdx
sav sg chdsav res dat fac raw indexed8 dmp mdmp dump pml pdb idb i64 id0 id1 id2
til nam gpr rep ghidra gzf png pcx bmp gif jpg jpeg tga tif tiff webp ico psd pdf
mp4 m4v webm avi mov mkv smk bik ogg flac mp3 wav mid midi aiff
""".split())
BLOCKED_DIRS = {"captures", "retail", "reference", "runtime", "ghidra-out"}
BINARY = (b"MZ", b"\x7fELF", b"RIFF", b"GIF87a", b"GIF89a", b"PK\x03\x04", b"%PDF-")
POINTERS = ("version https://git-lfs.github.com/spec/", "version https://hawser.github.com/spec/")
# Also screen for the common inline encodings of Windows executables and PNGs.
ENCODED = re.compile(r"(?:TVq[A-Za-z0-9+/]|TVp[A-Za-z0-9+/]|iVBORw0KGgo)[A-Za-z0-9+/]{76,}"
                     r"|(?:4[dD]5[aA]|89504[eE]470[dD]0[aA]1[aA]0[aA])[0-9a-fA-F]{76,}")


def inspect_entry(mode: bytes, name: str, problems: set[str]) -> None:
    if (mode not in (b"40000", b"100644", b"100755") or name in (".", "..", ".git")
            or not name or name != name.rstrip(" .") or any(c in name for c in "/\\:")):
        problems.add(f"non-regular or unsafe entry {name!r}")
    elif mode == b"40000":
        if name in BLOCKED_DIRS or name.endswith("ghidra-out") or "selected_decompilation" in name:
            problems.add(f"restricted directory {name!r}")
    elif (name.endswith(SUFFIXES) or name in ("clash95.c", "clash95.asm", "clash95.idc")
          or "selected_decompilation" in name):
        problems.add(f"restricted file {name!r}")


def blocked_path(path: str) -> str | None:
    parts = path.replace("\\", "/").casefold().split("/")
    if any(a == "cloud" and b == "fixtures" for a, b in zip(parts, parts[1:])):
        return "restricted directory 'cloud/fixtures'"
    problems: set[str] = set()
    for part in parts[:-1]:
        inspect_entry(b"40000", part, problems)
    inspect_entry(b"100644", parts[-1], problems)
    return min(problems, default=None)
