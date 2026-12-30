"""Stage only allowlisted launcher resources and embed their inventory identity."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/launcher"))
import package_resources as resources


def launcher_icon() -> bytes:
    """Draw the red and brass HD shield independently of the installed game."""
    transparent = bytes(4)
    outline, gold, light, shade, red, wine, ivory = (bytes.fromhex(color) for color in
        ("141516ff", "5bade0ff", "b3e8ffff", "234c7fff", "2130a3ff", "1a1e72ff", "c0f1ffff"))

    # At 16 pixels the serifs merge, so reserve a column between the letters.
    small = ("1001 11110", "1001 10001", "1111 10001", "1001 10001", "1001 10001", "1001 11110")

    def initials(x, y):
        # Serif capitals, with a round bowl for the D.
        if not 3.75 <= y < 10:
            return False
        for stem in (3.15, 6.35, 8.95):
            if abs(x-stem) < (.98 if y < 4.29 or y >= 9.46 else .52):
                return True
        if x < 8.95:
            return 3 < x < 6.4 and 6.43 <= y < 7.1
        dx, dy = max(0, x-10.05), y-6.875
        return (dx/3.15)**2 + (dy/3.125)**2 <= 1 <= (dx/2.0)**2 + (dy/2.54)**2

    def color(col, row, n):
        x, y = (col+.5)*16/n, (row+.5)*16/n
        u = abs(x-8)
        edge = min(7.86-u-.055*y, y-.34-.12*u, (15.83-y-.30*u-.067*u*u)*.77)
        if edge < 0:
            return transparent
        if edge < .38:
            return outline
        if edge < 1.22:
            if edge < .67:
                return light if x+y < 16 else gold
            return gold if x+y < 16 else shade
        if edge < 1.48:
            return outline
        if n == 16:
            if 3 <= col < 13 and 4 <= row < 10 and small[row-4][col-3] == "1":
                return ivory
            if row == 12 and u == .5:
                return gold
        elif initials(x, y):
            return ivory
        elif initials(x-.14, y-.2):
            return outline
        if u + abs(y-12) < .83 or u + abs(y-2.55) < .54:
            return light if x < 8 else gold
        return red if x + y < 15 else wine

    sizes = (16, 32, 48, 64, 128, 256)
    header = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    body = bytearray()
    for n in sizes:
        image = bytearray(struct.pack("<IiiHHIIiiII", 40, n, 2*n, 1, 32, 0, 4*n*n, 0, 0, 0, 0))
        mask = bytearray()
        for row in reversed(range(n)):
            bits = 0
            for col in range(n):
                pixel = color(col, row, n)
                image.extend(pixel)
                bits = (bits << 1) | (pixel == transparent)
            row_bytes = (n + 31) // 32 * 4
            mask.extend((bits << (row_bytes*8 - n)).to_bytes(row_bytes, "big"))
        image.extend(mask)
        header.extend(struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(image),
                                  6 + 16 * len(sizes) + len(body)))
        body.extend(image)
    return bytes(header + body)


def windows_version(version: str) -> str:
    """Put the same release identifier in Explorer and the launcher."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+))?", version)
    if not match:
        raise ValueError("Expected major.minor.patch with an optional -rc.N")
    number = tuple(int(value) for value in match.groups("0"))
    if max(number) > 65535:
        raise ValueError("Windows version fields must fit in 16 bits")
    return f"""VSVersionInfo(
    ffi=FixedFileInfo(filevers={number}, prodvers={number}, mask=63,
                      flags={2 if match[4] else 0}, OS=0x40004, fileType=1, subtype=0, date=(0, 0)),
    kids=[StringFileInfo([StringTable('040904b0', [
        StringStruct('FileDescription', 'Clash95 HD Launcher'),
        StringStruct('FileVersion', '{version}'),
        StringStruct('OriginalFilename', 'ClashHDLauncher.exe'),
        StringStruct('ProductName', 'Clash95 HD'),
        StringStruct('ProductVersion', '{version}')])]),
        VarFileInfo([VarStruct('Translation', [1033, 1200])])])
"""


def prepare(destination: Path) -> dict:
    destination = destination.resolve()
    if destination.is_relative_to(ROOT) or destination.exists():
        raise ValueError("Bundle staging needs a fresh directory outside the checkout.")
    # Complete the read-only preflight before creating staging or copying data.
    inventory = resources.inventory_bytes(ROOT)
    files = json.loads(inventory)["files"]
    source_bytes = {name: resources._read(ROOT, name) for name in resources.RESOURCE_FILES}
    if any(resources.sha256(data) != files[name] for name, data in source_bytes.items()):
        raise ValueError("Launcher source changed during package preflight.")
    raw_root = destination / "resources"
    for name, data in source_bytes.items():
        target = raw_root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
    with (raw_root / resources.INVENTORY_NAME).open("xb") as stream:
        stream.write(inventory)
    digest = resources.sha256(inventory)
    with (destination / "launcher_bundle_identity.py").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write('"""Build-generated compiled launcher resource identity."""\n')
        stream.write("INVENTORY_SHA256 = " + repr(digest) + "\n")
    resources.verify_resources(raw_root, digest)
    # Source inputs are rechecked after staging as well.
    if resources.inventory_bytes(ROOT) != inventory:
        raise ValueError("Launcher source changed during package staging.")
    from core import LAUNCHER_VERSION
    icon, version = destination / "launcher.ico", destination / "version.txt"
    icon.write_bytes(launcher_icon())
    version.write_text(windows_version(LAUNCHER_VERSION), encoding="utf-8")
    return {"resource_root": str(raw_root), "identity_root": str(destination),
            "icon": str(icon), "version": str(version),
            "inventory_sha256": digest, "resource_count": len(files),
            "hidden_imports": [name.removesuffix(".py").replace("/", ".").removesuffix(".__init__")
                               for name in resources.SOURCE_FILES] + ["launcher_bundle_identity"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.destination), indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
