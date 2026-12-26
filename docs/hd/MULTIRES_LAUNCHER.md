# Experimental multi-resolution launcher

The standalone Windows launcher now contains Classic, Framed, Complete HD and
Modal Widgets. Its `hd_multires_v1` successors cover every preset above native
800x600: 1024x768, 1280x720, 1280x960, 1366x768, 1920x1080, 2560x1440,
3440x1440 and 3840x2160. That makes thirty-two independent profile/resolution
combinations. The first batch was 1920x1080, 2560x1440 and 3840x2160; the
second added the other five presets. The 800x600 cells keep their own recipes.
Every new combination remains **experimental**. Classic 800x600 remains the
stable reference. The launcher opens in HD at 1920×1080 by default.

Below the 1144-pixel wide-menu width, the Classic predecessor has no RX
extension section. Classic 1024x768 therefore adds its own `.hdcode` section
for the bounded map code instead of extending an existing tail.

## Using the launcher

[Extract the Windows ZIP](INSTALL.md) and open `ClashHDLauncher.exe`.
Choose the GOG folder if requested. **Play** prepares and launches the
selected resolution. **Create HD exe** stops after preparation. The first run selects 1920×1080 with expanded tactical battles. **Play** starts the prepared copy. Preparation
does not start the game or overwrite the original executable. The standalone
launcher needs neither Python nor a repository checkout; it contains no game,
wrapper DLL, game assets or saves.

