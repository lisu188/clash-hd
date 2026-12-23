#!/usr/bin/env python3
"""Check all local Git objects before publication. No network or game required."""
from __future__ import annotations

import argparse
import codecs
from collections import Counter
import io
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import BinaryIO


if __package__:
    from . import update_readme_screenshots as gallery
elif str(Path(__file__).resolve().parent) in sys.path:
    import update_readme_screenshots as gallery
else:
    from tools import update_readme_screenshots as gallery

ROOT = Path(__file__).resolve().parents[1]
SUFFIXES = tuple("." + ext for ext in """
exe dll sys ocx msi msp cab zip rar 7z tar gz bz2 xz iso img cue bin vhd vhdx
sav sg chdsav res dat fac raw indexed8 dmp mdmp dump pml pdb idb i64 id0 id1 id2
til nam gpr rep ghidra png pcx bmp gif jpg jpeg tga tif tiff webp ico psd pdf
mp4 m4v webm avi mov mkv smk bik ogg flac mp3 wav mid midi aiff
""".split())
BLOCKED_DIRS = {"captures", "retail", "reference", "runtime", "ghidra-out"}
BINARY = (b"MZ", b"\x7fELF", b"RIFF", b"GIF87a", b"GIF89a", b"PK\x03\x04", b"%PDF-")
POINTERS = ("version https://git-lfs.github.com/spec/", "version https://hawser.github.com/spec/")
# Also screen for the common inline encodings of Windows executables and PNGs.
ENCODED = re.compile(r"(?:TVq[A-Za-z0-9+/]|TVp[A-Za-z0-9+/]|iVBORw0KGgo)[A-Za-z0-9+/]{76,}"
                     r"|(?:4[dD]5[aA]|89504[eE]470[dD]0[aA]1[aA]0[aA])[0-9a-fA-F]{76,}")
BLOCKED_TEXT = ("/releases/download/" + "hd-1080p-preview-images/",
                "github.com/" + "user-attachments/assets/",
                "repository: lisu188/" + "clash-assets", "git lfs pull --include='runtime/" + "gog-32003")
EXTERNAL = "external game dependency or capture link"
CHUNK = 65536


def inspect_blob(reader: BinaryIO, size: int) -> str | None:
    decode = codecs.getincrementaldecoder("utf-8-sig")()
    first, tail, problem = True, "", None
    while size:
        block = reader.read(min(size, CHUNK))
        if not block:
            raise OSError("Truncated Git blob")
        size -= len(block)
        if problem:
            continue  # Consume the entire object before reading the next header.
        if (first and block.startswith(BINARY)) or b"\0" in block:
            problem = "binary content"
            continue
        try:
            text = tail + decode.decode(block, final=(size == 0))
        except UnicodeDecodeError:
            problem = "invalid UTF-8"
            continue
        folded = text.casefold()
        if first and folded.startswith(POINTERS):
            problem = "Git LFS pointer"
        elif any(marker in folded for marker in BLOCKED_TEXT):
            problem = EXTERNAL
        elif ENCODED.search(text):
            problem = "possible encoded PE or PNG"
        first, tail = False, text[-128:]
    return problem


def inspect_entry(mode: bytes, name: str, problems: set[str]) -> None:
    if (mode not in (b"40000", b"100644", b"100755") or name in (".", "..", ".git")
            or not name or name != name.rstrip(" .") or any(c in name for c in "/\\:")):
        problems.add(f"non-regular or unsafe entry {name!r}")
    elif mode == b"40000":
        if name in BLOCKED_DIRS:
            problems.add(f"restricted directory {name!r}")
    elif (name.endswith(SUFFIXES) or name in ("clash95.c", "clash95.asm", "clash95.idc")
          or "selected_decompilation" in name):
        problems.add(f"restricted file {name!r}")


class PreviewPaths:
    """Track every name, including aliases of an entire root tree."""

    def __init__(self) -> None:
        self.parents: dict[bytes, set[bytes]] = {}
        self.other: set[bytes] = set()
        self.nested: set[bytes] = set()

    def record(self, mode: bytes, raw: bytes, oid: bytes, parent: bytes = b"") -> None:
        if mode == b"40000":
            self.nested.add(oid)
        elif mode == b"100644" and raw == b"README.md":
            self.parents.setdefault(oid, set()).add(parent)
        else:
            self.other.add(oid)

    def root_readme_only(self, oid: bytes, roots: set[bytes]) -> bool:
        # The index has full paths and uses the empty parent marker.
        parents = self.parents.get(oid, set())
        return (bool(parents) and oid not in self.other and parents.isdisjoint(self.nested)
                and any(not parent or parent in roots for parent in parents))


def inspect_index(entries: bytes, needed: set[bytes], problems: set[str],
                  paths: PreviewPaths | None = None) -> None:
    for entry in entries.split(b"\0"):
        if not entry:
            continue
        meta, raw = entry.split(b"\t", 1)
        mode, oid, stage = meta.split()
        if stage != b"0":
            raise ValueError("Unmerged index entries need review")
        needed.add(oid)
        if paths is not None:
            paths.record(mode, raw, oid)
        parts = raw.decode("utf-8").casefold().split("/")
        for i, folder in enumerate(parts[:-1]):
            inspect_entry(b"40000", folder, problems)
            if folder == "cloud" and parts[i + 1] == "fixtures" and i + 2 < len(parts):
                problems.add("restricted directory 'cloud/fixtures'")
        inspect_entry(mode, parts[-1], problems)


