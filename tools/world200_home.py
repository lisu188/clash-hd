"""Hidden World200 return orders using the original minimap, tile dispatcher and queue."""
from __future__ import annotations

import re


def install(bp, log, stop, capture, end_turn):
    """Use the first army and the tile just south of the human castle.

    t0 is the completed action: 1 recenter, 2 select, 5 pan home, 3 plan,
    4 confirm. The destination stays in view through both map clicks. The
    standard probe restricts map substitutions to phases 2 through 4.
    """
    x, y = "wo(@$t1)", "wo(@$t1+2)"
    left, top = "poi(@$t18+222e8)", "poi(@$t18+222ec)"
    gx, gy = "by(@$t4)", "(by(@$t4+1)+2)"
    selected = "dwo(@$t19+111b58)"
    count = "dwo(@$t1+13c)"
    book = "@$t18+150000"
    bp(0x40DC1F, '.if ((@$t0!=1) & (@$t0!=5)) { ' + stop("home_minimap") + ' }; r eax=1; gc')
    for va, reg, here, goal, origin in ((0x40DC4A, 'eax', x, gx, 1667), (0x40DC74, 'edx', y, gy, 15)):
        bp(va, f'.if (@$t0==1) {{ r {reg}=({here}+0n{origin})<<by(@$t19+14512c) }} '
           f'.else {{ r {reg}=({goal}+0n{origin})<<by(@$t19+14512c) }}; gc')
    bp(0x408594, '.if (@$t0!=0) { ' + log("HOME_SEEN %d %d %d", "@ebp, poi(@esp+54), @eax")
       + '.if ((@eax==0) | (@$t0<2) | (@$t0>4)) { ' + stop("home_fog") + ' } }; gc')
    bp(0x409854, f'.if ((@$t0!=2) | ({selected}!=0)) {{ ' + stop("home_selection")
       + ' }; .echo W200_HOME_PICK; gc')
    bp(0x409A6C, '.if ((@$t0!=3) | (@eax!=0)) { ' + stop("home_plan") + ' }; '
       + log("HOME_PLAN %d %d %d %d", "@edx, @ebx, @ecx, poi(@esp)") + 'gc')
    fields = (f"{x}, {y}, by(@$t1+e), {count}, by({book}), by({book}+1), "
              f"by({book}+2), by({book}+3), by({book}+4), by({book}+5), dwo({book}+8), "
              "by(@$t1+140), by(@$t1+141)")
    values = " ".join(["%d"] * 13)
    # 00411F60 checks the stack's minimum AP against the next queued cost.
    # A tired army can spend a day waiting. Observe both the comparison and
    # the caller's refusal without changing the branch, AP or the queue.
    bp(0x411FE6, '.if ((@$t0==4) & (poi(@esp+14)==@$t19+9bca) & (@eax<@esi)) { '
       + log("HOME_SHORT %d %d %d %d", f"@ecx, @eax, @esi, wo(@$t1+13e+4*{count})") + '}; gc')
    bp(0x409BCA, '.if ((@$t0==4) & (@eax==0)) { ' + log("HOME_WAIT " + values, fields) + '}; gc')
    bp(0x409C0E, f'.if ((@$t0!=4) | (@eax!=0) | (@edx!=1) | ({count}==0) | ({count}>0n100)) {{ '
       + stop("home_confirm") + ' }; ' + log("HOME_CONFIRM " + values, fields) + 'gc')
    bp(0x409C13, log("HOME_ADVANCE " + values, fields)
       + f'.if ((@$t0!=4) | ({count}>0n100)) {{ ' + stop("home_advance") + ' }; '
       + f'.if (({x}=={gx}) & ({y}=={gy}) & ({count}==0)) {{ r @$t5=1 }}; gc')
    branch = (
        '.if (@esp!=@$t14) { ' + stop("home_stack") + ' }; '
        '.if (@$t0==1) { '
        + log("HOME_CENTER %d %d %d %d %d %d", f"{x}, {y}, {left}, {top}, {selected}, {count}")
        + f'.if ({selected}==0x0ffffffff) {{ r @$t0=2 }} .else {{ r @$t0=5 }} }} '
        '.elsif (@$t0==2) { r @$t0=5 } '
        '.elsif (@$t0==5) { '
        + log("HOME_AIM %d %d %d %d %d", f"{gx}, {gy}, {left}, {top}, {selected}")
        + f'.if ({count}==0) {{ r @$t0=3 }} .else {{ r @$t0=4 }} }} '
        '.elsif (@$t0==3) { r @$t0=4 } '
        '.elsif (@$t0==4) { r @$t0=0; ' + end_turn + ' } .else { ' + stop("home_phase") + ' }; '
        '.if (@$t0!=0) { '
        + f'.if ((@$t0!=2) & ({selected}!=0)) {{ ' + stop("home_owner") + ' }; '
        '.if ((@$t0==4) & (@$t12==0)) { ' + capture("ordered") + ' }; '
        + f'.if (@$t0==2) {{ r @$t2=(({x}-{left})*40)+40; r @$t3=(({y}-{top})*40)+30 }} '
        f'.else {{ r @$t2=(({gx}-{left})*40)+40; r @$t3=(({gy}-{top})*40)+30 }}; '
        'r esp=@esp-8; ed @esp (@$t19+adf0) (@$t19+b0e5); '
        '.if (@$t0==5) { r eip=@$t19+dc10 } .else { '
        '.if ((@$t2<20) | (@$t2>=0n1674) | (@$t3<10) | (@$t3>=0n1000)) { '
        + stop("home_offscreen") + ' }; r eip=@$t19+84a0 } }; gc'
    )
    bp(0x40B0E5, branch)
    return ('r @$t1=@$t18+23ee6; r @$t4=@$t18+7c6ea; r @$t14=@esp; r @$t0=1; '
            f'.if ((by(@$t1+4)!=0) | (wo(@$t1+6)!=5) | (by(@$t4+2)!=0) | '
            f'({x}<0n14) | ({y}<8) | ({x}>0n185) | ({y}>0n192)) {{ '
            + stop("home_start") + ' }')