The supported original SHA-256 remains
`500055d77d03d514e8d3168506bd10f67cd8569bcc450604ff8192f46cdaf3ae`.
The launcher remembers one HD resolution. All ten named sizes are available,
plus supported custom sizes. The [launcher guide](LAUNCHER.md#one-hd-setup)
lists the build for each size. Expanded battles use a separate
`battle/<revision>/<resolution>/` directory under the selected output root.
The four underlying profiles remain available through explicit command-line
options. Their original preferences are preserved independently.

The existing source CLI uses the same recipe registry:

```powershell
python -B src/launcher/run.py --profile completehd --resolution 3840x2160 --describe-plan
python -B src/launcher/run.py --profile completehd --resolution 3840x2160 --prepare
```

The new `hd_multires_v1` identity is separate from each frozen predecessor.
Explicit legacy stages still select their existing recipes. Other presets and
custom dimensions have not been qualified by this first batch.

## Implemented source behavior

- Framed-derived profiles install bounded full-map repaint and actual-world
  mouse admission, including owned army input where that profile provides it.
  Small maps no longer need to fill the full-tile viewport.
- Classic installs separate bounded map/partial-cell/mouse adapters while
  retaining Classic frame, native command descriptors and panel branches.
  It does not call a Framed builder under the Classic name.
- Tile size remains 64 pixels. Cells outside the actual world are excluded
  from targeting; camera clamping respects world bounds.
- Candidate preparation and launch verification reconstruct exact bytes,
  metadata and a canonical initial-image probe. A private source issuer rejects
  altered frozen producers and ignores replaceable public builder aliases.
- The package contains a fixed allowlist of exact source resources because
  those constructors authenticate their own source. A compiled inventory
  identity checks the extracted resources before exposing HD backends.
- The successor records checked predecessor source bindings as canonical
  relative paths. Historical recipes retain their metadata; temporary one-file
  extraction directories do not become part of the new candidate identity.

These are installed source/byte capabilities. They are not fresh native input,
screen composition, save/load or endurance acceptance.

## Verification and remaining acceptance

The public source/CPU tests use authored synthetic memory and callbacks. An
optional local lane constructs all thirty-two candidates from the exact user-owned
original without executing the game:

```powershell
python -B tools/test_hd_multires_candidate.py --original-backed C:/Clash/clash95.exe
python -B tools/test_hd_multires_installed_cpu.py --original-backed C:/Clash/clash95.exe
```

`tools/hd_multires_qualification.py` prepares immutable candidate bundles or
authenticates their executable, metadata, probe, original and current launcher
catalog. Its selected-cell report keeps the whole release target at 36 and
never promotes missing runtime lanes. The fifteen native acceptance lanes and
candidate-bound installed expanded battle remain unfinished.

The separate final Adjacent/Unit successor and original-backed CPU fixture
prove only the valid-index/type-minus-one provider-free route through real
Count and Unit returns. Normal sprite-bearing Unit routes, provider/RLE
ownership, complete battle installation, native lifetime and healthy full-game
continuity remain separate work. A source or emulator pass is not gameplay proof.

The installed-candidate CPU fixture loads actual reconstructed candidate bytes
at two image bases. It covers small and tall worlds, partial cells, camera
clamping, full/incremental paint and ordinary-map targeting in both presentation
modes. Its drawing/input callbacks remain models. The fresh portable-metadata
receipt is `reports/hd-multires-installed-cpu-20261027-portable.json`; the earlier
source closure's receipt is preserved separately.

`tools/hd_multires_hidden_session.py` authenticates an exact selected bundle
before creating an isolated hidden desktop and owned process job. It implements
initial loaded-byte and natural-menu/acquisition diagnostics. Its map-idle and
map-pan routes first replay the canonical initial image. They then reach the
adventure map through the legacy hidden soak's disclosed debugger-forced route:
- fast-forwarded intro sleeps;
- bypassed DirectInput acquisition;
- forced main-menu and load-slot clicks;
- the canonical soak extra, including native arrow-key pans;
- skipped map drag-scroll starts after map entry.

The unacquired hidden mouse leaves stale button bytes, so the original drag
handler (`0x407B90`) sees a held button and scrolls the map by a page from a
far-left pointer, which the HD clamp then pins. After map entry every drag
start therefore takes the handler's own not-held exit (`0x407BC6`). The first
sixteen skips are logged with their flags, button bytes, pointer and scroll
position. The report counts those logged lines as `drag_scroll_skips` and
discloses `drag_scroll=cdb_forced_skip`; later skips are not logged.

Every breakpoint site of that route, and the main-menu, load-list and PlayGame
ranges, are byte-identical to the original in all 36 candidates. The host binds
map entry and the soak-ready surface to the adopted process and the selected
canvas, samples process telemetry on a fixed one-second grid and the surface
every 60 seconds,
and replays the whole retained log through the shared soak row grammar. The
route's duration is its 64 Hz system-tick delta, which the host clock
corroborates within polling jitter.

All thirty-two successor cells passed this 120 s map-idle route on a hidden
desktop; the compact receipt is
[`reports/hd-multires-hidden-map-20261103.json`](../../reports/hd-multires-hidden-map-20261103.json).
The receipt measures each run's final frame through its own palette:
- All 24 Framed, Complete HD and Modal Widgets cells show frame art along
  all four edges (at least 91% of each edge strip) and in the bottom-right
  action-bar corner (at least 74%).
- All eight Classic cells show only partial top and left border art, with
  black right and bottom edges and a black action-bar corner, which are the
  known proxy and frame-gutter limits.

These are `hidden_cdb_host` observations with `input_or_callback_forced` set.
On 2026-12-04 the [source-art comparison](../../reports/hd-multires-map-art-20261204.json)
reopened the final indexed frame, candidate and probe recorded for each of the
32 runs. Across all eight resolutions, each Framed, Complete HD and Modal
Widgets frame matched every native frame-band and footer pixel and all six
buttons. Each also had the expected contrasting one-pixel minimap perimeter
at the recorded scroll. This compares the outline pixels without observing a
native drawing call. In the eight Classic frames none of the six buttons
matched at the bottom-right or native 640×480 anchor. Visible Classic HUD
composition still needs a wrapper capture.

To repeat the comparison against the archived map-idle sessions, run
`python -B tools/hd_multires_map_art.py --session-root C:/ClashTests/hd-multires-hidden --game-data C:/Clash/DATA`.
It prints measurements and any pixel mismatches. Missing or changed inputs
interrupt the replay. The full geometry lane also requires tile, panel, modal
and return-route observations.

The memory-only proxy's software surface can omit separately composed HUD
layers, so its frames are not visible composition, input or endurance
acceptance. The old Classic 800x600 runner is separate. A local Classic 1080p
hidden attempt observed a genuine mouse Acquire denial; its failed report is
retained as a diagnostic, not acceptance.

The menu-idle route stays observation-only by default. Its menu-ready
observation is the main-menu hit test at `+0x19b80`, which fires every frame
while the menu waits. The former `+0x47d61` anchor is a dispatch poll that only
runs after a menu choice.

On a hidden desktop the game never reaches its menu: the mouse Acquire is
denied (`0x80070005`) and the keyboard Acquire never follows. The opt-in
`--hidden-menu-entry` therefore fast-forwards the intro sleeps and applies the
map route's acquisition bypass. Both steps are disclosed in the report, and it
writes no input, clicks or menu state.

An idle menu stops locking its surface, so its frames are read from the
source-built proxy's single buffer for the live surface of that exact canvas
(`frame_source=proxy_surface_buffer`). A Classic 1024x768 run passed 120 s at
the centered native menu with one sample per second.

The proxy log is replayed in order to find that buffer. The game destroys and
recreates its canvas surface during start-up, and the heap can return the
same address. The earlier parser treated every destroyed address as dead, so
about half of the hidden menu runs timed out at a menu they had reached.
Only each address's latest creation and the Locks after it now count. The
two failed farm runs' retained logs (Classic 1024x768, Complete HD
2560x1440) both resolve to their live buffer under the fixed parser.

