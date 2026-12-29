#!/usr/bin/env python3
"""Record the map, castle, facility, army and Keep screens of one exact build on a private desktop.

The pictures are the input of complete_hd_route_geometry.py. Both sides run the same routes: the 1920x1080 build
and the unmodified 640x480 original on the same save. Without --execute only the plan is printed.

A route is driven by x86 CDB. The nine forced routes call the game's own screens directly from the map poll. The
two click routes only replace the button and coordinate reads of the map click handler, so the caller checks of a
real click are passed too. Nothing is sent to a window. This is hidden evidence, never proof of a visible window
or of a physical mouse.

Pictures are written under relative names, so a command text and its digest do not depend on the machine.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import framed_modal_canvas_probe as modal  # noqa: E402
import hd_multires_hidden_session as hidden  # noqa: E402
import hd_multires_qualification as files  # noqa: E402
import hd_multires_route_extras as extras  # noqa: E402
from src.patcher import hd_multires_candidate as candidate, pe_extension  # noqa: E402

SCHEMA = "complete_hd_route_v2"
SIZES = {"hd": (1920, 1080), "original": (640, 480)}
FACILITIES = ("hospital", "school", "workshop", "smith", "barracks", "peasants")
ROUTES = ("overview", "return", "army", *FACILITIES, "castle-click", "keep-click", "map-upper")
UPPER_CAMERA = 0, 9
# The one reviewed build of src/ddraw_surfdump_proxy. It draws to a window only with CLASH_PROXY_PRESENT=1.
PROXIES = ("d7132c03706a9d25de1c45235c890d173f2b9d3866bdce4dd2a0a1e8cd49c619",)
COLORS = "ddraw+21af0"  # Where that build keeps the 256 colors it was given last.
EXE = "clash95_hd.exe"
MAX_FILE = 64 * 1024 * 1024
STATIC = "DATA/", "AVI/"  # Large archives the game only reads. All other inputs are renewed for every start.
REPEATS = 2
LOAD_LIMIT = 1200  # Comparing the whole loaded image takes one to six minutes, depending on the load of the machine.

READY = "(@$t14 == 1) & (poi(00400040) == 2) & (poi(00400048) >= 4) & (@$t16 == 0)"
GAME = "poi(005202e4)"
SCROLL = f"poi({GAME}+222e8), poi({GAME}+222ec)"
DONE = ".echo SWEEP_DONE; q"
NATIVE_LOAD = b"ed 00544cfc 00005000; ed 00544d00 00002980;"

# The moments of each route. A closing map picture is taken three redraws after the return to the map.
PICTURES = {
    "overview": ("overview", "overview-loop2", "overview-loop40"),
    "return": ("return-map-before", "return-overview", "return-before-render", "return-restored",
               "return-redraw1", "return-redraw4"),
    "army": ("army-map-before", "army-portraits", "army-after-redraw", "army-poll", "army-later"),
    "castle-click": ("click-map-before", "click-overview", "click-loop", "click-map-after"),
    "keep-click": ("click-map-before", "keep-open", "keep-loop", "keep-repainted", "click-map-after"),
    "map-upper": ("map-upper",),
    **{name: (name,) for name in FACILITIES},
}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- instruction bytes under the breakpoints

def _call(at, target):
    return "e8" + struct.pack("<i", target - at - 5).hex()


# The build enters and leaves the overview through its own code at exactly these sites.
HD_BYTES = {0x422180: "e9194615005583ec2089c5", 0x4224A8: "b8c0d45100e88e25feffe8a8431500",
            0x4224B7: "ff25b6815c0090", 0x4411F4: "e8d78d1600"}
CLICK_BYTES = {0x40ADF0: "5152b8d84c5400", 0x4084A0: "5351525657", 0x4084AE: "85c00f853d", 0x4084BB: "8a0d2c5154",
               0x4084D2: "d3fb83fb10", 0x40856D: "85c07512b8", 0x4087E1: "85c00f851a", 0x408594: "85c00f8457",
               0x4094EB: "e880570100", 0x4094F0: "83c4585d5f"}
ARMY_BYTES = {0x408030: "53", 0x408131: "5e", 0x408136: "31c0", 0x406980: "53", 0x40A500: "51", 0x423B00: "53",
              0x423420: "53", 0x4080EF: "3b15581b5100", 0x423B32: "b801000000", 0x423B3C: "5a",
              0x423B2D: _call(0x423B2D, 0x423420), 0x423B37: _call(0x423B37, 0x418700)}


def sites(route: str) -> dict[int, str]:
    """Original bytes at every place where the route stops or enters the game."""
    found = {0x40B0C3: "e8386c0400", 0x40B0C8: "b8d84c540089eae8fc540500"}
    if route == "map-upper":
        return found
    if route == "army":
        return found | ARMY_BYTES
    if route == "castle-click":
        return found | CLICK_BYTES | {0x41ED6A: "e811340000", 0x42239F: "89f231c9b8", 0x4223CB: "85c00f8407"}
    if route == "keep-click":
        return found | CLICK_BYTES | {0x44120F: "b8d84c5400", 0x4412E0: "833d843c540000", 0x4411F4: "e80775fdff",
                                      0x4411F9: "83c4685f5a59c3"}
    overview = modal.ROUTES["castle_overview"]
    found |= {0x422180: overview.entry_bytes, 0x42239A: "e801eb0300" + overview.return_bytes,
              modal.LOOP: modal.COMMON[modal.LOOP]}
    if route == "return":
        return found | {0x4223CB: "85c00f8407010000", 0x4224A8: "b8c0d45100e88e25feffe88988feff",
                        0x4224B7: "833d846e520000"}
    found |= {va: modal.COMMON[va] for va in (modal.GATE, modal.CALLBACK, 0x4225E2, 0x4225F6, modal.PRESENT)}
    if route in FACILITIES:
        screen = modal.ROUTES[route]
        found |= {screen.entry_va: screen.entry_bytes,
                  screen.branch_va: "b9" + struct.pack("<I", screen.entry_va).hex(),
                  screen.present_call_va: _call(screen.present_call_va, modal.PRESENT) + screen.return_bytes}
    return found


def check_sites(route: str, side: str, image: bytes) -> int:
    view, expected = pe_extension.inspect_pe(image), sites(route)
    for va, old in expected.items():
        accepted = [bytes.fromhex(old)]
        if side == "hd" and va in HD_BYTES:
            accepted.append(bytes.fromhex(HD_BYTES[va]))
        at = view.file_offset(va - view.image_base, len(accepted[0]))
        need(any(image[at:at + len(data)] == data for data in accepted), f"{route}: unknown bytes at {va:08x}")
    return len(expected)


# --- debugger text

def say(text: str, *values: str) -> str:
    return r'.printf \"SWEEP_' + text + r'\\n\"' + "".join(", " + value for value in values)


def capture(name: str) -> str:
    """Write the colors of the moment, the game's backing and the proxy's primary. Each surface needs a known size."""
    return (
        f".writemem pictures/{name}-palette.bin {COLORS} L?400; "
        "r @$t9=poi(005202e0); .if (@$t9 != 0) { "
        + say(f"BACKING name={name} size=(%d,%d) pixels=%p render=%p hook=%p",
              "wo(@$t9)", "wo(@$t9+2)", "poi(@$t9+4)", "poi(00511230)", "poi(005199d8)") + "; "
        ".if ((wo(@$t9) == 0n1920) & (wo(@$t9+2) == 0n1080) & (poi(@$t9+4) != 0)) { "
        f".writemem pictures/{name}-backing.indexed8 poi(@$t9+4) L?1fa400 }} "
        ".elsif ((wo(@$t9) == 0n640) & (wo(@$t9+2) == 0n480) & (poi(@$t9+4) != 0)) { "
        f".writemem pictures/{name}-backing640.indexed8 poi(@$t9+4) L?4b000 }} }}; "
        "r @$t8=poi(0051d57c); .if (@$t8 != 0) { "
        + say(f"PRIMARY name={name} width=%d pixels=%p", "poi(@$t8+48)", "poi(@$t8+5c)") + "; "
        ".if ((poi(@$t8+48) == 0n1920) & (poi(@$t8+5c) != 0)) { "
        f".writemem pictures/{name}-primary.indexed8 poi(@$t8+5c) L?1fa400 }} "
        ".elsif ((poi(@$t8+48) == 0n640) & (poi(@$t8+5c) != 0)) { "
        f".writemem pictures/{name}-primary640.indexed8 poi(@$t8+5c) L?4b000 }} }}; ")


def at_map(body: str) -> str:
    """The one trigger of a route: the map poll after the save was loaded and drawn."""
    return f'bp 0040b0c8 ".if ({READY}) {{ {say("CAMERA scroll=(%d,%d)", SCROLL)}; {body} }} .else {{ gc }}"'


def at(va: int, state: str, body: str) -> str:
    return f'bp {va:08x} ".if ({state}) {{ {body} }}; gc"'


def move_camera(line: str, camera) -> list[str]:
    """Write the camera and call the game's full repaint first. The repaint returns to the same map poll."""
    head, tail = f'bp 0040b0c8 ".if ({READY}) {{ ', ' } .else { gc }"'
    need(line.startswith(head) and line.endswith(tail), "unexpected map trigger")
    x, y = camera
    first = (say(f"FORCED_SCROLL from=(%d,%d) to=({x},{y})", SCROLL)
             + f"; ed ({GAME}+222e8) 0n{x}; ed ({GAME}+222ec) 0n{y}; "
             "r esp=@esp-4; ed @esp 0040b0c8; r eax=1; r eip=00418700; gc")
    # 0040006c is the pan scratch of the soak text and free on this idle route. (00400070 is the PE header.)
    return ["ed 0040006c 0", f"{head}.if (poi(0040006c) == 0) {{ ed 0040006c 1; {first} }} .else {{ "
            f"{line[len(head):-len(tail)]} }}{tail}"]


