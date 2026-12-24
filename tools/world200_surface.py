#!/usr/bin/env python3
"""Capture one local World200 validation build on a private desktop.

Default is a read-only preflight. Pass --execute for one hidden x86 CDB job.
The default route stops on the first human frame. --pan reveals the human
map for two additional diagnostic views. --turns sets the native human
advance flag and observes the strategic AI dispatch and return each day.
No interactive desktop, input injection, retail saves or menu shortcuts.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher.pe_extension import inspect_pe
from src.world200.native_end import TEXT_BYTES, texts
from src.world200.patch_plan import PARENT_SHA256, STAGE
from tools import world200_menu

ROOT = Path("C:/ClashTests/world200-20261220")
ASSETS = Path("C:/ClashTests/hd-multires-runtime-assets-20261025")
PROXY = Path("C:/ClashTests/battle-completehd-1080-20261204/run01/ddraw.dll")
CDB = Path("C:/Program Files (x86)/Windows Kits/10/Debuggers/x86/cdb.exe")
PROXY_SHA = "d7132c03706a9d25de1c45235c890d173f2b9d3866bdce4dd2a0a1e8cd49c619"
CDB_SHA = "0ef2091e7071c86b49bc4a75d6f0c1402bb134e5b5fcc267a8da4735409536c8"
# Digest of the sorted-key, non-save records from the isolated input manifest.
INPUT_SHA = "9e5af8a345690c00b02b6f31da6b02d3b8afe139aba7ae96b6c416ce70c46fa9"
SIZE = 1920, 1080
PIXELS = SIZE[0] * SIZE[1]
POOL = ROOT / ("archives-" + INPUT_SHA[:12])
EXE = "clash95_world200.exe"
HEALTHY = dict(host_exited=True, job_empty=True, handles_closed=True, errors=[])


def check(valid, message):
    if not valid:
        raise ValueError(message)


def write(path, data):
    with path.open("xb") as stream:
        stream.write(data)


def report(path, data):
    write(path, json.dumps(data, sort_keys=True, indent=2).encode("utf-8"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def plain(path):
    for part in (path, *path.parents):
        st = part.lstat()
        check(not stat.S_ISLNK(st.st_mode) and not
              getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
              f"Reparse point in {path}")
    return path


def verify_file(path, expected, length=None):
    info = plain(path).stat()
    check(stat.S_ISREG(info.st_mode) and (length is None or info.st_size == length)
          and file_sha(path) == expected, f"Unexpected input {path}")
    return [info.st_dev, info.st_ino]


def assets():
    manifest = json.loads(plain(ASSETS / "asset-stage.json").read_text(encoding="utf-8-sig"))
    rows = [r for r in manifest["files"] if not r["path"].startswith("save/")]
    check(digest(json.dumps(rows, sort_keys=True).encode()) == INPUT_SHA,
          "Unrecognized isolated asset manifest")
    return rows


def shared(row):
    return row["path"].startswith(("DATA/", "AVI/"))


def capacity(free, total, required):
    check(10 * (free - required) > total, "C: would breach the 10% free space reserve")
    return dict(free=free, total=total, planned=required)


def reserve(required):
    current = shutil.disk_usage(ROOT)
    return capacity(current.free, current.total, required)


def verify_inputs(rows, run=None):
    """The pool is a checked private copy, never a link into an existing installation."""
    pooled = POOL.exists()
    archived = json.loads(plain(POOL / "identity.json").read_text()) if pooled else {}
    identities = {}
    for row in rows:
        rel = row["path"]
        source = (POOL if pooled and shared(row) else ASSETS) / rel
        ident = verify_file(source, row["sha256"], row["bytes"])
        if shared(row):
            identities[rel] = ident
            if pooled:
                check(archived.get(rel) == ident and
                      not source.samefile(plain(ASSETS / rel)) and
                      not source.stat().st_mode & stat.S_IWRITE, f"Untrusted archive {rel}")
                if run:
                    check(source.samefile(plain(run / rel)), f"Changed archive link {rel}")
    return identities


def stage_assets(rows, run):
    if not POOL.exists():
        POOL.mkdir()
        identities = {}
        for row in filter(shared, rows):
            rel = row["path"]
            target = POOL / rel
            target.parent.mkdir(exist_ok=True)
            with (ASSETS / rel).open("rb") as stream, target.open("xb") as dest:
                shutil.copyfileobj(stream, dest)
            target.chmod(stat.S_IREAD)
            identities[rel] = verify_file(target, row["sha256"], row["bytes"])
        report(POOL / "identity.json", identities)
    for name in ("world200", "save"):
        (run / name).mkdir()
    for row in rows:
        rel = row["path"]
        target = run / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if shared(row):
            os.link(POOL / rel, target)
        else:
            write(target, (ASSETS / rel).read_bytes())
            verify_file(target, row["sha256"], row["bytes"])
    return verify_inputs(rows, run)


def checked_ranges(meta, image_size):
    ranges = meta["probe_contract"]["checked_ranges"]
    check(isinstance(ranges, list) and 1 <= len(ranges) <= 13, "Invalid probe range count")
    result = {}
    for record in ranges:
        start, length = record["rva"], record["bytes"]
        check(type(start) is int and type(length) is int and 0 <= start < start + length <= image_size
              and all(start >= a + n or start + length <= a for a, n in result.items()),
              "Overlapping or invalid probe range")
        result[start] = length
    check(0 in result and sum(result.values()) <= 16 * 1024**2, "Invalid loaded image coverage")
    return result


def candidate(folder, expected, *, current=True):
    """Read a retained build. Its own recipe entry pins its stage and parent."""
    from src.world200.candidate import _identity

    image = plain(folder / EXE).read_bytes()
    manifest = plain(folder / "world200.json").read_bytes()
    meta = json.loads(manifest)
    _identity(image, meta)
    check(not current or (meta["stage"], meta["parent_sha256"]) == (STAGE, PARENT_SHA256),
          "A new session needs a build of the newest recipe")
    check(digest(image) == meta["candidate_sha256"] == expected and meta["resolution"] == "1920x1080"
          and (meta["resume_slot"] is None or
               (type(meta["resume_slot"]) is int and 0 <= meta["resume_slot"] <= 10)),
          "A World200 validation candidate is required")
    pe = inspect_pe(image)
    check(pe.image_base == 0x400000 and
          [s.name.rstrip(b"\0") for s in pe.sections[-2:]] == [b".w2code", b".w2data"],
          "Unexpected World200 image layout")
    # The breakpoints of a finished session were compared before it began.
    for address, signature in () if not current else (
        (0x40141E, "e932010000"), (0x401DDA, "2eff1518a44e00"),
        (0x47BD66, "8b4608508b10ff521c85"), (0x47BD73, "c7863401000001000000"),
        (0x47BDAE, "8b4604508b10ff521c85"), (0x47BDBF, "c7863801000001000000"),
        (0x40B660, "5351525631d2"), (0x40B0E0, "e82b2b0000e8c6370000"),
        (0x40B8C3, "e898f1ffffebc0"), (0x40B9BE, "e8ad65040089f0e8b6530500"),
        (0x451F70, "5351525657"), (0x451F7C, "e86f400000"), (0x45215B, "c38d442000"),
        (0x40A943, "85c00f85af000000"), (0x40A9FA, "b8d84c540031d2"),
        (0x40ED70, "535152565755"), (0x418700, "e924b61400"),
        (0x40ADF0, "5152b8d84c5400"), (0x40B9CF, "b8d84c5400e8b7550500"),
        (0x4443E0, "535156575583ec"), (0x4449A4, "893d143d5400eb"),
        (0x444490, "515256575583ec"), (0x4444E9, "a1e40252008b80"),
        (0x44724F, "3b0d543d540074"), (0x450978, "e8c365ffffebc9"),
        (0x445424, "85c00f8501040000"),
        (0x411743, "e8183c0300"), (0x411748, "0fbf4d008d"),
        (0x41CE7A, "85c074e6"), (0x41CF48, "b8e4de4e00"),
        (0x41B3DB, "e8c0100000"), (0x41BA67, "85c0"),
        (0x41BE69, "e832060000"), (0x4510E9, "b8d84c5400"),
        (0x45117C, "56b8d84c5400"), (0x40B1B9, "893d00035200"),
        (0x40B21D, "891d04035200"), (0x40BA89, "39cb"), (0x40BAAF, "31c0"),
        (0x40DC1F, "85c00f84ca"), (0x40DC4A, "31d28a0d2c"),
        (0x40DC74, "89c331c0d3"), (0x40B0E5, "e8c6370000"),
        (0x42E9E0, "56575581ec"), (0x42F2FA, "6915ec0252"),
        (0x42D9C0, "85c0751789"), (0x42E501, "e8bab8feff"),
        (0x42DDD7, "89e0e8e2bf"), (0x42E53E, "e89ddfffff"),
        (0x42E5A0, "51565783ec"), (0x42F5B1, "89e881c49c"),
        (0x41B14A, "89c7a1e402"), (0x4084A0, "5351525657"),
        (0x4084AE, "85c00f853d"), (0x4084BB, "8a0d2c5154"),
        (0x4084D2, "d3fb83fb10"), (0x40856D, "85c07512b8"),
        (0x4087E1, "85c00f851a"), (0x4094EB, "e880570100"),
        (0x42239F, "89f231c9b8"), (0x4223CB, "85c00f8407"),
        (0x4224B7, "ff25b6815c"), (0x4094F0, "83c4585d5f"),
        (0x41ED6F, "8b3dd89951"), (0x408594, "85c00f8457"),
        (0x44120F, "b8d84c5400"), (0x4411F9, "83c4685f5a"), (0x41ED00, "a1d8995100"),
        (0x41D010, "b8dfde4e00"), (0x42D560, "5283ec0ce8"),
        (0x42DAB0, "52ba010000"), (0x42DDDE, "83f803741a"),
        (0x409854, "e817a30100"), (0x409A6C, "e82fad0000"),
        (0x409C0E, "e81d670000"), (0x409C13, "e868cdffff"),
        (0x411FE6, "39f07cb5b8"), (0x409BCA, "85c00f8417"),
        *world200_menu.SITES,
    ):
        before = bytes.fromhex(signature)
        at = pe.file_offset(address - pe.image_base, len(before))
        check(image[at:at+len(before)] == before, f"Unexpected observer site {address:08x}")
    return image, meta, digest(manifest), checked_ranges(meta, pe.image_size)


def dump_path(run, rva):
    return run / f"initial-{rva:08x}.bin"


MINIMAP_POINTS = (
    (99, 100, "crossing"),  # centered, so the same (85, 92) origin as --pan
    (-1, 15, None), (200, 15, None), (35, -1, None), (35, 200, None),
    (0, 0, "northwest"), (199, 0, "northeast"),
    (0, 199, "southwest"), (199, 199, "far"),
)


def requested_views(pan, turns, navigate=False, castle=False, scout=False, slot_menu=False,
                    reveal=False, keep=False):
    if slot_menu:
        return ("start", "saved", "returned")
    if scout:
        return ("start", "ordered", "returned")
    if navigate:
        return ("start", *(name for _, _, name in MINIMAP_POINTS if name))
    if pan:
        return ("start", "crossing", "far")
    if turns or castle:
        return ("start", *["revealed"] * reveal, *["keep"] * keep, "returned")
    return ("start",)


def _minimap(bp, stop, capture, done):
    """Run the actual click reader and painter. Substitute only register reads."""
    # 0040B0E0 normally calls 0040DC10. Keep its ownership and scale checks.
    # Supply button and coordinate read results at the following instructions,
    # never moving the cursor, sending input or editing the camera.
    points = ''.join(f'.elsif (@$t15==0n{step}) {{ r @$t2=0n{1681+x}; r @$t3=0n{23+y}; '
                     f'.echo W200_MAP_POINT {x} {y} }} '
                     for step, (x, y, _) in enumerate(MINIMAP_POINTS, 1))
    bp(0x40DC1F, '.if ((@$t0!=0) | (@esp!=(@$t13-18))) { ' + stop("button_read")
       + ' } ' + points + '.else { ' + stop("minimap_phase") + ' }; r eax=1; r @$t0=1; gc')
    bp(0x40DC4A, '.if ((@$t0!=1) | (wo(@$t19+123344)!=0n1674) | (wo(@$t19+123346)!=0n16) | '
       '(by(@$t19+123f54)!=1) | (by(@$t19+14512c)>8)) { ' + stop("minimap_origin")
       + ' }; r eax=@$t2<<by(@$t19+14512c); r @$t0=2; gc')
    bp(0x40DC74, '.if (@$t0!=2) { ' + stop("minimap_x") + ' }; r edx=@$t3<<by(@$t19+14512c); '
       'r @$t0=3; gc')
    bp(0x40B0E5, '.if ((@$t0!=3) | (@esp!=@$t13)) { ' + stop("minimap_return")
       + ' }; r @$t0=0; r @$t15=@$t15+1; r esp=@esp-4; ed @esp (@$t19+b0e0); '
       'r eip=@$t19+adf0; gc')
    # The diagnostic reveal is scoped to the human and cannot be saved.
    body = ('.if (@$t15==0) { ' + capture("start")
            + 'r @$t0=0; r @$t13=@esp; r @$t15=1; .echo W200_REVEAL_HUMAN; '
            'r esp=@esp-4; ed @esp (@$t19+b0e0); r eax=0; r eip=@$t19+ed70 } '
            '.elsif (@esp!=@$t13) { ' + stop("navigation_stack") + ' } ')
    for step, (_, _, name) in enumerate(MINIMAP_POINTS, 2):
        if name:
            body += f'.elsif (@$t15==0n{step}) {{ ' + capture(name)
            body += (done if step == len(MINIMAP_POINTS) + 1 else '') + ' } '
    return body.rstrip() + '; gc'


CASTLE_EVENTS = ("CASTLE_TARGET", "CASTLE_SEEN", "CASTLE_SELECTED", "CASTLE_OVERVIEW",
                 "CASTLE_ESCAPE", "CASTLE_RESTORE", "CASTLE_BACK", "CASTLE_RETURN")
KEEP_EVENTS = (*CASTLE_EVENTS[:3], "KEEP_OPEN", "VIEW keep", "KEEP_ESCAPE", "KEEP_REPAINT",
               "KEEP_BACK", "CASTLE_RETURN")


def _map_reader(bp, *, during_orders=False):
    # Substitute a point inside the map after the panel exclusion and before
    # the original screen-to-world division. No cursor position is written.
    def substitute(location, operation):
        if during_orders:
            operation = '.if ((@$t0>=2) & (@$t0<=4)) { ' + operation + ' }'
        bp(location, operation + '; gc')

    substitute(0x4084AE, 'r eax=0')
    substitute(0x4084BB, 'r eax=@$t2<<by(@$t19+14512c)')
    substitute(0x4084D2, 'r ebx=@$t3<<by(@$t19+14512c)')
    for location in (0x40856D, 0x4087E1):
        substitute(location, 'r eax=1')


def _scout(bp, log, stop, capture, end_turn):
    """Recenter with the minimap, select army zero and give two short orders per day."""
    # t0 = 1 after the minimap, 2 after selection, 3 after a plan, 4 after a move.
    # Return through the normal paint call to the instruction after the minimap.
    _map_reader(bp, during_orders=True)
    selected = "dwo(@$t19+111b58)"
    x, y = "wo(@$t1)", "wo(@$t1+2)"
    cx, cy = "poi(@$t18+222e8)", "poi(@$t18+222ec)"
    ap, count = "by(@$t1+e)", "poi(@$t1+13c)"
    # A minimap click centers its tile, so aim at the scout's own tile.
    bp(0x40DC1F, '.if (@$t0!=1) { ' + stop("scout_minimap") + ' }; r eax=1; gc')
    bp(0x40DC4A, f'r eax=({x}+0n1681)<<by(@$t19+14512c); gc')
    bp(0x40DC74, f'r edx=({y}+0n23)<<by(@$t19+14512c); gc')
    # There can also be a normal hover poll during the end-turn dispatch.
    bp(0x408594, '.if (@$t0!=0) { ' + log("SCOUT_SEEN %d %d %d", "@ebp, poi(@esp+54), @eax")
       + '.if ((@eax==0) | (@$t0<2) | (@$t0>4)) { ' + stop("scout_fog") + ' } }; gc')
    bp(0x409854, f'.if ((@$t0!=2) | ({selected}!=0)) {{ ' + stop("scout_selection")
       + ' }; .echo W200_SCOUT_PICK; gc')
    bp(0x409A6C, '.if ((@$t0!=3) | (@eax!=0)) { ' + stop("scout_plan") + ' }; '
       + log("SCOUT_PLAN %d %d %d %d", "@edx, @ebx, @ecx, poi(@esp)") + 'gc')
    # The native queue is reversed. Its first record is the destination.
    # Capture cumulative costs before the move consumes these records.
    bp(0x409C0E, log("SCOUT_PATH %d %d %d %d %d",
                    f"{count}, poi(@$t1+140), poi(@$t1+144), poi(@$t1+148), poi(@$t1+14c)")
       + f'.if ((@$t0!=4) | (@eax!=0) | (@edx!=1) | ({count}<2) | ({count}>4)) {{ '
       + stop("scout_confirm") + ' }; '
       + log("SCOUT_CONFIRM %d %d %d", f"{x}, {y}, {ap}") + 'gc')
    bp(0x409C13, log("SCOUT_ARRIVE %d %d %d %d", f"{x}, {y}, {ap}, {count}")
       + f'.if ((@$t0!=4) | ({count}!=0)) {{ ' + stop("scout_arrival") + ' }; gc')
    # Use the native selection retained from the previous day when present.
    # The first move goes south to clear the adjacent friendly field armies.
    branch = (
        '.if (@esp!=@$t14) { ' + stop("scout_stack") + ' }; '
        '.if (@$t0==1) { '
        + log("SCOUT_CENTER %d %d %d %d %d", f"{x}, {y}, {cx}, {cy}, {selected}")
        + f'.if (({cx}+0n14!={x}) | ({cy}+8!={y})) {{ ' + stop("scout_camera")
        + f' }}; .if ({selected}==0x0ffffffff) {{ r @$t0=2 }} .else {{ r @$t0=3 }} }} '
        '.elsif (@$t0==2) { r @$t0=3 } '
        '.elsif (@$t0==3) { .if ((@$t12==0) & (@$t5==0)) { ' + capture("ordered")
        + ' }; r @$t0=4 } .elsif (@$t0==4) { r @$t5=@$t5+1; '
        '.if (@$t5==2) { r @$t0=0; ' + end_turn + ' } .else { r @$t0=3 } } '
        '.else { ' + stop("scout_phase") + ' }; '
        '.if (@$t0!=0) { '
        + f'.if ((@$t0!=2) & ({selected}!=0)) {{ ' + stop("scout_owner") + ' }; '
        f'r @$t2=(({x}-{cx})*40)+40; r @$t3=(({y}-{cy})*40)+30; '
        '.if (@$t0!=2) { r @$t3=@$t3+80; '
        '.if ((@$t12!=0) | (@$t5!=0)) { r @$t2=@$t2+80 } }; '
        '.if ((@$t2<20) | (@$t2>=0n1674) | (@$t3<10) | (@$t3>=0n1000)) { '
        + stop("scout_offscreen") + ' }; '
        'r esp=@esp-8; ed @esp (@$t19+adf0) (@$t19+b0e5); r eip=@$t19+84a0 }; gc'
    )
    bp(0x40B0E5, branch)
    return ('r @$t1=@$t18+23ee6; r @$t14=@esp; r @$t0=1; r @$t5=0; '
            f'.if ((by(@$t1+4)!=0) | (wo(@$t1+6)!=5) | ({count}!=0) | '
            f'({x}<0n14) | ({y}<8) | ({x}>0n181) | ({y}>0n184)) {{ '
            + stop("scout_start") + ' }')


def _castle(bp, stop, capture, done, run, reveal=False, keep=False):
    _map_reader(bp)
    bp(0x408594, '.if ((@$t15!=1) | (@eax==0) | (@ebp!=by(@$t1)) | '
       '(poi(@esp+54)!=by(@$t1+1))) { ' + stop("castle_tile")
       + ' }; .echo W200_CASTLE_SEEN; r @$t15=2; gc')
    bp(0x4094EB, '.if ((@$t15!=2) | (@eax!=0)) { ' + stop("castle_selection")
       + ' }; .echo W200_CASTLE_SELECTED; r @$t15=3; gc')
    if keep:
        # A Keep opens as a small window on the map, without its own canvas or
        # palette. No generated world starts with one. The home castle borrows
        # the building kind from the click until the window closes.
        bp(0x44120F, '.if ((@$t15==3) & (poi(@$t19+143c80)==@$t1)) { .echo W200_KEEP_OPEN; '
           'r @$t15=4; r @$t4=0 } .elsif (@$t15!=4) { ' + stop("keep_owner")
           + ' }; r @$t4=@$t4+1; .if (@$t4==0n20) { ' + capture("keep")
           + '.echo W200_KEEP_ESCAPE; eb @$t1+4 2; ed @$t19+143c84 1; r @$t15=5 }; gc')
        way_out = (0x4411F9, "KEEP_REPAINT"), (0x41ED00, "KEEP_BACK")
    else:
        bp(0x42239F, '.if ((@$t15!=3) | (poi(@$t19+126a64)!=@$t1) | '
           '(poi(@esp+0n56)!=(@$t19+1ed6f))) { ' + stop("castle_owner")
           + ' }; .echo W200_CASTLE_OVERVIEW; r @$t15=4; gc')
        # Capture while the castle owns its palette. The proxy's palette at process
        # exit will be the restored map palette.
        bp(0x4223CB, '.if (@$t15!=4) { ' + stop("castle_escape") + ' }; '
           + capture("castle", modal=True)
           + 'r @$t4=poi(poi(poi(@$t19+11d57c)+a4)+1c); .if (@$t4==0) { '
           + stop("castle_palette") + ' }; '
           + f'.writemem {(run / "castle-palette.bin").as_posix()} (@$t4+c) L400; '
           '.echo W200_CASTLE_ESCAPE; r eax=1; r @$t15=5; gc')
        way_out = (0x4224B7, "CASTLE_RESTORE"), (0x41ED6F, "CASTLE_BACK")
    for phase, (address, name) in enumerate((*way_out, (0x4094F0, "CASTLE_RETURN")), 5):
        bp(address, f'.if (@$t15!={phase}) {{ ' + stop("castle_return")
           + f' }}; .echo W200_{name}; r @$t15={phase+1}; gc')
    first = '.if (@$t15==0) { ' + capture("start")
    if reveal:
        # Fog hides the partial last row on day one. Reveal and redraw the map
        # so the return has to repaint known ground there.
        first += ('r @$t13=@esp; r @$t15=9; .echo W200_REVEAL_HUMAN; '
                  'r esp=@esp-4; ed @esp (@$t19+b0e0); r eax=0; r eip=@$t19+ed70 } '
                  '.elsif ((@$t15==9) & (@esp==@$t13)) { r @$t15=0n10; '
                  'r esp=@esp-8; ed @esp (@$t19+adf0) (@$t19+b0e0); r eax=1; r eip=@$t19+18700 } '
                  '.elsif ((@$t15==0n10) & (@esp==@$t13)) { ' + capture("revealed"))
    return (first
            + 'r @$t1=@$t18+7c6ea; .if ((by(@$t1+2)!=0) | (by(@$t1+4)!=2) | '
            '(wo(@$t1+10)!=0) | (dwo(@$t19+111b58)!=0x0ffffffff)) { '
            'db @$t1 L12; dd @$t19+111b58 L1; ' + stop("home_castle")
            + ' }; r @$t2=((by(@$t1)-poi(@$t18+222e8))*40)+40; '
            'r @$t3=((by(@$t1+1)-poi(@$t18+222ec))*40)+30; '
            '.if ((@$t2<20) | (@$t2>=0n1674) | (@$t3<10) | (@$t3>=0n1000)) { '
            + stop("castle_offscreen") + ' }; .echo W200_CASTLE_TARGET; ' + 'eb @$t1+4 0; ' * keep +
            'r @$t13=@esp; r @$t15=1; r esp=@esp-8; ed @esp (@$t19+adf0) (@$t19+b0e0); '
            'r eip=@$t19+84a0 } .elsif ((@esp!=@$t13) | (@$t15!=8)) { '
            + stop("castle_dispatch") + ' } .else { ' + capture("returned") + done + ' }; gc')


TACTICAL_EVENTS = ("DECISION", "ENTRY", "PAINT", "COMMAND", "QUESTION",
                   "YES", "RETREAT", "RESULTS", "DISMISS", "RELEASE", "RETURN")


def _tactical(bp, stop, capture, run):
    """Choose retreat for the actual human defender. Do not edit units or the result."""
    # Preserve the interrupted caller including EFLAGS. The two callbacks nest.
    # Neither moves the system mouse or asks the window to process a message.
    def invoke(sp, descriptor, ret, callback):
        return (f'r @$t{sp}=@esp; r esp=@esp-20; '
                'ed @esp @edi @esi @ebp @ebx @edx @ecx @eax @efl; '
                f'r eax={descriptor}; r esp=@esp-4; ed @esp (@$t19+{ret:x}); '
                f'r eip=@$t19+{callback:x}; ')

    def restore(sp):
        return (f'.if ((@esp+20)!=@$t{sp}) {{ ' + stop("callback_stack") + ' }; '
                'r edi=poi(@esp); r esi=poi(@esp+4); r ebp=poi(@esp+8); r ebx=poi(@esp+c); '
                'r edx=poi(@esp+10); r ecx=poi(@esp+14); r eax=poi(@esp+18); '
                'r efl=poi(@esp+1c); r esp=@esp+20; ')

    bp(0x42E9E0, '.if ((@$t7!=3) | (poi(@esp)!=(@$t19+1b14a))) { ' + stop("field_entry")
       + ' }; .echo W200_TACTICAL_ENTRY; r @$t7=4; gc')
    bp(0x42F2FA, '.if (@$t7==4) { .echo W200_TACTICAL_PAINT; r @$t7=5 }; gc')
    bp(0x42D9C0, '.if (@$t7==5) { r eax=1 }; gc')
    field = "poi(@$t19+132048)"
    bp(0x42E501, f'.if ((@$t7!=5) | (poi(@$t19+1202ec)!=0) | ({field}==0)) {{ '
       + stop("command_owner") + ' }; '
       + f'.writemem {(run / "arena-header.bin").as_posix()} {field} L330; '
       + f'.if ((poi({field}+324)==0) | (poi({field}+324)>0n20) | (poi({field}+320)!=7)) {{ '
       + stop("field_size") + ' }; .echo W200_TACTICAL_COMMAND; '
       + capture("arena", modal=True) + 'r @$t7=6; '
       + invoke(3, "@$t19+114c4c", 0x2E53E, 0x2D560) + 'gc')
    bp(0x42DDD7, '.if (@$t7==6) { .if (poi(@esp+0n85)!=(@$t19+2dab0)) { '
       + stop("yes_callback") + ' }; .echo W200_TACTICAL_QUESTION; '
       + capture("retreat", modal=True) + 'r @$t7=7; '
       + invoke(4, "@esp+0n85", 0x2DDD7, 0x2DAB0)
       + '} .elsif (@$t7==7) { ' + restore(4)
       + '.if (poi(@$t19+132080)!=1) { ' + stop("yes_result")
       + ' }; .echo W200_TACTICAL_YES; r @$t7=8; r eax=3; r eip=@$t19+2ddde } '
       + '.else { ' + stop("retreat_state") + ' }; gc')
    bp(0x42E53E, '.if ((@$t7!=8) | (poi(@$t19+132064)!=1)) { ' + stop("retreat_denied")
       + ' }; ' + restore(3) + '.echo W200_TACTICAL_RETREAT; r @$t7=9; gc')
    bp(0x42E5A0, '.if (@$t7!=9) { ' + stop("results")
       + ' }; .echo W200_TACTICAL_RESULTS; r @$t7=0n10; gc')
    bp(0x42F5B1, '.if ((@$t7!=0n11) | (poi(@$t19+132048)!=0)) { ' + stop("field_release")
       + ' }; .echo W200_TACTICAL_RELEASE; r @$t7=0n12; gc')
    bp(0x41B14A, '.if ((@$t7!=0n12) | (poi(@$t19+1202ec)!=1)) { ' + stop("field_return")
       + ' }; .echo W200_TACTICAL_RETURN; r @$t7=0; gc')


def commands(run, ranges, pan=False, turns=0, *, save_slot=None, trace_footer=False,
             resume_slot=None, conquest=False, tactical=False, navigate=False, castle=False,
             scout=False, home=False, slot_menu=False, autoplay=False, reveal=False, keep=False):
    """Use the game image base from the x86 PEB for every breakpoint and address."""
    check(re.fullmatch(r"[a-zA-Z0-9_:/.-]+", run.as_posix()) and ".." not in run.parts,
          "Unsafe debugger output path")
    check(type(turns) is int and 0 <= turns <= 50 and not (turns and pan), "Unsupported route")
    check(not conquest or turns == 50 and save_slot is None, "Invalid conquest parameters")
    check(not tactical or turns and not conquest, "Tactical rehearsal needs a bounded AI turn")
    check(not autoplay or turns and not (tactical or scout or home or castle or slot_menu or navigate),
          "Autoplay requires a separate turn or conquest run")
    check(not scout or turns and not (conquest or tactical), "Scouting needs ordinary AI turns")
    check(not home or scout and resume_slot is not None, "A return order needs a resumed scout")
    check(not navigate or not (pan or turns or save_slot is not None), "Minimap replay must be isolated")
    check(not castle or not (pan or turns or navigate or save_slot is not None or resume_slot is not None),
          "Castle rehearsal requires the new-game view")
    check(castle or not (reveal or keep), "Only the castle rehearsal has a revealed map and a Keep")
    check(not slot_menu or (not any((pan, turns, navigate, castle, scout, tactical, conquest))
                            and type(save_slot) is int and 0 <= save_slot < 10 and save_slot != resume_slot),
          "The slot menu needs its own route and a fresh user slot from 0 to 9")
    check(save_slot is None or (type(save_slot) is int and 0 <= save_slot <= 10 and not pan),
          "Save uses a real turn, without the diagnostic reveal")
    lines = [
        'sxe -c ".echo W200_AV; .exr -1; r; kv; dds @esp L60; lm; q" av',
        'r @$t19=poi(@$peb+8)',
        r'.printf "W200_BASE %08x\n", @$t19',
        r'.printf "WORLD_PID %08x\n", @$tpid',
    ]
    for start, n in ranges.items():
        lines.append(f".writemem {dump_path(run, start).as_posix()} (@$t19+0x{start:x}) L?{n:x}")
    lines.append(".echo W200_INITIAL_SNAPSHOT")
    lines.extend(f"r @$t{number}=0" for number in range(5, 19))

    def bp(va, body):
        lines.append(f'bp (@$t19+0x{va-0x400000:x}) "{body}"')

    def log(message, args):
        return r'.printf \"W200_' + message + r'\\n\", ' + args + '; '

    def stop(message):
        return f".echo W200_FAIL {message}; r; kv; lm; q"

    if trace_footer:
        for va, action in ((0x62EF00, 'r ebx; r ecx; dd @esp Lb'),
                           (0x62EFA8, 'r eax'), (0x62EFBD, 'r eax; r edx'),
                           (0x422907, 'db poi(poi(@$t19+126ef4)+4) L10'),
                           (0x422A37, 'r eax')):
            lines.append(f'bp /1 (@$t19+0x{va-0x400000:x}) ".echo FOOTER_{va:x}; {action}; gc"')

    bp(0x401DDA, 'da poi(@esp+4); da poi(@esp+8); ' + stop("quit"))
    if slot_menu:
        lines.append('r @$t0=0')
    if resume_slot is not None:
        check(type(resume_slot) is int and 0 <= resume_slot <= 10, "Invalid HD resume slot")
    if resume_slot is not None or slot_menu:
        bp(0x444490, log("LOAD_SLOT %d", "@eax") + 'gc')
        # The user may have started from a separate launcher resume slot.
        # Snapshot only the later, explicitly selected in-game reload.
        restore = (f'.if (@$t0==2) {{ .writemem {(run / "restore.state").as_posix()} '
                   f'poi(@$t19+1202e4) L?{world200_menu.STATE_BYTES:x}; }}; ' if slot_menu else '')
        bp(0x4444E9, '.echo W200_RESTORE; ' + restore + 'gc')
        bp(0x44467E, '.echo W200_LOAD_FACTS; gc')
    for va, label in ((0x40141E, "RULES_READY"), (0x401555, "MAP_SETUP"),
                      (0x40155A, "ENTER_SCENARIO"), (0x44B0F5, "SCAN_MAP"),
                      (0x40D330, "MINIMAP"), (0x451EC0, "SEED_FACTS"),
                      (0x44C2A0, "CENTER_VIEW")):
        bp(va, f'.if (@$t18==0) {{ .echo W200_{label} }}; gc')
    if not conquest:
        bp(0x401564, stop("unexpected_exit"))
    # Follow the hidden CDB acquisition bypass used by the repo surface harness.
    for device, start, end in (("MOUSE", 0x47BD66, 0x7BD73), ("KEYBOARD", 0x47BDAE, 0x7BDBF)):
        bp(start, f'.echo W200_BYPASS_{device}; r eax=0; r eip=@$t19+0x{end:x}; gc')
    bp(0x40B660, '.echo W200_PLAY; r @$t18=poi(@$t19+1202e4); gc')
    if not conquest and not slot_menu:
        bp(0x40B9CF, stop("game_over_or_exit"))
    # The single-player banner can block forever on a desktop without devices.
    bp(0x40A943, 'r @$t11=@$t11+1; .if ((@$t11==8) & (@eax==0)) { '
       '.echo W200_BANNER_ACK; r eax=1 }; .if (@$t11>8) { ' + stop("banner") + ' }; gc')
    bp(0x40A9FA, 'r @$t11=0; gc')
    player = "poi(@$t19+1202ec)"
    day = "wo(@$t18+222f6)"
    x, y = "poi(@$t18+222e8)", "poi(@$t18+222ec)"
    owner = "poi(@$t19+1199d8)-@$t19"
    state = log("FRAME player=%d day=%d x=%d y=%d owner=%08x battle=%d width=%d height=%d",
                f"{player}, {day}, {x}, {y}, {owner}, poi(@$t19+132048), "
                "poi(@$t18+222e0), poi(@$t18+222e4)")
    state += (
        '.if ((@$t18==0) | (@$t18!=poi(@$t19+1202e4)) | '
        f'({player}!=0) | ({x}>0n171) | ({y}>0n184) | (poi(@$t18+222e0)!=0n200) | '
        '(poi(@$t18+222e4)!=0n200) | (poi(@$t19+132048)!=0) | '
        '(poi(@$t18+22313)!=1) | (poi(@$t18+228a2)!=0)) { ' + stop("state") + ' }; '
        'r @$t16=poi(poi(@$t19+1202e0)+4); .if (@$t16==0) { ' + stop("pixels") + ' }; '
    )

    def capture(name, *, modal=False):
        stem = (run / name).as_posix()
        header = ('r @$t16=poi(poi(@$t19+1202e0)+4); ' if modal else f'.echo W200_VIEW {name}; ')
        if slot_menu and name in ("start", "returned"):
            header += f'.writemem {stem}.state @$t18 L?{world200_menu.STATE_BYTES:x}; '
        pixels = PIXELS
        if name == "castle":
            header += ('.if ((wo(poi(@$t19+1202e0))!=0n640) | (wo(poi(@$t19+1202e0)+2)!=0n480)) { '
                       'dw poi(@$t19+1202e0) L2; ' + stop("castle_dimensions") + ' }; ')
            pixels = 640 * 480
        return (header + f'.writemem {stem}.indexed8 @$t16 L?{pixels:x}; '
                'r @$t17=poi(@$t19+11d57c); .if (@$t17!=0) { '
                '.if ((wo(@$t19+11d4c0)==0n1920) & (wo(@$t19+11d4c2)==0n1080) & '
                '(poi(@$t17+48)==0n1920) & (poi(@$t17+5c)!=0)) { '
                f'.writemem {stem}-primary.indexed8 poi(@$t17+5c) L?{PIXELS:x}; '
                '} }; ')

    done = '.echo W200_DONE; q'
    if conquest:
        # Observe both predicates, their caller's result and the free-game
        # epilogue. Neither the participants nor the outcome are modified.
        for site, reason, human, ai in ((0x4510E9, "DEFEAT", 0, 1),
                                        (0x45117C, "VICTORY", 1, 0)):
            bp(site, f'.if (({player}!=0) | (@$t5!=0) | (poi(@$t18+222f8)!={human}) | '
               f'(poi(@$t18+22887)!={ai})) {{ ' + stop("winner") + ' }; '
               + log(reason + " day=%d", day) + f'r @$t5={1 + human}; '
               + capture("returned") + 'gc')
        bp(0x40B1B9, '.if (@$t5!=1) { ' + stop("defeat") + ' }; .echo W200_DEFEAT_RETURN; gc')
        bp(0x40B21D, '.if (@$t5!=2) { ' + stop("victory") + ' }; .echo W200_VICTORY_RETURN; gc')
        bp(0x40B9CF, '.if ((@$t5==0) | (poi(@$t19+1202f8)!=1)) { ' + stop("early_exit")
           + ' }; ' + log("RESULT defeat=%d victory=%d", "poi(@$t19+120300), poi(@$t19+120304)")
           + 'gc')
        bp(0x40BA89, '.if ((@ebx!=@ecx) | (wo(@$t18+222f1)!=0xffff) | '
           '(wo(@$t18+222f3)!=0xffff)) { ' + stop("mission") + ' }; .echo W200_FREE_GAME; gc')
        bp(0x40BAAF, '.echo W200_CLEANUP; gc')
        bp(0x401564, done)
        done = stop("conquest_budget")
    if save_slot is not None and not slot_menu:
        # Use the game's own save routine at a human polling boundary. Its
        # register ABI takes EAX=slot, EDX=16-byte label. Stop at its actual
        # caller's return site before any unrelated instruction can run.
        label = " ".join(f"{n:02x}" for n in slot_label(save_slot))
        bp(0x4449A4, '.if ((@$t9==0) | (@esp!=(@$t9-10)) | (@eax!=1)) { '
           + stop("save_return") + ' }; ' + f'.echo W200_SAVED {save_slot}; ' + done)
        done = ('dd @$t18+23ec3 L2; dd @$t18+222f1 L1; '
                '.if ((poi(@$t18+23ec3)!=0) | (poi(@$t18+23ec7)!=0) | '
                '(wo(@$t18+222f1)!=0xffff) | (wo(@$t18+222f3)!=0xffff)) { '
                + stop("save_state") + ' }; '
                f'r @$t9=@esp; r esp=@esp-14; eb @esp+4 {label}; '
                f'ed @esp (@$t19+449a4); r edx=@esp+4; r eax=0n{save_slot}; '
                'r eip=@$t19+443e0')
    if slot_menu:
        body = world200_menu.install(bp, log, stop, capture, done, save_slot)
    elif castle:
        body = _castle(bp, stop, capture, done, run, reveal, keep)
    elif navigate:
        body = _minimap(bp, stop, capture, done)
    elif pan:
        # Capture first, then call RevealAll(player=0) once. Chain the normal
        # tile painter and frame redraw, with a checked ESP on the way back.
        def draw(phase, left, top):
            return (f'r @$t15={phase}; ed @$t18+222e8 0n{left}; ed @$t18+222ec 0n{top}; '
                    'r esp=@esp-8; ed @esp (@$t19+0xadf0); ed @esp+4 (@$t19+0xb0e0); '
                    'r eax=1; r eip=@$t19+18700')
        body = (
            '.if (@$t15==0) { ' + capture("start") +
            'r @$t13=@esp; r @$t15=1; .echo W200_REVEAL_HUMAN; '
            'r esp=@esp-4; ed @esp (@$t19+0xb0e0); r eax=0; r eip=@$t19+0xed70 } '
            '.elsif (@esp!=@$t13) { ' + stop("pan_stack") + ' } '
            '.elsif (@$t15==1) { ' + draw(2, 85, 92) + ' } '
            '.elsif (@$t15==2) { ' + capture("crossing") + draw(3, 171, 184) + ' } '
            '.else { ' + capture("far") + done + ' }; gc'
        )
    elif turns:
        pair = f"{player}, {day}"
        # This single-caller event asks whether to accept a marriage proposal.
        # Set the same two result fields as the negative callback at 00446460.
        # The dialog itself and all event processing remain active in the game.
        bp(0x44724F, '.if ((poi(@esp+0xdc)-@$t19!=0x5097d) | '
           f'({player}!=0) | (poi(@$t19+143d54)!=0)) {{ ' + stop("proposal") + ' }; '
           + log("DECLINE_PROPOSAL player=%d day=%d", pair)
           + 'ed @$t19+143d54 1; ed @$t19+143d58 0; gc')
        # A castle warning can block the human turn before the first map
        # paint. A unit with zero morale can also leave during day rollover.
        warning = "poi(@esp+34)-@$t19"
        # Only a finished game calls this window from the added code, to name the
        # result. Keep the picture and the text, then answer it like a click.
        result = (f'.if (@$t5==0) {{ ' + stop("ending") + ' }; .if (@$t4==0) { r @$t4=1; '
                  + log("ENDING player=%d day=%d", pair) + capture("ending", modal=True)
                  + f'.writemem {(run / "ending-text.bin").as_posix()} poi(@esp+8) L?{TEXT_BYTES:x}; }}; r eax=1; gc '
                  if conquest else stop("game_over_or_exit"))
        finished = f'.if ({warning}>0x0ec000) {{ {result} }} .else {{ '
        dismissal = ('.if ((' + warning + '==0x2f4e1) & (@$t7==0n10)) { '
                     '.echo W200_TACTICAL_DISMISS; r @$t7=0n11; r eax=1 } .else { '
                     if tactical else '')
        bp(0x445424, finished + dismissal + f'.if ((({warning}!=0x45974) & ({warning}!=0x45a05) & '
           f'({warning}!=0x11748)) | '
           f'({player}!=0) | (@$t8>=0n5000)) {{ da poi(@esp+8); ' + stop("notice") + ' }; '
           + log("NOTICE_ACK caller=%08x player=%d day=%d", f"{warning}, {pair}")
           + 'r @$t8=@$t8+1; r eax=1; ' + ('}; ' if tactical else '') + 'gc }')
        # A castle that the human side has finished asks for its name while the
        # day changes. Press its Done button inside the window's own loop, after
        # the game has painted it, and keep the name that the game proposes.
        bp(0x445F64, f'.if ((poi(@esp+4c)-@$t19!=0x1e3da) | ({player}!=0)) {{ '
           + stop("castle_name") + ' }; ' + log("CASTLE_NAME player=%d day=%d", pair)
           + capture("castle-name", modal=True) + 'ed @$t19+143d54 1; gc')
        # A player can be attacked during the opposing turn. Branch into
        # the game's second button after it has painted the command dialog.
        # Combat effects, strength and the result remain entirely native.
        caller = "poi(@esp+134)-@$t19"
        decision = (log("AUTO_DECISION caller=%08x player=%d day=%d", f"{caller}, {pair}")
                    + '.if (@$t6==0) { ' + capture("decision", modal=True)
                    + 'r @$t6=1 }; r @$t7=1; r eip=@$t19+1cf48; ')
        if tactical:
            _tactical(bp, stop, capture, run)
            decision = (f'.if ((@$t6==0) & ({caller}==0x1b043) & ({player}==1)) {{ '
                        '.echo W200_TACTICAL_DECISION; ' + capture("decision", modal=True)
                        + 'r @$t6=1; r @$t7=3; r eip=@$t19+1d010 } .else { ' + decision + '}; ')
        bp(0x41CE7A, f'.if ((({caller}!=0x1b043) & ({caller}!=0x1ba67)) | '
           '(@$t7!=0)) { ' + stop("combat_caller") + ' }; ' + decision + 'gc')
        for entry in (0x41B3DB, 0x41BE69):
            bp(entry, '.if (@$t7==1) { ' + log("AUTO_CALL player=%d day=%d", pair)
               + 'r @$t7=2 }; gc')
            bp(entry + 5, '.if (@$t7==2) { ' + log("AUTO_RETURN player=%d day=%d", pair)
               + 'r @$t7=0 }; gc')
        bp(0x40B8C3, log("ADVANCE player=%d day=%d", pair) + 'gc')
        bp(0x40B8C8, log("NEXT player=%d day=%d", pair) + 'gc')
        bp(0x40B9BE, log("AI_CALL player=%d day=%d", pair) + 'r @$t13=@esp; gc')
        bp(0x40B9C3, log("AI_RETURN player=%d day=%d", pair) +
           '.if (@esp!=@$t13) { ' + stop("ai_stack") + ' }; r @$t12=@$t12+1; gc')
        end_turn = log("END_TURN player=%d day=%d", pair) + 'r @$t10=@$t10+1; ed @$t19+1202fc 1'
        finish = f'@$t12==0n{turns}'
        if autoplay:
            # A treasure that the delegated side digs up opens a window that
            # waits for a click. Answer it inside its own loop, after the game
            # has painted it. The computer opponent never gets this window.
            bp(0x440093, f'.if ((poi(@esp+28)-@$t19!=0x43d19) | ({player}!=0)) {{ '
               + stop("treasure") + ' }; ' + log("TREASURE_ACK player=%d day=%d", pair)
               + capture("treasure", modal=True) + 'r eax=1; gc')
            # Delegate the human side's orders once per ordinary turn. Preserve
            # the real player flags, world state and both native win predicates.
            # Inspect the stack after six pushes and 0xc8 bytes of locals.
            bp(0x451F7C, f'.if ({player}==0) {{ '
               '.if ((@esp+e4!=@$t14) | (poi(@esp+e0)!=@$t19+b0e5)) { ' + stop("delegate_stack")
               + ' }; ' + log("DELEGATE_CALL player=%d day=%d", pair) + '}; gc')
            bp(0x45215B, f'.if ({player}==0) {{ '
               '.if ((@esp+4!=@$t14) | (poi(@esp)!=@$t19+b0e5)) { ' + stop("delegate_return")
               + ' }; ' + log("DELEGATE_RETURN player=%d day=%d", pair) + '}; gc')
            bp(0x40B0E5, f'.if ((@esp!=@$t14) | ({player}!=0) | (poi(@$t18+22313)!=1) | '
               '(poi(@$t18+228a2)!=0) | (@$t7!=0)) { ' + stop("delegate_flags")
               + ' }; ' + end_turn + '; gc')
            action = 'r @$t14=@esp; r esp=@esp-4; ed @esp (@$t19+b0e5); r eip=@$t19+51f70'
        elif home:
            import world200_home
            _map_reader(bp, during_orders=True)
            action = world200_home.install(bp, log, stop, capture, end_turn)
            finish = f'({finish}) | (@$t5==1)'
        else:
            action = _scout(bp, log, stop, capture, end_turn) if scout else end_turn
        body = (
            f'.if ({finish}) {{ ' + capture("returned") + done + ' } .else { '
            '.if (@$t15==0) { ' + capture("start") + 'r @$t15=1 }; '
            f'.if ((@$t10>0n{turns}) | (poi(@$t19+1202fc)!=0) | (poi(@$t19+1202f8)!=0)) {{ '
            + stop("turn") + ' }; '
            + action + ' }; gc'
        )
    else:
        body = capture("start") + done + ('; gc' if save_slot is not None else '')
    bp(0x40B0E0, state + body)
    lines += ["g", ""]
    check(max(map(len, lines)) < 4000, "Debugger command too long")
    return "\r\n".join(lines).encode("ascii")


def slot_label(slot, slot_menu=False):
    if slot_menu:
        return world200_menu.LABEL
    return f"World200 #{slot}".encode("ascii").ljust(16, b"\x00")


def scout_orders(events, day, first, previous, *, legacy=False):
    """Require selection or retention, true visibility, planned coordinates and spent AP."""
    def read(prefix, count):
        check(events and events[0].startswith(prefix + " "), "Missing scout " + prefix)
        parts = events.pop(0).split()[1:]
        check(len(parts) == count and all(re.fullmatch(r"-?\d+", part) for part in parts),
              "Unexpected scout fields")
        return tuple(map(int, parts))

    def expect(*entries):
        check(events[:len(entries)] == list(entries), "Unexpected scout tile or order")
        del events[:len(entries)]

    x, y, left, top, selected = read("SCOUT_CENTER", 5)
    check((left, top) == (x-14, y-8) and 0 <= left <= 171 and 0 <= top <= 184
          and selected in (-1, 0) and (not previous or previous[-1]["to"] == [x, y]),
          "Unexpected scout position or owner")
    if selected == -1:
        # 0040F0D6 returns -1 for a directly revealed tile. Other values
        # include partial neighbouring silhouettes.
        expect(f"SCOUT_SEEN {x} {y} -1", "SCOUT_PICK")
    for i in range(2):
        tx, ty = x + (0 if first and i == 0 else 2), y + 2
        visible = f"SCOUT_SEEN {tx} {ty} -1"
        expect(visible, f"SCOUT_PLAN {x} {y} {tx} {ty}")
        if first and i == 0:
            expect("VIEW ordered")
        expect(visible)
        path = []
        if not legacy:
            length, *records = read("SCOUT_PATH", 5)
            check(2 <= length <= 4, "Unexpected short order length")
            px, py, spent = x, y, 0
            visited = {(px, py)}
            for record in reversed(records[:length]):
                sx, sy, cost = record & 255, (record >> 8) & 255, record >> 16
                check(0 <= sx < 200 and 0 <= sy < 200 and (sx, sy) not in visited
                      and max(abs(px-sx), abs(py-sy)) == 1 and spent < cost <= 255,
                      "Invalid queued scout step")
                path.append([sx, sy, cost])
                visited.add((sx, sy))
                px, py, spent = sx, sy, cost
            check((px, py) == (tx, ty), "Wrong queued scout destination")
        ax, ay, before = read("SCOUT_CONFIRM", 3)
        bx, by, after, count = read("SCOUT_ARRIVE", 4)
        check((ax, ay, bx, by) == (x, y, tx, ty) and count == 0 and 0 <= after < before <= 255
              and (i == 0 or previous[-1]["ap_after"] == before), "Scout did not execute its order")
        order = dict(day=day, start=[x, y], to=[tx, ty], ap_before=before, ap_after=after)
        if path:
            check(before - after == path[-1][2], "Scout spent points differ from the queued cost")
            order["path"] = path
        previous.append(order)
        x, y = tx, ty


def observations(log, pan, turns, *, save_slot=None, resume_slot=None, conquest=False,
                 tactical=False, navigate=False, castle=False, scout=False, home=False,
                 legacy_scout=False, slot_menu=False, autoplay=False, reveal=False, keep=False,
                 silent_end=False):
    """Compare every native transition, including the day-zero no-op in PlayGame."""
    markers = [line.rstrip()[5:] for line in log.splitlines() if line.startswith("W200_")]
    check(markers and re.fullmatch(r"BASE [0-9a-fA-F]{8}", markers[0])
          and markers[1:2] == ["INITIAL_SNAPSHOT"] and markers.count("PLAY") == 1 + int(slot_menu)
          and markers[-1:] == ["DONE"] and markers.count("DONE") == 1,
          "Incomplete debugger route")
    events, frames, views, proposals, notices, combat = [], [], [], [], [], []
    field_events, desertions, treasures, names = [], [], [], []
    startup = [m for m in markers[2:markers.index("PLAY")] if m not in {
        "BYPASS_MOUSE", "BYPASS_KEYBOARD"}]
    boot = ["RULES_READY", "MAP_SETUP", "ENTER_SCENARIO"]
    boot.extend(["SCAN_MAP", "MINIMAP", "SEED_FACTS", "CENTER_VIEW"] if resume_slot is None
                else [f"LOAD_SLOT {resume_slot}", "RESTORE", "LOAD_FACTS", "MINIMAP"])
    check(startup == boot, "Unexpected game startup")
    for marker in markers[markers.index("PLAY") + 1:-1]:
        if slot_menu and marker == "PLAY":
            events.append("MENU_RESTART")
            continue
        if marker in {"BYPASS_MOUSE", "BYPASS_KEYBOARD", "BANNER_ACK", "PLAY"}:
            continue
        if marker.startswith("FRAME "):
            match = re.fullmatch(r"FRAME player=0 day=(\d+) x=(\d+) y=(\d+) owner=0000ad40 "
                                 r"battle=0 width=200 height=200", marker, re.I)
            check(match, f"Unexpected ordinary map state {marker}")
            day, x, y = map(int, match.groups())
            check(x <= 171 and y <= 184, "Camera out of bounds")
            frames.append((day, x, y))
            events.append(f"FRAME {day}")
        elif marker.startswith("VIEW "):
            views.append(marker[5:])
            events.append(marker)
        elif marker.startswith("DECLINE_PROPOSAL "):
            check(turns and frames and events[-1:] == [f"ADVANCE player=1 day={frames[-1][0]}"]
                  and marker == f"DECLINE_PROPOSAL player=0 day={frames[-1][0]+1}"
                  and marker not in proposals, "Unexpected proposal response")
            proposals.append(marker)
        elif marker.startswith("NOTICE_ACK caller=00011748 "):
            check(turns and frames and events[-1:] == [f"ADVANCE player=1 day={frames[-1][0]}"]
                  and marker == f"NOTICE_ACK caller=00011748 player=0 day={frames[-1][0]+1}",
                  "Unexpected desertion notice")
            desertions.append(marker)
        elif marker.startswith("NOTICE_ACK "):
            notice = re.fullmatch(r"NOTICE_ACK caller=00045(?:974|a05) player=0 day=(\d+)",
                                  marker, re.I)
            check(turns and notice and events[-1:] == [f"NEXT player=0 day={notice[1]}"],
                  "Unexpected castle warning")
            notices.append(marker)
        elif marker.startswith("CASTLE_NAME "):
            check(turns and frames and events[-1:] == [f"ADVANCE player=1 day={frames[-1][0]}"]
                  and marker == f"CASTLE_NAME player=0 day={frames[-1][0]+1}",
                  "Unexpected castle name window")
            names.append(marker)
        elif marker.startswith("TREASURE_ACK "):
            check(autoplay and frames and len(combat) % 3 == 0
                  and events[-1:] == [f"DELEGATE_CALL player=0 day={frames[-1][0]}"]
                  and marker == f"TREASURE_ACK player=0 day={frames[-1][0]}",
                  "Unexpected treasure window")
            treasures.append(marker)
        elif marker.startswith("TACTICAL_"):
            check(tactical and turns and frames and events[-1:] == [f"AI_CALL player=1 day={frames[-1][0]}"]
                  and not combat, "Unexpected tactical battle outside the first AI attack")
            field_events.append(marker.removeprefix("TACTICAL_"))
        elif marker.startswith("AUTO_"):
            check(turns and frames, "Unexpected battle outside gameplay")
            active = "DELEGATE" if autoplay and events[-1:] == [f"DELEGATE_CALL player=0 day={frames[-1][0]}"] else "AI"
            side = int(active == "AI")
            check(events[-1:] == [f"{active}_CALL player={side} day={frames[-1][0]}"],
                  "Unexpected battle outside an automated turn")
            phase = len(combat) % 3
            action = (r"DECISION caller=0001b(?:043|a67)", "CALL", "RETURN")[phase]
            check(re.fullmatch(rf"AUTO_{action} player={side} day={frames[-1][0]}", marker, re.I),
                  "Automatic combat did not follow its native route")
            combat.append(marker)
        else:
            check(len(combat) % 3 == 0, "Incomplete combat before the next game event")
            check(not field_events or tuple(field_events) == TACTICAL_EVENTS, "Incomplete field battle")
            events.append(marker)
    check(tuple(field_events) == (TACTICAL_EVENTS if tactical else ()), "Unexpected tactical battle route")
    check(frames and tuple(views) == requested_views(pan, turns, navigate, castle, scout, slot_menu,
                                                     reveal, keep), "Missing surface markers")
    orders = []
    outcome = None
    day = frames[0][0]
    expected = [f"FRAME {day}", "VIEW start"]
    if slot_menu:
        check(type(save_slot) is int and 0 <= save_slot < 10 and save_slot != resume_slot,
              "Unexpected dialog slot")
        expected.extend((*world200_menu.events(save_slot), f"FRAME {day}", "VIEW returned"))
        check(frames == [frames[0], frames[0]], "In-game reload changed day or camera")
    elif castle:
        if reveal:
            expected.extend(("REVEAL_HUMAN", f"FRAME {day}", f"FRAME {day}", "VIEW revealed"))
        expected.extend((*(KEEP_EVENTS if keep else CASTLE_EVENTS), f"FRAME {day}", "VIEW returned"))
        check(set(frames) == {frames[0]}, "Castle returned to another camera or day")
    elif navigate:
        expected.extend(("REVEAL_HUMAN", f"FRAME {day}"))
        positions = [frames[0], frames[0]]
        for x, y, name in MINIMAP_POINTS:
            expected.extend((f"MAP_POINT {x} {y}", f"FRAME {day}"))
            if name:
                positions.append((day, min(max(x - 14, 0), 171), min(max(y - 8, 0), 184)))
                expected.append(f"VIEW {name}")
            else:
                positions.append(positions[-1])
        check(frames == positions, "Minimap accepted a border or computed the wrong camera")
    elif pan:
        expected.extend(("REVEAL_HUMAN", f"FRAME {day}", f"FRAME {day}", "VIEW crossing",
                         f"FRAME {day}", "VIEW far"))
        check(frames[-2:] == [(day, 85, 92), (day, 171, 184)], "Incorrect camera probes")
    elif turns:
        advances = len(frames) - 1 if conquest or home else turns + int(day == 0)
        check(not conquest or 0 < advances < turns, "Conquest did not finish in time")
        for _ in range(advances):
            if autoplay:
                expected.extend((f"DELEGATE_CALL player=0 day={day}", f"DELEGATE_RETURN player=0 day={day}"))
            if scout:
                # Leave the surrounding frame and AI event order for the common verifier.
                sequence = events[len(expected):]
                if home:
                    import world200_home
                    world200_home.order(sequence, day, orders)
                else:
                    scout_orders(sequence, day, not orders, orders, legacy=legacy_scout)
                events[len(expected):] = sequence
            expected.extend((f"END_TURN player=0 day={day}", f"ADVANCE player=0 day={day}",
                             f"NEXT player=1 day={day}"))
            if day != 0:
                expected.extend((f"AI_CALL player=1 day={day}", f"AI_RETURN player=1 day={day}"))
            expected.extend((f"ADVANCE player=1 day={day}", f"NEXT player=0 day={day+1}",
                             f"FRAME {day+1}"))
            day += 1
        if home:
            check(orders and 0 < advances <= turns and (advances == turns or not orders[-1]["remaining"]),
                  "Return order stopped early")
        if conquest:
            outcome = "VICTORY" if f"VICTORY day={day}" in events else "DEFEAT"
            score = "defeat=0 victory=1" if outcome == "VICTORY" else "defeat=1 victory=0"
            if autoplay:
                expected.extend((f"DELEGATE_CALL player=0 day={day}", f"DELEGATE_RETURN player=0 day={day}"))
            expected.extend((f"END_TURN player=0 day={day}", f"{outcome} day={day}", "VIEW returned",
                             *(() if silent_end else (f"ENDING player=0 day={day}",)),
                             f"{outcome}_RETURN", f"RESULT {score}", "FREE_GAME", "CLEANUP"))
        else:
            expected.append("VIEW returned")
    if save_slot is not None and not slot_menu:
        expected.append(f"SAVED {save_slot}")
    check(events == expected and len(combat) % 3 == 0,
          "Unexpected event order, day progression or AI dispatch")
    return dict(frames=frames, ai_returns=sum(m.startswith("AI_RETURN ") for m in events),
                delegated_turns=sum(m.startswith("DELEGATE_RETURN ") for m in events),
                end_turns=sum(m.startswith("END_TURN ") for m in events),
                banner_acks=markers.count("BANNER_ACK"), declined_proposals=proposals,
                castle_warnings=notices, desertions=desertions, treasures=treasures, castle_names=names,
                castle_return=castle, combat=combat, tactical=field_events,
                views=views, human_outcome=outcome, scout_orders=orders)


def ending_text(run, outcome):
    """Compare the text that the game showed with the texts of this result. Return its language."""
    raw = plain(run / "ending-text.bin").read_bytes()
    rows = texts(outcome.lower())
    check(len(raw) == TEXT_BYTES and rows.find(raw) % TEXT_BYTES == 0,
          "The end message does not name this result")
    return ("pl", "en", "de")[rows.find(raw) // TEXT_BYTES]


def arena_size(run):
    """Recount the native field at 0042EE36 from the first tile of each column."""
    header = plain(run / "arena-header.bin").read_bytes()
    check(len(header) == 0x330, "Incomplete field header")
    expected = next((x for x in range(20) if header[x*40:x*40+2] == b"\xff\xff"), 20)
    rows, columns, left, top = struct.unpack_from("<4I", header, 0x320)
    check(1 <= expected == columns <= 20 and (rows, left, top) == (7, 0, 0),
          "Native arena extent or scroll does not match the loaded field")
    return dict(columns=columns, rows=rows, scroll=[left, top], header_sha256=digest(header))


def menu_state(run, slot):
    states = {}
    for name in ("start", "restore", "returned"):
        path = plain(run / (name + ".state"))
        check(path.stat().st_size == world200_menu.STATE_BYTES, "Incomplete native state")
        states[name] = path.read_bytes()
    path = plain(run / "world200" / f"{slot}.bin")
    check(path.stat().st_size == world200_menu.SLOT_BYTES, "Incomplete native slot")
    data = path.read_bytes()
    comparison = world200_menu.compare_states(data, **states)
    return dict(**comparison, slot_sha256=digest(data),
                state_sha256={k: digest(v) for k, v in states.items()})


def saved_turn(run, slot, seed, revision, slot_menu=False):
    from src.world200.live_slots import read_slot
    from src.world200.persistence import load_save, save_atomic

    snapshot = read_slot(run / "world200", slot)
    check(snapshot.label == slot_label(slot, slot_menu) and snapshot.seed == seed, "Saved turn identity changed")
    check(snapshot.generator_revision == revision, "Saved turn generator revision changed")
    path = run / f"{slot}.chdsav"
    save_atomic(path, snapshot)
    check(load_save(path) == snapshot, "Saved turn did not round-trip exactly")
    return dict(slot=slot, path=str(path), sha256=file_sha(path), route_count=len(snapshot.routes),
                generator_revision=revision, bytes=path.stat().st_size)


def loaded_image(run, image, meta, ranges, log):
    from src.world200.candidate import verify_loaded

    bases = re.findall(r"^W200_BASE ([0-9a-fA-F]{8})\s*$", log, re.M)
    check(len(bases) == 1, "Missing or ambiguous initial loader base")
    dumps = {}
    for start, n in ranges.items():
        path = plain(dump_path(run, start))
        check(path.stat().st_size == n, f"Unexpected mapped bytes at RVA {start:08x}")
        dumps[start] = path.read_bytes()
    return verify_loaded(image, meta, int(bases[0], 16), dumps)


def previews(run, views):
    from PIL import Image
    from hd_layout_asset_composition import RESOURCE_SHA256, resource_member

    archive = plain(run / "DATA/minimum.res").read_bytes()
    check(digest(archive) == RESOURCE_SHA256, "Map palette archive changed")
    map_palette = resource_member(archive, "MAP.PAL")[8:]
    captures = {}
    for view in views:
        palette = map_palette
        if view == "castle":
            entries = plain(run / "castle-palette.bin").read_bytes()
            check(len(entries) == 1024, "Missing castle palette entries")
            palette = b"".join(entries[i:i+3] for i in range(0, 1024, 4))
        for stem in (view, view + "-primary"):
            path = run / (stem + ".indexed8")
            size = (640, 480) if stem == "castle" else SIZE
            if not path.is_file() or path.stat().st_size != size[0] * size[1]:
                continue
            raw = plain(path).read_bytes()
            image = Image.frombytes("P", size, raw)
            image.putpalette(palette)
            png = run / (stem + ".png")
            with png.open("xb") as stream:
                image.save(stream, format="PNG")
            captures[stem] = dict(indexed8_sha256=digest(raw), png_sha256=file_sha(png),
                                  colors=len(set(raw)), preview=str(png))
    return captures


def timeout_stack(run, job):
    """Sample only the game child in our own private job before teardown."""
    import ctypes as c
    from ctypes import wintypes as w
    from owned_hidden_process import OwnedHiddenProcess

    class ProcessList(c.Structure):
        _fields_ = [("count", w.DWORD), ("listed", w.DWORD), ("pids", c.c_size_t * 4)]

    members = ProcessList()
    kernel = job._api.kernel
    # JobObjectBasicProcessIdList. Refuse an ambiguous process tree.
    check(kernel.QueryInformationJobObject(job._job, 3, c.byref(members),
                                           c.sizeof(members), None), "No job process list")
    children = set(members.pids[:members.listed]) - {job.pid}
    # Windows may add a console host. Select only CDB's actual debuggee.
    prefix = (run / "session.log").read_bytes()[:32768].decode("ascii", "ignore")
    match = re.findall(r"^WORLD_PID ([0-9a-f]{8})\s*$", prefix, re.I | re.M)
    check(len(match) == 1, "Missing initial debuggee identity")
    child = int(match[0], 16)
    check(members.count == members.listed and child in children,
          f"Unexpected test job ({members.count} processes, {members.listed} listed)")
    kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel.OpenProcess.restype = w.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD)]
    handle = kernel.OpenProcess(0x1000, False, child)
    check(handle, "Timed-out child exited")
    try:
        name, size = c.create_unicode_buffer(32768), w.DWORD(32768)
        check(kernel.QueryFullProcessImageNameW(handle, 0, name, c.byref(size))
              and Path(name.value) == run / EXE, "Unexpected timed-out child")
        verify_file(CDB, CDB_SHA)
        out = run / "timeout-stack.txt"
        argv = [CDB, "-pv", "-p", str(child), "-c", "~0s; r; dds @esp L180; kv; lm; q"]
        with out.open("xb") as stream:
            with OwnedHiddenProcess(argv, run, dict(os.environ), stream) as reader:
                status = reader.wait(25)
        return dict(sample=out.name, sha256=file_sha(out), exit_code=status, cleanup=reader.cleanup)
    finally:
        job._api.close_handle(handle)


def session(run, result, image, meta, ranges, rows, script, args):
    from owned_hidden_process import OwnedHiddenProcess

    views = requested_views(args.pan, args.turns, args.navigate, args.castle, args.scout, args.slot_menu,
                            args.reveal, args.keep)
    result["asset_identity"] = stage_assets(rows, run)
    if args.resume_save:
        from src.world200.live_slots import stage_slot
        from src.world200.persistence import load_save

        payload = load_save(args.resume_save)
        check(file_sha(args.resume_save) == result["resume_sha256"] and payload.seed == meta["seed"]
              and payload.generator_revision == result["generator_revision"],
              "Resume save differs from the preflight or candidate seed")
        stage_slot(run / "world200", meta["resume_slot"], payload)
    write(run / EXE, image)
    write(run / "ddraw.dll", PROXY.read_bytes())
    write(run / "session.cdb", script)
    refs = {CDB: CDB_SHA, run / EXE: args.sha256, run / "ddraw.dll": PROXY_SHA,
            run / "session.cdb": digest(script), run.parent / EXE: args.sha256,
            run.parent / "world200.json": result["manifest_sha256"]}
    before = {str(path): verify_file(path, expected) for path, expected in refs.items()}
    result["launch_identity"] = before
    result["before_launch"] = reserve(result["capture_budget"])
    argv = [CDB, "-hd", "-logo", run / "session.log", "-cf", run / "session.cdb", run / EXE]
    job = None
    try:
        with (run / "stdout.txt").open("xb") as stream:
            with OwnedHiddenProcess(argv, run, dict(os.environ), stream) as job:
                try:
                    result["exit_code"] = job.wait(result["timeout_seconds"])
                except subprocess.TimeoutExpired:
                    result["timed_out"] = True
                    result["errors"].append("Hidden game exceeded its deadline")
                    try:
                        result["timeout_stack"] = timeout_stack(run, job)
                    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as error:
                        result["errors"].append(f"Timeout diagnostics - {error}")
    finally:
        if job is not None:
            result["cleanup"] = job.cleanup
    log_file = run / "session.log"
    if log_file.exists():
        check(plain(log_file).stat().st_size <= 128 * 1024**2, "Debugger log too large")
        result["log_sha256"] = file_sha(log_file)
        log = log_file.read_text(encoding="utf-8", errors="replace")
        result["markers"] = [s for s in log.splitlines() if s.startswith("W200_")]
    else:
        log = ""
    # Retain diagnostic previews and independent gate results even if one fails.
    def gate(key, action):
        try:
            result[key] = action()
        except (ValueError, KeyError, OSError, TypeError) as error:
            result["errors"].append(f"{key} - {error}")

    gate("loaded", lambda: loaded_image(run, image, meta, ranges, log))
    gate("captures", lambda: previews(run, views))
    if args.tactical:
        gate("arena", lambda: arena_size(run))
    if args.castle and not args.keep:
        gate("castle_captures", lambda: previews(run, ("castle",)))
        gate("castle_palette_sha256", lambda: file_sha(run / "castle-palette.bin"))
    if args.slot_menu:
        gate("menu_captures", lambda: previews(run, world200_menu.CAPTURES))
        gate("menu_state", lambda: menu_state(run, args.save_slot))
    modals = ("decision", "arena", "retreat") if args.tactical else tuple(
        name for name in ("decision", "treasure", "castle-name", "ending") if (run / f"{name}.indexed8").exists())
    if modals:
        gate("modal_captures", lambda: previews(run, modals))
    gate("route", lambda: observations(log, args.pan, args.turns, save_slot=args.save_slot,
                                       resume_slot=meta["resume_slot"], conquest=args.until_conquest,
                                       tactical=args.tactical, navigate=args.navigate, castle=args.castle,
                                       scout=args.scout, home=args.return_home, slot_menu=args.slot_menu,
                                       autoplay=args.autoplay, reveal=args.reveal, keep=args.keep))
    if args.until_conquest:
        gate("ending_language", lambda: ending_text(run, result["route"]["human_outcome"]))
    if args.save_slot is not None:
        gate("saved_turn", lambda: saved_turn(run, args.save_slot, meta["seed"], result["generator_revision"],
                                             args.slot_menu))
    proxy_log = plain(run / "ddraw_surfdump_proxy.log").read_text(encoding="ascii", errors="replace")
    check("loaded present_enabled=0" in proxy_log and "present_enabled=1" not in proxy_log,
          "Missing non-presenting proxy confirmation")
    check({str(path): verify_file(path, expected) for path, expected in refs.items()} == before,
          "Launch files changed")
    check(verify_inputs(rows, run) == result["asset_identity"], "Private archives changed")
    check(result.get("exit_code") == 0 and result.get("cleanup") == HEALTHY, "Job did not exit cleanly")
    check(all(result.get("captures", {}).get(k, {}).get("colors", 0) > 1 for k in views),
          "Missing or uniform indexed surface")
    if args.tactical:
        check(all(result.get("modal_captures", {}).get(k, {}).get("colors", 0) > 1 for k in modals),
              "Missing or uniform tactical modal")
    if args.slot_menu:
        check(all(result.get("menu_captures", {}).get(k + suffix, {}).get("colors", 0) > 1
                  for k in world200_menu.CAPTURES for suffix in ("", "-primary")), "Missing slot display")
    if args.castle and not args.keep:
        check(all(result.get("castle_captures", {}).get(k, {}).get("colors", 0) > 1
                  for k in ("castle", "castle-primary")), "Missing or uniform castle surface")
    check(not re.search(r"syntax error|unable to read memory|couldn.t resolve|^W200_(FAIL|AV)",
                        log, re.I | re.M), "Debugger reported an error")
    result["passed"] = not result["errors"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha256", required=True, help="Full expected World200 executable digest")
    parser.add_argument("--run", required=True, help="Fresh session name beneath the candidate folder")
    route = parser.add_mutually_exclusive_group()
    route.add_argument("--pan", action="store_true", help="Reveal and redraw center and southeast views")
    route.add_argument("--castle", action="store_true", help="Select the human castle and return to the map")
    route.add_argument("--slot-menu", action="store_true", help="Name, save and reload a turn through the dialogs")
    route.add_argument("--navigate", action="store_true",
                       help="Replay native minimap handling at the center, borders and four corners")
    route.add_argument("--until-conquest", action="store_true",
                       help="Require a native free-game outcome, within 50 rounds")
    route.add_argument("--turns", type=int, choices=range(1, 51), metavar="N", default=0,
                       help="Number of complete native AI turns required (1..50)")
    parser.add_argument("--reveal", action="store_true",
                        help="Reveal the map before --castle, to check the partial last row on return")
    parser.add_argument("--keep", action="store_true",
                        help="Open the --castle building as a Keep, a small window on the map")
    parser.add_argument("--save-slot", type=int, choices=range(11), help="Save the final human turn")
    parser.add_argument("--autoplay", action="store_true",
                        help="Ask the game's AI to choose human-side orders on each turn")
    parser.add_argument("--tactical", action="store_true",
                        help="Require a human defensive field battle and native retreat during --turns")
    parser.add_argument("--scout", action="store_true",
                        help="Use native map selection, planning and movement before each AI turn")
    parser.add_argument("--return-home", action="store_true",
                        help="Return a resumed scout to its starting tile, stopping on arrival or --turns")
    parser.add_argument("--resume-save", type=Path, help="Stage a verified HD save for a resume build")
    parser.add_argument("--trace-footer", action="store_true", help="Record the first tooltip blits")
    parser.add_argument("--timeout", type=int, help="Seconds, 1..3600")
    parser.add_argument("--execute", action="store_true", help="Run the hidden job after preflight")
    args = parser.parse_args()
    if args.slot_menu and args.save_slot is None:
        args.save_slot = 3
    if args.return_home:
        args.scout = True
    if args.until_conquest:
        args.turns = 50
    args.sha256 = args.sha256.lower()
    check(re.fullmatch(r"[a-f0-9]{64}", args.sha256), "Invalid SHA-256")
    check(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}", args.run), "Unsafe run name")
    check(args.timeout is None or 1 <= args.timeout <= 3600, "Invalid timeout")
    folder = ROOT / args.sha256[:12]
    run = folder / args.run
    check(not run.exists() and not run.is_reserved(), "Choose a fresh run name")
    image, meta, manifest_sha, ranges = candidate(folder, args.sha256)
    check((meta["resume_slot"] is None) == (args.resume_save is None),
          "Resume candidates require exactly one HD save, new games require none")
    resume_sha = None
    revision = meta["generator_revision"]
    if args.resume_save:
        from src.world200.persistence import load_save

        restored = load_save(plain(args.resume_save))
        check(restored.seed == meta["seed"], "Mismatched World200 seed")
        revision = restored.generator_revision
        resume_sha = file_sha(args.resume_save)
    script = commands(run, ranges, args.pan, args.turns, save_slot=args.save_slot,
                      trace_footer=args.trace_footer, resume_slot=meta["resume_slot"],
                      conquest=args.until_conquest, tactical=args.tactical, navigate=args.navigate,
                      castle=args.castle, scout=args.scout, home=args.return_home, slot_menu=args.slot_menu,
                      autoplay=args.autoplay, reveal=args.reveal, keep=args.keep)
    rows = assets()
    verify_file(PROXY, PROXY_SHA)
    verify_file(CDB, CDB_SHA)
    verify_inputs(rows)
    pool_bytes = 0 if POOL.exists() else sum(r["bytes"] for r in rows if shared(r))
    # Include two indexed frames plus PNG per view, loaded-byte evidence,
    # private cache/config, process logs, and headroom for in-game scratch.
    count = (len(requested_views(args.pan, args.turns, args.navigate, args.castle, args.scout, args.slot_menu,
                                 args.reveal, args.keep))
             + 3 * int(args.tactical) + int(args.castle) + len(world200_menu.CAPTURES) * int(args.slot_menu))
    budget = (192 * 1024**2 + 4 * PIXELS * count + 3 * world200_menu.STATE_BYTES * int(args.slot_menu)
              + sum(ranges.values()) + len(image) + sum(r["bytes"] for r in rows if not shared(r)))
    result = dict(stage=STAGE, candidate_sha256=args.sha256, parent_sha256=PARENT_SHA256,
                  resolution="1920x1080", seed=meta["seed"], manifest_sha256=manifest_sha,
                  proxy_sha256=PROXY_SHA, cdb_sha256=CDB_SHA, command_sha256=digest(script),
                  producer_sha256=file_sha(Path(__file__)), asset_manifest_sha256=INPUT_SHA,
                  archive_pool=str(POOL), new_archive_bytes=pool_bytes, capture_budget=budget,
                  preflight=reserve(pool_bytes + budget), run=str(run), pan=args.pan,
                  turns=args.turns, save_slot=args.save_slot, trace_footer=args.trace_footer,
                  resume_slot=meta["resume_slot"], resume_sha256=resume_sha, generator_revision=revision,
                  until_conquest=args.until_conquest, tactical=args.tactical, navigate=args.navigate,
                  castle=args.castle, reveal=args.reveal, keep=args.keep, scout=args.scout,
                  return_home=args.return_home,
                  home_producer_sha256=file_sha(Path(__file__).with_name("world200_home.py")) if args.return_home else None,
                  execute=args.execute, timed_out=False,
                  timeout_seconds=args.timeout or (1800 if args.turns == 50 else 180),
                  mode="private desktop, x86 CDB, non-presenting proxy, MAP.PAL preview",
                  slot_menu=args.slot_menu, autoplay=args.autoplay,
                  menu_producer_sha256=file_sha(Path(world200_menu.__file__)) if args.slot_menu else None,
                  input=("debugger-invoked native AI on the human side, end turns, acknowledgements and auto combat"
                         if args.autoplay else "debugger-invoked Save and Load callbacks with substituted row, button and key reads"
                         if args.slot_menu else
                         "native minimap and map with substituted button and coordinate reads, end turn and acknowledgements"
                         if args.scout else "map dispatcher after panel exclusion, substituted coordinate and button reads, "
                         + ("borrowed Keep kind, debugger-written close flag" if args.keep else "substituted escape read")
                         if args.castle else "debugger-invoked reveal with substituted minimap button and coordinate register reads"
                         if args.navigate else "debugger-selected end turns, defensive field command and native retreat callbacks"
                         if args.tactical else "debugger-forced end turn, banner and warning acknowledgement, "
                         "proposal rejection and automatic battle selection"
                         if args.turns else "debugger-invoked reveal and camera redraws"
                         if args.pan else "ordinary entry with acquisition bypass"),
                  physical_input_verified=False, visual_acceptance=False, promotion_ready=False)
    print(json.dumps(result, indent=2), flush=True)
    if not args.execute:
        return 0
    run.mkdir()
    result.update(errors=[], passed=False)
    try:
        session(run, result, image, meta, ranges, rows, script, args)
    except Exception as error:
        result["errors"].append(f"{type(error).__name__} - {error}")
    finally:
        result["free_after"] = shutil.disk_usage(ROOT).free
        report(run / "result.json", result)
    print(json.dumps({key: result.get(key) for key in
                      ("passed", "errors", "cleanup", "loaded", "captures", "route", "saved_turn")}, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