The first ordered short ladder passed for Framed 1920x1080 on a hidden desktop
(`reports/hd-multires-soak-ladder-framed-1920x1080-20261103.json`). Its five
rungs were a 120 s menu idle with the hidden menu entry, 120 s and 600 s map
idle, then 600 s and 1800 s map pan:
- Every map rung measured exactly 64 system ticks and one telemetry sample
  per second. The pan rungs made 59 and 179 native arrow pans.
- Peak growth was 312 KiB working set, 340 KiB private bytes and 3 handles,
  against the legacy 64 MiB, 64 MiB and 128-handle limits.
- Every map rung logged the sixteen-line drag-skip cap. Live saves stayed
  unchanged and owned-process cleanup was verified.

The matrix-cell release evaluation replays `short_soak_ladder` and
`resolution_coverage` as passing. The other fourteen lanes have no evidence,
so the cell fails. These remain forced-route hidden-host observations.

The ladder ran with the session producer before its continuity extension.
The replay pins the producer's exact bytes, so that receipt documents the
earlier producer; every soak lane must be collected again with the current
one.

### Hidden save/load continuity extra

A 120 s map-idle run can add one continuity extra from
`tools/hd_multires_route_extras.py` (`--route-extra`). The extras module and
each template it lists are pinned producer sources, so new extras never
change the session module. The session composes the extra after the soak
extra and rejects any reused breakpoint site; a second `bp` on one address
would silently replace the first.

`forced-save` loads `load_slot` through the forced route. At the first
world-map loop entry (`0x40B0C1`, before the first poll) it keeps EAX and EDX,
calls the native `saveGame` (`0x4443E0`) for `save_slot` and restores both
registers on return; `saveGame` preserves the others. The run discloses
`save=cdb_forced_save_game` and snapshots the loaded and saved isolated
slots before launch. Afterwards it requires the loaded slot unchanged and
the saved slot rewritten, and keeps a copy of the save in the run directory.
Slot 0 is never a save target. The map loop and `saveGame` are
byte-identical to the original in all 36 candidates.

The save format copies two process-local object pointers verbatim: the
trailing dword of 500 725-byte records at game data `+0x23EE6` and of 100
467-byte records at `+0x7C6EA`. Loading recreates them, so two saves of one
state differ there whenever the heap moves. The user's own slot 0, written
by the original game, holds such pointers in the same fields. The
save/load comparison zeroes only those 2,400 bytes
(`route_extras.POINTER_FIELDS`, derived from the bounds and fields the code
uses) and keeps the raw hashes.

