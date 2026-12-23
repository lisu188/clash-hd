#!/usr/bin/env python3
"""Silent settings and independent observations for the CompleteHD 1080p diagnostic.

The installed game's audio settings are never written. Only the authenticated
test process sees the debugger's no-device responses. A wave open or write is
a failure, even if the private game options were off.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

import hd_multires_hidden_session_v2 as v2
from src.patcher import battle_hd_complete_trim as recipe

v1 = v2.v1
SCHEMA = "completehd_muted_session_v1"
PRODUCER = "tools/completehd_muted_session.py"
SOURCES = (*v2.PRODUCER_SOURCES, "tools/completehd_muted.py", PRODUCER)
POLICY = dict(game_arguments=["-n"], intro_video=False, video_worker_sleeps="native",
              music=False, effects=False, direct_sound="no_device", wave_devices=0,
              wave_open="stop", wave_write="stop", prestart_hold_ms=12000)
SITES = {0x4E979E: "ff2518a64e00", 0x4701E0: "2eff1558a44e00", 0x4703CA: "2eff155ca44e00",
         0x4709A7: "2eff156ca44e00", 0x401419: "e8b2490100", 0x401595: "e826640400"}
# Hashes include the complete canonical probe, startup hooks, timers and exactly one resume.
COMMANDS = {
    "menu-idle-120": "7e764dd0616b664c925262ac3151703f87a38dff2cb4bc42dbcf3ad597ff8d1c",
    "map-idle-120": "de0ca918a5212b827e05e797a16b3ea5adabe9f0a588a0340f071d8215dd571f",
    "map-idle-600": "1c932bc228504d3f5514e32ddeb53963dcca5135ea319f3076108dd2709f203d",
    "map-pan-600": "c6e80830d2052ede1ac8d5a232da52458c1e7829f7cd6d586e8c841f13fd4fb2",
    "map-pan-1800": "1110347bf8e4627b0809c9bc0432a7a04fd8c25184a030eb163c64669832e028",
    "map-idle-7200": "e7f62a5769de0c14085d650652a8a4df31d6e307150fd07a5636d26a77aaca64",
    "map-pan-7200": "8cabf0966763619169236e70f40c20f025c586da0d222c35b2b37db1024993a7",
    "save": "5af3241d3b5dfd150f81dce2e0f07632f12d70f367fd89370c3f17e68158fe60",
    "reload_save": "86d6d7ef1cfeb1ab0a753d5be9aab2b71d28856dab9cc50d07c566c25f510fc4",
    "turn": "9ad70935407160ac167f3dd7e1a39b3147c95b4b111542237fc65e27b8ae3808",
    "campaign": "9679529103b62cfebb9323d050dc511db18cb907cadfb290820e1c10ae193eda",
    "reload_end": "1076ba0ea05f7b7e0ccbd32dcc700eed860aabbd0e6fd4e0dcb4b09a4499629c",
}
SETTINGS = "MUTED_FLAGS pc=00401419 music=0 effects=0 live1=0 live2=0"
GUARDS = ("MUTED_ARMED", "MUTED_HOLD", "MUTED_RESUME")
EVENTS = ("MUTED_NO_DIRECTSOUND", "MUTED_NO_WAVE_DEVICES", SETTINGS, "MUTED_INTRO_OFF")
LINES = (
    '.if (@$t19 != 0x400000) { .echo MUTED_STOP_BASE; q }',
    'bp 004e979e ".echo MUTED_NO_DIRECTSOUND; r eax=88780078; r eip=poi(@esp); r esp=@esp+0x10; gc"',
    'bp 004701e0 ".echo MUTED_NO_WAVE_DEVICES; r eax=0; r eip=004701e7; gc"',
    'bp 004703ca ".echo MUTED_STOP_WAVE_OPEN; q"',
    'bp 004709a7 ".echo MUTED_STOP_WAVE_WRITE; q"',
    r'bp /1 00401419 ".if ((poi(005188c0) | poi(005188c4) | poi(005174d4) | poi(005174d8)) != 0) '
    r'{ .echo MUTED_STOP_SETTING; q }; .printf \"MUTED_FLAGS pc=%p music=%x effects=%x live1=%x live2=%x\\n\", '
    r'@eip, poi(005188c0), poi(005188c4), poi(005174d4), poi(005174d8); gc"',
    'bp /1 00401595 ".if (poi(00511134) != 0) { .echo MUTED_STOP_VIDEO; q }; '
    '.if ((poi(005188c0) | poi(005188c4) | poi(005174d4) | poi(005174d8)) != 0) '
    '{ .echo MUTED_STOP_RECHECK; q }; .echo MUTED_INTRO_OFF; gc"',
    '.echo MUTED_ARMED', '.echo MUTED_HOLD', '.sleep 0n12000', '.echo MUTED_RESUME', 'g',
)


def require(ok, message: str):
    if not ok:
        raise ValueError(message)


def check_identity(identity: dict):
    expected = dict(cell_id="completehd/1920x1080", resolution="1920x1080", profile="completehd",
                    recipe_revision=recipe.REVISION, stage=recipe.STAGE, base_sha256=recipe.BASE_SHA256,
                    candidate_sha256=recipe.CANDIDATE_SHA256, probe_sha256=recipe.PROBE_SHA256)
    require(type(identity) is dict and all(identity.get(k) == v for k, v in expected.items()),
            "Only the CompleteHD 1080p framed castle build can use this diagnostic.")


def check_image(image: bytes, probe: bytes):
    require(v1._sha(image) == recipe.CANDIDATE_SHA256 and v1._sha(probe) == recipe.PROBE_SHA256,
            "The 1080p candidate or probe differs.")
    pe = recipe.pe.inspect_pe(image)
    require(pe.image_base == v1.MAP_IMAGE_BASE, "Unexpected preferred image base.")
    for va, hex_bytes in SITES.items():
        old = bytes.fromhex(hex_bytes)
        start = pe.file_offset(va - pe.image_base, len(old))
        require(image[start:start + len(old)] == old, f"Unexpected audio instruction at {va:08x}.")


def compose(probe: bytes, normal: bytes) -> bytes:
    """Preserve the exact initial-image check and the original measured route."""
    require(bool(probe) and normal.startswith(probe), "Expected the full canonical image probe.")
    suffix = normal[len(probe):]
    end = b"\r\ng\r\n"
    # Count instructions by line. Two adjacent resumes share a CRLF delimiter.
    resumes = re.findall(rb"^[ \t]*g(?=[\s;]|$)", suffix, re.M | re.I)
    require(suffix.endswith(end) and len(resumes) == 1 and suffix.count(b"HDSESSION_TARGET pid=") == 1,
            "Expected one initial stop and one resume.")
    # Keep the existing menu sleep skips. Playback worker sleeps stay native.
    lines = suffix[:-len(end)].decode("ascii").split("\r\n")
    for site in ("0046e4d0", "0046e6df", "0046fd01"):
        skip = [line for line in lines if line.startswith("bp " + site + " ") and "SURFDUMP_SKIP_AVI_SLEEP" in line]
        require(len(skip) == 1, "The video sleep observer changed.")
        lines.remove(skip[0])
    require(not any("SURFDUMP_SKIP_AVI_SLEEP" in line for line in lines), "Unexpected video sleep observer.")
    body = "\r\n".join([*lines, *LINES, ""])
    sites = v1.route_extras.breakpoint_sites(body)
    require(len(sites) == len(set(sites)) and {f"{va:08X}" for va in SITES} <= set(sites),
            "Missing audio guard or overlapping breakpoint.")
    return probe + body.encode("ascii")


def reserve(path: Path):
    usage = shutil.disk_usage(path)
    require(usage.free > usage.total / 10 + 3 * 2**30, "Insufficient disk reserve for a hidden session.")
    return usage.free


def check_options(path: Path):
    data = v1.qualification.read_file(path, 256)
    require(len(data) == 27 and data[16:24] == bytes(8), "Test music and effects must already be off in the isolated options.")


def audio_flags(native, target):
    for va in (0x5174D4, 0x5188C0):
        require(native.read(target, va, 8) == bytes(8), "Playback enabled in the test process.")
    return [0, 0, 0, 0]


def observations(text: str, *, finished: bool, route: str) -> list[str]:
    """Require each event once, before the timed route, and reject any stop."""
    require(route in v1.ROUTES, "Unknown muted route.")
    lines = [line.strip() for line in text.splitlines()]
    require(not any(re.search(r"syntax error|couldn't resolve error|unable to insert breakpoint", line, re.I)
                    for line in lines), "CDB reported a command error.")
    events = [line for line in lines if line.startswith("MUTED_")]
    require(tuple(events) == GUARDS + EVENTS,
            "Missing, duplicate, reordered or unsuccessful audio guards.")
    markers = [line for line in lines if line.startswith(("HDSESSION_MENU_READY ", "SOAK_ROUTE_START ",
                                                          "SOAK_ROUTE_END "))]
    expected = (["HDSESSION_MENU_READY"] if route == "menu-idle"
                else ["SOAK_ROUTE_START"] + (["SOAK_ROUTE_END"] if finished else []))
    require([line.split()[0] for line in markers] == expected
            and lines.index(events[-1]) < lines.index(markers[0]), "Wrong order for the muted route.")
    return events
