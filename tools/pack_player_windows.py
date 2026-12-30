#!/usr/bin/env python3
"""Package one reviewed, self-tested x64 launcher. Never scan a game directory."""
from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import distribution
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
APP = "ClashHDLauncher.exe"
ARCHIVE = "ClashHD-Windows-x64.zip"
# Only upstream license text is retrieved, and only by this packaging command.
NOTICES = {
    "OpenSSL": ("openssl/openssl/openssl-3.5.10/LICENSE.txt",
                "7d5450cb2d142651b8afa315b5f238efc805dad827d91ba367d8516bc9d49e7a"),
    "Expat": ("python/cpython/v3.14.11/Modules/expat/COPYING",
              "31b15de82aa19a845156169a17a5488bf597e561b2c318d159ed583139b25e87"),
    "LibTomMath": ("libtom/libtommath/v1.3.0/LICENSE",
                   "2fa64b163659f41965c9815882a8296d3d03ff546b76153e11445f9bdecf955a"),
    "zlib": ("madler/zlib/v1.4/LICENSE",
             "e32ff4e00d9d94930537635291da39e7e612703334bf6fde8c7f1686fe8a45a2"),
    "zlib-ng": ("zlib-ng/zlib-ng/2.2.5/LICENSE.md",
                "6c9f0d975b41afaa34d22f55bb8986ce69e5cb7ad327cb2b28820cd425edf5ee"),
}
START = """CLASH95 HD  {version}      |      Windows x64

1. Install Clash for Windows from your GOG library. Close the game.
   Back up your saved games before trying the mod.

2. Extract this ZIP to its own folder. Open ClashHDLauncher.exe.
   You do not need to install Python or copy any files into the game.

3. On first use, click "Choose game folder". Select the GOG folder
   containing clash95.exe and DATA. The launcher remembers this folder.
   The title picture comes from your installed game.

4. Leave 1920 x 1080 selected and click Play. Confirm the experimental
   build if you want to try it. Play prepares HD automatically.
   The first start can take a few minutes.

To play again, open ClashHDLauncher.exe and click Play.
For the stable layout, choose 800 x 600. To play the original, use GOG.

If Play stays grey, open Settings and choose Diagnostics. Repair missing
files with GOG. Use Back to menu to return to Play.
Never download replacement game files or DLLs from a third-party site.

Help and troubleshooting
https://github.com/lisu188/clash-hd/blob/{commit}/docs/hd/INSTALL.md

This unofficial mod requires your own copy of Clash. It contains no game
or graphics wrapper. See Licenses for the project and runtime notices.
"""


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_inputs(app: Path, sha: str, output: Path) -> bytes:
    if app.name != APP or app.is_symlink() or app.resolve().is_relative_to(ROOT) or not app.is_file():
        raise ValueError(f"Expected a separate {APP} build outside Git")
    if (output.name != ARCHIVE or not output.parent.is_dir() or output.exists()
            or output.resolve().is_relative_to(ROOT) or output.is_symlink()):
        raise ValueError(f"Choose a new {ARCHIVE} outside Git")
    raw = app.read_bytes()
    if not raw.startswith(b"MZ") or digest(raw) != sha.lower():
        raise ValueError("Launcher bytes differ from the self-tested executable")
    return raw


def verify_bundle(bundle, runtime: Path, inventory: bytes, inventory_name: str) -> None:
    """Check all embedded project files and the origin of every native library."""
    records = json.loads(inventory)["files"]
    names = {name.replace("\\", "/"): name for name in bundle.toc}
    if len(names) != len(bundle.toc) or len({name.casefold() for name in names}) != len(names):
        raise ValueError("Duplicate bundle path")
    required = {inventory_name, *records, "run", "PYZ.pyz", "base_library.zip", "python314.dll", "_tkinter.pyd"}
    if not required.issubset(names):
        raise ValueError(f"Missing files in launcher: {sorted(required - names.keys())}")
    if any(bundle.toc[names[path]][-1] != "b" for path in (inventory_name, *records)):
        raise ValueError("Invalid source resource type")
    if bundle.extract(names[inventory_name]) != inventory:
        raise ValueError("Launcher was built from different sources")
    for path, expected in records.items():
        if digest(bundle.extract(names[path])) != expected:
            raise ValueError(f"Changed resource {path}")
    for path, name in names.items():
        if path in records or path == inventory_name:
            continue
        kind = bundle.toc[name][-1]
        if kind in ("s", "m") and path in {
            "pyiboot01_bootstrap", "pyimod01_archive", "pyimod02_importers",
            "pyimod03_ctypes", "pyimod04_pywin32", "pyi_rth_inspect",
            "pyi_rth_multiprocessing", "pyi_rth_pkgutil", "pyi_rth__tkinter", "struct", "run",
        }:
            continue
        if kind == "z" and path == "PYZ.pyz":
            modules = bundle.open_embedded_archive(name).toc
            allowed = {"launcher_bundle_identity"}
            for file in records:
                if file.endswith(".py"):
                    parts = Path(file).with_suffix("").parts
                    allowed.add(parts[-1])
                    allowed.update(".".join(parts[:i]) for i in range(1, len(parts) + 1))
            for module in modules:
                if module.partition(".")[0] not in sys.stdlib_module_names and module not in allowed:
                    raise ValueError(f"Unexpected Python module {module}")
            continue
        if kind == "b" and path == "base_library.zip":
            with zipfile.ZipFile(io.BytesIO(bundle.extract(name))) as library:
                if library.testzip() or not library.namelist() or any(
                    not p.endswith(".pyc") or p.split("/")[0].split(".")[0] not in sys.stdlib_module_names
                    for p in library.namelist()
                ):
                    raise ValueError("Unexpected Python library content")
            continue
        if (kind == "b" and re.fullmatch(r"[a-zA-Z0-9._-]+\.(?:dll|pyd)", path)
                and path.lower() not in ("ddraw.dll", "dinput.dll")):
            data = bundle.extract(name)
            if any((folder / path).is_file() and (folder / path).read_bytes() == data
                   for folder in (runtime, runtime / "DLLs")):
                continue
        raise ValueError(f"Unrecognized embedded file {path}")


