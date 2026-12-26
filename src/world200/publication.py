"""Publish immutable local World200 builds. Never write into a retail install."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat

from src.launcher.settings import BUILD_ROOT

from . import candidate

OUTPUT = BUILD_ROOT
# Space that stays free on the drive, whatever its size.
RESERVE = 1024**3
REPOSITORY = Path(__file__).resolve().parents[2]


def _plain(path: Path) -> None:
    for item in (*reversed(path.parents), path):
        if not os.path.lexists(item):
            continue
        entry = item.lstat()
        if (stat.S_ISLNK(entry.st_mode)
                or getattr(entry, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(f"World200 output cannot traverse a link or reparse point: {item}")
    if path.resolve() != path:
        raise ValueError(f"World200 output has an alias: {path}")


def checked_directory(directory: Path, *, root: Path = OUTPUT) -> Path:
    path = Path(directory)
    if (not path.is_absolute() or ".." in path.parts or path == root
            or not path.is_relative_to(root) or path.is_relative_to(REPOSITORY)):
        raise ValueError(f"World200 output must be a dedicated subdirectory of {root}")
    _plain(path)
    if path.exists() and not path.is_dir():
        raise ValueError(f"World200 output directory is occupied: {path}")
    return path


def reserve(directory: Path, required: int) -> None:
    if type(required) is not int or required < 0:
        raise ValueError("invalid World200 output reservation")
    path = directory
    while not path.exists() and path.parent != path:
        path = path.parent
    free = shutil.disk_usage(path).free
    if free - required < RESERVE:
        raise ValueError(f"Not enough free space on {path.anchor}. This step needs {required / 1024**3:.2f} GB and "
                         f"{RESERVE / 1024**3:.0f} GB must stay free, but only {free / 1024**3:.2f} GB are free.")


def _publish_file(path: Path, data: bytes) -> None:
    _plain(path)
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    _plain(path)
    if (not path.is_file() or path.stat().st_nlink != 1
            or path.stat().st_size != len(data) or path.read_bytes() != data):
        raise ValueError(f"World200 output differs from the verified build, left untouched: {path}")


def publish(directory: Path, image: bytes, metadata: dict) -> Path:
    candidate._identity(image, metadata)
    parent = checked_directory(directory)
    out = checked_directory(parent / metadata["candidate_sha256"][:12])
    encoded = candidate._json(metadata) + b"\n"
    reserve(parent, len(encoded) + len(image) + 2 * 1024**2)
    out.mkdir(parents=True, exist_ok=True)
    _plain(out)
    exe = out / candidate.FILENAME
    _publish_file(exe, image)
    _publish_file(out / candidate.MANIFEST, encoded)
    return exe