def upper_lines() -> list[str]:
    # The menu phase leaves its counts in $t0 to $t5. Only $t16 and $t17 are still 0 here.
    body = (".if (@$t17 == 0) { r @$t17=1; r @$t5=poi(00400048)+3; gc } "
            ".elsif ((@$t17 == 1) & (poi(00400048) >= @$t5)) { " + capture("map-upper") + DONE + " } .else { gc }")
    return move_camera(at_map(body), UPPER_CAMERA)


def castle_call(route: str) -> str:
    """Enter the overview of castle 0 from the map poll. Its return address is the poll."""
    return (
        ".if ((poi(005202e4) == 0) | (poi(005202e0) == 0) | (poi(005199d8) != 0040ad40)) { .echo SWEEP_REJECT_MAP; q }; "
        "r @$t1=poi(005202e4)+7c6ea; "
        ".if ((by(@$t1+2) > 4) | (by(@$t1) >= poi(poi(005202e4)+222e0)) | (by(@$t1+1) >= poi(poi(005202e4)+222e4))) "
        "{ .echo SWEEP_REJECT_OWNER; q }; r @$t16=@$tid; r @$t17=@esp-4; "
        + say("CASTLE_CALL pid=%x tid=%x map=%p owner=%p rootesp=%p redraws=%d", "@$tpid", "@$tid", "poi(005202e0)",
              "@$t1", "@$t17", "poi(00400048)") + "; "
        + (capture("return-map-before") if route == "return" else "")
        + "r esp=@$t17; ed @esp 0040b0c8; r eax=0; r eip=00422180; gc")