The map grid (100 x 100 cells of 14 bytes from game data `+0`, cell (x, y) at
`1400 * x + 14 * y`) also holds two animation timers per cell, the dwords at
`+6` and `+10`. Each time the native map redraw (`0x406FA0`) advances an
animated terrain or object frame in its window, it stores `Time_Now` plus a
frame delay there. The loader (`0x444490`) zeroes both timers in every cell
of the loaded map's dimensions (`+0x222E0` and `+0x222E4`) right after it
reads a save. A save written after map play therefore carries uptime-based
timers that any reload resets, so the comparison also zeroes those timers
(`route_extras.MAP_CELL_TIMER_FIELDS`) inside the loaded map. Saves 2, 3
and 5 of the user's original game carry such timers too.

On Framed 1920x1080 a forced save of slot 0 into slot 7, then a reload of
slot 7 saved into slot 8, both passed. Each `saveGame` returned 1. The
reload read exactly the first save's bytes. The two saves differ in 22
bytes, all inside those pointer fields, and have the same normalized state.
Against the source slot 0, the first save differs only in pointer fields
and its empty 16-byte name.

### Hidden forced day of turns

`forced-turn` is a second extra, so the session module is unchanged. At the
world-map loop site `0x40B0C8` it saves `before_slot`. It then calls the native
`nextPlayer` (`0x40AA60`) every 128 ticks until the day word (`gd+0x222F6`) has
advanced by one and player 0 is current again, then saves `after_slot`. There
are at most five calls. Each forced call keeps every general register and the
flags and restores them when the call returns with its ESP. Its state uses the
only header padding free in all 36 candidates (`0x4003C0`-`0x4003FF`); the
older day diagnostic's `0x400300` lies inside the section table of 18 HD
candidates.

The unacquired hidden mouse leaves stale button bytes. The day banner
(`0x40A943`) and its release wait treat them as clicks and held buttons. The
wait tests left (`0x4609E0`) every iteration and right (`0x4609FC`) only
when left reads released. It ends only when both read released in one
iteration. The banner is observed for eight polls and the wait for eight
iterations. Only then may the banner result, or in the eighth iteration each
held button's result, be overridden once, disclosed as
`turn_input=cdb_bounded_stale_button_result_overrides`.

On Framed 1920x1080 the run saved slot 5. Calls 1-3 returned players 1-3. Call
4 logged the native day increment 1 to 2, the banner and its release wait,
then returned player 0 on day 2. The run saved slot 6, and the map redrew to
its 120 s route end. The cycle took about 660 ticks. No result override was
needed; the banner's eighth test read the stale bytes as a click, which is
not input. Every nextPlayer, banner and release-wait site is byte-identical
to the original in all 36 candidates.

`forced-campaign` continues the same calls through two or three consecutive
days before its after-save. On Framed 1920x1080 a three-day campaign returned
the day word 1 to 4 in 12 calls, each day back at player 0. Days 3 and 4 each
needed one disclosed right-release override in the eighth iteration, and both
saves returned 1. A forced save then reloaded the campaign's end slot. Its
resave had the same normalized state.

Before the timers were normalized, the campaign failed its state check in
all 12 cells at 2560x1440, 3440x1440 and 3840x2160, and in none of the 20
narrower cells:
- Each end save differs from its reload's resave only in those two timers:
  70, about 148 and about 221 cells respectively.
- From the slot-0 start the animated cells begin 18 rows below the top of
  the view, so only views at least 1440 pixels tall reach them.
- The resave is written at map-loop entry, before the first redraw.

The 12 retained campaigns pass unchanged once the timers are zeroed. This is
a comparison artifact, not an HD defect.

### Neutralized failed mouse reads

On a hidden desktop every mouse `GetDeviceState` fails (`8007000C`, not
acquired). The game still copies its 16-byte stack buffer into the mouse state
(`0x47C03C`-`0x47C062`), so stale stack bytes become motion and held buttons:
- phantom drag starts, which the drag-scroll skip handles;
- banner acknowledgments and endless release waits;
- a cursor that drifts anywhere on the HD canvas.

