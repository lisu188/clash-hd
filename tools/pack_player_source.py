#!/usr/bin/env python3
"""Build a compact source ZIP from one reviewed Git commit. No game required."""
from __future__ import annotations

import argparse
import hashlib
import io
from pathlib import Path
import posixpath
import re
import subprocess
import sys
import zipfile

if __package__:
    from . import public_source as policy
else:
    import public_source as policy

ROOT = Path(__file__).resolve().parents[1]
GUIDES = ("LICENSE", "NOTICE.md", "README.md", "SECURITY.md", "docs/hd/INSTALL.md")
LINK = re.compile(r"\]\((?!https?://|#)([^)#]+)(#[^)]*)?\)")


def archive(root: Path, resources: tuple[str, ...]) -> bytes:
    """Keep the launcher's exact bytes, independent of filters and checkout EOLs."""
    def git(*args: str, data: bytes = b"") -> bytes:
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(root), *args], input=data
        )

    head = git("rev-parse", "--verify", "HEAD^{commit}").strip()
    if git("status", "--porcelain", "--untracked-files=no"):
        raise ValueError("Use a clean checkout without tracked changes for packaging.")
    tree = {}
    for entry in git("ls-tree", "-r", "-z", head.decode()).split(b"\0")[:-1]:
        info, path = entry.split(b"\t", 1)
        mode, _, oid = info.split()
        tree[path.decode("utf-8")] = (mode, oid)

    names = sorted((*resources, *GUIDES))
    if not resources or len({name.casefold() for name in names}) != len(names):
        raise ValueError("Missing or duplicate launcher inventory")
    for name in names:
        if (policy.blocked_path(name) or "\\" in name
                or (name not in GUIDES and not name.endswith((".py", ".json", ".ini")))
                or tree.get(name, (None,))[0] not in (b"100644", b"100755")):
            raise ValueError(f"Expected a regular tracked source file: {name}")

    request = b"".join(tree[name][1] + b"\n" for name in names)
    blobs = io.BytesIO(git("cat-file", "--batch", data=request))
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w") as out:
        out.comment = head
        for name in names:
            oid, kind, size = blobs.readline().split()
            raw = blobs.read(int(size))
            if (oid != tree[name][1] or kind != b"blob" or len(raw) != int(size)
                    or blobs.read(1) != b"\n"):
                raise ValueError(f"Invalid Git object for {name}")
            problem = policy.inspect(io.BytesIO(raw), len(raw), name)
            if problem:
                raise ValueError(f"{name}: {problem}")
            if name in GUIDES:
                raw = link_guides(raw, name, head.decode(), names, tree)
            info = zipfile.ZipInfo("ClashHD/" + name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            out.writestr(info, raw, zipfile.ZIP_DEFLATED, compresslevel=9)
    return result.getvalue()


def link_guides(raw: bytes, name: str, commit: str, names: list[str], tree: dict) -> bytes:
    """Point to the same revision online only for documents omitted from the ZIP."""
    def replace(match: re.Match[str]) -> str:
        target = posixpath.normpath(posixpath.join(posixpath.dirname(name), match[1]))
        if target not in tree:
            raise ValueError(f"Missing target in {name}: {target}")
        if target in names:
            return match[0]
        return f"](https://github.com/lisu188/clash-hd/blob/{commit}/{target}{match[2] or ''})"

    return LINK.sub(replace, raw.decode("utf-8")).encode("utf-8")


def write_archive(output: Path, payload: bytes) -> None:
    if (output.suffix.lower() != ".zip" or output.resolve().is_relative_to(ROOT)
            or ":" in output.name):
        raise ValueError("Choose a new .zip outside the checkout.")
    with output.open("xb") as stream:
        stream.write(payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT))
    from src.launcher.package_resources import RESOURCE_FILES

    try:
        packet = archive(ROOT, RESOURCE_FILES)
        write_archive(args.output, packet)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(hashlib.sha256(packet).hexdigest(), args.output)
