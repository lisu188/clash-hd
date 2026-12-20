"""Hidden World200 save selector, in-game reload and map return verification."""

from src.world200.native_start import LABEL_BYTES, PLANES, ROUTES, ROUTE_BYTES, SEED_OFFSET, SLOT_BYTES
from src.world200.persistence import ARMY_BASE, ARMY_STRIDE, BUILDING_BASE

LABEL = b"200".ljust(16, b"\0")
STATE_BYTES = ROUTES + ROUTE_BYTES
CAPTURES = ("save-list", "save-name", "load-list")
SITES = (
    (0x409CE0, "b801000000"), (0x409CEA, "e8a19e0100"),
    (0x409D00, "31c0e849b0"), (0x409D07, "a3641b5100"),
    (0x444D50, "5351525657"), (0x444F69, "85c00f84c5"),
    (0x444F7C, "d3f83d7403"), (0x444F9A, "d3fa81eaba"),
    (0x44502B, "85c0740731"), (0x445249, "89c583f8ff"),
    (0x445224, "85c0740731"), (0x44489D, "e92cffffff"),
    (0x4449AC, "56a1183d54"), (0x40B8B6, "833df80252"),
)


def compare_states(slot, start, restore, returned):
    """Compare the exact loader copy before handle relinking and the subsequent live orders."""
    if len(slot) != SLOT_BYTES or any(len(m) != STATE_BYTES for m in (start, restore, returned)):
        raise ValueError("Invalid World200 selector state length")
    if slot[:LABEL_BYTES] != LABEL:
        raise ValueError("Wrong saved row")
    # Validate immediately on returning from the private reader. The original
    # loader subsequently relinks the object handles and advances animations.
    cursor = LABEL_BYTES
    for offset, size in PLANES:
        if restore[offset:offset+size] != slot[cursor:cursor+size]:
            raise ValueError(f"Native restore differs at plane {offset:#x}")
        cursor += size
    book = slot[SEED_OFFSET+4:]
    for memory in (start, restore, returned):
        if memory[ROUTES:] != book:
            raise ValueError("Pending orders changed across the slot dialog")
    # The last four bytes of each army record are a runtime handle. Keep
    # coordinates, owner, units, all 100 waypoints and the hidden flag.
    for army in range(ARMY_BASE, BUILDING_BASE, ARMY_STRIDE):
        record = slice(army, army + ARMY_STRIDE - 4)
        if start[record] != restore[record] or returned[record] != restore[record]:
            raise ValueError("Army changed across the slot dialog")
    return dict(plane_bytes=cursor - LABEL_BYTES, route_bytes=len(book),
                army_records=(BUILDING_BASE - ARMY_BASE) // ARMY_STRIDE)


def install(bp, log, stop, capture, done, slot):
    """Call both native callbacks. Let the menu write the name and select reload.

    t0 counts the open dialogs. t8 counts scan codes passed to the game's
    character mapper. The 640x480 dialog is centered in the HD surface.
    """
    mode = "poi(@$t19+143d1c)"
    picked = "dwo(@$t19+143d18)"
    label = "poi(@$t19+143d28)"
    row = f"0n{slot}"
    bp(0x444D50, '.if (@eax==1) { .echo W200_MENU_SAVE } .else { .echo W200_MENU_LOAD }; gc')
    # The native painter reads this slot once on opening Load and once
    # with the selected row highlighted before double-click handling.
    bp(0x44489D, f'.if ((@$t0==2) & (poi(@esp+14)=={row})) {{ '
       '.if (poi(@esp)!=00303032) { ' + stop("load_name")
       + f' }}; .if ({picked}==0x0ffffffff) {{ .echo W200_MENU_NAMED }} '
       + f'.elsif ({picked}=={row}) {{ .echo W200_MENU_HIGHLIGHT }} .else {{ '
       + stop("menu_highlight") + ' } }; gc')
    bp(0x444F69, 'r @$t7=@$t7+1; .if (@$t7>0n12) { dd @$t19+143d14 L9; ' + stop("menu_poll_limit")
       + f' }}; .if ({picked}==0x0ffffffff) {{ '
       f'.if ((@$t0==1) & ({mode}==1)) {{ ' + capture("save-list", modal=True)
       + f'}} .elsif ((@$t0==2) & ({mode}==0)) {{ ' + capture("load-list", modal=True)
       + '} .else { ' + stop("menu_mode") + ' }; r eax=1 } '
       + f'.elsif ({picked}=={row}) {{ r eax=0 }} .else {{ dd @$t19+143d14 L9; '
       + stop("menu_selection") + ' }; gc')
    # Replace the read registers only, leaving both comparisons and the
    # native row division intact. Y = 442 + 22*slot + 9.
    bp(0x444F7C, 'r eax=0n960<<@cl; gc')
    bp(0x444F9A, f'r edx=0n{451+22*slot}<<@cl; gc')
    bp(0x44502B, f'.if ({picked}!={row}) {{ ' + stop("menu_row") + ' }; '
       + log("MENU_ROW %d %d", f"{mode}, {picked}") +
       '.if (@$t0==1) { r eax=0 } .else { r eax=1 }; gc')
    # Three key reads, then the native Enter branch. No writes to the
    # text buffer or keyboard, no mouse, no window messages.
    bp(0x445249, '.if (@$t8==0) { r eax=3 } .elsif (@$t8<3) { r eax=b } '
       '.else { r eax=0xffffffff }; r @$t8=@$t8+1; gc')
    bp(0x445224, '.if (@$t8==3) { '
       + f'.if (({label}!=00303032) | (poi(@$t19+143d24)!=3)) {{ ' + stop("menu_name")
       + ' }; .echo W200_MENU_TYPED; ' + capture("save-name", modal=True)
       + 'r eax=1 } .else { r eax=0 }; gc')
    bp(0x4443E0, f'.if ((@eax!={row}) | (@edx!=@$t19+143d28) | (poi(@esp)!=@$t19+449a4)) {{ '
       + stop("menu_save_caller") + ' }; .echo W200_MENU_WRITE; gc')
    bp(0x4449A4, '.if (@eax!=1) { ' + stop("menu_write") + f' }}; .echo W200_SAVED {slot}; gc')
    bp(0x409CEA, '.echo W200_MENU_CLOSED; gc')
    bp(0x4449AC, f'.if ({picked}!={row}) {{ ' + stop("menu_missing") + ' }; .echo W200_MENU_FOUND; gc')
    bp(0x409D07, f'.if (@eax!={row}) {{ ' + stop("menu_result") + ' }; .echo W200_MENU_REQUEST; gc')
    bp(0x40B9CF, f'.if ((@$t0!=2) | (poi(@$t19+111b64)!={row}) | (poi(@$t19+1202f8)!=1)) {{ '
       + stop("menu_exit") + ' }; .echo W200_MENU_LEAVE; gc')
    # The save callback redraws the map. Finish that repaint before opening
    # Load, then return to the human loop so it can process the requested slot.
    bp(0x40B0E5, '.if (@esp!=@$t14) { ' + stop("menu_stack") + ' }; '
       '.if (@$t0==1) { .echo W200_MENU_REPAINT; r @$t16=poi(poi(@$t19+1202e0)+4); '
       + capture("saved") + 'r @$t0=2; r esp=@esp-4; ed @esp (@$t19+b0e5); r eip=@$t19+9d00 }; gc')
    return ('.if (@$t0==0) { ' + capture("start") + 'r @$t0=1; r @$t14=@esp; '
            'r esp=@esp-8; ed @esp (@$t19+adf0) (@$t19+b0e5); r eip=@$t19+9ce0 '
            '} .elsif (@$t0==2) { ' + capture("returned") + done + ' } .else { '
            + stop("menu_poll") + ' }; gc')


def events(slot):
    return ["MENU_SAVE", f"MENU_ROW 1 {slot}", "MENU_TYPED", "MENU_WRITE",
            f"SAVED {slot}", "MENU_CLOSED", "MENU_REPAINT", "VIEW saved",
            "MENU_LOAD", "MENU_NAMED", "MENU_HIGHLIGHT", f"MENU_ROW 0 {slot}", "MENU_FOUND",
            "MENU_REQUEST", "MENU_LEAVE", f"LOAD_SLOT {slot}", "RESTORE",
            "LOAD_FACTS", "MENU_RESTART"]