In a farm of continuity runs this hung two reloads and ended two campaigns
(Complete HD 2560x1440, Modal Widgets 3440x1440) with an access violation in
the unchecked native `GetPixel` (`0x403F50`). That read used native
coordinates (-956, -240) on a 640-wide surface.

A continuity extra can request `neutral_mouse: true`. A failed read's buffer
is then zeroed at the call's return (`0x47C02C`, byte-identical in all 36
candidates), reporting no motion and no buttons, as for an idle player.
Successful reads are untouched. The run discloses
`mouse_state=cdb_neutral_failed_mouse_reads` and logs its first four
neutralized reads; the replay requires them. The turn and campaign lanes use
it, so each day's banner now always needs its one disclosed acknowledgment
and the release wait returns on its first test. Requests without the key keep
their exact spec, so the save/load round trip is unchanged.

With it, a three-day Complete HD 2560x1440 campaign and its end-state reload
both passed, with no access violation. Whether a real cursor far outside a
centered native screen can reach the same unchecked read remains an open
question for a targeted diagnostic.

### Re-armed pan steps (`pan-retry`)

The soak extra holds one arrow key for exactly one call of the native
handler (`0x407D20`) and logs the resulting scroll at the next call. By
2026-11-04, six of the 19 completed 1800 s pan rungs in the hidden farm
had failed the strict cycle regrade, with no global order failure:
- In five, the handler declined a held key, so one step never moved
  and the following steps drifted off the cycle.
- In one, an audio-stack debug string without a newline (`AUDIOSES`
  `ReturnHr`, `88890004`) shared the log line of one `SOAK_PAN_SET` row,
  so the row was lost. This occurred in 1 of 140 retained logs.

A static CDB disassembly of a candidate shows three branches to the
handler's common exit (`0x407F3C`) that decline a held key:
- the scroll rate limit (`jbe` at `0x407D4A`, while now is not after the
  last scroll time plus 16 less the speed);
- the input flag `0x545140` (`jne` at `0x407D57`);
- a held Alt key (`jne` at `0x407D69`).

Every call that is not skipped then reaches `0x407E95`, after the four
arrow blocks. The key test itself (`0x461570`) only reads bit 7 of the
keyboard byte. These four sites are byte-identical in all 32 map
candidates; only the clamp constants differ by resolution.

The `pan-retry` extra runs on the soak's own map-pan route (600, 1800 or
7200 s). It returns the soak step to its due state, and the soak presses
the same key again at the next call, in either case:
- one of the three branches is about to decline the soak's held key;
- the key is still held at `0x407E95` and the scroll is exactly the
  previous step's position.

The extra's own rules:
- It writes only the soak extra's step state, never the scroll fields, the
  keyboard state or a native variable.
- Native code still applies every check, clamp and repaint.
- The soak counts no redraws while a step is due or held, so no heartbeat
  can separate a scroll move from its row.
- A step is re-armed at most 64 times, then the probe prints
  `HDPAN_REARM_LIMIT` and fails closed. The first 32 re-arms are logged.
- At `0x407E95` a row's value packs the four held arrow bytes, so a key
  cleared before the handler read it shows as 0.
- The extra's own rows begin on a fresh line.

The run discloses `pan_retry=cdb_soak_pan_step_rearmed_when_handler_declines`.
Any map-pan row, a ladder rung or the two-hour lane, may carry exactly this
extra with `neutral_mouse`, or no extra. Map-idle and menu rows carry none.
The soak rows and every grading rule are the same either way. The farm runs
the two-hour pan lane and new pan rungs with it.

A forced pan on the map-idle route was rejected. The session's own map
grading, which is pinned, refuses any scroll change without a
`SOAK_PAN_SET` row, and a validation run failed exactly so.

Validation on 2026-11-04 (hidden desktop, 600 s map-pan):
- Modal Widgets 3840x2160 (branch sites only) and Framed 1024x768 (all four
  sites) passed the session and the replay's step rules. Each logged 59 pan
  events on the exact cycle with neutralized mouse reads, and neither
  needed a re-arm.
