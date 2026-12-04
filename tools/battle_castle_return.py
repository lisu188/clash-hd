"""Extend the audited battle-to-Peasants route through native controls and map restoration."""

import struct
from pathlib import Path
from src.patcher import battle_hd_complete_present_bounds as stage
from src.patcher import battle_hd_complete_mouse as mouse_stage
from src.patcher import battle_hd_complete_castle_panel as panel_stage

STAGES = (stage, mouse_stage, panel_stage)

MARKERS = (
    "BATTLE_CASTLE_INCREMENT",
    "BATTLE_CASTLE_INCREMENT_RETURN",
    "BATTLE_CASTLE_BACK",
    "BATTLE_CASTLE_CONTROLS_RELEASED",
    "BATTLE_CASTLE_NATIVE_RETURN",
    "BATTLE_CASTLE_FORCE_OVERVIEW_EXIT",
    "BATTLE_CASTLE_MAP_RESTORED",
    "BATTLE_CASTLE_MAP_LOOP",
    "BATTLE_CASTLE_MAP_REDRAW_RETURNED",
)
STEMS = ("post-castle-map-natural-primary", "post-castle-map-primary")
OFFSCREEN = "post-castle-map-offscreen"


def extend(commands, folder: Path, image, meta):
    pe = stage.pe
    pe._require(
        (meta["stage"], pe._sha(image))
        in {(item.STAGE, item.CANDIDATE_SHA256) for item in STAGES},
        "clipped tactical stage required",
    )
    old = "L?1fa400; q } .else { .echo COMPLETE_BATTLE_REJECT_PEASANTS"
    pe._require(commands.count(old) == 1, "Peasants first-present capture boundary differs")
    commands = commands.replace(
        old, "L?1fa400; r @$t0=0n10; gc } .else { .echo COMPLETE_BATTLE_REJECT_PEASANTS"
    )
    neutral = ".if (@$t18 == 0) { eb 005451c0 00; ed 00544d04 0; }"
    pe._require(commands.count(neutral) == 1, "inherited menu cleanup differs")
    commands = commands.replace(
        neutral, ".if ((@$t18==0) & (@$t0!=0n20) & (@$t0!=0n22)) { eb 005451c0 00; ed 00544d04 0; }"
    )
    # The first visit is already bound to this thread and stack. Its fixed
    # first-entry state machine must disarm before Back revisits the overview.
    for va in (0x42239F, 0x4223C1, 0x422590, 0x42262C, 0x42B0A0, 0x42B35E):
        prefix = f"\nbp {va:08x} "
        pe._require(commands.count(prefix) == 1, "duplicate initial castle observer")
        commands = commands.replace(prefix, f"\nbp /1 {va:08x} ")
    view = pe.inspect_pe(image)
    pe._require(len(meta["guarded_map_presentation_calls"]) == 5, "five clipped copies required")
    for va in meta["guarded_map_presentation_calls"]:
        at = view.file_offset(va - view.image_base, 5)
        pe._require(
            image[at] == 0xE8
            and va + 5 + struct.unpack_from("<i", image, at + 1)[0] < meta["allocation"]["code_va"],
            "map copy guard must belong to the authenticated facility parent",
        )
    marker = 'bp 0040b0c8 ".if ((@$t19 == 3)'
    pe._require(commands.count(marker) == 1, "map poll ownership boundary differs")

    def capture(name):
        return f".writemem {(folder/(name+'.indexed8')).as_posix()} poi(poi(0051d57c)+5c) L?1fa400"

    map_return = (
        ".if ((@$t0==0n14) & (@$tid==@$t16) & (@$t6>=4)) { "
        ".if ((@esp!=(@$t17+4)) | (poi(00532048)!=0) | (poi(005199d8)!=0040ad40) | "
        "(wo(poi(005202e0))!=0n1920) | (wo(poi(005202e0)+2)!=0n1080) | "
        "(poi(poi(0051d57c)+48)!=0n1920)) { .echo BATTLE_CASTLE_REJECT_MAP; q }; "
        ".echo BATTLE_CASTLE_MAP_LOOP; " + capture(STEMS[0]) + "; r @$t0=0n15; r @$t5=@$t6 } "
        ".elsif ((@$t0==0n15) & (@$tid==@$t16) & (@$t6>@$t5)) { "
        ".if (@esp!=(@$t17+4)) { .echo BATTLE_CASTLE_REJECT_REDRAW; q }; "
        ".echo BATTLE_CASTLE_MAP_REDRAW_RETURNED; "
        + capture(STEMS[1])
        + f"; .writemem {(folder/(OFFSCREEN+'.indexed8')).as_posix()} poi(poi(005202e0)+4) L?1fa400; q }}"
    )
    commands = commands.replace(marker, 'bp 0040b0c8 "' + map_return + " .elsif ((@$t19 == 3)")

    def hit(x, y):
        return f"ed 00544cfc (0n{x}<<by(0054512c)); ed 00544d00 (0n{y}<<by(0054512c)); eb 00544d04 1"

    increment, back = hit(829, 487), hit(730, 750)
    lines = [
        'bp 00406fa1 ".if (((@$t0==0n14) | (@$t0==0n15)) & (@$tid==@$t16)) { r @$t6=@$t6+1 }; gc"',
        'bp 0042ad44 ".if ((@$t0==0n23) & (@$tid==@$t16) & (@eax==00544cd8)) { eb 005451c0 0; eb 00544d04 0 }; gc"',
        f'bp 0042b37f ".if ((@$t0==0n10) | (@$t0==0n21)) {{ .if ((@$tid!=@$t16) | (@eax!=00514840) | (@edi!=@eax) | (poi(00531cf4)!=@$t1)) {{ .echo BATTLE_CASTLE_REJECT_SCAN; q }}; .if (@$t0==0n10) {{ {increment}; r @$t0=0n20 }} .else {{ {back}; r @$t0=0n22 }} }}; gc"',
        'bp 0042ac80 ".if ((@$t0!=0n20) | (@$tid!=@$t16) | (@eax!=00514840) | (poi(@esp)!=00419c60) | ((by(@$t1+1b4)&3f)!=0)) { .echo BATTLE_CASTLE_REJECT_INCREMENT; q }; .echo BATTLE_CASTLE_INCREMENT; eb 00544d04 0; r @$t0=0n23; gc"',
        'bp 00419c60 ".if (@$t0==0n23) { .if ((@$tid!=@$t16) | (@ebx!=00514840) | ((by(@$t1+1b4)&3f)!=1)) { .echo BATTLE_CASTLE_REJECT_INCREMENT_RETURN; q }; .echo BATTLE_CASTLE_INCREMENT_RETURN; r @$t0=0n21 }; gc"',
        'bp 0042a990 ".if ((@$t0!=0n22) | (@$tid!=@$t16) | (@eax!=005149e8) | (poi(@esp)!=00419c60)) { .echo BATTLE_CASTLE_REJECT_BACK; q }; .echo BATTLE_CASTLE_BACK; eb 00544d04 0; r @$t0=0n24; gc"',
        'bp 0042b398 ".if ((@$t0!=0n24) | (@$tid!=@$t16) | (poi(00531ce8)!=1) | (poi(00514840)!=0n174) | (poi(005149e8)!=0n42) | (poi(0053242c)!=0n184) | (poi(00532430)!=0n279)) { .echo BATTLE_CASTLE_REJECT_LEAVE; q }; .echo BATTLE_CASTLE_CONTROLS_RELEASED; r @$t0=0n11; gc"',
        'bp /1 0042262e ".if ((@$t0!=0n11) | (@$tid!=@$t16) | (@esp!=(@$t4-0n56))) { .echo BATTLE_CASTLE_REJECT_CALLBACK_RETURN; q }; .echo BATTLE_CASTLE_NATIVE_RETURN; r @$t0=0n12; gc"',
        'bp 004223cb ".if ((@$t0==0n12) & (@$tid==@$t16)) { .echo BATTLE_CASTLE_FORCE_OVERVIEW_EXIT; r eax=1; r @$t0=0n13 }; gc"',
        'bp /1 004224b7 ".if ((@$t0!=0n13) | (@$tid!=@$t16)) { .echo BATTLE_CASTLE_REJECT_MAP_RESTORE; q }; .echo BATTLE_CASTLE_MAP_RESTORED; r @$t0=0n14; r @$t6=0; gc"',
    ]
    for va in meta["guarded_map_presentation_calls"]:
        lines.append(
            f'bp {va:08x} ".if ((@$t0==0n13) & (@$tid==@$t16)) {{ .echo BATTLE_CASTLE_COPY_{va:08X} }}; gc"'
        )
    if meta["stage"] == panel_stage.STAGE:
        dispatch = meta["castle_return_panel"]["dispatch"]
        lines.extend((
            f'bp {dispatch:08x} ".if ((@$t0==0n14) & (@$tid==@$t16)) {{ .echo BATTLE_CASTLE_REPAINT_ENTER }}; gc"',
            f'bp {dispatch+5:08x} ".if ((@$t0==0n14) & (@$tid==@$t16)) {{ .echo BATTLE_CASTLE_REPAINT_RETURN; '
            + capture("castle-repaint-primary")
            + f'; .writemem {(folder/"castle-repaint-backing.indexed8").as_posix()} poi(poi(005202e0)+4) L?1fa400 }}; gc"',
        ))
    pe._require(commands.endswith("\ng\n"), "execution boundary differs")
    return commands[:-2] + "\n".join(lines) + "\ng\n"
