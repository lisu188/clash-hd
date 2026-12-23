"""Stage the user's own World200 resources in a private working directory."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat

from src.world200 import publication

# These are the data archives used by the local skirmish, including the
# native battle and end-of-game movies. No executable, save, map directory,
# debugger, injection component or arbitrary game-folder file is imported.
ARCHIVES = tuple("AVI/" + name + ".AVI" for name in (
    "ATAK_ZAM", "ATAK_ZAS", "BATTLE", "CHLOP", "CRE_AN", "INT_A", "INT_CLSA",
    "KON_POR1", "KOP_BUD", "LOGO", "P_POSLA", "SW_CHS", "SW_POG", "UKRYCIE",
    "UWIEZIC", "WPAD_PUL", "ZAKL_PUL", "ZARAZA", "ZCIECIE", "ZNISZCZE", "ZWY01", "ZWY02",
)) + tuple("DATA/" + name for name in (
    "GFX3.RES", "INFOANG.RES", "INFOPOL.RES", "IS.RES", "MAPS.RES", "MISINFOA.RES",
    "MISWAVA.RES", "MUSIC.RES", "mainmap1.wav", "mainmap2.wav", "mainmap3.wav",
    "maximum.res", "minimum.res", "normal.res",
))
PRIVATE = ("CLASH.CFG", "STRATEG/CLASH.DAT", "STRATEG/PRIOR", "default.rec", "options.cfg")
# Copied when present but never demanded. The GOG package does not contain
# them. The program does not mention two of them, reads the Polish texts only
# in the Polish version and records default.rec itself.
OPTIONAL = frozenset(("DATA/INFOPOL.RES", "DATA/IS.RES", "DATA/mainmap3.wav", "CLASH.CFG", "default.rec"))
CACHE_NAME = re.compile(r"[a-z0-9]{7,8}\.s32", re.ASCII | re.IGNORECASE)


@dataclass(frozen=True)
class Resource:
    name: str
    size: int
    sha256: str

    def pool_file(self, pool: Path) -> Path:
        # The digest binds both the archive name's directory and its content.
        return pool / self.sha256 / self.name


def measure(root: Path, name: str) -> Resource:
    path = root / name
    publication._plain(path)
    if not path.is_file():
        raise ValueError(f"The game folder has no {name}. Repair the installation in GOG Galaxy, then try again. "
                         f"Missing game resource {path}")
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return Resource(name, size, digest.hexdigest())


def inventory(game: Path, wrapper: str) -> tuple[Resource, ...]:
    cache = game / "GFX" / "CACHE"
    publication._plain(cache)
    names = [name for name in ARCHIVES + PRIVATE + (wrapper,)
             if name not in OPTIONAL or os.path.lexists(game / name)]
    if cache.is_dir():
        names.extend("GFX/CACHE/" + item.name for item in sorted(cache.iterdir())
                     if CACHE_NAME.fullmatch(item.name))
    return tuple(measure(game, name) for name in names)


def _identity(path: Path) -> tuple:
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _cached(row: Resource, pool: Path, game: Path, checked: dict) -> bool:
    """Whether the shared pool holds this archive with the right contents.

    ``checked`` belongs to one preparation. It saves repeated reading of an
    unchanged file. The finished play folder is always read completely again.
    """
    cached = row.pool_file(pool)
    publication._plain(cached)
    if not cached.exists():
        return False
    if checked.get(cached) == _identity(cached) and not cached.stat().st_mode & stat.S_IWRITE:
        return True
    if (not cached.is_file() or cached.samefile(game / row.name)
            or measure(pool / row.sha256, row.name) != row):
        raise ValueError(f"World200 archive cache failed verification. Left untouched at {cached}. "
                         "Delete this file and the launcher copies it from your game again.")
    if cached.stat().st_mode & stat.S_IWRITE:
        # Deleting an old play folder in Explorer clears the write protection
        # of all hard links. The contents are right, so protect them again and
        # look once more in case something wrote to the file in between.
        cached.chmod(stat.S_IREAD)
        if measure(pool / row.sha256, row.name) != row:
            raise ValueError(f"World200 archive changed while it was checked: {cached}")
    checked[cached] = _identity(cached)
    return True


def required(rows: tuple[Resource, ...], pool: Path, game: Path, checked: dict | None = None) -> int:
    checked = {} if checked is None else checked
    return sum(row.size for row in rows
               if row.name not in ARCHIVES or not _cached(row, pool, game, checked))


def _copy(source: Path, destination: Path, row: Resource) -> None:
    target = destination / row.name
    publication._plain(source / row.name)
    publication._plain(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with (source / row.name).open("rb") as stream, target.open("xb") as out:
        shutil.copyfileobj(stream, out, length=1024 * 1024)
    if measure(destination, row.name) != row:
        raise ValueError(f"Resource changed during preparation of {target}")


def deploy(rows: tuple[Resource, ...], pool: Path, game: Path, run: Path, checked: dict | None = None) -> None:
    """Copy writable files. Hardlink only verified, read-only launcher archives."""
    checked = {} if checked is None else checked
    for name in ("save", "GFX/CACHE", "DATA", "AVI"):
        (run / name).mkdir(parents=True)
    for row in rows:
        if row.name not in ARCHIVES:
            _copy(game, run, row)
            continue
        cached = row.pool_file(pool)
        if not _cached(row, pool, game, checked):
            _copy(game, pool / row.sha256, row)
            cached.chmod(stat.S_IREAD)
        target = run / row.name
        publication._plain(target)
        if not _cached(row, pool, game, checked):
            raise ValueError(f"Missing World200 archive {cached}")
        try:
            os.link(cached, target)
        except OSError:
            # NTFS can exhaust the per-file hard link count. A private copy is
            # still safe if the volume has enough room for both copies.
            publication.reserve(run, row.size + 128 * 1024**2)
            _copy(pool / row.sha256, run, row)
            target.chmod(stat.S_IREAD)
        if target.samefile(game / row.name):
            raise ValueError(f"World200 session must never link to the game installation: {target}")
