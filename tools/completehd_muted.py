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
from src.patcher import battle_hd_complete_entry_footer as recipe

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
    "menu-idle-120": "a35d3c434dd3b33f9dacf85d02755096576c94be7a28e264c2f790f3291a5258",
    "map-idle-120": "427607365ce3289f26e3ffd8688a6b18c565445118dc866d99e9315b0907fee5",
    "map-idle-600": "cd7cf429cf5c2b9a1ba89218d5aa788a6f3ac416c1d6934237843d5121f64779",
    "map-pan-600": "5372a0a0129ccfac5dac10323d1ae12bf14368e87d2f2915b7a87f26db577130",
    "map-pan-1800": "c27a7814a457eca26c059012846857c8140efd685933243eae99e0411da8b1d9",
    "map-idle-7200": "9aad14ad038919d51b5e82c2aa78f9e5196f67f1b965546d65d4b8d87e46c538",
    "map-pan-7200": "239ee148f3ed82e8ba5dd6899afc61dc6020f1936d72c3d4d3ba07785bfeadc6",
    "save": "1d1a14b72dfdbdbb056728262474cbeebf4bfd749be7677451287e36c60b09e5",
    "reload_save": "24ea2c9c3fa19341b235ed3b02ce8445a0d1176831e4a0da0ac1e9c4303598a6",
    "turn": "2f3c3f7d93af67ac3f8777f7cf941125433e2d760796b0eeffe6f95c470f5bbd",
    "campaign": "8e37ca67b1fa1f2f025464cef0436b5026b495be6d4df1e87821def9382bf3bb",
    "reload_end": "4d398d93707134c9dc0e64675cb815b53b8f3ff715adeefa379812743235d97f",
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
            "Only the CompleteHD 1080p entry-footer build can use this diagnostic.")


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