def order(events, day, previous):
    """Bind the camera, selected unit, stored destination and AP to both clicks."""
    def need(ok, what):
        if not ok:
            raise ValueError(f"Invalid return order on day {day} ({what})")

    def read(prefix, size):
        need(events and events[0].startswith("HOME_" + prefix + " "), prefix)
        values = events.pop(0).split()[1:]
        need(len(values) == size and all(re.fullmatch(r"-?\d+", v) for v in values), prefix)
        return tuple(map(int, values))

    def eat(marker):
        need(events and events[0] == marker, marker)
        events.pop(0)

    x, y, left, top, selected, queue = read("CENTER", 6)
    need((left, top) == (x-14, y-8) and selected in (-1, 0) and 0 <= queue <= 100, "scout")
    if previous:
        need(previous[-1]["to"] == [x, y] and previous[-1]["remaining"] == queue > 0, "queue continuity")
    if selected == -1:
        eat(f"HOME_SEEN {x} {y} -1")
        eat("HOME_PICK")
    tx, ty, left, top, selected = read("AIM", 5)
    need((left, top) == (tx-14, ty-8) and selected == 0 and 14 <= tx < 186 and 8 <= ty < 193, "target")
    visible = f"HOME_SEEN {tx} {ty} -1"
    if not queue:
        eat(visible)
        eat(f"HOME_PLAN {x} {y} {tx} {ty}")
    if not previous:
        eat("VIEW ordered")
    eat(visible)
    def movement(prefix):
        ax, ay, ap, count, kind, owner, gx, gy, hx, hy, generation, sx, sy = read(prefix, 13)
        # A long route has a separate destination, owner and generation. On
        # its last segment only the reversed native queue holds the endpoint.
        if generation:
            need(0 < generation and count and (kind, owner, gx, gy) == (1, 0, tx, ty)
                 and (hx, hy) == (sx, sy) and 0 <= sx < 200 and 0 <= sy < 200, "stored destination")
        else:
            need(not any((kind, owner, gx, gy, hx, hy)), "retired route")
            if count:
                need((sx, sy) == (tx, ty), "final segment")
            else:
                # The game's empty queue can retain stale coordinates at +4.
                sx = sy = 0
        return ax, ay, ap, count, sx, sy, generation

    waiting = bool(events and events[0].startswith("HOME_SHORT "))
    if waiting:
        army, balance, cost, queued_cost = read("SHORT", 4)
        need(army == 0 and 0 <= balance < cost == queued_cost <= 255, "next step cost")
    ax, ay, before, length, sx, sy, generation = movement("WAIT" if waiting else "CONFIRM")
    need((ax, ay) == (x, y) and 0 < length <= 100 and (not queue or queue == length), "confirmation")
    if not queue:
        need(generation and max(abs(x - tx), abs(y - ty)) > 48, "long route")
    if previous:
        need(previous[-1]["goal"] == [tx, ty] and previous[-1]["after_generation"] == generation
             and previous[-1]["after_segment"] == [sx, sy], "changed order")
    if waiting:
        need(before == balance and queue == length, "insufficient movement points")
        previous.append(dict(day=day, start=[x, y], goal=[tx, ty], to=[x, y], planned=False,
                             ap_before=before, ap_after=before, queue=length, remaining=length,
                             segment=[sx, sy], after_segment=[sx, sy], generation=generation,
                             after_generation=generation, next_step_cost=cost))
        return
    bx, by, after, remaining, fx, fy, updated = movement("ADVANCE")
    need((bx, by) != (x, y) and 0 <= bx < 200 and 0 <= by < 200 and 0 <= after < before <= 255,
         "movement points or position")
    if remaining:
        need(0 < remaining <= 100, "queue size")
        if updated == generation:
            need(remaining < length and (sx, sy) == (fx, fy), "continuation")
        else:
            need(generation and (updated > generation or updated == 0) and (sx, sy) != (fx, fy),
                 "refill")
    else:
        need((bx, by) == (tx, ty) and not updated, "arrival")
    previous.append(dict(day=day, start=[x, y], goal=[tx, ty], to=[bx, by], planned=not queue,
                         ap_before=before, ap_after=after, queue=length, remaining=remaining,
                         segment=[sx, sy], after_segment=[fx, fy], generation=generation,
                         after_generation=updated))
