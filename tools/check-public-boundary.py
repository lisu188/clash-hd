#!/usr/bin/env python3
"""Check the staged Git blobs and the tracked working files before publication."""

from __future__ import annotations

import os
from pathlib import Path
import stat
import subprocess
import sys


if __package__:
    from . import public_source as policy
elif str(Path(__file__).resolve().parent) in sys.path:
    import public_source as policy
else:
    from tools import public_source as policy

ROOT = Path(__file__).resolve().parents[1]
blocked_path = policy.blocked_path
CHUNK = policy.CHUNK
inspect = policy.inspect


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