def overview_lines(route: str) -> list[str]:
    guard = "(@$t16 == @$tid) & (@esp == (@$t17-0n56)) & (poi(@$t17) == 0040b0c8) & (poi(00526a64) == @$t1)"

    def presented(body, once="/1 "):
        return (f'bp {once}0042239f ".if ({guard}) {{ .echo SWEEP_OVERVIEW_PRESENTED; {body}gc }} '
                '.else { .echo SWEEP_REJECT_PRESENT; q }"')

    lines = [at_map(castle_call(route))]
    if route == "overview":
        loop = ("r @$t5=@$t5+1; .if (@$t5 == 2) { .echo SWEEP_OVERVIEW_LOOP2; " + capture("overview-loop2")
                + "} .elsif (@$t5 == 0n40) { .echo SWEEP_OVERVIEW_LOOP40; " + capture("overview-loop40") + DONE + " }")
        return [*lines, presented(capture("overview") + "r @$t0=0n20; r @$t5=0; "),
                at(0x4223C1, "(@$t0 == 0n20) & (@$tid == @$t16)", loop)]
    if route == "return":
        poll = ".elsif ((@$t0 == 0n{}) & (@$tid == @$t16) & (poi(00400048) >= @$t5)) {{ "
        after = (".if ((@$t0 == 0n14) & (@$tid == @$t16) & (@esp == (@$t17+4))) { .echo SWEEP_MAP_POLL_AFTER_CASTLE; "
                 "r @$t0=0n15; r @$t5=poi(00400048)+1; gc } "
                 + poll.format(15) + capture("return-redraw1") + "r @$t0=0n16; r @$t5=poi(00400048)+3; gc } "
                 + poll.format(16) + capture("return-redraw4") + DONE + " } .else { gc }")
        closing = "(@$t0 == 0n13) & (@$tid == @$t16)"
        return [*lines, f'bp 0040b0cd "{after}"',
                presented(capture("return-overview") + "r @$t0=0n12; "),
                at(0x4223CB, "(@$t0 == 0n12) & (@$tid == @$t16)",
                   say("FORCE_OVERVIEW_EXIT original=%x", "@eax") + "; r eax=1; r @$t0=0n13"),
                at(0x4224B2, closing, ".echo SWEEP_BEFORE_MAP_RENDER; " + capture("return-before-render")).replace("bp ", "bp /1 ", 1),
                f'bp /1 004224b7 ".if ({closing}) {{ .echo SWEEP_MAP_RESTORED; {capture("return-restored")}'
                'r @$t0=0n14 } .else { .echo SWEEP_REJECT_MAP_RESTORE; q }; gc"']
    screen = modal.ROUTES[route]
    lines.append(presented("r @$t0=4; r @$t4=@$t17; r @$t2=@$tid; ", once=""))
    # The dispatch from the overview into a facility is the proven one of the modal probe.
    _, dispatch = modal._legacy_commands(screen, *SIZES["hd"], 0, "existing_flags")
    lines += [f'bp {va:08x} "{body}"' for va, body in (dispatch[index] for index in range(84, 89))]
    lines.append(f'bp {screen.stop_va:08x} ".if ((@$t0 == 9) & (@$tid == @$t16) & (@esp == (@$t6-0n'
                 f'{screen.local_stack_bytes})) & (poi(@$t6) == 0042262e)) {{ .echo SWEEP_FACILITY_PRESENTED; '
                 f'{capture(route)}{DONE} }} .else {{ .echo SWEEP_REJECT_FACILITY; q }}"')
    return lines