- A Complete HD 1366x768 diagnostic forced every path; the native flag
  and the scroll fields were never written:
  - At step 5, `eax` was set to 1 at the input-flag test (`0x407D55`), so
    the branch declined the key three times.
  - At steps 10 and 15, the held arrow bytes were cleared at the handler
    entry three times, and the join logged `not_taken` with value 0.
  - Each of those steps was then taken on the cycle with its original
    due tick.
  - Step 50 was cleared 70 times, logged `HDPAN_REARM_LIMIT`, and failed
    the session, the extra's markers and the cycle regrade.
  That diagnostic is not evidence. The template's echo text was reflowed
  afterwards so that no echoed line begins with a marker name; its
  commands are unchanged.

### Lost steps come from the debugger (`pan-press`)

The handler was not what lost the steps; the debugger's breakpoint reports
were. In about 2,500 natural pan-retry steps no re-arm ever fired, yet a
pan-retry ladder rung (Modal Widgets 3840x2160, 1800 s) lost an Up step
with no re-arm logged:
- `[0x545140]` is not the copied mouse state, which is based at
  `0x545198`, and a 120 s hidden map-idle diagnostic never saw it set.
- Only the arrow handler reads or writes the last-scroll time
  `0x5202A0`.
- CDB reports some breakpoint hits twice and others not at all. A
  campaign run logged two non-adjacent breakpoints twice in a row. Hit
  counters on two consecutive handler instructions (`0x407D21`,
  `0x407D22`) diverged in both directions, hitting a 24-row log cap
  within minutes in each of three runs. Consecutive breakpoints stress
  the debugger's step-over, so that rate overstates isolated ones.

When the soak's own entry breakpoint (`0x407D20`) is reported twice on the
call that presses a key, its second run sees the key held. It prints the
unmoved scroll and ends the step before the handler reads the key, so no
branch ever declines. When its print call is not reported, the key stays
held for one more call.

The `pan-press` extra takes each press over from the soak:
- Right after the soak's redraw breakpoint marks a step due (`0x406FA1`),
  `0x406FA2` moves the step to a private state that the soak ignores.
- At `0x407D26`, inside the handler and after the soak's entry
  breakpoint, it clears the four arrows and presses the soak's own key
  toward the step's target. It then hands the step back, so the soak
  prints the result at the next call.
- It re-arms declined or untaken steps exactly as pan-retry does, and
  only while a key is held.
- At the join after the arrow blocks (`0x407E95`) it releases the key once
  the scroll has moved, so a missed print call cannot move a second cell.
- Each breakpoint acts only on the one state it expects. A twice-reported
  breakpoint repeats nothing, and a missed one waits for the next call.
  Losing a step now takes two bad reports within one step.
- It writes only the soak's step state and the arrow keys the soak itself
  drives, and discloses `pan_press=cdb_extra_pressed_soak_pan_key_until_taken`.
- `0x406FA2` and `0x407D26` are byte-identical in all 32 map candidates.

A map-pan row may carry `{pan-steady, neutral_mouse}`, `{pan-press,
neutral_mouse}`, `{pan-retry, neutral_mouse}` or no extra. Earlier runs
stay valid, and new farm runs use pan-steady (next section).

Validation on 2026-11-04 (hidden desktop, 1800 s map-pan, `pan-press` with
`neutral_mouse`):
- Framed 1024x768 passed the session and the replay's step rules: 179 pan
  events on the exact cycle, no re-arm and four neutralized mouse reads.
- A Modal Widgets 3840x2160 diagnostic added the consecutive-instruction
  counters. They hit their 24-row cap within the first minute, yet all 179
  pan events stayed on the exact cycle with no re-arm and no limit. That
  diagnostic is not evidence.
- The same counters on two pan-retry runs (Modal Widgets 3840x2160 and
  Framed 1024x768) also hit their caps. Both runs stayed on the cycle, as
  expected at about one lost step in 1,700.

### Slotted steps and ended debug-string lines (`pan-steady`)

