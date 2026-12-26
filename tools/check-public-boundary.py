#!/usr/bin/env python3
"""Check the staged Git blobs and the tracked working files before publication."""

from __future__ import annotations

import codecs
import os
from pathlib import Path
import stat
import subprocess
import sys
from typing import BinaryIO


if __package__:
    from . import public_source as policy
elif str(Path(__file__).resolve().parent) in sys.path:
    import public_source as policy
else:
    from tools import public_source as policy

ROOT = Path(__file__).resolve().parents[1]
blocked_path = policy.blocked_path
ASSETS = "lisu188/" + "clash-assets"
PROHIBITED = ("repository: " + ASSETS, "git lfs pull --include='runtime/" + "gog-32003")
CHUNK = 64 * 1024


def inspect(stream: BinaryIO, size: int, path: str) -> str | None:
    """Consume exactly one source file, including the tail of a large blob."""
    decode = codecs.getincrementaldecoder("utf-8-sig")()
    first = True
    tail = ""
    problem = None
    while size:
        block = stream.read(min(size, CHUNK))
        if not block:
            raise OSError("Truncated source file")
        size -= len(block)
        if problem:
            # Stay aligned with the next object in git cat-file --batch.
            continue
        if first and block.startswith(policy.BINARY):
            problem = "binary file header"
        elif b"\x00" in block:
            problem = "binary data"
        else:
            try:
                text = tail + decode.decode(block, final=not size)
            except UnicodeDecodeError:
                problem = "source is not UTF-8"
                continue
            folded = text.casefold()
            if first and folded.startswith(policy.POINTERS):
                problem = "Git LFS payload pointer"
            elif policy.ENCODED.search(text):
                problem = "possible encoded PE or PNG"
            elif any(marker in folded for marker in PROHIBITED):
                problem = "blocked public runtime dependency"
            elif ASSETS in folded and not path.casefold().endswith(".md"):
                problem = "private game asset dependency"
            tail = text[-128:]
        first = False
    return problem


def check(root: Path) -> list[str]:
    root = root.resolve()
    git = ["git", "--no-replace-objects", "-C", str(root)]
    entries = subprocess.check_output([*git, "ls-files", "--stage", "-z"]).split(b"\0")
    issues = []
    with subprocess.Popen(
        [*git, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as blobs:
        if blobs.stdin is None or blobs.stdout is None:
            raise OSError("Missing Git object stream")
        for entry in entries:
            if not entry:
                continue
            metadata, raw = entry.split(b"\t", 1)
            mode, oid, stage = metadata.split()
            name = os.fsdecode(raw)
            problem = blocked_path(name)
            if problem:
                issues.append(f"{problem}: {name}")
                continue
            if stage != b"0" or mode not in (b"100644", b"100755"):
                issues.append(f"expected a resolved regular source file: {name}")
                continue

            blobs.stdin.write(oid + b"\n")
            blobs.stdin.flush()
            header = blobs.stdout.readline().split()
            if len(header) != 3 or header[:2] != [oid, b"blob"] or not header[2].isdigit():
                raise OSError(f"Cannot read staged blob for {name}")
            problem = inspect(blobs.stdout, int(header[2]), name)
            if blobs.stdout.read(1) != b"\n":
                raise OSError(f"Invalid staged blob boundary for {name}")
            if problem:
                issues.append(f"index: {problem}: {name}")
                continue

            path = root / name
            try:
                info = path.lstat()
            except FileNotFoundError:
                # A local deletion or sparse checkout cannot remove the indexed blob.
                continue
            if not stat.S_ISREG(info.st_mode) or path.resolve() != path:
                issues.append(f"working tree: expected a regular source file: {name}")
                continue
            with path.open("rb") as stream:
                problem = inspect(stream, info.st_size, name)
                if stream.read(1):
                    raise OSError(f"Source changed while reading {name}")
            if problem:
                issues.append(f"working tree: {problem}: {name}")
        blobs.stdin.close()
        if blobs.wait():
            raise OSError("Git object stream failed")
    return issues


def main() -> int:
    try:
        problems = check(ROOT)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Public boundary check failed: {exc}", file=sys.stderr)
        return 1
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    print("PUBLIC_BOUNDARY_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