def army_lines() -> list[str]:
    """Select unit 3 at world (16,19) through the game's own unit click, wherever the camera stands."""
    x, y = "(0n64+(0n16-poi(@$t1+222e8))*0n64)", "(0n48+(0n19-poi(@$t1+222ec))*0n64)"
    ready = ("(poi(005199d8) == 0040ad40) & (poi(00526994) == 0) & (poi(00526990) == 0) & (poi(005202ec) == 0) & "
             "((poi(00511b58) & 0x00000000ffffffff) == 0xffffffff) & (poi(00544d04) == 0) & "
             "(poi(@$t1+222e0) == 0n100) & (poi(@$t1+222e4) == 0n100) & "
             "(poi(@$t1+222e8) <= 0n16) & (poi(@$t1+222ec) <= 0n19) & "
             f"({x} < (wo(poi(005202e0))-0n64)) & ({y} < (wo(poi(005202e0)+2)-0n80)) & "
             "(poi(@$t1+24765) == 00130010) & (by(@$t1+24769) == 0)")
    trigger = (
        "r @$t1=poi(005202e4); "
        + say("ARMY_HANDOFF scroll=(%d,%d) selected=%d prior=%d lower=%d post=%d player=%d unitxy=%x owner=%d flags=%x",
              "poi(@$t1+222e8)", "poi(@$t1+222ec)", "poi(00511b58)", "poi(00514194)", "poi(00526994)", "poi(00526990)",
              "poi(005202ec)", "poi(@$t1+24765)", "by(@$t1+24769)", "poi(00544d04)")
        + f"; .if ({ready}) {{ " + capture("army-map-before")
        + "r @$t16=@$tid; r @$t2=@$tid; r @$t3=@esp; r @$t0=1; "
        f"ed 00544cfc ({x} << by(0054512c)); ed 00544d00 ({y} << by(0054512c)); eb 005451c0 80; ed 00544d04 1; "
        + say("ARMY_CONTROLLED scroll=(%d,%d) screen=(%d,%d) unit=3 world=(16,19) predicate_forced=0",
              "poi(@$t1+222e8)", "poi(@$t1+222ec)", x, y)
        + "; r esp=@esp-4; ed @esp 0040b0c8; r esp=@esp-4; ed @esp 00406980; r eip=00408030; gc } "
        ".else { .echo SWEEP_REJECT_ARMY_STATE; q }")
    after = (
        ".if (((@$t0 == 3) | (@$t0 == 4)) & (@$tid == @$t2) & (@esp == @$t3)) { "
        + say("ARMY_RETURNED state=%d selected=%d prior=%d lower=%d", "@$t0", "poi(00511b58)", "poi(00514194)", "poi(00526994)")
        + "; " + capture("army-poll") + "r @$t0=5; r @$t5=poi(00400048)+3; gc } "
        ".elsif ((@$t0 == 5) & (@$tid == @$t2) & (poi(00400048) >= @$t5)) { "
        + say("ARMY_LATER redraws=%d selected=%d lower=%d", "poi(00400048)", "poi(00511b58)", "poi(00526994)")
        + "; " + capture("army-later") + DONE + " } .else { gc }")

    def state(number):
        return f"(@$t0 == {number}) & (@$tid == @$t2)"

    return [
        at_map(trigger), f'bp 0040b0cd "{after}"',
        at(0x4080EF, state(1), say("ARMY_OCCUPANCY world=(%d,%d) unit=%d selected=%d", "@esi", "@ecx>>1", "@edx", "poi(00511b58)")),
        at(0x408131, state(1), say("ARMY_SELECTION_RETURN eax=%x selected=%d", "@eax", "poi(00511b58)") + "; r @$t0=2"),
        at(0x408136, state(1), say("ARMY_SELECTION_FAIL eax=%x selected=%d", "@eax", "poi(00511b58)")),
        at(0x406980, state(2), "eb 005451c0 00; ed 00544d04 0; r @$t0=3; "
           + say("ARMY_UPDATER caller=%p selected=%d prior=%d lower=%d", "poi(@esp)", "poi(00511b58)", "poi(00514194)", "poi(00526994)")),
        at(0x40A500, state(3), say("ARMY_PANEL_UPDATE selected=%d", "poi(00511b58)")),
        at(0x423B00, state(3), say("ARMY_OPEN selected=%d prior=%d lower=%d", "poi(00511b58)", "poi(00514194)", "poi(00526994)")),
        at(0x423B32, state(3), ".echo SWEEP_ARMY_PORTRAITS_DRAWN; " + capture("army-portraits")),
        at(0x423B3C, state(3), ".echo SWEEP_ARMY_MAP_REDRAWN; " + capture("army-after-redraw") + "r @$t0=4"),
    ]