The first pan-press farm (2026-11-04, six to seven parallel hidden slots)
completed fifteen two-hour pan runs, and every one failed the step floor of
718 with 706 to 716 logged steps. No run lost a step to the handler or to a
misreported breakpoint; a regrade of all 451 retained farm sessions found
two other causes:

- Drift. The soak restarts each ten-second interval at the redraw that
  found a step due, so every step waits for one redraw and the waits add up
  over 720 intervals. Two-hour runs at 23 to 46 redraws a second logged 718
  or 719 steps. With the pan-press breakpoints on a loaded host the rate
  fell to 7 to 10 a second, and seven runs logged exactly 716.
- Lost rows. The Windows audio stack reports failures to an attached
  debugger (`AUDIOSES.DLL`, `ReturnHr`, `88890004`). Such a string ends
  without a newline when its result code has no message text, so the next
  row CDB printed shared its line, and the anchored parser did not read it.
  This lost 85 rows in 17 sessions, 78 of them in that farm: up to ten pan
  rows in one run, 22 heartbeats and one route end.

The same farm's start-up and proxy-build timeouts came with seven sessions
running at once; the earlier farms at four parallel slots had passed all 74
of their completed jobs.

The `pan-steady` extra repeats the pan-press breakpoints unchanged and adds
one rule to the takeover at `0x406FA2` and one debugger event handler:

- A step's slot is the logged tick of the step before plus 640 ticks, and
  the first slot counts from the route start. At the takeover the extra
  moves the soak's own last-pan tick back to the slot, so the next interval
  starts there and no drift adds up.