def read_notice(name: str, path: str, expected: str) -> bytes:
    """Retry temporary upstream failures, always checking the same pinned text."""
    url = "https://raw.githubusercontent.com/" + path
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as reply:
                data = reply.read(64 * 1024 + 1)
            break
        except urllib.error.HTTPError as error:
            error.close()
            if attempt == 2 or error.code not in (408, 429, 500, 502, 503, 504):
                raise
        except (TimeoutError, ConnectionError, urllib.error.URLError) as error:
            reason = getattr(error, "reason", error)
            if attempt == 2 or not isinstance(reason, (TimeoutError, ConnectionError)):
                raise
        time.sleep(2 ** attempt)
    if len(data) > 64 * 1024 or digest(data) != expected:
        raise ValueError(f"Unexpected license text for {name}")
    return data


def licenses(runtime: Path) -> dict[str, bytes]:
    files = {"ClashHD": (ROOT / "LICENSE").read_bytes(),
             "Python": (runtime / "LICENSE.txt").read_bytes()}
    for product, binary, member in (("Tcl", "tcl90.dll", "tcl_library/license.terms"),
                                    ("Tk", "tcl9tk90.dll", "tk_library/license.terms")):
        with zipfile.ZipFile(runtime / "DLLs" / binary) as lib:
            files[product] = lib.read(member)
    package = distribution("pyinstaller")
    (terms,) = (p for p in package.files or [] if p.name == "COPYING.txt")
    files["PyInstaller"] = terms.read_binary()
    for name, (path, expected) in NOTICES.items():
        files[name] = read_notice(name, path, expected)
    return files


def archive(raw: bytes, version: str, commit: str, terms: dict[str, bytes]) -> bytes:
    if not re.fullmatch("[0-9a-f]{40}", commit) or not re.fullmatch(r"\d+\.\d+\.\d+(?:-rc\.\d+)?", version):
        raise ValueError("Invalid source revision or launcher version")
    if set(terms) != {"ClashHD", "Python", "Tcl", "Tk", "PyInstaller", *NOTICES}:
        raise ValueError("Unexpected license list")
    files = {APP: raw, "START HERE.txt": START.format(version=version, commit=commit).replace("\n", "\r\n").encode()}
    for name, text in sorted(terms.items()):
        if not text.strip() or b"\0" in text:
            raise ValueError(f"Invalid notice for {name}")
        text.decode("utf-8-sig")
        files[f"Licenses/{name}.txt"] = text
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w") as out:
        out.comment = commit.encode("ascii")
        for name, content in files.items():
            entry = zipfile.ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = (0o100755 if name == APP else 0o100644) << 16
            out.writestr(entry, content, compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(result) as check:
        if check.namelist() != list(files) or any(check.read(k) != v for k, v in files.items()):
            raise ValueError("ZIP contents changed")
    return result.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("launcher", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sha256", required=True, help="Hash recorded before testing the launcher")
    args = parser.parse_args()
    if sys.platform != "win32" or sys.version_info[:3] != (3, 14, 11) or sys.maxsize <= 2**32:
        parser.error("Use the reviewed Windows x64 Python 3.14.11 packaging environment")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT):
        parser.error("Package a clean commit")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    sys.path.insert(0, str(ROOT / "src/launcher"))
    import package_resources
    from core import LAUNCHER_VERSION
    from PyInstaller.archive.readers import CArchiveReader

    src = Path(sys.base_prefix)
    exe = validate_inputs(args.launcher, args.sha256, args.output)
    manifest = package_resources.inventory_bytes(ROOT)
    verify_bundle(CArchiveReader(str(args.launcher)), src, manifest, package_resources.INVENTORY_NAME)
    if args.launcher.read_bytes() != exe:
        raise ValueError("Launcher changed during inspection")
    data = archive(exe, LAUNCHER_VERSION, commit, licenses(src))
    with args.output.open("xb") as stream:
        stream.write(data)
    print(json.dumps({"commit": commit, "version": LAUNCHER_VERSION,
                      "launcher_sha256": digest(exe), "inventory_sha256": digest(manifest),
                      "zip_sha256": digest(data), "bytes": len(data)}))


if __name__ == "__main__":
    main()