def inspect_tree(data: bytes, hash_size: int, cloud_trees: set[bytes],
                 fixture_parents: set[bytes], oid: bytes, problems: set[str], paths: PreviewPaths) -> None:
    # Each entry appears even when another name or an earlier commit uses
    # the same blob. The single name chosen by rev-list --objects can miss it.
    start = 0
    while start < len(data):
        end = data.index(b"\0", start)
        mode, raw = data[start:end].split(b" ", 1)
        child = data[end + 1:end + 1 + hash_size]
        if len(child) != hash_size:
            raise ValueError("Malformed Git tree")
        start = end + 1 + hash_size
        name = raw.decode("utf-8").casefold()
        inspect_entry(mode, name, problems)
        paths.record(mode, raw, child.hex().encode("ascii"), oid)
        if mode == b"40000":
            if name == "cloud":
                cloud_trees.add(child.hex().encode("ascii"))
            if name == "fixtures":
                fixture_parents.add(oid)


def check(root: Path, *, allow_shallow: bool = False) -> tuple[Counter, set[str]]:
    git = ["git", "--no-replace-objects", "-C", str(root)]
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")

    def read(*args: str) -> bytes:
        return subprocess.check_output([*git, *args], env=env)

    if not allow_shallow and read("rev-parse", "--is-shallow-repository").strip() != b"false":
        raise ValueError("A full local repository is required")
    if read("for-each-ref", "--format=%(refname)", "refs/replace"):
        raise ValueError("Remove replacement refs from the publication copy before review")
    hash_size = {b"sha1": 20, b"sha256": 32}[read("rev-parse", "--show-object-format").strip()]
    read("fsck", "--full", "--strict", "--no-reflogs", "--no-dangling")
    needed = set(read("rev-list", "--objects", "--no-object-names", "--all", "HEAD").splitlines())
    problems: set[str] = set()
    paths = PreviewPaths()
    review: set[bytes] = set()
    if read("rev-parse", "--is-bare-repository").strip() == b"false":
        inspect_index(read("ls-files", "--stage", "--full-name", "-z"), needed, problems, paths)
    counts: Counter = Counter()
    cloud_trees: set[bytes] = set()
    fixture_parents: set[bytes] = set()
    with subprocess.Popen([*git, "cat-file", "--batch-all-objects", "--unordered", "--batch"],
                          stdout=subprocess.PIPE, env=env) as proc:
        if proc.stdout is None:
            raise OSError("Missing Git object stream")
        for header in proc.stdout:
            oid, kind, raw_size = header.split()
            if len(oid) != hash_size * 2 or not raw_size.isdigit():
                raise ValueError("Unexpected Git object header")
            needed.discard(oid)
            counts[kind.decode("ascii")] += 1
            if kind in (b"blob", b"commit", b"tag"):
                problem = inspect_blob(proc.stdout, int(raw_size))
                if kind == b"blob" and problem == EXTERNAL and int(raw_size) <= CHUNK:
                    review.add(oid)
                elif problem:
                    problems.add(f"{kind.decode()} {oid[:12].decode()} contains {problem}")
            elif kind == b"tree":
                data = proc.stdout.read(int(raw_size))
                if len(data) != int(raw_size):
                    raise OSError("Truncated Git tree")
                inspect_tree(data, hash_size, cloud_trees, fixture_parents, oid, problems, paths)
            else:
                raise ValueError("Unsupported Git object")
            if proc.stdout.read(1) != b"\n":
                raise OSError("Invalid Git object boundary")
        if proc.wait():
            raise OSError("Git object stream failed")
    if needed or not counts["commit"]:
        raise ValueError("Incomplete local object inventory")
    if cloud_trees.intersection(fixture_parents):
        problems.add("restricted directory 'cloud/fixtures'")
    if review:
        roots = set(read("log", "--all", "--format=%T").splitlines())
        for oid in review:
            # Git can encounter a blob before its tree. Only decide once all
            # paths are known. Rescan the full text outside the seven panels.
            problem = "preview link outside the root README or unreferenced blob"
            if paths.root_readme_only(oid, roots):
                data = gallery.review_copy(read("cat-file", "blob", oid.decode("ascii")))
                problem = inspect_blob(io.BytesIO(data), len(data))
            if problem:
                problems.add(f"blob {oid[:12].decode()} contains {problem}")
    return counts, problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-shallow", action="store_true",
                        help="Check locally available objects in CI without claiming a full history review")
    args = parser.parse_args()
    try:
        counts, problems = check(ROOT, allow_shallow=args.allow_shallow)
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as error:
        print(f"History check failed: {error}", file=sys.stderr)
        return 1
    print(f"Local Git objects: {counts['commit']} commits, {counts['tree']} trees, "
          f"{counts['blob']} blobs, {counts['tag']} annotated tags")
    if problems:
        print("\n".join(sorted(problems)), file=sys.stderr)
        return 1
    label = "PUBLIC_SNAPSHOT_OK" if args.allow_shallow else "PUBLIC_HISTORY_OK"
    print(f"{label} (local pattern checks only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