- It does so only when the redraw came no more than 128 ticks after the
  slot (the legacy grader's two-second allowance), that redraw printed no
  heartbeat, and the extra also took over the step before. A heartbeat row
  carries the redraw tick, and a later row must not carry an earlier one.
- Otherwise the redraw tick stays and the next slot counts from it. One of
  at most 32 logged `HDPAN_TICK_KEPT` rows records the step, the step the
  extra expected, the heartbeat flag, the lateness and a running count.
- The logged tick of a slotted step is therefore its slot, at most two
  seconds before its redraw. A step that came later keeps its redraw tick
  and widens its logged interval.
- `sxe -c ".echo; gc" out` stops at every debug string the game process
  prints and ends its line. Nothing is filtered: the strings stay in the
  log, each on its own line. A synthetic debuggee showed the same strings
  sharing a row's line without the handler and standing alone with it.
- It writes the soak's step state and last-pan tick, the arrow keys the soak
  itself drives and its own header-padding scratch, never a scroll field or
  a native variable. It discloses
  `pan_schedule=cdb_extra_logged_pan_step_at_its_slot_within_128_ticks` and
  `debug_output=cdb_newline_after_each_debuggee_debug_string` beside the
  pan-press mechanism.

The replay grades a pan-steady row as any other pan row and adds the legacy
grader's periodic coverage (`hidden_pan_coverage_failures`): every logged
interval, from the route start to the first step and between steps, lies
between 640 and 768 ticks, and the last step is no further than that from
the route end. A late step therefore fails the row. Rows of the earlier
extras keep their earlier grading.

Validation on 2026-11-11 (hidden desktop, two parallel 600 s map-pan
sessions, `pan-steady` with `neutral_mouse`):
- Framed 1024x768 and Modal Widgets 3840x2160 both passed the session and
  every replay rule, including the periodic coverage. Each logged all 59
  steps of the route on the exact cycle, and every logged interval was
  exactly 640 ticks, at 14.5 and 13.7 redraws a second.
- Neither run needed a re-arm or kept a redraw tick, and each logged four
  neutralized mouse reads.
- No audio-stack string occurred in either run. The handler ended the lines
  of the input-switch start-up strings that every session prints, and both
  runs continued. The two-hour lane itself is validated by its farm runs.

`tools/hd_multires_visible_session.py` can prepare a specific Classic 1080p
five-minute acquisition/menu plan. Execution requires a fresh approval bound to
the exact plan, sources, candidate, assets and scope. It injects no input.

Each cell still requires real map/controls, castle and building routes, battle
entry/command/return, save/load and turn continuity, final-wrapper composition,
five genuine manual-input categories and the ordered endurance schedule.
The existing schedule is 54 minutes of short rungs, then two hours map-idle
and two hours map-pan: **4h54 per cell, 156h48 for the thirty-two successor cells**, before setup,
failed attempts and other observations. Visible/manual sessions require
specific approval under the repository rules.

### Hidden-lane receipt (`matrix_hidden_receipt.py`)

`tools/matrix_hidden_receipt.py` assembles the successor cells' hidden lanes
from retained farm runs. It is offline: it launches nothing and writes only
under a new directory in `C:\ClashTests`.

- For each cell it authenticates the candidate bundle in a matrix index
  directory.
- For each implemented hidden lane it reads every farm's
  `lists/<cell>-<lane>*.json`, newest session first. It pins each list's
  reports, logs and saves as a `matrix_cell_lane_evidence_v1` report and
  replays it, keeping the first list that passes, or else the newest one.
- It writes the cell's `matrix_cell_release_manifest_v1`, which
  `tools/matrix_release_evidence.py` then evaluates independently, and
  records the evaluator's verdict and failing checks in `receipt.json`.

```powershell
python -B tools/matrix_hidden_receipt.py --index-root C:/ClashTests/matrix-index-20261103 --farm-root C:/ClashTests/<farm> [--farm-root ...] --output-root C:/ClashTests/<new receipt directory>
```

Evaluate from a checkout whose `tools/hd_multires_hidden_session.py` has the
exact bytes that produced the runs (SHA-256 `2755e5a2…`): every replay binds
sessions to that producer and to the checkout's source closure.

## Comparing an explored map with the retail renderer

Run `python -B tools/compare_explored_map.py <retail_capture_directory> <hd_capture_directory>`
on a pair of completed hidden map captures. Both captures must have the same
save, facility data, map dimensions, scroll position and palette. The tool
rebuilds the HD executable and probe from the retained original, then compares
the shared terrain and the minimap backing. It checks each viewport outline
at its own size and lists differing terrain pixels by world tile.

On the explored 100×100 map at scroll (11, 17), CompleteHD 1920×1080 matched
retail across all 199,964 shared terrain pixels and 45,577 minimap pixels.
This result covers the captured scroll position and the earlier repairs stage.
See the [comparison receipt](../../reports/hd-explored-save-1080-20261204.json).

## Local packaging check

```powershell
powershell -NoProfile -File scripts/launcher/build_launcher_exe.ps1 -Python C:/path/to/python.exe -OutputDir C:/ClashTests/launcher/build -Execute
ClashHDLauncher.exe --package-selftest C:/ClashTests/package-selftest.json
```

The headless self-test checks 32 standard HD selections, the 32 earlier repair
selections, the 32 latest repair selections, the Classic and Framed 1280×720
tactical options, and the Framed and Complete HD 1920×1080 tactical options.
It verifies the bundled sources, the 1920×1080 automatic selection, the
Classic 800×600 reference and 32 settings round trips in temporary files. The build
checks its inputs before and after compilation. Any packaged-source change
requires a new executable and clean-folder verification.

The standalone restart receipt
[`reports/hd-multires-standalone-restart-20261103.json`](../../reports/hd-multires-standalone-restart-20261103.json)
records one build of commit `fb8672ba` and its package self-test with thirty-two
plans and settings roundtrips. Each of the thirty-two cells was prepared by two
separate launcher processes (64 in total), started from two clean folders
without Python on PATH. Each process ran on its own hidden desktop with its own
one-file extraction directory.
Every cell's executable, metadata and probe were byte-identical across both
runs and equal to the bundle that `tools/hd_multires_qualification.py`
prepared and authenticated; the original executable was unchanged. The first
twelve cells keep the executables and probes of the earlier
[twelve-cell receipt](../../reports/hd-multires-standalone-restart-20261102.json);
only their metadata source hashes moved with the two batch-2 builders. This is
construction and restart determinism only: no game, GUI, input, rendering or
release acceptance.
