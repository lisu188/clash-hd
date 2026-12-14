#!/usr/bin/env python3
"""Inventory direct x86 CALL references to authenticated World200 transitions."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

ORIGINAL_SHA256 = "500055d77d03d514e8d3168506bd10f67cd8569bcc450604ff8192f46cdaf3ae"
SCHEMA = "clash95_world200_transition_callers_v1"
TARGETS = {
    "game_init": 0x4011A0,
    "native_load_reconstruction": 0x444490,
    "player_visibility_initialization": 0x44AD60,
    "map_layers_without_full_reset": 0x44AA70,
    "map_reset_request": 0x44AE90,
}
CALL_RE = re.compile(
    r"^\\s*([0-9a-fA-F]+):\\s*((?:[0-9a-fA-F]{2}\\s+)+)call\\s+0x([0-9a-fA-F]+)(?:\\s+<[^>]+>)?\\s*$"
)


def parse_disassembly(disassembly: str) -> dict[str, list[dict]]:
    if type(disassembly) is not str:
        raise ValueError("disassembly must be text")
    by_target = {target: [] for target in TARGETS.values()}
    seen_sites = set()
    for line in disassembly.splitlines():
        match = CALL_RE.fullmatch(line)
        if match is None:
            continue
        site = int(match.group(1), 16)
        raw = bytes.fromhex(match.group(2))
        target = int(match.group(3), 16)
        if target not in by_target:
            continue
        if len(raw) != 5 or raw[0] != 0xE8:
            raise ValueError(f"unexpected direct CALL encoding at {site:#x}")
        encoded_target = (site + 5 + int.from_bytes(raw[1:], "little", signed=True)) & 0xFFFFFFFF
        if encoded_target != target:
            raise ValueError(f"CALL target encoding mismatch at {site:#x}")
        if site in seen_sites:
            raise ValueError(f"duplicate CALL site {site:#x}")
        seen_sites.add(site)
        by_target[target].append({
            "site_va": f"0x{site:08x}",
            "instruction_hex": raw.hex(),
            "target_va": f"0x{target:08x}",
        })
    for rows in by_target.values():
        rows.sort(key=lambda row: int(row["site_va"], 16))
    return {name: by_target[target] for name, target in TARGETS.items()}


def audit(original: Path, objdump: str = "objdump") -> dict:
    raw = original.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != ORIGINAL_SHA256:
        raise ValueError("unsupported original executable SHA-256")
    executable = shutil.which(objdump)
    if executable is None:
        raise ValueError("GNU objdump executable not found")
    file_info = subprocess.run([executable, "-f", str(original)], capture_output=True,
                               text=True, check=True, timeout=30)
    if "file format pei-i386" not in file_info.stdout:
        raise ValueError("original executable is not PE-i386 according to objdump")
    version = subprocess.run([executable, "--version"], capture_output=True,
                             text=True, check=True, timeout=30).stdout.splitlines()[0]
    result = subprocess.run([executable, "-d", "--wide", "-Mintel", str(original)],
                            capture_output=True, text=True, check=True, timeout=180)
    callers = parse_disassembly(result.stdout)
    return {
        "schema": SCHEMA,
        "status": "direct_call_inventory_only",
        "original_sha256": digest,
        "original_bytes": len(raw),
        "architecture": "pei-i386",
        "disassembler": version,
        "targets": {
            name: {
                "target_va": f"0x{TARGETS[name]:08x}",
                "direct_call_count": len(callers[name]),
                "direct_callers": callers[name],
            }
            for name in TARGETS
        },
        "limitations": [
            "Direct CALL references only; indirect calls, jump tables, callbacks and data-driven dispatch are not resolved.",
            "Linear disassembly can decode embedded data as instructions; call-site candidates require semantic review.",
            "No complete caller closure, runtime execution, hook safety or expanded-world admission is established.",
        ],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--objdump", default="objdump")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        report = audit(args.original, args.objdump)
        rendered = json.dumps(report, indent=2) + "\\n"
        if args.output is not None:
            output = args.output.resolve()
            if output.exists():
                raise ValueError("output already exists")
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("x", encoding="utf-8", newline="\\n") as handle:
                handle.write(rendered)
        print(rendered, end="")
        return 0
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"transition caller audit failed: {error}\\n")


if __name__ == "__main__":
    raise SystemExit(main())