def click_lines(side: str, keep: bool) -> list[str]:
    """Click castle 0. For the Keep its kind is 0 while the window is open, because no save starts with a Keep."""
    right, bottom = (1674, 1000) if side == "hd" else (608, 464)
    force = (
        "r @$t5=0; .if (wo(@$t1+10) != 0) { .echo SWEEP_REJECT_CASTLE_BUSY; q }; r @$t6=by(@$t1+4); eb @$t1+4 0; "
        + say("KEEP_FORCED kind=%d unit0=%d count0=%d", "by(@$t1+4)", "wo(@$t1+12)", "by(@$t1+1b)") + "; ") if keep else ""
    trigger = (
        ".if ((poi(005202e4) == 0) | (poi(005202e0) == 0) | (poi(005199d8) != 0040ad40)) { .echo SWEEP_REJECT_MAP; q }; "
        "r @$t1=poi(005202e4)+7c6ea; "
        + say("CLICK_FACTS castle=(%d,%d) owner=%d kind=%d scroll=(%d,%d) selected=%d player=%d", "by(@$t1)", "by(@$t1+1)",
              "by(@$t1+2)", "by(@$t1+4)", SCROLL, "poi(00511b58)", "poi(005202ec)")
        + f"; r @$t2=((by(@$t1)-poi({GAME}+222e8))*40)+40; r @$t3=((by(@$t1+1)-poi({GAME}+222ec))*40)+30; "
        f".if ((@$t2<20) | (@$t2>=0n{right}) | (@$t3<10) | (@$t3>=0n{bottom})) {{ .echo SWEEP_REJECT_OFFSCREEN; q }}; "
        + capture("click-map-before") + force
        + "r @$t16=@$tid; r @$t17=@esp; r @$t0=1; r esp=@esp-8; ed @esp 0040adf0 0040b0c8; r eip=004084a0; gc")
    after = (".if ((@$t0 == 4) & (@$t16 == @$tid) & (@esp == @$t17)) { .echo SWEEP_CLICK_MAP_POLL; r @$t0=5; r @$t5=poi(00400048)+3; gc } "
             ".elsif ((@$t0 == 5) & (@$t16 == @$tid) & (poi(00400048) >= @$t5)) { " + capture("click-map-after") + DONE + " } .else { gc }")
    # The menu phase leaves a count in $t0. $t16 is 0 until the click, so it tells a state of this route from that count.
    clicked, leaving, left = (f"(@$t0 == {number}) & (@$t16 == @$tid)" for number in (1, 2, 3))
    lines = [
        at_map(trigger), f'bp 0040b0cd "{after}"',
        at(0x4084AE, clicked, "r eax=0"),
        at(0x4084BB, clicked, "r eax=@$t2<<by(0054512c)"),
        at(0x4084D2, clicked, "r ebx=@$t3<<by(0054512c)"),
        at(0x40856D, clicked, "r eax=1"),
        at(0x4087E1, clicked, "r eax=1"),
        at(0x408594, clicked, say("CLICK_TILE x=%d y=%d seen=%d", "@ebp", "poi(@esp+54)", "@eax")),
        at(0x4094F0, left, ".echo SWEEP_CLICK_RETURNED; r @$t0=4"),
    ]
    if keep:
        return lines + [
            at(0x44120F, clicked, "r @$t5=@$t5+1; .if (@$t5 == 1) { "
               + say("KEEP_OPEN renderer=%p device=%p", "poi(005199d8)", "poi(00511230)") + "; " + capture("keep-open")
               + "} .elsif (@$t5 == 0n20) { " + capture("keep-loop")
               + ".echo SWEEP_KEEP_FORCE_EXIT; eb @$t1+4 @$t6; ed 00543c84 1; r @$t0=2 }"),
            at(0x4411F4, leaving, say("KEEP_REPAINT renderer=%p", "poi(005199d8)")),
            at(0x4411F9, leaving, capture("keep-repainted") + "r @$t0=3"),
        ]
    return lines + [
        at(0x41ED6A, clicked, say("CLICK_BUILDING renderer=%p esi=%p ebx=%p map=%p", "poi(005199d8)", "@esi", "@ebx", "poi(005202e0)")),
        at(0x42239F, clicked, say("CLICK_OVERVIEW return=%p castle=%p expected=%p", "poi(@esp+0n56)", "poi(00526a64)", "@$t1")
           + "; " + capture("click-overview") + "r @$t0=2; r @$t5=0"),
        at(0x4223CB, leaving, "r @$t5=@$t5+1; .if (@$t5 == 0n20) { " + capture("click-loop")
           + ".echo SWEEP_CLICK_FORCE_EXIT; r eax=1; r @$t0=3 }"),
    ]


def route_lines(route: str, side: str) -> list[str]:
    need(route in ROUTES and side in SIZES, "unknown route or side")
    if route == "army":
        lines = army_lines()
    elif route in ("castle-click", "keep-click"):
        lines = click_lines(side, route == "keep-click")
    else:
        lines = upper_lines() if route == "map-upper" else overview_lines(route)
    # A hidden mouse read fails and leaves stack bytes behind. The build clears them itself, the original does not,
    # and they would look like motion or a held button.
    neutral = list(extras.NEUTRAL_MOUSE_LINES) if side == "original" else []
    return [r'sxe -c ".echo; gc" out', *lines, *neutral]


def shift_load_point(text: bytes, size, origin) -> bytes:
    """Move the forced click on save slot 0 onto a centered load list."""
    if origin is None:
        return text
    dx, dy = origin
    need([dx, dy] == [(size[0] - 640) // 2, (size[1] - 480) // 2], "the load list is not centered")
    need(text.count(NATIVE_LOAD) == 2, "the forced load click is not written twice")
    return text.replace(NATIVE_LOAD, f"ed 00544cfc {(320 + dx) << 6:08x}; ed 00544d00 {(166 + dy) << 6:08x};".encode())


def join_commands(prefix: bytes, lines: list[str]) -> bytes:
    need(prefix.endswith(b"\r\ng\r\n"), "missing map startup boundary")
    taken = set(re.findall(rb"(?im)^bp\s+(?:/\d+\s+)?([0-9a-f]{8})\s", prefix.lower()))
    for line in lines:
        site = re.match(r"bp\s+(?:/\d+\s+)?([0-9a-f]{8})\s", line.lower())
        if site:
            # A second breakpoint on one address silently replaces the first.
            need(site[1].encode() not in taken, "occupied breakpoint " + site[1])
            taken.add(site[1].encode())
    return prefix[:-3] + ("\r\n".join(lines) + "\r\n").encode("ascii") + prefix[-3:]


# --- checks before a start

@dataclass
class Plan:
    side: str
    image: bytes
    identity: dict
    marker: str
    commands: dict[str, bytes]
    sites: dict[str, int]
    proxy: bytes
    debugger: Path
    debugger_sha256: str
    game: Path
    rows: list[dict]
    save: Path
    save_bytes: bytes
    out: Path


def check_digest(data: bytes, expected: str) -> str:
    need(re.fullmatch(r"[0-9a-f]{64}", expected), "give the full SHA-256 of the executable")
    need(sha(data) == expected, "the executable is not the requested build")
    return expected


def check_output(out: Path, side: str) -> Path:
    """The folder of one side is always new. The other side may already stand beside it."""
    out = files.plain_path(out, existing=False)
    need(not (out / side).exists(), "the output folder exists already")
    need(not any((part / ".git").exists() for part in (out, *out.parents)), "the output folder lies in a repository")
    return out


def check_proxy(path: Path) -> bytes:
    data = files.read_file(path, MAX_FILE)
    hidden._pe_x86(path)
    need(sha(data) in PROXIES, "not the reviewed ddraw.dll that keeps its pictures in memory")
    return data


def check_debugger(path: Path) -> str:
    digest = hidden._pe_x86(path)
    data = files.read_file(path, MAX_FILE).lower()
    name = "originalfilename\0".encode("utf-16-le")
    at_name = data.find(name)
    need(path.name.lower() == "cdb.exe" and at_name >= 0
         and "cdb.exe".encode("utf-16-le") in data[at_name + len(name):at_name + len(name) + 32],
         "the debugger is not x86 CDB")
    return digest


def identify(exe: Path, side: str, digest: str) -> dict:
    if side == "original":
        need(digest == candidate.ORIGINAL_SHA256, "the original is another executable")
        return dict(profile="retail", resolution="640x480", stage="unchanged-retail-reference",
                    recipe_revision="original_retail", candidate_sha256=digest, original_sha256=digest)
    declared = json.loads(files.read_file(exe.with_suffix(".candidate.json"), MAX_FILE))
    need(declared["candidate_sha256"] == digest, "the record beside the executable describes another build")
    need(declared["original_sha256"] == candidate.ORIGINAL_SHA256, "the build has another original")
    need(declared["resolution"] == "1920x1080", "only the 1920x1080 build has these routes")
    slots = declared["startup_slot_list"]
    need((slots["native_row_top"], slots["row_pitch"], slots["rows"]) == (155, 22, 10), "unknown load list")
    return {key: declared[key] for key in ("profile", "resolution", "stage", "recipe_revision", "candidate_sha256",
                                           "original_sha256", "startup_slot_list")}


def build_commands(image: bytes, identity: dict, side: str, routes) -> tuple[str, dict[str, bytes]]:
    probe, contract = candidate.render_probe(image, identity, "")
    prefix = hidden.map_command_script(probe.encode("ascii"), identity, {"probe_contract": contract}, route="map-idle",
                                       duration=600, soak_template=(ROOT / hidden.SOAK_TEMPLATE).read_bytes())
    prefix = shift_load_point(prefix, SIZES[side], identity.get("startup_slot_list", {}).get("origin"))
    return contract["acceptance_marker"], {route: join_commands(prefix, route_lines(route, side)) for route in routes}


def prepare(args) -> Plan:
    image = files.read_file(args.exe, MAX_FILE)
    digest = check_digest(image, args.sha256.lower())
    out = check_output(args.out, args.side)
    proxy, debugger_sha = check_proxy(args.proxy), check_debugger(args.cdb)
    identity = identify(args.exe, args.side, digest)
    checked = {route: check_sites(route, args.side, image) for route in args.routes}
    marker, commands = build_commands(image, identity, args.side, args.routes)
    return Plan(args.side, image, identity, marker, commands, checked, proxy, args.cdb, debugger_sha, args.game,
                hidden.asset_inventory(args.game), args.save, files.read_file(args.save, MAX_FILE), out)


def describe(plan: Plan) -> dict:
    """The plan without a folder of this machine."""
    return dict(schema=SCHEMA, side=plan.side, size=SIZES[plan.side], candidate_sha256=sha(plan.image),
                stage=plan.identity["stage"], recipe_revision=plan.identity["recipe_revision"],
                save_sha256=sha(plan.save_bytes), proxy_sha256=sha(plan.proxy), debugger_sha256=plan.debugger_sha256,
                game_files=len(plan.rows), game_bytes=sum(row["bytes"] for row in plan.rows),
                routes={route: dict(sites_checked=plan.sites[route], command_bytes=len(text), command_sha256=sha(text),
                                    pictures=PICTURES[route]) for route, text in plan.commands.items()})


# --- one start

def stage(plan: Plan, game: Path, static: bool):
    """Copy the large archives once, and everything the game may write anew for every start."""
    for row in plan.rows:
        if row["path"].startswith(STATIC) == static:
            target = game / row["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(plan.game / row["path"], target)
    if not static:
        (game / "save").mkdir(exist_ok=True)
        (game / "save/0.dat").write_bytes(plan.save_bytes)
        if plan.save.with_suffix(".fac").is_file():  # What the slot's player has explored belongs to the save.
            shutil.copyfile(plan.save.with_suffix(".fac"), game / "save/0.fac")


def source_state(plan: Plan) -> str:
    """Names, sizes and times of the player's files, to show that no run changed them."""
    rows = [plan.game / row["path"] for row in plan.rows] + [plan.save]
    return sha(json.dumps([(p.stat().st_size, p.stat().st_mtime_ns) for p in rows]).encode())


def remove(folder: Path):
    """A process that just ended can hold its files for a moment."""
    for _ in range(20):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.25)
    raise OSError("the private game folder could not be removed")


def read_log(text: str, marker: str) -> tuple[dict, list[str]]:
    """What the debugger said. Echoed commands start with a prompt and so never look like a marker."""
    lines = [line.strip() for line in text.splitlines()]
    marks = [line for line in lines if line.startswith(("SWEEP_", "HDSESSION_PLAYGAME", "HDSESSION_AV", "MCAP_"))]
    failures = []
    if marker not in lines:
        failures.append("the loaded image was not confirmed")
    if "SWEEP_DONE" not in lines:
        failures.append("the route did not reach its end")
    failures += [line for line in marks if re.match(r"SWEEP_REJECT|MCAP_\w*REJECT|HDSESSION_AV|SWEEP_ARMY_SELECTION_FAIL", line)]
    failures += [line[:120] for line in lines if re.match(r"\^ |Couldn't resolve|Memory access error|Unable to (read|write)", line)][:5]
    camera = re.findall(r"^SWEEP_CAMERA scroll=\((\d+),(\d+)\)$", "\n".join(marks), re.M)
    if not camera:
        failures.append("no camera position")
    return dict(camera=[int(v) for v in camera[-1]] if camera else None, markers=marks[:300]), failures


def collect(source: Path, folder: Path, route: str, side: str) -> tuple[dict, dict, list[str]]:
    """Move the pictures into the route's folder. Every moment needs its screen, its backing and its colors."""
    pictures, palettes, failures = {}, {}, []
    for path in sorted(source.glob("*.indexed8")):
        data = path.read_bytes()
        size = SIZES["original"] if path.stem.endswith("640") else SIZES["hd"]
        if len(data) != size[0] * size[1]:
            failures.append(f"{path.name} is incomplete")
        elif len(set(data)) < 2:
            failures.append(f"{path.name} has one color")
        pictures[path.name] = dict(width=size[0], height=size[1], sha256=sha(data))
        (folder / path.name).write_bytes(data)
    screen = "-primary.indexed8" if side == "hd" else "-primary640.indexed8"
    for name in PICTURES[route]:
        if name + screen not in pictures:
            failures.append(f"no screen picture {name}")
        if not {name + "-backing.indexed8", name + "-backing640.indexed8"} & set(pictures):
            failures.append(f"no backing picture {name}")
        path = source / f"{name}-palette.bin"
        data = path.read_bytes() if path.is_file() else b""
        if len(data) != 1024:
            failures.append(f"no colors of {name}")
            continue
        palettes[name] = sha(data)
        (folder / path.name).write_bytes(data)
    # The proxy itself writes a file whenever it is given new colors. This shows that the debugger read the right place.
    last = source.parent / "ddraw_surfdump_palette.bin"
    if not last.is_file() or palettes.get(PICTURES[route][-1]) != sha(last.read_bytes()):
        failures.append("the colors of the last picture are not those of the proxy")
    return pictures, palettes, failures


def start(plan: Plan, route: str, game: Path, timeout: float, job_type) -> tuple[dict, list[str], str]:
    """Run the game once. Only the processes of this job are ended, whatever happens."""
    for name in ("pictures", "save"):
        shutil.rmtree(game / name, ignore_errors=True)
    for name in ("cdb.log", "ddraw_surfdump_palette.bin", "ddraw_surfdump_proxy.log"):
        (game / name).unlink(missing_ok=True)
    stage(plan, game, static=False)
    (game / "pictures").mkdir()
    (game / EXE).write_bytes(plan.image)
    (game / "ddraw.dll").write_bytes(plan.proxy)
    (game / "session.cdb").write_bytes(plan.commands[route])
    environment = dict(os.environ, CLASH_PROXY_PRESENT="0", _NT_SYMBOL_PATH=".", _NT_ALT_SYMBOL_PATH="")
    result, failures, job, begun = {}, [], job_type(), time.monotonic()
    try:
        job.open()
        handle, _ = job.spawn(plan.debugger, ["-y", ".", "-logo", str(game / "cdb.log"), "-cf",
                                              str(game / "session.cdb"), str(game / EXE)], game, environment)
        deadline, seen_bytes, tail = begun + LOAD_LIMIT, 0, b"\n"
        while job.alive(handle):
            if tail is not None and (game / "cdb.log").exists():
                with (game / "cdb.log").open("rb") as stream:
                    stream.seek(seen_bytes)
                    block = stream.read()
                seen_bytes, tail = seen_bytes + len(block), tail[-40:] + block
                if b"\nHDSESSION_PLAYGAME pid=" in tail:  # The map is open. Only from here the route's own time counts.
                    deadline, tail = time.monotonic() + timeout, None
            if time.monotonic() > deadline:
                failures.append("timeout")
                break
            time.sleep(0.5)
    except Exception as error:  # A failed start is a result too. The job is closed below.
        failures.append(f"start failed, {type(error).__name__}")
    finally:
        cleanup = job.close()
    result.update(cleanup_verified=cleanup["cleanup_verified"], seconds=round(time.monotonic() - begun, 1))
    if not cleanup["cleanup_verified"]:
        failures.append("the owned processes were not all ended")
    log = game / "cdb.log"
    text = log.read_bytes().decode("latin-1") if log.exists() else ""
    seen, wrong = read_log(text, plan.marker)
    proxy_log = game / "ddraw_surfdump_proxy.log"
    said = proxy_log.read_text("latin-1") if proxy_log.exists() else ""
    if "present_enabled=0" not in said or "present_enabled=1" in said:
        wrong.append("the proxy did not confirm that it stays off the screen")
    return result | seen, failures + wrong, text


def lost_breakpoint(failures: list[str]) -> bool:
    """Under load CDB can miss a breakpoint. The game then goes on without a fault and the route never ends."""
    return "the route did not reach its end" in failures and not any(
        line.startswith(("SWEEP_REJECT", "MCAP_", "HDSESSION_AV", "SWEEP_ARMY", "start failed", "the owned"))
        for line in failures)


def record_route(plan: Plan, route: str, game: Path, timeout: float, job_type=hidden.HiddenJob) -> dict:
    folder = plan.out / plan.side / route
    folder.mkdir(parents=True)
    attempts = []
    for attempt in range(1 + REPEATS):
        result, failures, text = start(plan, route, game, timeout, job_type)
        if not lost_breakpoint(failures) or attempt == REPEATS:
            break
        attempts.append(dict(failures=failures, seconds=result["seconds"], last_markers=result["markers"][-3:]))
        (folder / f"cdb-lost-{attempt + 1}.log.gz").write_bytes(gzip.compress(text.encode("latin-1")))
    pictures, palettes, missing = collect(game / "pictures", folder, route, plan.side)
    (folder / "cdb.log.gz").write_bytes(gzip.compress(text.encode("latin-1")))
    producer = Path(__file__).read_bytes().replace(b"\r\n", b"\n")
    report = dict(schema=SCHEMA, route=route, side=plan.side, candidate_sha256=sha(plan.image),
                  stage=plan.identity["stage"], recipe_revision=plan.identity["recipe_revision"],
                  save_sha256=sha(plan.save_bytes), proxy_sha256=sha(plan.proxy), debugger_sha256=plan.debugger_sha256,
                  command_sha256=sha(plan.commands[route]), producer_sha256=sha(producer),
                  sites_checked=plan.sites[route], failures=failures + missing, pictures=pictures,
                  palettes=palettes, lost_attempts=attempts,
                  capture="hidden desktop, x86 CDB, memory surfaces", visible_runtime=False, physical_input=False,
                  promotion_ready=False, **result)
    (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return report


def record(plan: Plan, timeout: float, job_type=hidden.HiddenJob) -> list[dict]:
    """Run all routes one after another in one private copy of the game, which is always removed."""
    size = sum(row["bytes"] for row in plan.rows)
    files._reserve(plan.out, size + 512 * 1024 * 1024)
    (plan.out / plan.side).mkdir(parents=True)
    before, reports = source_state(plan), []
    game = Path(tempfile.mkdtemp(prefix="hd-routes-"))
    try:
        files._reserve(game, size + 64 * 1024 * 1024)
        stage(plan, game, static=True)
        for route in plan.commands:
            reports.append(record_route(plan, route, game, timeout, job_type))
            print(json.dumps({key: reports[-1][key] for key in ("route", "camera", "seconds", "failures")}
                             | {"lost": len(reports[-1]["lost_attempts"])}), flush=True)
    finally:
        remove(game)
    need(source_state(plan) == before, "a file of the given game folder changed during the runs")
    return reports


def route_list(text: str) -> tuple[str, ...]:
    routes = tuple(text.split(","))
    if len(set(routes)) != len(routes) or not set(routes) <= set(ROUTES):
        raise argparse.ArgumentTypeError("routes are " + ",".join(ROUTES))
    return routes


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--side", choices=tuple(SIZES), required=True)
    parser.add_argument("--exe", type=Path, required=True, help="the build, with its .candidate.json beside it, or the original")
    parser.add_argument("--sha256", required=True, help="full digest of --exe")
    parser.add_argument("--game", type=Path, required=True, help="folder with the player's own game data, only read")
    parser.add_argument("--save", type=Path, required=True, help="save file for slot 0")
    parser.add_argument("--proxy", type=Path, required=True, help="the non-presenting ddraw.dll")
    parser.add_argument("--out", type=Path, required=True, help="pictures go to <out>/<side>/<route>")
    parser.add_argument("--routes", type=route_list, default=ROUTES, help="comma list, default all")
    parser.add_argument("--cdb", type=Path, default=hidden.CDB, help="x86 cdb.exe")
    parser.add_argument("--timeout", type=float, default=180, help="seconds for a route after the save was loaded")
    parser.add_argument("--execute", action="store_true", help="run the game on a private desktop")
    args = parser.parse_args(argv)
    try:
        plan = prepare(args)
    except (ValueError, OSError, KeyError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return 2
    print(json.dumps(describe(plan), indent=1), flush=True)
    if not args.execute:
        return 0
    return 1 if any(report["failures"] for report in record(plan, args.timeout)) else 0


if __name__ == "__main__":
    raise SystemExit(main())
