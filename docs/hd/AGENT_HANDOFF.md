# Public project handoff

This file intentionally contains only source-level project state.

## Integrated XL menu on 2027-01-01

The [experimental 1080p builder](XL_MAPS.md) combines the keyboard parent,
both map layouts, the original picker, five-seat initialization, campaign
and match flow, save pairs and both Load views. Run
`python -B tools/test_xl_candidate.py` and add `--original` and `--parent`
for private replay. Keep the existing standalone World200 recipe and
protected stage separate. The launcher controls and the exact packaged
game require their own checks.

## XL generator on 2027-01-01

The [two five-seat landscapes](XL_GENERATOR.md) use the separate
`world200_xl_generator_v1` revision and [v4 participant contract](XL_ROSTER.md).
`src/world200/xl_generator.py` exports immutable terrain for IDs 20 and 21,
five fixed starts, pre-construction roster checks and equal opening assets.
The [native constructor](XL_START.md) now checks lobby choices and creates
the opening through native objects; menu and runtime acceptance remain separate.
Run
`python -B tools/test_world200_xl_generator.py -v`; add `--parent` with the
authenticated `81804ba8` image for native cell-cost comparisons at both bases.
The [source report](../../reports/xl-generator-20270101.json) distinguishes
structural and cell-cost results from gameplay acceptance. Earlier standalone
generator encodings and the protected stable stage remain unchanged.

## Optional Autoscout on 2027-01-01

The [Shift bar and Autoscout](AUTOSCOUT.md) standard 1080p experiment
has its own `--autoscout` selection. Build `0982697f` extends the
`5dee95ea` corner controls. The [current replay](../../reports/autoscout-tabs-1080-20270101.json)
checks the minimap, both Shift keys in Build, Road and Trap, and repeats
the [turn scenarios](../../reports/autoscout-turns-1080-20270101.json)
from `c23d81cb`. These cover hotseat, contact, an ambush, five scouts
and manual routes across reload. The compass caption shows the army size
before assignment. Shift clicks keep their page until mouse-up. Keep
assignments and stop reasons outside saves.
The [earlier shortcuts run](../../reports/autoscout-shortcuts-1080-20270101.json)
and [End Turn run](../../reports/autoscout-1080-20270101.json) describe
their own candidates. This option leaves the default presets unchanged.

## Direct start on 2027-01-01

For 1920×1080, the main menu build `4cda6c8a` extends the End Turn
build with shaded map notices. The optional gameplay build `b5854e10`
keeps the v5 gameplay fixes, E shortcut and immediate single-player
turns. Both create the indexed primary before skipping only
the startup movie call. Keep earlier stages replayable. Classic 800×600
uses the game's own `-n` argument for the whole session.

## Windowed fullscreen on 2027-01-01

The [Windows launcher](LAUNCHER.md#experimental-windowed-fullscreen-on-windows)
can manage the game window for one session. Windowed remains the default.
Keep the saved monitor separate from the current target. Reuse the same
integer-scaled wrapper template and game build for either display mode.
Run `python -B tools/test_launcher_windowed_fullscreen.py` for the display
policy and `python -B tools/test_launcher_world200.py` for save collection
after a display failure. Include the isolated Tk job for the one-time offer.

The [headless results](../../reports/windowed-fullscreen-20270101.json)
separate three checks. Both standard Play and World200 read all eight
wrapper settings beside the prepared executable. The installed wrapper
stopped at a startup dialog on a hidden desktop in both modes. A separate
non-presenting replay of `c25d216b` measured the client on two physical
monitors and one simulated target. The Win32 fixture checked the black
background and simulated focus and confinement. Visible composition,
physical input and real Alt+Tab remain open. No stage or release changed.

## English Campaign button on 2027-01-01

The earlier 1080p recipe `complete_hd_campaign_label_1080_v1` (`b7522beb`),
the other automatic Framed presets and custom Framed sizes correct **campain**
to **campaign**. The call at `0x447A6A` loads the main menu sprites, then
checks the language, table layout and encoded payload before moving any
ink. Normal and pressed lettering have equal left and right margins of 39
and 41 pixels respectively. The original archive stays untouched.

Run `python -B tools/test_campaign_label.py -v` with Unicorn installed.
Add `--maximum-res C:\Clash\DATA\maximum.res` locally to check both
decoded buttons against the installed artwork. The
[menu report](../../reports/campaign-label-20270101.json) distinguishes
hidden software-surface observations from physical input. The 1080p
`-haze-solo-validation` predecessor remains available by exact stage.
The stable stage and RC1 download are unchanged.

## Single-player turns on 2027-01-01

Complete HD at 1920×1080 inherits single-player turns from
`complete_hd_tactical_solo_1080_v1` (`bd62a795`). The earlier
`-haze-solo-validation` build remains available by exact stage.
The other eight automatic HD presets and supported
custom sizes use `-turn-wasd-campaign-e-solo-pages-keys-tabs-notices-validation`.
Earlier stages keep their builders and output directories. Classic and the protected stable stage are unchanged.

`src/patcher/solo_turns.py` intercepts the two announcement calls at
`0x40ac1a` (map) and `0x42e4b2` (battle). It reads all five player records
on each handoff. Only a sole active human matching the incoming player
skips the window. An inactive slot may still have the human flag. Shared
and ambiguous states take the original calls, including a human fighting
the computer while another human is active elsewhere.

The map still draws one random number in the range 1–7. Timing can
affect subsequent outcomes. Both paths wait for a held button to clear.
The tactical path restores the native pointer and uses the installed
center coordinates. Keep the existing campaign gates for older builds.
Run `python -B tools/test_solo_turns.py -v` with Unicorn installed and see
the [turn replays](../../reports/solo-turns-1080-20270101.json) for the
separate hidden input checks and their limits.

For Framed, run `python -B tools/test_solo_turns.py --framed C:\Clash\clash95.exe 1366x768 -v`.
The [Framed checks](../../reports/solo-turns-framed-20270101.json)
separate the size and x86 tests from the hidden 1366×768 replays.
One earlier hotseat attempt before the Campaign label change stopped
during loading at `0x462aec` before either turn call. Two retries
reached both battle handoffs on the same fixture. The cause of the load
fault remains open.

## Adventure map keys on 2027-01-01

The [1080p keyboard build](../../reports/map-shortcuts-1080-20270101.json)
(`81804ba8`) extends `4cda6c8a`. The [optional gameplay build](../../reports/map-shortcuts-retail-fixes-20270101.json)
(`8b815acb`) extends `b5854e10`. Both reuse the same four keyboard edits at
`0x5AD600`, `0x47BFFC`, `0x40B0CF` and `0x40B0E5`. Keep the code below
`0x5ADA00` and the input state at `0x64EB1C`. The two menu stages remain
available explicitly. Use `--candidate <prepared-exe>` or
`--retail-fixes <prepared-exe>` with `tools/test_map_shortcuts.py` to
exercise all seven actions on an authenticated image. The hidden replays
compare the sequence after Next Building with mouse input as well. A
previous army can be selected again before the list wraps.

The [1080p shortcut pilot](../../reports/map-shortcuts-pilot-20270101.json)
compares plain Tab, Space, N, B, F5 and F9 against the End Turn build.
`src/patcher/map_shortcuts.py` shares one state byte and the three End Turn
calls. Keep Shift and other modified chords free. With Unicorn installed,
run `python -B tools/test_map_shortcuts.py -v`. Add
`--original C:\Clash\clash95.exe` to rebuild the pilot in memory, reject
altered bytes, and replay the installed calls. This reference is independent
of the launcher's active build.

The [Framed keyboard checks](../../reports/map-shortcuts-framed-20270101.json)
cover the eight presets and one custom size. Keep the helper's leading
zero padding in the bounded-world append separate from the later backdrop
and menu extensions. The edit history contains the End Turn calls and their
replacements. The probe checks only the installed targets. Run
`python -B tools/test_map_shortcuts.py --framed C:\Clash\clash95.exe 1366x768 -v`
to reverse the four keyboard edits on their original parent, then check
all seven commands both before and after the corner menu changes. Use
`1918x1078` for the custom path. The [corner menu replays](../../reports/map-shortcuts-tabs-20270101.json)
compare keyboard and mouse selection on the same save. At 1366×768 the
top border includes the two left tabs and End Turn. Check the original
menu pixels as well as the surrounding frame.

The earlier 1920×1080 build `complete_hd_tactical_end_turn_1080_v1`
(`c25d216b`), the eight automatic Framed presets and custom Framed sizes
accept **E** for End Turn. The [End Turn replay](../../reports/map-end-turn-20270101.json)
records the input and evidence limits. Use the full stage ending in
`-haze-campaign-validation` to request the preceding build. The protected stage is unchanged.

`src/patcher/map_end_turn.py` opens the shortcut at the human map's
input pump. The redraw can poll again before the menu decision, so keep
the first valid press until that decision. Block held keys, modified
presses, failed reads and input from other screens. Return zero at the
same call site as the End Turn menu action. Leave the global keyboard
reader, internal turn flags and save-name input alone.

Run `python -B tools/test_map_end_turn.py` with Unicorn installed. Add
`--candidate <path-to-prepared-exe>` to exercise the installed 1080p
keyboard and human turn branches. Use `--framed C:\Clash\clash95.exe 1366x768`
for the same checks on an in-memory Framed build.

The earlier 1920×1080 build `complete_hd_tactical_wasd_1080_v1`
(`8e007a53`) added WASD to the two adventure map scroll loops, including
the one used during army movement. Keep the global keyboard reader intact.
The [before and after replay](../../reports/map-wasd-1080-20270101.json)
uses the same save and virtual keyboard. The movement loop was checked
separately in Unicorn. The protected stage is unchanged.

Run `python -B tools/test_map_wasd.py` with Unicorn installed. Supply
`--candidate <path-to-prepared-exe>` for the additional camera tests.
The previous `-haze-choice-validation` stage remains available explicitly.

The Framed presets and the custom builder retain the same key helpers
introduced in `-tactical-turn-wasd-validation`. Use
`python -B tools/test_map_wasd.py --framed C:\Clash\clash95.exe 1366x768 -v`
for a local in-memory build. See the [size checks](../../reports/map-wasd-framed-20270101.json).
The original 1366×768 probe checked both the installed vertical minimap
helper and the padding it had replaced. The new probe checks the final
helper and rejects comparisons that disagree with the executable.

World200 v16 uses `81804ba8`. Its [seed 13 replay](../../reports/map-shortcuts-world200-20270101.json)
checks cycling, construction, returning from a pan, private slot I/O and
two separate E presses after reload. The direct entry route checks the
indexed surface instruction it inherits from the menu build. Keep that
check before registering any startup edits. The v15 receipt retains
`c25d216b`. Its [End Turn replay](../../reports/map-end-turn-world200-20270101.json)
checks two separate E presses and the return to Red while the key is held.
Run `python -B tools/test_solo_turns.py --world200 <candidate-folder> -v`
against the current receipt and image. Use `--world200 <candidate-folder>`
with `tools/test_map_shortcuts.py`, `tools/test_map_wasd.py` and
`tools/test_map_end_turn.py` for the installed skirmish branches.
The [skirmish and battle replays](../../reports/solo-turns-world200-20270101.json)
cover return to the map and the two tactical handoffs. In `steps.lead_field`,
wait for playable controls with a sole human on the patched build. Earlier
builds and shared games still require the card before each dismissal.
Run `python -B tools/test_world200_play.py` to check both paths. Keep the [v14 camera checks](../../reports/map-wasd-world200-20270101.json)
bound to `8e007a53` and the v13 receipt to `d5aaf685`.

## Complete HD map controls on 2027-01-01

For standard maps at 1920×1080, the default stage ends in `-haze-tabs-validation`
(`5dee95ea`). The gameplay and save repairs use `-haze-f5tabs-validation`
(`80224398`). Their keyboard parents remain available. World200 v16
still uses `81804ba8`. Autoscout has its own stage.

Both stages reuse the Framed map code at `0x5AC000`. The two cache words
begin at `0x64EB80`. Leave the day counter, minimap and shortcuts under
native control. Run `python -B tools/test_map_tabs.py --candidate <prepared-exe>`
for either stage to recover its keyboard parent and exercise all seven
commands. See the [1080p checks](../../reports/map-tabs-1080-20270101.json).

## Framed notices on 2027-01-01

Preset v17 and custom v21 shade the map behind four types of notices.
They use the existing battle prompt's map snapshot and restore the map
when the last dialog closes. Keep the parchment's own outline. The
[turn replay](../../reports/framed-notices-20270101.json) covers a marriage
offer and the return to day 2. Run `python -B tools/test_framed_backdrop.py Pages Menus`
with Unicorn to test the four stack layouts and nested windows.

The adapter occupies 169 bytes in the last 192 bytes of the backdrop's
alignment gap. The single-player turn code occupies its beginning.
Keep the Complete HD notice source intact. The launcher and World200
verify it when reusing their 1080p builds.

## Framed map controls on 2027-01-01

Framed notices inherit the controls from `-solo-pages-keys-tabs-validation`.
Keep the native System and Map offsets and move only End Turn by the extra
width. Keep the minimap under the button. The idle map reuses the game's
localized picture for one day. The interactive dropdown still owns input.
Run `python -B tools/test_map_tabs.py` with Unicorn installed. The [map checks](../../reports/map-tabs-framed-20270101.json)
include the original 640×480 positions, two HD sizes and a day change.

## Framed main menu on 2027-01-01

The Framed shortcuts inherit the menu from the stage ending in
`-tactical-turn-wasd-campaign-e-solo-pages-validation`. See the [startup checks](../../reports/framed-main-menu-20270101.json).
The game normally creates an indexed primary after the last intro. Create
it at startup before skipping that call. Skipping the call alone left the
first menu with no primary. Keep movie playback enabled for later scenes.
Use the Framed Load adapters for Multiplayer names, portraits and map rows.
The corresponding 1080p pointer address contains data in these builds.

Run `python -B tools/test_framed_backdrop.py Pages` with Unicorn installed.
The private surface captures and simulated inputs do not establish physical
input, wrapper presentation or stable promotion.

## Centered battle window on 2026-12-29

The 1366×768 capture after choosing **Lead** showed a partial battle at
the top left. The map was visible through the command panel. See the
[tactical checks](../../reports/framed-tactical-20261228.json) for the
build, geometry and limits of the follow-up.

The experimental `-edges-encounter-tactical-turn-validation` stage puts the field,
controls and caption in one centered window over a shaded map. The original
seven rows keep their 64-pixel cells. Allow 32 pixels for the left rail,
160 for the sidebar and six for the shadow on either side. At 1366×768 a
16-column window spans [75, 1291) by [144, 624). The camera scrolls if the
board is wider than the available columns. On return the game must redraw
the map because the armies may have changed.

The [encounter report](../../reports/framed-encounter-20261228.json) covers
the earlier prompt only. Muted virtual runs at 802×602 and 1366×768 verified
its position and the return from Auto. The December 29 runs at 1280×720
and 1366×768 checked Lead, the centered turn card, Next, the native defender
retreat rule and movement. The turn card was 64 pixels left of center because
the game adds an inset after positioning it. Both dialog calculations now
allow for that inset.

On December 30, four tactical rounds at 1366×768 returned control to Wild
Lands. The next player picture used a packed 640×480 row layout on the
wider surface, leaving stripes and parts of the map visible. The Framed
adapter now moves the picture from bottom to top, clears all four margins
and centers the caption in each language. The separate in-battle turn
prompt still uses the battlefield coordinates.

The [player change checks](../../reports/framed-player-turn-20261230.json)
cover nine local builds. At 1366×768 the muted virtual replay reached the
day-two picture, verified the caption and all 741,888 margin pixels, then
returned to the human map. A direct comparison with the installed chess
picture found differences only under the caption. At 802×602 the camera
reached both horizontal limits with drags and arrow keys. At both sizes
all four map edges and six controls matched. The 1366×768 route skipped
the result scroll. Physical input and the visible wrapper
still need separate checks. Run `python -B tools/test_complete_center_turn.py`
with Unicorn installed to test the picture and caption instructions.
Run `python -B tools/test_framed_backdrop.py` with Unicorn installed and
`python -B tools/test_launcher_multiresolution.py` for source checks.

## Castle, army and Keep pictures on 2026-12-29

Five geometry checks were open for Complete HD at 1920×1080: partial map
tiles, the army panel, the castle and Keep windows, the castle rooms, and
the map after leaving them. `tools/complete_hd_routes.py` records twelve
routes of one executable on a hidden desktop with x86 CDB, each picture
with the 256 colors of its moment. `tools/complete_hd_route_geometry.py`
compares a build with the original and needs no game. That includes the map
itself: the frame, the minimap, the buttons and the part of the land that the
original shows, at two cameras. `de31739e` passes all five, and so does
`d5aaf685`, which dims the map behind the battle choice.
Six older builds fail where their known faults lie, and `fa27547b` passes
the four that were recorded. The [route report](../../reports/completehd-route-geometry-1080-20261229.json)
has the numbers and every excused place with its limit.

For a new build, add its digest, its recipe and its shade rule to `BUILDS`
in the comparison tool. Then record it and compare:

```powershell
python -B tools/complete_hd_routes.py --side hd --exe <build.exe> --sha256 <digest> --game <game copy> --save <0.dat> --proxy <ddraw.dll> --out <folder> --execute
python -B tools/complete_hd_route_geometry.py --hd <folder>/hd --original <original folder>/original --out <result.json>
```

Record one side at a time. Each takes 10 to 40 minutes, depending on the
load of the PC. Recordings of the original stay valid until the recorder
changes, because its digest is part of every report. The comparison ends
with exit code 0 only if all five checks pass.

The caption line may be empty or show the original's text. The game names the
land once the pointer has rested for two seconds, and a quick recording is
over before that.

`tools/matrix_route_geometry.py` adds the recordings to the geometry lane of
a release cell. It composes the debugger text again from the two executables
of the cell and reads every picture and its colors by their digests. The cell
needs its map and pan captures first, and neither build has them yet. All of
this is hidden evidence with forced routes or debugger-supplied clicks. It
proves no visible window, no real mouse and no promotion.

## Optional standard-map gameplay fixes at 1920×1080

The [gameplay and save fixes](RETAIL_FIXES.md) now use the compact battle
window as their parent. Select `--retail-fixes` for the separate
main menu build based on `complete_hd_retail_fixes_1080_v5`. It extends the `de31739e` window,
verifies the version 2 repairs and [version 3 WASD controls](../../reports/map-wasd-retail-fixes-20270101.json),
then adds [E for End Turn](../../reports/map-end-turn-retail-fixes-20270101.json).
Version 5 keeps those edits and adds the [single-player turn calls](../../reports/solo-turns-retail-fixes-20270101.json).
The exact `-box-fix4-validation` stage still selects the previous builder.
Use `tools/test_map_tabs.py --candidate <prepared-exe>` with the current
build. Match the earlier keyboard and solo tests to their own pinned
predecessors. The automatic `5dee95ea` build also has the dimmed
prompt. Keep their stages, metadata and output directories separate.

Run `python -B tools/test_retail_fixes.py` with Unicorn installed. With a
local original, `python -B tools/verify_retail_fixes.py --original C:\Clash\clash95.exe`
also checks the actual filters, gate destruction, castle write-back and
visibility planes. These are isolated CPU checks. Visible play, physical
input, native save recovery and stable promotion remain open.

## Centered map edges, army previews and rooms on 2026-12-27

Automatic selection uses `modalwidgets_castle_canvas_haze_system_commands_groups_entry_edges_encounter_tactical_turn_wasd_campaign_e_solo_pages_keys_tabs_notices_v17`
for the eight presets in `src/display_plan.py`, including 1280×720. Custom
sizes use the same builder. Keep 800×600 Classic and 1920×1080 Complete HD
separate. Explicit older profiles, including the previous 720p battle
recipes, and the RC1 download retain their own paths.

The [edge report](../../reports/framed-map-edges-20261227.json) covers the
new map projection. The full draw owns unused margin pixels. Incremental
updates preserve them. The 32-pixel fade reads the rendered surface, never
the hidden terrain. Use `WorldPlan.pixel_origin` for the first visible tile.
The command panel, minimap and tooltip still use screen coordinates.
Run `python -B tools/test_framed_map_edges.py` with Unicorn installed.

The [map entry report](../../reports/framed-entry-caption-20261227.json)
covers 48 offline builds and ten muted virtual runs. At 2560×1440 the
first map panel could leave a black gap in the bottom caption until the
System menu opened. Restore the cached plate once before drawing that
panel. Later terrain names and the army meter use their normal updates.

The [army report](../../reports/framed-map-commands-20261227.json) covers
held group previews, construction buttons and a paid move followed by Load.
The group renderer uses the installed portrait entry in the current build.
A separate hook preserves the normal selected group on release. The pointer
and the bottom-right control hit boxes use the same viewport as the map.
Run `python -B tools/test_framed_map_commands.py` with Unicorn installed.

The [earlier castle report](../../reports/framed-castle-haze-20261227.json)
covers the loader, map entry, framed rooms, Back and a paid move. The
first panned test at 1366×768 opened Hospital help on entry. The castle
mask now accepts only local pixels in the window. The jump occupies the
full displaced block and removes its four stale HIGHLOW entries.
The renderer samples its trim from the current map edges, excluding the
caption. The snapshot and shaded image occupy zero-filled writable memory.

The [System menu report](../../reports/framed-system-menu-20261227.json)
covers the repair for misplaced 1918×1078 dialogs and damaged map edges.
The current builds anchor the tabs in the corners and move each dialog
with its controls. Castle rooms keep their added frame.
Save, Load and Options draw their own outlines over the shaded snapshot.
A successful Load hands control to the incoming map. Cancelling restores
the previous view. Visible wrapper, physical input, small maps, tactical
play and stable promotion remain separate checks.

## Launcher distribution and first run on 2026-12-26

Players use [ClashHD-Windows-x64.zip](INSTALL.md). The
[packaging job](PUBLICATION.md#windows-player-zip) checks the source
inventory and runs the standalone self-tests separately from the source
workflows. It contains no retail runtime. Python source on Linux uses
`~/.local/share/ClashHD/builds/launcher` for generated copies. The first-run
check uses an empty temporary home and actual Tk widgets on Xvfb.
Keep Wine gameplay, installed-wrapper testing and manual input open.

The public [frame fixtures](FRAMED_OFFLINE_VALIDATION.md) use PyPNG and
NumPy. Separately authorized client capture uses MSS. The player ZIP
requires no image-processing packages.

## Map notices at 1920×1080 on 2026-12-30

The December 30 validation build used `complete_hd_notices_1080_v1` (`81c88be5`).
It shades the map behind native notices and leaves the parchment edges alone.
It skips notices owned by a battle or another window. The separate player
handoff still covers the previous map.

The [private display results](../../reports/completehd-map-notices-1080-20261230.json)
cover Auto, the next day, a marriage proposal and the map after declining it.
All four edges and six actions matched on both ordinary maps. The other
three notice entry points have CPU coverage only. Run
`python -B tools/test_complete_center_backdrop.py` with Unicorn installed.

## Shaded battle choice at 1920×1080 on 2026-12-29

The earlier automatic 1080p build is `complete_hd_tactical_choice_1080_v1`
(`d5aaf685`). It dims the adventure map under Lead and Auto, then restores
the live map before the cursor returns. The parchment keeps its own outline.
The [muted virtual checks](../../reports/completehd-battle-choice-1080-20261229.json)
covered both choices. Lead matched the preceding battle window at the turn
card and after a two-tile move. Auto returned to the next player day with
all four edges and six commands intact.

Run `python -B tools/test_complete_center_backdrop.py` with Unicorn installed.
The previous `-haze-box-validation` stage remains available explicitly.
The separate 200×200 generator still uses its own authenticated parent.
Physical input and the visible wrapper remain open. No stable promotion.

## Compact tactical window at 1920×1080 on 2026-12-26

Validation recipe `complete_hd_tactical_window_1080_v1` builds `de31739e`
from the unit table repair below. It keeps the 64-pixel cells and centers
the field and command panel together over a shaded copy of the previous map.
The bottom rail has one nameplate. The game supplies its artwork at runtime.

Run `python -B tools/test_complete_center_window.py` with Unicorn installed.
The [hidden runs](../../reports/completehd-battle-window-1080-20261226.json)
covered 14×7 and 16×7 boards, a command, retreat, the map redraw and school
entry. These runs used debugger-directed actions on an isolated desktop.
The 14-column setup selected a different native board in memory. The field,
unit card and command pixels matched the earlier captures at their respective
positions. The map returned with all four edges and six buttons intact.
Physical input and stable promotion remain open.

The launcher now selects this experimental recipe at 1920×1080. The earlier
unit table recipe remains available as `-haze-unit-validation`. The loader
verifies each bundle with its own metadata. World200 v11 uses the same
compact window and retains the v10 description for old receipts.

[Integration checks](../../reports/completehd-window-integration-1080-20261226.json)
used a private relative mouse and non-presenting DirectDraw. Clicking a castle
opened the barracks, court and population panels. The adventure map returned
with its four edges and six buttons intact. A castle defender moved two cells.
Retreat worked in both open-field encounters after debugger-assisted setup.
World200 v11 resumed a v10 save on day 26. The minimap reached the center,
all four corners and the saved view. An in-game save restored the five armies,
five buildings, occupancy, traps, visibility and resting terrain on day 26
after a computer turn reached day 27. Sound was disabled throughout.

[Map and control checks](../../reports/completehd-map-controls-1080-20261226.json) used the same
experimental build with private virtual input and audio off. Right-clicking an
army before selection, while selected and after moving opened its tooltip
32 pixels right and 16 pixels below the pointer. Moving west cost four
movement points. Six visits to castle rooms returned to the same map view.
The 100×100 minimap matched all 10,000 saved visibility bits at the start,
center, four corners and restored position. The terrain audit excluded
feathered fog boundaries. All 40 map captures matched the four frame
edges and six action buttons.

Two more v11 runs used private mouse and keyboard input. A seed 13 save
restored 41 pending steps and their costs after a turn. A new seed 7 game
reached day 51 with all 50 computer turns observed and a new save. All
51 daily map captures matched the frame edges and six controls. The
[World200 notes](WORLD200.md#battle-window-parent-on-26-december-2026)
separate these checks from a full conquest win and visible play.

## Units in the barracks at 1920×1080 on 2026-12-25

The previous 1080p default was validation build `fa27547b`. It changes 246 bytes
of the castle build `f8017e64`, all of them back to the original's values.

- The barracks offered up to three units that do not exist. Scrolling the list down
  to one of them ended the game. The unit table at `0x512568` has room for 40 records
  of 88 bytes, and the game has 35 kinds of units. The list takes every record
  whose first field is not zero (`0x4359B0`). An early HD build had taken the five empty
  records for free room and put its castle code there.
- In the Complete HD builds later layers had already taken away the ways into three of
  the four pieces. The last one, from `0x4352B3`, copied a strip to a place
  beside the castle's own 640×480 picture, so nothing is lost with it.

Run `python -B tools/test_complete_center_unit_table.py`. The
[barracks measurements](../../reports/completehd-unit-table-1080-20261225.json) put
the list of this build beside the former one and the original game. All other
bytes that this build changes in the original's data were checked for the same mistake.
Physical input and promotion are still open.

**Earlier recipes and RC1:** some experimental builds used these records
and `0x513E80` in the next table. That caused crashes in Barracks and at
the walls line. The stable stage contains neither. The current automatic
castle presets and custom sizes check both tables against the original.
Before you use zeros in the original's data as free room, find every loop that
reads the table in front of them, and see how far it reads.

The stage name again has 507 of 512 characters. This layer replaced the ending
`-wall` with `-unit`.

## Castle walls and new buildings at 1920×1080 on 2026-12-24

The preceding build was `f8017e64`. It changes 133 bytes
of the page build `cf7ccf40`.

- Pointing at "walls upgrade" in the castle menu ended the game in every castle
  that could have better walls. The menu's table ends at `0x513E8A`. Its last
  three words say that this line has no hint in any language. An early HD build
  had taken the zeros from `0x513E80` on for free room and put code for the
  map's status panel there, so the game read code as the address of a hint. The
  Complete HD builds never run that code, because `0x435DA0` jumps over it. Both
  places have their original bytes again.
- A new building fades into the castle's picture, and then the bar writes the
  money that is left. Both steps drew straight on the screen at their 640×480
  place. They now draw inside the castle window.

Run `python -B tools/test_complete_center_castle_build.py` with Unicorn. The
[castle measurements](../../reports/completehd-castle-build-1080-20261224.json)
put hidden runs of this build beside the former one and the original game.
Physical input and promotion are still open.

## Menu pages, water and camera at 1920×1080 on 2026-12-24

The preceding build was `cf7ccf40`. It changes 315 bytes
of the lightning build `fe98e208`.

- For the map a game replaces the 640×480 main picture `[0x5202E0]` by one of
  1920×1080 pixels, and nobody put the small one back. After a game the main
  menu, its pages and the title page of each later mission lay three times side
  by side. The build keeps the small picture in the word `0x596F4C` of
  `.hdstate` and puts it back when the game ends.
- The second title page of a mission and the page for several players opened at
  the upper left, and on the latter nobody could choose a head, a name or a map.
  Both now stand in the middle, and the clicks went with them.
- Save, Load and Options shade the map behind them. The pointer still held the
  bright piece that it had covered and left it behind as a square. The build
  lifts the pointer while the map gets darker.
- The picture of the team, which a hidden word opens on the map, left the map
  standing around it. The screen is now cleared first and comes back whole.
- The game moves water, fires and flags only in the rows that it counts. The
  loops at `0x406FE1` and `0x4072EF` now count the partial 17th row too.
- "Next castle" and the view of an event put their target three cells from the
  upper left corner. It now stands in column 14 and row 8, like an army.

Run `python -B tools/test_complete_center_pages.py` with Unicorn. The
[page measurements](../../reports/completehd-pages-1080-20261224.json) put hidden
runs of this build beside the former one and the original game. Physical input
and promotion are still open.

The stage name again has 507 of 512 characters. This layer replaced the ending
`-bolt` with `-page`.

## The battle lightning at 1920×1080 on 2026-12-24

The preceding build was `fe98e208`. It changes 33 bytes
of the menu build `a694dd9b`.

A side that gives no order for two rounds of a battle makes the gods angry.
`0x42C1D0` shows a human side the message, throws a bolt of 233×434 pixels
to (100,16) and then copies back what lay behind it. At 1920×1080 that is the
black ground beside the battlefield. The bolt now strikes at (470,316). It
crosses the field from its upper edge down, to the left of the message. The
game takes the ground from a picture without the message, so the part that is
put back ends in front of the message window.

Run `python -B tools/test_complete_center_lightning.py` with Unicorn. The
[lightning measurements](../../reports/completehd-lightning-1080-20261224.json)
come from hidden battles in which the player only ended turns until the
game's own rule sent the bolt. Physical input and promotion are still open.

## Menus, small windows and films at 1920×1080 on 2026-12-23

The preceding build was `a694dd9b`. It changes 533 bytes of the Keep build
`2735900f`.

- The map menu (All, Buildings, Units, None) painted the map while the menu's
  renderer was active and damaged the frame, as the Keep did. It now paints as
  the map renderer.
- The caption box stayed empty after Save, Load and Options. Its text returns.
- The build menu has three groups of six buttons: buildings, roads and traps.
  They lay at their 640×480 places, and each repaint drew the everyday
  buttons. They now lie on the action bar, and a repaint draws the open group.
  The word `0x596F48` in `.hdstate` notes that the menu is open.
- The Keep, the harbour, the question about your own trap, the message about a
  find, the name of a new castle and a queen's whim opened at the upper left.
  They and the short films moved by (+640,+300). A film greys the whole screen.
- The original game can crash in its introduction. A 24-bit film has no colours
  behind its 40-byte header, but the player copies 1,024 bytes from there. The
  build reserves them.

Run `python -B tools/test_complete_center_map_menu.py` with Unicorn. Seventeen
hidden Windows scenarios with relative pointer steps ran beside the original
game. The windows differed only below the pointer, and the action buttons and
the caption matched. The
[report](../../reports/completehd-map-menu-1080-20261223.json) tabulates them
with the clicked castle and Keep under CDB. Physical input and promotion are
still open.

## Leaving a Keep at 1920×1080 on 2026-12-23

The preceding build was `2735900f`. It changes 15 bytes
of the castle click build `d803d70d`.

A building of kind 0 is a Keep. It opens as a small window on the map,
without a canvas. When it closes, `0x4411F4` paints the map while the
Keep's redraw routine `0x440BB0` is still the active renderer. The HD
painter serves only the map renderer, so its native fallback ran. It
changed 37,206 pixels of the frame and wiped all but the last 24 rows of
the action buttons. The castle repair already contained the code that
paints as the map renderer and hands back the previous one. Both ways out
now call it.

Run `python -B tools/test_complete_center_keep_return.py` with Unicorn. The
[Keep measurements](../../reports/completehd-keep-return-1080-20261223.json)
cover hidden Windows runs in which the game's own map click handler opened
the window. No retained save contains a Keep, so the debugger lent a castle
the building kind for the visit. In that build the window opens at its original
position in the upper left. The runs do not establish physical input, and
the stable stage remains unchanged.

The stage name has 507 of the 512 characters that the loaded-image check
accepts. This layer replaced the ending `-trim-tap` with `-keep`. The next
one needs a shorter name too.

## Castles opened with a click at 1920×1080 on 2026-12-23

The preceding build was `d803d70d`. It changes 40 bytes of the framed
build `730d9ebc`.

Builds `3d94bb09` and `730d9ebc` refuse every castle that is opened with a
click on the map. Their snapshot wrapper adds one return address in front of
the caller check at `0x6437A0`, and that check measures fixed distances up
the stack. A refused castle draws its 640×480 artwork straight onto the
1080p map. The records below did not claim natural entry. Their routes and
CPU tests entered the castle while the map renderer was active, and the
check accepts that state without looking at the stack.

With the canvas in place a second effect appeared. The castle paints the map
before its caller makes the map renderer active again, and the HD painter
then skips the last 24 rows. The build now repaints as the map renderer and
hands back the previous one.

Run `python -B tools/test_complete_center_castle_click.py` with Unicorn. It
drives the emitted call chain with the stack of a real click and also shows
that the former check refuses it. The [click measurements](../../reports/completehd-castle-click-1080-20261223.json)
cover hidden Windows runs in which the game's own map click handler opened
the castle. Check later castle changes with such a click as well. The runs
do not establish physical input, and the stable stage remains unchanged.

The [silent 1080p schedule](COMPLETEHD_MUTED_TESTS.md) still targets
`730d9ebc`.

## World200 on the repaired 1080p build on 2026-12-23

The 200x200 mode now extends `fa27547b`, the same build that the 1080p
launcher selects. Its stage is
`complete-hd-unit-table-1920x1080-world200-validation` with candidate recipe
v10. New games use generator v4 since recipe v6. When a game ends, a scroll
names victory or defeat before the program closes. Recipe v9 words the defeat so
that it is also true after a surrender, and draws the border of the unknown land in
the rows below the last tile. Hidden runs
covered map navigation, a clicked castle, a Keep, the save dialogs, computer
turns, scout orders, a return order from a recipe v5 save and a field battle
from a save of the first parent.
See the [run table](WORLD200.md#unit-table-parent-on-25-december-2026).
Run the castle route with `--reveal`, with and without `--keep`, whenever
this parent changes. It also checks the partial last map row after the
visit. The audit grades retained sessions of the older recipes against their
own stage and parent, and it refuses a window that stays on the screen after
closing. Physical input and
promotion remain open.

## Framed castle panels at 1920×1080 on 2026-12-20

The preceding framed build was `730d9ebc`. Castle and
facility views use a centered 640×480 canvas. The renderer reuses strips
of the clean adventure map border, converts them to the active palette
and draws a two-pixel inset and a six-pixel shadow on the surrounding
map. No screen art is bundled. Save, Load and Options keep their original
shaped edges. The renderer leaves the map footer and minimap alone.

Run `python -B tools/test_complete_center_trim.py` with Unicorn to
check the relocated patch, every output pixel, menu ownership, repeated
palette changes and restoration. The checks use synthetic surfaces.
The stable stage remains unchanged.

[Frame measurements](../../reports/completehd-window-frame-1080-20261220.json)
cover two muted Windows runs using a hidden desktop and debugger callbacks.
Both the castle and Barracks matched all 1,766,400 expected exterior pixels.
The castle exit restored the map backing exactly. The first displayed
map differed at the cursor. The Barracks run ends inside the facility.
Separately, a CPU replay over eight earlier views checked the frame writes
even where drawing a shadow on black leaves the color unchanged. Those
replays do not establish additional Windows routes or player input.

## Shaded map behind centered windows at 1920×1080 on 2026-12-20

The preceding shaded-map build was `3d94bb09`.
[Map backdrop results](../../reports/completehd-backdrop-1080-20261220.json)
identify the executable, source, probe and private evidence. The patch
keeps one clean map snapshot per owned canvas. It remaps only the margins
when the active palette changes. The original 640×480 castle or menu
continues to draw in the center. The map menu path handles Save, Load
and Options. Tooltips and turn handoffs do not enter that path.

Two castle routes, six facilities and all three map menus passed the
exterior pixel check. All tested returns preserved the bottom 24 rows
of terrain, four frame edges and six action buttons. The earlier preview
left 39,891 shaded pixels beside the buttons after closing a menu.
Run `python -B tools/test_complete_center_backdrop.py` with Unicorn
for the isolated CPU checks. The Windows tests used hidden software
surfaces and forced callbacks. They do not prove physical input, natural
entry, facility exit, save writes, endurance or release readiness.
Keep the stable stage unchanged.

## Relative mouse and castle exit at 1920×1080 on 2026-12-20

The preceding 1080p control build was `53e25676`.
[Claude’s input findings](https://github.com/lisu188/clash-hd/pull/221#issuecomment-7764036993)
identified the difference between scripted cursor placement and a real
DirectInput mouse. The successor uses relative movement and a per-monitor
DPI manifest. It keeps both devices available for another acquisition,
discards all 256 stale key bytes on a failed read and bounds picture
lookups before touching castle pixels.

The original and patched pointer routines agreed on 517 movements with
the same speed and bounds. All 17 speed settings scale by the picture
width. See the [CPU checks and exact build](../../reports/completehd-controls-1080-20261220.json).
Run `python -B tools/check_completehd_controls_cpu.py --original <retail> --candidate <controls>`
only with the authenticated local files and Unicorn installed.

On a forced, muted Windows route from slot 0 at camera (0, 9), the
immediate return from the castle matched the entire previous map on
both surfaces. The first and fourth redraws retained the last 24 terrain
rows left of the action bar. The earlier build lost 11,983 pixels there.
All four borders and all six action buttons passed. Repeating preparation
reused the executable, patch metadata and probe. This evidence applies
to the build above. Physical input and promotion remain open.

## World200 private validation on 2026-12-20

The separate `complete-hd-army-1920x1080-world200-validation` stage starts
200x200 games with the v3 woodland layout. HD-only saves from both the
v2 and v3 generators retain their terrain. In hidden seed-13 runs, 36 orders
took 73 steps to (113,104). A long return survived two mid-order reloads and
two days with insufficient movement points. The scout reached (43,32) on
day 34. Seed 2390 reached day 51 after 50 AI turns and ended in AI conquest
on day 59 after a reload. See the
[woodland results](WORLD200.md#woodland-map-checks-on-20-december-2026).

Earlier hidden runs on the v2 layout include
native minimap navigation to all four corners, a castle visit, a tactical
retreat, automatic field and siege combat, an AI conquest, 50 consecutive AI
turns and a day-51 save and reload. With normal fog, 36 human-side movement
orders reached (113,104). A fresh process resumed the day-19 save, then
completed four more orders to (119,112). These are hidden debugger results. See
[World200](WORLD200.md) for exact evidence and limitations. All native
storage in this build is owned by one expanded game allocation. The earlier
standalone bank fixtures below remain historical. Keep stable unchanged.

Use the [launcher skirmish dialog](LAUNCHER.md#how-to-play-a-200--200-map) or
`python -B src/launcher/run.py --world-mode large200 --seed 13 --describe-plan`.
The 200x200 mode has its own private working directory and HD-only collection
step at process exit. Do not start a prepared executable directly. The normal
resolution selector and inspection-only `--map-size` keep their existing roles.

## World200 source components on 2026-12-13

The caller-driven Windows storage owner now composes the existing bank and
lifecycle code with the original `GetCurrentThreadId`, `VirtualAlloc` and
`VirtualFree` imports. Its 64-byte record tracks an allocation receipt separately
from the child controller. Four entries initialize, acquire, resolve and release
storage; cleanup remains possible after the live native-owner global changes.
Release consumes the active receipt before the OS call, retains pending ownership
until success, and enters terminal quarantine on failure without implicit retry.
An independent regression caught and fixed loss of that receipt when failed
release coincided with descriptor corruption.

Twenty-two storage tests and six import/authentication tests pass. The complete
World200 source suite has 141 passing tests across 13 suites, with all 21 cloud
checks passing. Four original-backed cases execute the real reset after the old
bank is released, then rebind the same addresses at generation 2 and reject the
old handle. The three Windows API services are explicitly modeled; actual Windows
allocation, installed hooks and complete native lifetime coverage remain open.
The frozen parent and existing primitives are unchanged. See the
[storage checkpoint](../../reports/world200-native-storage-20261213.json).

The storage-lifecycle successor provides six authored x86 operations for a
caller-owned 32-byte controller and 705,016-byte expanded bank. Seventeen CPU
and source tests pass, covering owner/generation rejection, mutation ordering,
same-address reuse, generation exhaustion and at-most-once pointer transfer.
Four original-backed cases execute the real native reset/memset closure at two
image bases with DF clear/set. Each clears all 586,398 native bytes exactly
once while touching neither controller nor bank; explicit fixture sequencing
verifies revocation, detach and complete reinitialization before generation 2.
No native hook, allocator/free integration or scenario admission is installed.
Consumers must be quiescent; returned raw pointers cannot be revoked. See the
[lifecycle checkpoint](../../reports/world200-bank-lifecycle-20261213.json).

The current consumer review authenticates 35 selected native spans and
12 Complete HD source obligations against the original and the 94-file
`543240de` parent closure. Original-backed CPU fixtures passed 244 renderer
inverse-coordinate and fog-getter cases at two image bases. Native fog is
X-major and must transpose into the expanded Y-major bank; the 100-waypoint
path capacity and fixed player/entity records must remain unchanged. The
literal worklist still contains 3,160 sites outside the selected spans;
these are review candidates, not proven remaining world consumers. Full
alias/caller coverage and emitted successor integration are pending. See the
[consumer-review checkpoint](../../reports/world200-consumer-audit-20261213.json)
for the earlier 31-span snapshot. The additional lifecycle spans establish
fatal allocation-wrapper failure, a terrain import without full reset,
independent player-fog initialization and unchecked live-state loading. Full
caller coverage and native gameData deallocation remain unproven.

Seeded 200x200 scenario inputs, checked expanded buffers, a wide-cost route
reference with native-sized segments, and a transactional HD save container
are implemented as source-only components. The cloud check includes their
synthetic suites. An original-backed native inventory verifies ten concrete
capacity witnesses. Authored x86 bank primitives pass CPU fixtures, and the
original initializer/constructor closure passes success/modeled-NULL checks at
two image bases with only the allocator return modeled; that fixture does not
execute the wrapper's fatal failure path. Revision 2 explicitly translates
native X-major maps and X/Y entity/path records into the public row-major
buffers. The earlier seed-13 example is historical. This checkpoint covered
only source fixtures. The 20 December validation stage above is separate.
See [World200 implementation and native frontier](WORLD200.md).

## 1080p battle return on 2026-12-20

Two muted hidden Windows runs of `40283216` used the same private
encounter. The debugger selected the encounter and exercised both a
disabled and an enabled command, Retreat and its confirmation. After
the results, the game returned to the map and opened the castle school.
In a separate run both sides used the native AI. After three turns the
defender was gone, the original controllers were restored and play passed
from player zero to player one. These are forced routes with a memory-only
proxy. They do not establish physical input or a release pass.

The field occupied (384, 316) through (1407, 763), centered beside
the controls. The 640×480 school was centered on the entire display.
The two runs placed their pointers in different locations. Comparing the
live layers against the original artwork accounted for all five lower
battle controls, both cursors and all six returned map commands.

To compare the same 16×7 encounter locally, run
`python -B tools/completehd_tactical_frames.py RETREAT AI MINIMUM.RES --columns 16`.
Both directories must contain `battle-primary.indexed8`, `map-return.indexed8`,
`map-return-natural-primary.indexed8` and `map-return-primary.indexed8`.
The first also needs `battle.indexed8`. Use the original local control archive.
This is a pixel comparison. It requires identical returned backings and
different, non-overlapping cursor locations. It does not interpret combat
outcomes or authenticate the process. See the [battle measurements](../../reports/completehd-tactical-return-1080-20261220.json).

## First 1080p map and consecutive turns on 2026-12-15

These earlier checks used the then-current 1080p validation build `40283216`.
The [entry and turn checks](../../reports/completehd-entry-footer-1080-20261215.json)
cover two paths into the same four-player map. The previous build cleared
the caption before a terrain label was ready. With no pending briefing,
the new branch checks the map owner, both surface sizes, their method
tables and the inclusive bounds before calling the native restore.
The first and fifth polls each matched the original empty caption across
all 4,860 pixels. All 4,396 differences from the previous build were
inside the 314 by 14 interior. The normal hover label still appeared.
The queued briefing keeps its own restore.

On a muted private Windows desktop the debugger requested End Turn
three times and acknowledged the three announcements. The original and
HD builds each ran all nine AI turns. Each day the shared map area,
commands and minimap outside the camera outlines matched exactly on the
two back surfaces. The camera remained at (0, 12) and player zero kept
the same 80 explored cells.

On a separate muted virtual display the installed wrapper reached day
four through the top menu. Right-clicking cavalry before and after
selection showed details by the pointer. Both releases cleared them.
The filesystem guard stopped the run after the move west. All 45 frames
were retained. These checks cover automated input and private surfaces.

The [Valley and save checks](../../reports/completehd-valley-roundtrip-1080-20261215.json)
also used `40283216`. Both versions finished a Valley turn with four AI
players and three debugger selections of Auto. The two rosters and the
Lead and Auto controls matched on every prompt. On day two, player zero
had the same 160 explored cells. The black mask matched across 245,760
aligned map pixels, and all six commands returned. The original finished
with 355 armies and HD with 356. The two final images differed at 7,491
map pixels. These runs cannot establish deterministic play or speed.

During one AI turn, the camera showed a second group of castles at the
lower left. All 42 visible tiles there were already explored. The original
also showed those castles. The two versions agreed on which pixels were
black in four comparisons of 245,760 aligned map pixels each.

To check a 640×480 or 1920×1080 frame without a pointer or minimap, run
`python -B tools/completehd_fog_audit.py SAVE FRAME --camera 36 24 --bare-map`
with the actual camera for that frame. Use a map without a selected group
or dialog. The lower-right commands or AI banner are allowed. The command
checks full tiles and skips the feathered border. It cannot verify enemy
visibility. Three frames fell between different camera readings. Only
the later reading in each pair matched the terrain. The readings and
images were sampled separately.

In a separate test, a fresh HD process loaded private slot six and saved
into slot seven. The camera stayed at (51, 23). All 6,500 exploration
bytes and the entire FAC file matched. The DAT files differed at 620
bytes, all within active army and building fact handles. Both processes
entered the native routines through the debugger. Separate x86 checks
at two image bases covered 136 map entries, 5,760 army copies and 48
movement cases with prior saves as fixtures.

The current build still needs tactical battle and return checks, a longer
stability run and a human Windows playtest. The protected stable stage
is unchanged.

## Comparing 1080p turns on 2026-12-15

The [turn comparison](../../reports/completehd-turn-records-1080-20261215.json)
covers two different maps with the original and `cb0b96a3`. Both ran on
a muted private Windows desktop. The debugger requested one end turn on
the smaller map. All three native AI turns completed and player zero
returned on day two. The lower-right banner matched the original, then
all six commands returned. At all three samples the same 2,324 of
199,964 aligned map pixels were black. The minimap matched outside the
two differently sized camera rectangles.

The valley test in this report forced five advances and skipped the AI.
All 6,500 exploration bytes matched before and after the day change.
The two final DATs still differ at 13,150 bytes. The strict comparison
flags 12,462. Of these, 12,272 vary only in bits left in the temporary
unit records by the native copy at `004115E0`. Another 44 combine those
bits with a dragon animation phase. Two camera bytes and 144 town and
player event bytes also differ. Independent random outcomes can change
gameplay. The FAC files matched. Keep the strict comparison unchanged.

Run `python tools/completehd_turn_records.py --images ORIGINAL HD` with
local images for the ten synthetic rosters. Append
`--saves ORIGINAL_BEFORE HD_BEFORE ORIGINAL_AFTER HD_AFTER` for the
paired valley saves with unchanged rosters and exploration. This checks
the non-event copy path at two bases with four temporary fill patterns.
It does not test a whole campaign or establish physical input or release
acceptance.

## Player exploration on map entry at 1920×1080 on 2026-12-15

The [map-entry comparison](../../reports/completehd-entry-fog-1080-20261215.json)
covers the valley immediately after loading. Both the original and
`cb0b96a3` retained 160 explored cells for the human player. At
`0040B680`, the game checks each controller. A zero value calls
`0040ED70` to reveal all 10,000 cells. This applied to the other four
players. All 6,500 bytes across the five saved maps matched, including
the padding bits. Keep enemy detection separate from exploration.

The local CPU test checks the five-player loop at two image bases for
both builds. It replaces only the redraw call. Run
`python tools/completehd_fog_entry.py --images ORIGINAL HD` for all 32
player combinations. Append `--saves INPUT ORIGINAL_RESULT HD_RESULT` to
compare two immediate saves from the same starting position.

Separate hidden Windows runs forced load and save with audio disabled.
The HD camera moved from (61, 28) to (51, 23). After alignment, one of
18 sampled pairs matched all 245,760 shared map pixels. All nine map
frames matched the four borders, caption background and six commands.
The DAT files differed at the camera and runtime references. The FAC
files matched. This evidence does not establish visible Windows play,
physical input, campaign endurance or promotion.

## Standalone 1080p preparation on 2026-12-15

The packaged launcher now discovers the shared 84-file source list
through its original provider when building `cb0b96a3`. Each subsequent
request opens and hashes every listed file and checks it against the
package inventory. The original provider runs again before the build
can return. The list is local to one construction and discarded on
errors. Other stages and source launches keep their previous behavior.

The [Windows timing check](../../reports/completehd-first-prepare-1080-20261215.json)
measured 179.0 and 91.4 seconds for one first preparation per package.
The candidate, metadata, debugger script, wrapper and configuration
matched byte for byte. No game code or prior runtime result changed.

## Army movement at 1920×1080 on 2026-12-15

Build `cb0b96a3` introduced batched army movement at 1080p.
Two calls to the animation loop during human movement now use the same
guarded screen copy as the idle map. The original game still draws the
tiles, handles input, advances the army and reveals terrain. The extra
caller checks apply only to this validation stage. Unrecognized calls
keep the original per-tile behavior.

The [movement checks](../../reports/completehd-walk-batch-1080-20261215.json) timed
the same two-tile order three times per build on a muted virtual display.
From the first step to the last reveal, median time fell from 27.01 to
1.72 seconds. Each run advanced 43 steps and revealed 12 more tiles.
These timings are specific to this software display.

The strict local save comparison with `398e633f` did not pass. All 128
unclassified bytes were in the moved army's waypoint storage. Both
counts were zero. The FAC files matched. After reload the army took a
new order, moved north and survived a second save and reload. All 173
explored tiles remained visible across the five first-reload checks.
Keep the byte discrepancy separate from the gameplay observations.

The [local x86 replay](../../reports/completehd-waypoint-storage-1080-20261215.json)
checked the original, `398e633f` and `cb0b96a3` at two load addresses.
For this two-step order each image copied a 404-byte queue. The planner
left its last 388 bytes untouched before the copy. All 128 unclassified
differences fell inside that suffix. The empty path checks read only the count.
Changing all unused starting bytes preserved the route and step costs.

The native reveal routine reached 161, 166 and 173 explored cells and
kept all 173 on the return step. All 52 southbound minimap captures
matched the corresponding 10,000-cell mask. The replay supplies the
checked positions and records tile requests without drawing. It does
not prove whole-save equality, enemy visibility or physical input.

## First briefing caption at 1920×1080 on 2026-12-15

The earlier validation build `398e633f` introduced this behavior.
The first-day adapter asks the game to restore the saved caption just
before the queued briefing. It checks the surface and all four bounds.
Other messages and subsequent hovers keep their existing paths.

[Opening caption checks](../../reports/completehd-briefing-footer-1080-20261215.json)
cover the first campaign and a loaded Mission 6. The first 324×15
caption matches all 4,860 original pixels. Only 4,392 black pixels
inside it changed from the previous build. All six commands and the
parchment interior match the original. Each Mission 6 load produced
three identical frames. The tear detector still flags that map. The
71 high-contrast rows on each briefing align with the tile labels
and frame edges.

Gameplay used a muted virtual display with isolated saves. Windows
checks cover launcher preparation and the initial debugger image.
Physical input, Windows gameplay and promotion remain separate.

## Map menu backing at 1920×1080 on 2026-12-15

The earlier validation build `fc2f248a` introduced this behavior.
The centered top menu used the live map surface as a backup at X=0.
It overwrote tiles 644 pixels to the left of the menu. The validation
recipe shifts both rectangles of three map copies together. Castle
highlight copies retain their own transformation.

[Menu and fog checks](../../reports/completehd-menu-backing-1080-20261215.json)
compare the same two cancellations on a new campaign and in the valley
with and without an army selected. The old copies contained 67,080 to
81,538 nonblack pixels. All six areas were dark on release and stayed
dark on both later samples, before the minimap toggle. Movement added
12 explored tiles. Gameplay used a muted virtual display and isolated
saves. The Windows debugger checked the image before game entry.

The original 640×480 Mission 1 also shows the red coordinates. On
`fc2f248a`, the caption retained a black gap until the first hover.

## First-day briefing and map captions at 1920×1080 on 2026-12-15

The earlier validation build `2e7aec91` introduced this behavior.
A successful minimap move invalidates the last hover coordinate. The
next terrain hover uses the original delay and visibility rules even
if the screen position repeats. While over the minimap the previous
label can remain. The first-day prompt waits until the initial map
redraw. Its pending request is cleared before display and checked
against the current game, mission and day.

On a private muted display, two Mission 6 loads from different maps
matched the original briefing text area and all six buttons. Both
matched the four frame edges and the same lower 24 rows of terrain
before and after dismissal. The coordinate labels coincide with 68
of the 71 high-contrast rows on each briefing. The full-screen tear
warning remains recorded. The three minimap edge views passed.

The [map and briefing checks](../../reports/completehd-map-caption-1080-20261215.json)
include both hover directions and twenty short minimap presses.
After moving and reloading, five views covered all 173 explored
tiles. Windows checks cover the package and initial loaded image.
Gameplay used private Xvfb with virtual input. Physical input, Windows
gameplay and promotion remain separate.

## Minimap presses at 1920×1080 on 2026-12-15

The earlier validation build `66c48831` introduced this behavior.
The human map loop now combines the final primary copies for one
animation pass. It still draws the original tiles and calls the original
input polls. The selected army, current player, camera, minimap and
surface must stay consistent. The AI keeps its separate entry checks.

On a private muted display the [animation replay](../../reports/completehd-map-batch-1080-20261215.json)
reached the requested tile with ten 140 ms presses and ten 100 ms presses.
The same route exposed a separate caption problem. After a minimap pan,
returning to exactly the same screen pixel can retain the previous
terrain description until the pointer moves. The terrain and minimap
matched the exploration bits during both trips. After a move and reload,
five views also covered all 173 explored tiles. A separate Mission 6
briefing retained the previous bottom strip and obscured part of the six
commands until dismissal. Windows checks covered
preparation and the loaded image before game entry. The protected stage
and physical input status are unchanged.

## Narrow 1080p battlefields on 2026-12-20

The original and CompleteHD `40283216` returned the same dimensions for
all 109 battlefield resources in an isolated x86 check. Two boards have
14 columns instead of 16. One empty resource returned zero columns and
was excluded from gameplay checks.

Four muted, debugger-driven runs covered retreat and AI resolution on
both narrow boards. HPT0 used a forced terrain lookup. HPD0 required a
one-character change to the in-memory resource name before loading.
Each 896×448 field had equal margins inside the tactical play area.
Both retreats led back to the same map. In both AI fights the attacker
was lost and the next player took control.

When that outcome and the camera have been verified independently, run
`python tools/completehd_tactical_loss.py <survivor> <casualty> <normal.res> --tile 14 22 --camera 0 12`
on the two indexed backings before cursor composition. Drawing the original
Light Cavalry on the loss frame accounted for all 1,143 differing pixels
in each of eight pairs. The ordinary identical-map check remains strict.
The [measurements](../../reports/completehd-narrow-battles-1080-20261220.json)
cover software surfaces and forced routes only. Manual controls, visible
composition and promotion remain separate.

## Battle roster inspection at 1920×1080 on 2026-12-14

The earlier validation build `d4aa163d` introduced this behavior.
Hold the right button over a portrait in either army at the Lead troops
or Auto prompt. The dark label opens below the portrait, leaving its
strength readable. The game still chooses which strengths to show.
Only this caller changes the native help panel. The protected stage
remains unchanged.

A private muted replay verified the first and second rows on the
Wildlands side and the front row on the Red side. Release restored
every pixel. Empty cells and right-clicks on either decision button
changed no pixels. Castle Treasury and Peasants Population help kept
their previous appearance. The earlier label in `3f5572c2` could
obscure the inspected portrait and its strength.

The [full replay](../../reports/completehd-roster-1080-20261215.json)
covers four prompts, a tactical battle, retreat and the next player turn.
Ten occupied portrait holds and four blank or decision targets restored
the original frame on release. The diagnostic on Windows covered the
loaded image before game entry. All gameplay here used private Xvfb.

On day two and after reload, the stored (61, 28) position mapped to
(51, 23). Fourteen views covered all 160 explored cells. An aligned
576×384 crop of the original 640×480 game and HD had identical black
masks, including the eastern edge of the fog. Five 140 ms presses in
the original returned from unexplored terrain. Five 140 ms attempts
in this HD run left the camera in fog until a longer press. Treat
minimap input as open on this build. No physical input claim is made.

### Repeat preparation

The earlier launcher replayed `d4aa163d` from the original and the 14,396
records in the exact prepared metadata. It authenticated all three
artifacts against hashes in the launcher and recipe before parsing.
The current replay pin follows the latest automatic 1080p revision. Source, display,
deployment and byte comparisons remain in force. The local Windows
package took 157.65 seconds for a fresh preparation and 8.75 and 8.61
seconds for subsequent preparations. These are local preparation times.
No game was started by the benchmark.

## Right-click inspection at 1920×1080 on 2026-12-14

The earlier `b0d7be61` build introduced army previews. Hold the right
button over an army to see its occupied portraits by the pointer. The
game still chooses which strengths to show. The regular selection stays
on the bottom left. The native button poll continues while the preview
is held, then the original release path restores the previous selection
and redraws the map. The protected patcher stage remains unchanged.

Seven muted virtual holds covered friendly and foreign groups, with and
without a selection, and placement near the bottom and right edges.
All seven had identical consecutive held frames and intact action buttons.

On the [same build](../../reports/completehd-armies-1080-20261214.json),
a move exposed 12 more tiles. After saving and reloading, five views
covered all 173 explored tiles and agreed with the minimap. No previously
explored tile was lost. This does not establish enemy visibility or fog
edge artwork. For a first-player 100×100 save with no selected group,
an open minimap and a pointer parked off the HUD, pass the **live** camera
origin and pointer coordinates to the local audit. For example, run
`python -B tools/completehd_fog_audit.py SAVE FRAME --camera 51 24 --pointer 920 580`.
Use the camera for that frame, since panning changes the origin.

The [prior `8e9f9f0f` replay](../../reports/completehd-focus-1080-20261214.json)
verified both minimap scales, four portrait panels, a castle panel and the
southern edge. Its group previews still damaged the frame during a hold.

This build retains the previous stage’s centered minimap target, portrait
and building tips, and one bottom frame. The final 24 pixels beyond the
last terrain row fade into fog. The minimap targets (14, 8) within the
29×16 view when bounds allow. The placement helper is shared with the
tactical unit and wall callers.

## Unified launcher on 2026-12-14

Starting the launcher without a profile picks **1920×1080** on first use,
then remembers one HD resolution. The 1080p selection uses the latest
Complete HD tactical stage. See the [resolution table](LAUNCHER.md#one-hd-setup).
The old command-line switches still select exact profiles and validation stages.
Use `--profile classic --resolution 800x600` for the protected reference.
GUI defaults do not change the patcher default or qualify an experimental stage.

## Southern map edge at 1920×1080 on 2026-12-14

The earlier experimental build `325fb0e7` tried a second wooden band.
A 29×16 view leaves 24 pixels past the final world row
at maximum south scroll. The game still clears out-of-world cells first.
After the existing map composition guard succeeds, the new adapter uses
a strip from the loaded right frame to finish that area before army and
command composition. It leaves navigation and hit testing unchanged.

A muted virtual replay on a 50×50 map confirmed that the trim disappears
one row inland and returns at the boundary. On a 100×100 map the selected
army and minimap survived the return. The strip is decorative. The earlier
`b57ce3cc` stage remains available by its exact stage string.

That replay showed portrait and building details near the top left.
Minimap clicks placed the target at the camera origin. See the
[southern edge checks](../../reports/completehd-south-1080-20261214.json).

## Centered map and army input at 1920×1080 on 2026-12-13

The previous validation build `b57ce3cc` restores the center tile of the original
9×7 view at tile (14, 8) within 29×16 full tiles. This puts the focus at
(960, 560). Map boundaries can prevent centering. Only the player camera
record gets the inverse adjustment on Save and End Turn. The game has no
marker to distinguish older HD coordinates from original ones.

The camera-only build `d0f466f2` exposed a second issue. Selecting an army
could move the sword to (609, 450) and a one-tile move could shift the view.
The successor retains the HD pointer bounds on the ordinary map and uses the
expanded view for movement checks. The animated computer banner stays at
the bottom right. The stable stage and other resolutions are unchanged.

A muted Wine/Xvfb replay selected a four-unit army and moved it southeast
without moving the camera. The slot 8 replay returned to the saved focus
after three Auto decisions. Saving to an isolated slot, panning with the
minimap and reloading also restored that focus. These runs used virtual
input. On a 50×50 map at its south limit, the last full tile row leaves a
24-pixel strip above the frame. It fills when the camera moves inland.
Normal Windows input and a full campaign still need verification.
[Camera and movement checks](../../reports/completehd-camera-1080-20261213.json)

## Complete HD long computer turn at 1920x1080 on 2026-12-12

On isolated slot 8, `8577d1b6` returned control to Red on day 2 after
three Auto decisions. The last Wildlands banner appeared in the sample
at 1,053.8 seconds and the centered turn announcement at 1,072.5 seconds
after End Turn. The wait included decision time and concurrent tests.
Turn speed still needs work. The previous run on `117b7e08` stopped earlier.

In this muted virtual session, 140 ms clicks dismissed the announcement,
selected and loaded slot 0 from the map, then selected a unit and a group.
Check startup Load and ordinary Windows input separately. Right-click
attempts did not confirm a unit details panel.
[Wildlands and short clicks](../../reports/completehd-wildlands-1080-20261212.json)

## Complete HD turn announcements and map return at 1920×1080 on 2026-12-12

The earlier **Expanded tactical battle + centered controls** option
selected build `8577d1b6`. The launcher remembers an explicit choice
for the saved resolution of each supported profile.

The player announcement now copies the original 640×480 picture into the
center of the HD surface and centers its caption. Earlier builds placed
three copies across the first 160 rows and left old map pixels below them.
The first repair, `c085af4c`, still left fragments under the mouse pointer
after Save and Cancel. The current build restores the pointer after both
map redraws. Successful Load retains its original path.

A muted Wine/Xvfb test loaded slot 0, reached days 2, 3 and 4 and reloaded
the day 3 save. The day 4 picture matched all 307,200 pixels of the same
picture in the original game. All four edges and six commands matched on
12 map captures. The measured cursor region was clear after Save, Load
and both cancellations. The test did not touch live saves. The stable stage
is unchanged. [Turn and menu checks](../../reports/completehd-turn-slots-1080-20261212.json)

## Complete HD castle controls and computer turns at 1920×1080 on 2026-12-12

**Expanded tactical battle** previously selected validation build `117b7e08`.
Options, confirmations, Court, Barracks, Recruit and castle menus use
the centered artwork and matching click targets. The map redraw after
Options restores its frame, all six command buttons and the pixels beneath
the pointer. Castle and Peasants help opens by the right-clicked label.

During pathfinding the game can refresh dozens of animated tiles in one
pass. The HD presenter now copies their combined rectangle once, with the
original draws, timers, message polls and AI logic intact. A private muted
test on slot 8 reached Wildlands within 18 seconds of the pre-turn sample.
The previous overlay build still showed League1 after five minutes.
These are samples from one save. They do not predict every turn duration.

On the same run, a castle attack resolved with Auto. The next army battle
opened the centered unit details and returned to the computer turn after
retreat. Wildlands continued moving after four attacks. The bounded
session ended on day 1. The later slot 8 test above reached day 2.
The packaged launcher reproduced the executable and probe.
Keep the original game and raw sessions local. The stable stage is unchanged.
[Verification results](../../reports/completehd-overlays-1080-20261212.json)

## Complete HD army footer at 1920×1080 on 2026-12-12

**Expanded tactical battle** previously built `543240de`. The original game saves
a textured background before drawing a caption. HD captured a blank primary
surface instead. The four map callers now read the validated frame in
memory. The army AP meter and its cursor bounds move with the caption.

Two muted original 640×480 sessions and one muted HD session used the same
isolated saves. All 4,860 footer pixels matched in 17 comparisons, including
full and partial AP, terrain, and returns from Wolveshir and an army battle.
The standalone launcher reproduced the candidate and probe. These comparisons
exclude building attacks, low morale and physical Windows input. The stable stage
is unchanged. [Comparison results](../../reports/completehd-army-footer-20261212.json)

## Centered Complete HD at 1920×1080 on 2026-12-12

The **Expanded tactical battle** option previously built `87106382`. It centers the
in-game Save and Load scrolls, pre-battle choice, turn notice, retreat
confirmation and result at (960, 540). The tactical board uses the center
of the playable area at (896, 540). Its position depends on the live grid
dimensions. The map menu stays at the top and the minimap stays at the
upper right. Press **M** on the map to show or hide the minimap.

A muted Wine/Xvfb playtest exercised the centered controls, castle return,
a 16×7 battle and both pre- and post-battle reloads. A second session
checked minimap movement and the M shortcut. The packaged launcher prepared
the same binary, probe, wrapper and configuration. This evidence covers
virtual input on one validation stage. Physical Windows input, other board
sizes in the running game and stable promotion remain separate.
[Centering and minimap checks](../../reports/completehd-centered-1080-20261212.json)

## Complete HD 1920×1080 playtest on 2026-12-12

The **Expanded tactical battle** option previously built `0a61fbbd`. On a private
Wine/Xvfb display with the installed GOG wrapper and audio disabled, virtual
clicks opened the centered Load list, entered Wolveshir and returned via the
displayed Back button. The castle animations stayed inside the centered scene.
An army attacked, advanced through a tactical command and retreated. All six
map buttons and four borders matched after the castle, retreat, both saves,
reload and canceling Load. The border check excludes the changing tooltip.

Loading the original slot put six units back at the starting position.
Reloading the post-battle save restored four at the new position. All 8,192
checked pixels matched. The next save preserved the game state. Only runtime
handles and animation fields differed in the DAT files. The FAC files matched
byte for byte. This automated playtest covers one experimental selection.
Physical Windows input and stable promotion remain separate.
[Playtest and launcher hashes](../../reports/completehd-1080-virtual-playtest-20261212.json)

## Selected HD runtime checks on 2026-12-04

On the Classic 1920×1080 candidate, the presenting diagnostic proxy showed
all six main-menu choices. Both DirectInput devices returned success from
Acquire in the owned foreground window. The menu remained idle for 120.438
seconds. The single frame passed the tear heuristic. Manual device response
and deployment with the user's wrapper still require separate observations.

On Complete HD 1920×1080, a hidden run selected an army through the native
selection routine. All four frame bands, the footer, six action buttons,
the eight checked portrait bodies and the exposed panel background matched
the expected pixels. The run used debugger-controlled selection, and its
portrait check covers rows 20–48 of each card. Both sessions closed their
processes and preserved the live saves. The compact record identifies the
exact candidates, producer reports and capture hashes. [Selected runtime
checks](../../reports/hd-multires-selected-runtime-20261204.json)

At the same scroll position in an explored 100×100 save, Complete HD
1920×1080 matched all 199,964 terrain pixels available for comparison with
the original 640×480 game. The two minimaps matched on all 45,577 sampled
pixels outside their respective viewport outlines. The larger game view and
the native reference came from isolated slot loads under the hidden debugger.
[Explored-map comparison](../../reports/hd-explored-save-1080-20261204.json)

The Framed 1280×720 tactical option returned from the native battle result to
the adventure map with all four frame edges, the footer and all six action
buttons intact at the first natural map poll. The debugger initiated the
battle and retreat. [Battle return measurements](../../reports/battle-framed-map-return-20261204.json)

The Modal Widgets repair restored the adventure map after leaving the
barracks at both 1920×1080 and 3840×2160. After four redraws, the four
frame edges, footer, all six action buttons and the minimap outline
matched in each hidden software capture. [Modal return measurements](../../reports/hd-modal-widgets-v2-return-20261204.json)

The opt-in Framed 1920×1080 tactical recipe completed a native 16×7 battle
and returned through the results screen to the ordinary map loop. The first
map frame and the next redraw matched byte for byte. The standalone
launcher built from `c3d3cc54` prepared the same candidate
(`60b4b8f5…`) with the installed wrapper. Its clean-folder self-test
passed all 96 map selections and the three tactical selections.
[Framed 1080p battle measurements](../../reports/battle-framed-1080-20261204.json)

The current Modal Widgets 1920×1080 deployment (`ad84cf91…`) also
reconstructed from the supported original, including its 40,463,031-byte
metadata file and 32,417,562-byte probe. The release checker resolves the
same explicit stage as the launcher. Each hidden session must still match
that candidate, probe and source closure.

Two 1280×720 standard-map idle runs reached their two-hour endpoints, and
a Complete HD 1920×1080 pan reached 30 minutes. Each run missed one process
sample interval by enough to fail the liveness requirement. The three
sessions closed their owned processes. Their raw reports and separate
candidate identities are recorded in the [endurance measurements](../../reports/hd-multires-endurance-20261204.json).

For the earlier standard HD recipe, all 32 profile and resolution combinations
passed replay of the retained resolution, save/load, turn and campaign evidence.
Of those 32, 24 passed the short endurance ladder, 14 passed the long map idle,
and 17 passed the long map pan. Each result binds to the original standard
candidate and probe. The latest repairs need their own runtime evidence.
[Standard HD results by profile and resolution](../../reports/hd-multires-hidden-lane-replay-20261204.json)

The standalone Windows launcher prepared the Complete HD 1920×1080 tactical
candidate `1a163630` from the installed original. Independent prelaunch
verification checked the deployed executable, probe, metadata, wrapper and
configuration against the packaged source. This build includes the centered
castle controls and list. A controlled Peasants-to-map return on its castle
predecessor encountered a native blit error, which is under investigation.
[Portable launcher verification](../../reports/hd-complete-castle-tactical-launcher-20261204.json)

The next Complete HD 1080p tactical launcher prepares `7b2cd099`. A hidden
native battle using both original AIs ended after three turns. The defender
was eliminated, the game returned all six map buttons and the original
next-player routine advanced from player zero to one. In a separate run,
retreat followed by Peasants, increment and Back returned to the map after
four redraws. Its DirectDraw primary displayed two of six action buttons.
The backing-surface check on the map-only bounds candidate `88f661ea`
found all six buttons after castle return. The input check on `7b2cd099` observed a successful DirectInput read
and a failed read that discarded four stale words on an isolated Wine display.
[Tactical package](../../reports/hd-complete-tactical-mouse-launcher-20261204.json),
[AI battle](../../reports/battle-completehd-mouse-ai-victory-20261204.json),
[castle return](../../reports/battle-completehd-mouse-castle-map-20261204.json) and
[mouse reads](../../reports/hd-complete-tactical-mouse-input-1080-20261204.json).

An earlier Complete HD 1920×1080 tactical build was `31e2078d`. In a
hidden native run, retreat and a visit to Peasants returned all six
buttons to the DirectDraw primary. Both sampled frames matched the four
border bands and footer. The 51 differing map pixels belonged to two
successive native flag frames. In another run the original AI eliminated
the defender in six turns. The game advanced to the next player and the
two sampled map frames were identical. Both runs used isolated saves.
[Castle return](../../reports/battle-completehd-castle-panel-map-20261204.json)
and [AI victory](../../reports/battle-completehd-castle-panel-ai-20261204.json).

On the Complete HD map-only repair, returning from Peasants restored all six
command buttons on the actual DirectDraw primary at 1280×720 and 3840×2160.
The native increment and Back callbacks ran before the controlled return to
the overview and map. After four redraws, the four border bands, footer and
minimap outline matched in both sizes, including the native cursor and its
saved background at the left edge. The earlier capture of each facility's
first presentation belongs to the corresponding predecessor. See the [720p
return](../../reports/hd-complete-castle-hud-720-native-20261204.json) and
[4K return](../../reports/hd-complete-castle-hud-4k-native-20261204.json).

## Hidden-soak integrity checkpoint - 2026-10-08

The historical short ladder's saved 5/5 flags are not current acceptance. A
read-only environment-dispatch regrade fails all five canonical reports because
their exact external patch-stage manifests are absent. Their candidate, proxy
and raw-frame references also lack retained backing. Keep the original receipts
and failed/interrupted two-hour attempts unchanged; do not substitute unrelated
older manifests or automatically repeat the visible menu run.
See the [compact revalidation conclusion](../../reports/hidden-soak-revalidation-20261008.json).

Source checks now require complete periodic sampling and forced-pan coverage,
valid hidden-frame metrics and per-row process telemetry, ordered and matching
terminal markers, strict disk and physical-root preflight, fresh short-ladder
grading, and exact retained hidden-long source/patch byte bindings. The synthetic
integration, isolated harness preflight/storage and mocked-native cleanup suites
are registered in the aggregate. These are source and fixture results, not newly
executed endurance evidence. The shared elapsed
endpoint bound remains `duration - interval - 2`; individual sample/pan gaps
allow at most two seconds of scheduling jitter.

At the October 8 checkpoint, C: was about 94.6% used. The disk reserve
deferred large fixtures, builds, captures and the two aggregate refreshes
at that time. Measure current capacity before starting a new batch.

The follow-up source batch retains every periodic and terminal raw frame with an
exclusive create, flush and SHA reread. Admission includes the complete raw
schedule and RGB edge-PNG costs; unreadable inventories, reparse points, invalid
sizes and artifact overflow fail closed. Retained live-bound pan plans and actual
marker line positions are independently checked through assembly and grading.
Hidden artifact layout requires matching immediate run directories under the
exact hidden roots and candidate-local proxy files; this is lexical containment,
not physical file authentication.

Assembly and the public hidden grader now independently reopen every retained
raw frame, candidate, patch manifest, proxy, build/runtime/CDB log and probe
through a bounded read-only reader. Root-first link/reparse checks and held-file
and endpoint identity checks reject observed drift. The real protected-stage
patch reporter recomputes all selected candidate observations; frame SHA and
indexed8 metrics are recomputed from full retained bytes. CDB log replay compares
actual anchored rows, inventories, line positions and failure flags. Collection
hash/size receipts are required, and pre-launch input receipts are not resealed
after runtime. The proxy manifest also pins its DEF and build script.

The three retained-byte suites are registered in the aggregate. Positive source
fixtures use fixed RAM artifacts and only scoped private file-reader mocks;
hashing, patch selection and all graders remain real. Following production
builders and fresh CLI processes reject missing external backing after those
scopes exit. Malformed hidden arrays, counts, failure flags, overflowing UTC
timestamps, out-of-native-range process counters and nonfinite values fail
without being coerced into plausible observations. Failed inventories remain
in JSON and no longer abort diagnostic Markdown rendering. Visible/guest graders
retain their existing behavior. This is observed retained-byte consistency, not file
immutability, original-derived whole-candidate or native-producer authentication.
The generated probe now comes only from the canonical composer
`tools/hidden_soak_probe_composition.py`. The runner records its exact
`probe_composition` parameters, and the binary grader rebuilds the probe from
the retained templates and fails on any byte difference. Parity with the former
inline PowerShell composition is pinned in
[the parity receipt](../../reports/hidden-soak-probe-composition-parity-20261102.json)
for all seven hidden rung parameter sets and both range boundaries; the real
D0 composition also equals the retained probe of the 2026-11-02 diagnostic
run. Reports without the composition record now fail. This is construction
evidence, not proof that CDB executed the probe. The original samples JSON
still needs an independent byte binding.

The native host source now creates CDB suspended, assigns and verifies a
kill-on-close/no-breakaway job before resume, and uses retained handles for
termination, generation checks, drain and closes. Failed CreateProcess outputs
remain diagnostics rather than kill/close authority. The cleanup envelope keeps
operation receipts and errors. Source-derived layout and mocked orchestration
fixtures do not compile C# or execute this native adapter, and successful poll
waits are not a complete retained transcript. Native verification and independent
cleanup-receipt regrading remain required.

The sampler still discovers its candidate by PID/path and reopens it for live
ReadProcessMemory. Loaded-image/target and native-producer authentication, held
coherent frame reads, independently verified cleanup receipts, an independent
samples-JSON byte binding and running-time rather than wall-clock coverage
remain production gaps. Retained-file checks and physical-path preflight do not authenticate
immutable file or process identity. No fresh runtime evidence was produced by
the retained-byte source batch.
Manual DirectInput, final visible composition, release and promotion remain
unresolved; the protected stable stage and launcher defaults are unchanged.

The 2026-10-13 source follow-up again regraded all five canonical short reports
without writing them: fresh acceptance remains 0/5. At the cleanup observation
C: exceeded 95% used; remeasure capacity before admission. The hidden external
roots are absent. The original executable and all 3,382
preservation-baseline files still match their recorded hashes. Focused source
checks and fixture results do not satisfy either runtime prerequisite.
The bounded cleanup removed only 31 reproducible Python caches (742,531 logical
bytes) and an empty test scratch directory. Two unreproduced stale caches and all
evidence were retained. Measured C: free space changed from 48,440,086,528 to
48,440,958,976 bytes; the reserve still fails and large writes remain deferred.
The user requested a replacement-evidence plan on 2026-10-13. See the
[prepared strategy](HD_SOAK_TEST_ROADMAP.md#replacement-evidence-plan-requested-2026-10-13).
It grants no replacement execution or visible-session approval. The missing
visible menu prerequisite remains separate from the four proposed hidden map
replacements, and the complete old canonical namespace must be archived before
any canonical refresh or replacement write.
The source follow-up makes `source_report_binding` mandatory in the public
hidden dispatcher and folds its failures into `overall`. It reopens the
unchanged embedded external `report_json`; an explicitly selected canonical
copy must have exactly the same bytes. Strict typed JSON comparison rejects
duplicate/nonfinite data and boolean/numeric substitutions. Short status,
intro completion and hidden long admission compare saved binding records and
source SHA against a fresh grade, so even matching changes to both copies
invalidate a stale guard. The CLI, refresh and triage forward their actual
selected path. The registered bounded source/alias fixtures are not runtime,
native-producer or immutable-file proof and restore no missing evidence.

This source batch reaches the public history through a content-only integration
on the sanitized remote; it changes no evidence state. During that integration
on 2026-11-01, C: measured 89.68% and then 67.04% used within minutes while
unrelated workstation jobs ran. The earlier >95% observation no longer holds,
but transient readings are not admission: remeasure every relevant volume with
all pending allowances immediately before any runtime or large write.

User-approved hidden map-pan diagnostics on 2026-11-01/02 (stable candidate
`5E162FA8...`, 800x600) exposed and verified repairs for four defects. The
retained reader compared path and handle stats that Windows reports differently:
Python 3.12+ ctime meaning and extension-derived `.exe` execute bits. It rejected
every real file until it compared only API-stable identity. The forced pan wrote
scroll fields without the native full repaint, so frames after the first pan
mixed stale and redrawn cells. Each pan step is now taken by the native
arrow-key handler `00407D20` at its own main-loop call from CDB-written key
state (`pan_mechanism=cdb_forced_native_arrow_key`), so clamping, repaint and
render-device state follow native code. Edge PNGs use the retained DirectDraw
palette only when the dump is complete. Two fixture suites now build sealed
ladders inside the private reader scope. The final runs passed their report and
shared guard. They are not ladder rungs or replacement evidence, and earlier
hidden map-pan frame metrics cannot show coherent panning. See the
[diagnostic record](../../reports/hidden-soak-diagnostic-runs-20261101.json).

## Public repository state

- The repository contains independently authored patcher/launcher source,
  source-only tests, documentation, and minimal patch metadata.
- Original or patched executables, retail assets, saves, screenshots, runtime
  captures, debugger dumps, decompiler output, and disassembler exports are not
  public project artifacts.
- Public CI must not download or reconstruct the original game from another
  repository.
- Runtime validation is performed locally against a user-supplied lawful copy
  and its raw evidence remains outside source control.

## Stable public entry points

- [README](../../README.md)
- [Development and verification](DEVELOPMENT.md)
- [Launcher](LAUNCHER.md)
- [Resolution release matrix](RESOLUTION_RELEASE_MATRIX.md)
- [Release runbook](FINISH_LINE_RUNBOOK.md)
- [Contributor rules](../../AGENTS.md)

## Engineering state

### Selected multi-resolution launcher batch

The versioned `hd_multires_v1` launcher route now covers Classic, Framed,
Complete HD and Modal Widgets at every preset above native 800x600: 1024x768,
1280x720, 1280x960, 1366x768, 1920x1080, 2560x1440, 3440x1440 and 3840x2160.
The 800x600 cells keep their own recipes, and Classic 800x600 stays the
protected stable default.
Source and standalone Windows launchers share exact recipe/provenance checks.
Separate bounded map/input integration preserves Classic style and the three
framed profile identities. All thirty-two cells remain experimental; this does
not install expanded battle or accept native gameplay, input or endurance.
See [the multi-resolution launcher](MULTIRES_LAUNCHER.md) for usage, packaging,
current verification boundaries and the selected-cell qualification tool.
The standalone build's restart determinism for all thirty-two cells is
recorded in `reports/hd-multires-standalone-restart-20261103.json` (64 hidden
launcher processes); the earlier twelve-cell receipt
`reports/hd-multires-standalone-restart-20261102.json` is retained. Both are
construction evidence only.

The separately versioned Adjacent/Unit caller successor has source/scalar
coverage and a local original-backed CPU fixture through real Unit RET4 on a
valid-index/type-minus-one provider-free route. It does not establish normal
sprite-bearing Unit routes or a full installed battle. The compact retained
report is `reports/battle-adjacent-unit-bounded-return-cpu-20261025.json`.

The fresh continuation successor now checks 43 post-return windows and two
field-loss joins at the current allocation addresses, without installing hooks.
The retained `reports/battle-continuation-v2-source-cpu-20261025.json` separates
modeled callback/CPU checks from the provider-free real Count RET0 and Unit RET4
path. Sprite/resource ownership, RLE interruption and the complete atomic battle
installer remain unfinished. The installed-map CPU receipt for the portable
launcher metadata is `reports/hd-multires-installed-cpu-20261027-portable.json`.
Hidden Classic 1080p initial-image and Acquire diagnostics remain local; they
do not establish visible input, map endurance or release acceptance.
The successor hidden session now has map-idle and map-pan routes. Each replays
the canonical image, then reaches the map through the legacy hidden soak's
disclosed forced route. Every site of that route is byte-identical to the
original in all 36 candidates. All thirty-two successor cells passed a 120 s
map-idle run on a hidden desktop. Each had forced map entry, its exact
canvas-sized surface, 2,935 to 3,216 redraws over at least 7,680 system ticks
and three software-surface frames, with clean shutdown and live saves
unchanged; see `reports/hd-multires-hidden-map-20261103.json`. These remain
`hidden_cdb_host` observations with forced input. The proxy surface can omit
HUD layers, so visible composition, input, endurance and soak-lane verification
stay open. See [the launcher notes](MULTIRES_LAUNCHER.md).

`battle_profile_primitive_request_v2.py` recomposes one fresh shared guard for
the 43 normal-return windows and 13 query frames (eleven sprite requests and
two line requests). Saved Effect identity and native argument shadows are
checked before and after modeled Thread callbacks. The selected twelve-cell
source/CPU suite and original-authenticated RAM construction passed; the compact
receipt is `reports/battle-primitive-request-v2-source-cpu-20261027.json`.
Its minimum unallocated RX remainder is 2,990 bytes. The parent supplies
eleven sprite queries and two line queries. Installation remains open.

On 2026-12-04 the separate Line V2 producer constructed both whole-window
line adapters in RAM for all four profiles at 1920x1080, 2560x1440 and
3840x2160. The checker decoded every emitted instruction, checked all declared
relocation operands and both native Line calls, and matched the 43 proposed
hook windows against the original. The smallest measured RX remainder was
2,616 bytes. See the [canonical construction receipt](../../reports/battle-line-replay-v2-construction-20261204.json).

The [separate CPU receipt](../../reports/battle-line-replay-v2-cpu-20261204.json)
covers 288 cases across those twelve cells, two bases and two draw modes.
192 prepared requests executed the original x86 Line/fill path. The other
96 had an empty clip and bypassed drawing. The fixture compared the full
indexed surface, caller registers, arithmetic flags, caller arguments, stack
cleanup and both continuations. It uses synthetic allocations, surfaces and
caller frames with modeled Thread callbacks. Both checks run locally with
the explicit original path and the battle workflow's Capstone and Unicorn
versions:

```powershell
python -B tools/check_battle_line_replay_v2.py --original-backed C:/Clash/clash95.exe
python -B tools/check_battle_line_replay_v2_cpu.py --original-backed C:/Clash/clash95.exe
```

The [battle effect CPU receipt](../../reports/battle-tile-effect-cpu-20261204.json)
covers the finite 64x64 Tile sprite call at `0x430733`. Two original owner
branches load `EXPL1.S32` and `EXPL3.S32` from the exact local `minimum.res`.
The native loader allocates descriptors and publishes its table. The Tile
branch looks up each descriptor, renders its RLE stream and returns to
`0x430736`. The native release branch frees the descriptors and payload and
clears the owner pointer. File I/O, logging and allocation services are
modeled. The fixture supplies the Tile frame and a 1920x1080 memory surface.

All 84 source frames matched an independent full-buffer pixel oracle at both
the first and last cells of a 20x7 arena and at two image bases. Four
mismatched-cell cases skipped the draw. Every pixel write stayed inside its
Tile clip. EXPL1 made 160 reads before the selected frame's start, all inside
the same live member. A future provider must therefore retain the complete
encoded member while such frames draw. Production allocator lifetime,
interrupted decoding, the remaining ten sprite sites, battle installation and
return to the map remain open. The local checker uses Unicorn and the packages in
`tools/requirements-framed-offline.txt`.

```powershell
python -B tools/check_battle_effect_sprite_cpu.py --original-backed C:/Clash/clash95.exe --resource C:/Clash/DATA/minimum.res
```

The source tree remains the authority for implemented patch stages and
resolution behavior. `src/launcher/resolutions.json` is the user-facing
resolution registry. The patcher must verify the expected input executable
identity and old bytes before applying changes.

The full completion target remains all four profiles at all nine presets.
The separate versioned matrix-cell release context in
`tools/matrix_release_evidence.py` freshly authenticates each selected candidate
and binds the actual launcher/catalog, typed features and source closure.
It replays resolution metadata and, from retained `hd_multires_hidden_session`
runs, the three hidden-host soak lanes (`tools/matrix_soak_lanes.py`) and the
hidden save/load round trip, day of turns and campaign route
(`tools/matrix_continuity_lanes.py`). Geometry is replayed in three layers, all
eight checks only for Complete HD 1920x1080. The other eight matrix-context runtime lanes
(including the legacy-only panel adapter),
installed expanded battle and promotion remain unsupported. This does not
change the legacy 1920x1080 context, advertise any missing preset or promote a
recipe. See the
[matrix contract](RESOLUTION_RELEASE_MATRIX.md#versioned-matrix-cell-release-context).
A local index of all 36 launcher-selected candidates now authenticates every
candidate, and each cell's `resolution_coverage` lane passes in this context
(`reports/resolution-release-matrix-index-20261103.json`). The other fifteen
lanes have no evidence and fail explicitly. Framed 1920x1080 has since
passed `short_soak_ladder` on a hidden desktop, so its release evaluation now
passes two lanes and fails fourteen
(`reports/hd-multires-soak-ladder-framed-1920x1080-20261103.json`).
That run predates the session's continuity extension; the replay pins the
producer's bytes, so soak lanes must be collected again with the current
producer. Its forced-save round trip, forced day of turns and three-day
campaign on Framed 1920x1080 replay as passing `save_load_roundtrip`,
`turn_advancement` and `campaign_routes`; see
[the launcher notes](MULTIRES_LAUNCHER.md).
Lost pan steps came from CDB reporting some breakpoint hits twice and
others not at all; the `pan-press` extra takes each press over from the
soak. The first two-hour pan-press farm (2026-11-04) then failed all fifteen
completed pan runs on the step floor for two other reasons: the soak's
per-step drift, and audio-stack debugger strings without a newline that
shared the next log row's line. New pan rows carry the disclosed
`pan-steady` extra with `neutral_mouse`, which logs each step at its
ten-second slot and ends every debug string's line; its rows must also pass
the legacy periodic coverage. Earlier `pan-press` and `pan-retry` rows stay
valid. Run at most four hidden slots at once: seven overloaded the host into
start-up and proxy-build timeouts. Probe counters can repeat or skip; keep
every extra idempotent per state. See
[the launcher notes](MULTIRES_LAUNCHER.md#slotted-steps-and-ended-debug-string-lines-pan-steady).

The matrix geometry checker now replays the loaded-image contract and the
frame and footer measurements. It authenticated 32 standard HD candidates
and the current Modal Widgets 1920×1080 candidate (`ad84cf91`). All 24
applicable standard sessions and the current session matched the four frame
bands and footer. The current candidate also passed its five-session short
endurance ladder. [Geometry measurements](../../reports/hd-multires-matrix-geometry-20261204.json)
and [current endurance measurements](../../reports/hd-multires-current-modal-ladder-20261204.json).
The [December map-art replay](../../reports/hd-multires-map-art-20261204.json)
checks exact frame bands, footer and six buttons in all 24 four-sided profile
captures. The predicted minimap perimeter also matches the indexed pixels
at every recorded scroll. All eight Classic captures lack matching button
pixels at the two tested anchors. These observations cover one retained
map frame per cell. The remaining geometry work includes:
- `partial_tiles` and `minimap_viewport` need candidate-bound comparisons on
  retained full-canvas map frames. The arrow
  handler's clamps are resolution-patched; on Modal Widgets 3840x2160 they
  are width less 59 and height less 33.
- `army_panel`, `modal_canvas`, `centered_native_screens` and `map_return`:
  disclosed forced entry into the army panel and the castle and barracks
  screens through new route extras, frames of each, and the map after return.
- The legacy stage tools (`minimap_viewport_audit.py`,
  `framed_modal_canvas_probe.py`, `castle_ui_center_geometry.py`,
  `partial_tile_trace_probe.py`) each encode one stage's fixed geometry. They
  need per-cell generalization from the candidate recipe, plus a replay
  module with negative fixtures. Expect several days of work.

`tools/matrix_hidden_receipt.py` rebuilds the 32-cell hidden-lane receipt
offline from the farms' retained lists. The matrix evaluator remains the
only judge. Two findings come from the 2026-11-30 rebuild:
- `campaign_routes` had failed `state_consistent` in all 12 cells at
  2560x1440, 3440x1440 and 3840x2160, and nowhere else. The only differences
  were per-cell animation timers that the native map redraw (`0x406FA0`)
  writes and the loader (`0x444490`) zeroes. The state digest now zeroes
  them as well, inside the loaded map (`route_extras.MAP_CELL_TIMER_FIELDS`).
  This is not an HD defect; see
  [the launcher notes](MULTIRES_LAUNCHER.md#hidden-forced-day-of-turns).
- Telemetry-gap failures in two-hour lanes coincide with the host
  idle-sleeping during farms. Long re-runs need the host kept awake, and
  every session must be checked against the sleep and resume events.

The four all-preset source constructors are
[`classic_all_presets_candidate.py`](../../src/patcher/classic_all_presets_candidate.py),
[`framed_all_presets_candidate.py`](../../src/patcher/framed_all_presets_candidate.py),
[`complete_hd_all_presets_candidate.py`](../../src/patcher/complete_hd_all_presets_candidate.py)
and [`modal_widgets_all_presets_candidate.py`](../../src/patcher/modal_widgets_all_presets_candidate.py).
Classic retains the actual scalar predecessor at 800x600 and 1024x768, and the
menu-widget predecessor at the seven wider presets. Framed retains its inset
four-border map/minimap and native modal fallback; it borrows no owned-modal
bytes from the other profiles.
The Modal Widgets successor carries the full owned slots, primary surface,
text and widget chain across the nine canonical presets. All use separate
validation identities and retain the frozen recipes. They do not install the
expanded-battle successor or change launcher defaults or stable status.

`tools/resolution_recipe_authentication.py` privately reconstructs the legacy
and all-preset Complete HD recipes from a pinned 27-source graph. The matrix
captures its canonical source loader before public helper or builder aliases
can replace it, and checks source identity before and after reconstruction.
The legacy recipe retains its five supported presets; its successor supports
all nine. Byte, metadata and probe authentication supplies no runtime proof.

[`battle_profile_context.py`](../../src/patcher/battle_profile_context.py)
independently reconstructs those parents and derives profile-specific code/state
allocation plans. Classic and Framed need fresh RX and RW sections; Complete HD
and Modal Widgets can reserve a disjoint region in the authenticated existing
state page. The plan checks header bounds, zero state, declared fields and the
active relocation inventory. It installs no battle code. Dynamic state lifetime,
loader behavior, animation/dialog/exit routing and runtime acceptance remain
separate unfinished requirements.

[`battle_profile_context_v2.py`](../../src/patcher/battle_profile_context_v2.py)
is the versioned allocation successor for future complete re-emission. It
privately reconstructs the frozen parents and reserves 256 KiB of fresh RX and
64 KiB of fresh RW space for every profile and preset. The first RW page
protects a future 128-byte battle record; the remaining 60 KiB is an unpopulated
provider reservation with no proven record schema, capacity or lifetime.
Modal Widgets grows `SizeOfHeaders` from `0x400` to `0x800` in memory. An exact
old/new file-offset inventory covers section storage and supported COFF, line,
security and debug fields; unknown resources fail closed. Loaded RVAs and
HIGHLOW operands remain fixed. No new section, code, state, provider, candidate
file or hook is installed. Historical emitters must be re-emitted and fully
relocated for these new addresses before a complete installer can use them.
The original context and protected default remain unchanged.

[`battle_profile_lifecycle.py`](../../src/patcher/battle_profile_lifecycle.py)
emits an uninstalled lifecycle component from independently authenticated
profile parents. It stages a private native-size backing, checks the complete
inactive modal owner, and prepares separate cleanup paths for native allocation
failure and normal battle return. The allocation-failure path preserves native
termination. Normal cleanup retains a receipt until the native epilogue restores
the saved owner and globals. Synthetic x86 fixtures use explicit callback models;
they establish no native lifetime or healthy map-return proof. Drawing, input,
camera, animation, dialogs/results and all quit paths still need atomic
integration before an expanded-battle candidate can be installed.

[`battle_profile_lifecycle_v2.py`](../../src/patcher/battle_profile_lifecycle_v2.py)
privately reconstructs the versioned allocation context and re-emits the frozen
lifecycle at fresh RX/RW addresses. The bounded source transformation and
complete operand inventory retain original native callback targets and planned
whole-byte hook checks. The first 128-byte owned and inherited records are
compared completely; all remaining new RW bytes must stay zero because no
provider records exist. Nonzero inherited modal tail is explicitly unsupported
by this restrictive admission, and does not prove native dynamic-field lifetime.
Checks run after each modeled callback before following cached headers. The
component's maximum added helper stack is 456 bytes; its 4K code occupies 27,252
bytes for Classic/Framed or 45,962 for Complete HD/Modal Widgets. Those are
component bounds, not complete-chain capacity. Synthetic fixtures cover all 36
geometries at two image bases, including actual outer-adapter stack and null
failure routes with modeled callbacks. The optional original-backed lane
reconstructs only in RAM. No hook, section, provider or candidate is installed;
native lifetime, full battle integration and all runtime acceptance remain open.

[`battle_profile_routing_v2.py`](../../src/patcher/battle_profile_routing_v2.py)
re-emits the frozen routing after the privately authenticated fresh lifecycle.
It protects the complete new RX/RW spans and the separate inherited modal page,
checks full 128-byte records and exact-zero tails before cached accesses, and
rechecks after modeled thread callbacks. Query status zero requires exact virgin
records without a callback; owned/history/callback loss returns status two.
Neither status authorizes a native target write: both initial adapters restore
the incoming ABI and reach an explicit unsafe endpoint. That endpoint establishes
no production cancellation, healthy fallback or map restoration. Six routing
entries retain 1280-byte local frames with a complete typed operand inventory;
nested source allowances are not a full-chain or native capacity proof. Public
fixtures use modeled callbacks and synthetic pixel buffers, with the original
RAM lane separately opt-in. No hook, provider or candidate is installed. Frozen
predecessors, all runtime gates and the protected default remain unchanged.

[`battle_profile_field_v3.py`](../../src/patcher/battle_profile_field_v3.py)
re-emits the pinned terrain function after fresh routing. It preserves six
queries/draw entries, the explicit 1280-byte frame and independently derived
post-Tile return receipts. Fixed records, globals, cached-pointer bindings,
caller-frame controls and zero tails are checked before the ownership callback
and again before cached objects are read. Modeled receipt loss stops subsequent
Tiles and unauthorized restoration. Query rejection remains `FFFFFFFF`; exact
virgin draw denial remains zero; ownership/history/receipt loss remains two.
These outcomes establish no interruption inside native Tile or healthy return.

The independent operand inventory covers absolute values, scalars and all
CALL/Jcc/JMP transfers. The complete RX/RW and inherited modal spans stay
protected, with no provider records or padding borrowing. Frozen lease/content/
continuation/primitive/line families still need successors for this fresh plan,
its complete branch inventory and actual post-Tile descriptors. Modeled Tile
pixels, callback/stack observations and optional original RAM reconstruction
establish no native field, arena clipping, provider/RLE lifetime, full-chain
capacity, installed hook/candidate or runtime acceptance.

[`battle_profile_stack_lease_v2.py`](../../src/patcher/battle_profile_stack_lease_v2.py)
re-emits the frozen stack-only lease after canonical field V3. Its complete
typed operand inventory and actual field/lease post-CALL descriptors replace
historical frame-offset assumptions. Full fixed/tail/pointer/control checks
surround modeled callbacks; independent shadows reject paired descriptor and
helper-copy changes before cached reads. Unknown private return/control
corruption reaches an explicit unsafe terminal, which supplies no healthy
unwind or native cancellation proof. Exact virgin denial remains distinct
from owned/history loss and owned off-field denial.

The lease, helper and field retain explicit 192-, 512- and 1280-byte frames.
The helper's authored numeric interval is `[EBP-44, EBP+552)`; it establishes
no mapped/native or complete-chain stack capacity. Seven native families use
modeled callbacks, and genuine receiver/argument validity remains unproved.
Frozen Field V3 does not consume latched lease loss. The separate field-loss
join below supplies an uninstalled post-normal-Tile successor; native next-Tile
and intra-Tile cancellation remain unfinished. Content/continuation/primitive/line joins,
provider/RLE ownership, clipping, atomic installation, quit and healthy map
return are still required. No hook, provider or candidate is installed, and
source or CPU results supply no runtime, release or stable-promotion acceptance.

The first full lease V2 source/CPU batch retained 16 passes and one fixture
error at the intentional terminal UD2. Its bounded instruction-size harness
used an invalid size sentinel; the diagnostic remains in
[`battle-stack-lease-v2-local-fixture-failure-20261006.json`](../../reports/battle-stack-lease-v2-local-fixture-failure-20261006.json).
The successor fixture checks ordinary sizes separately from the exact final
invalid-instruction receipt. This historical failed batch is not a complete
suite pass or runtime proof.

[`battle_profile_content_v2.py`](../../src/patcher/battle_profile_content_v2.py)
reconstructs the canonical fresh field and lease before emitting 28 body-site
content reads. Its complete typed operand inventory and actual body/finish
receipts record native 8-, 16- and 32-bit destinations; value preparation does
not prove native instruction replacement. Full fixed records,
zero tails, pointer/control bindings and independent descriptor shadows are
checked around the modeled thread callback and before cached or payload reads.
Every captured ancestry span rejects overlap with the complete RX, RW and
separate modal allocations before its first read.

The 784-byte helper owns 67 control shadows and six mutable-descriptor shadows.
Its checked interval is `[EBP-44, EBP+824)`; this is a numeric source/model
bound, not mapped/native or whole-chain capacity proof. Count remains admitted
only through the source-owned ordinary draw ancestry. Outside neighbors return
their native empty value without reading outside the bounded payload. Unknown
private control corruption reaches an unsafe terminal, which establishes no
healthy native unwind. Continuation/primitive/line successors, native ABI and
receiver/argument validity, provider/RLE lifetime, clipping, atomic installation,
quit and healthy map return remain unfinished. No hook, provider or candidate
is installed; source and CPU results supply no runtime or promotion acceptance.

The first full Content V2 batch retained 16 passes and one fixture failure:
the invalid-index assertion compared signed Python EAX with its actual DWORD
representation. Status two was preserved. The diagnostic remains in
[`battle-content-v2-local-fixture-failure-20261006.json`](../../reports/battle-content-v2-local-fixture-failure-20261006.json).
This historical failed batch establishes no complete suite pass. The frozen
successor (`681fbf96...` producer, `cfd0ecf6...` fixture) passed all 17 source and
synthetic CPU methods on 2026-10-06, without skips, in 1815.105 seconds. Its
26-source closure stayed unchanged; 5653 modeled observations reached at most
the checked 868-byte interval. These remain uninstalled source/model results,
with no native capacity, runtime or promotion acceptance.

The separate original-backed RAM method then failed its direct emission-object
comparison. Private reconstruction creates distinct relocation dataclass types;
the final fixture (`4ba3ae48...`) compares complete field/byte records instead.
The corrected RAM method passed in 165.854 seconds, with its source closure and
original bytes unchanged. Only this optional method changed; all seventeen
default method ASTs remain identical to the passing source/model batch. The
historical failure remains in the diagnostic. No candidate file or native
runtime was produced by either RAM check.

[`battle_profile_field_loss.py`](../../src/patcher/battle_profile_field_loss.py)
adds a separate source-authenticated join after fresh Content V2. It verifies
and replaces only the two actual post-Tile receipt CALLs in an in-memory
Field V3 emission. Native Tile CALLs, their return PCs, all frozen emitters and
the original executable remain unchanged. A bounded stack-only gate consumes
latched lease loss/status two before another Tile or renderer restoration.

The earlier pre-Tile admission supplies the invocation receipt. Complete fixed
records, globals, pointer/control bindings, exact-zero tails, descriptor and
ancestor-control shadows surround one fixed owning-thread query. Only afterward
does the callback-free full field receipt read cached objects. The frozen
combined routing/same-invocation guards cannot be reused at this boundary:
they can reread cached headers before a new lease-only loss is checked.
Detected helper/ancestor-control mismatches reach a declared UD2 endpoint,
not an unchecked healthy unwind. The live Thread CALL return word and ESP
cannot be validated by this caller before a corrupted callback RET executes;
native callback ABI/control remains explicitly unproved. Callback-time paired descriptor/outer-control changes have
independent shadows; pairs already present at post-Tile admission still lack
an independent pre-Tile receipt and remain unproved.

The first new healthy fixture incorrectly expected the private renderer rather
than the actual pre-invocation renderer. Its honest failure is retained in
[`battle-field-loss-local-fixture-failure-20261013.json`](../../reports/battle-field-loss-local-fixture-failure-20261013.json).
The corrected oracle measures the renderer before the invocation. Tests and
aggregate registration supply source/CPU observations only, not a full native
or release pass. The 512-byte helper has a numeric `[EBP-44, EBP+552)` checked
interval, not mapped/native or whole-chain capacity proof. No PE candidate or
native hook is installed; intra-Tile/provider/RLE cancellation, native ABI,
clipping, remaining content/continuation/primitive/line adapters, camera/input,
presentation, dialog/results, quit and healthy map return remain open.

The [2026-10-13 source checkpoint](../../reports/battle-field-loss-source-20261013.json)
records the exact producer/fixture hashes and passing 13-method source/CPU
suite, exercised through the 20-method sanitized collection suite. A separate
genuine-original Modal Widgets/1920x1080 reconstruction passed in RAM only;
it wrote no candidate and executed no native code. These observations do not
complete any release cell or full aggregate evidence refresh.

The first hosted Framed Windows registration failed because that workflow had
not installed the required pinned CPU interpreter. The
[CI diagnostic](../../reports/battle-field-loss-ci-failure-20261013.json)
retains the exact failed head/job. The workflow correction installs the same
`unicorn==2.1.4` as the dedicated CPU jobs and gives the enlarged source batch
a bounded 45-minute allowance. The actual no-skip suite and every acceptance
threshold remain unchanged; fresh exact-head CI is required for this correction.

[`battle_profile_tile_replay.py`](../../src/patcher/battle_profile_tile_replay.py)
adds eleven uninstalled native-destination/scalar-tail adapters after the fresh
field-loss join: nine Tile occupancy reads and two Tile type reads. It clones
complete source-authenticated Content V2 blocks using actual body receipts,
not frozen 640-byte helper or payload-prefix assumptions. The new intrinsic
admission CALL return is checked before entering the canonical parent guard.
Valid values restore the native EAX/EDI destination, all other registers and
incoming flags before the exact displaced scalar instructions execute. The
single selected HIGHLOW at `0x430462` moves into the A1 scalar replay.

The independent byte/operand contract covers all cloned blocks, finish/guard
instructions, native resume targets and planned windows. A scalar cannot be
reclassified as an absolute relocation. Both the exact original and the
authenticated relayout parent must retain the complete old windows and selected
HIGHLOW inventory. Planned patches are receipts only; no hook or candidate is
installed, and frozen predecessors remain unchanged.

Denied admission, malformed payload and unknown control/status reach UD2.
No native early epilogue is borrowed: the four Tile epilogue pop words lack a
complete cleanup receipt. The 784-byte frame and `[EBP-44, EBP+824)` interval
remain numeric model bounds, not native mappings or whole-chain capacity.
The seventeen remaining content sites have a separate uninstalled successor
below. Post-normal-return/Count admission, primitive and line successors,
provider/RLE ownership, clipping, native ABI,
input/camera/presentation/results/quit and healthy return remain required.
Source and scalar CPU fixtures establish no native installation, runtime,
manual-input, endurance, release-cell acceptance or promotion.
The [2026-10-14 source checkpoint](../../reports/battle-tile-replay-source-20261014.json)
records all ten strict methods passing through the actual aggregate registration:
all 36 source cells and eleven scalar replays across four profiles, two bases
and both draw modes at 800x600 only. The genuine-original Modal Widgets/1080p
public reconstruction is a separate RAM-only result. Neither observation is
a full aggregate evidence refresh or full 36-cell CPU/runtime matrix.
The first full collection exposed two stale total-dispatch assertions in older
failure-retention fixtures after adding the new runner. The
[count diagnostic](../../reports/battle-tile-replay-collection-count-failure-20261014.json)
retains the failed checkpoint and exact `172 != 171` assertions. Updating those
two counts preserves the original golden order and all failure-retention
checks; it does not convert that batch into a pass.
That full batch completed with 21 methods and three count failures; its actual
13-method field-loss, 10-method Tile and 26-method matrix runners all passed.
The corrected complete collection then passed all 21 methods, including those
same actual component runners, without changing their producer or fixture
bytes. This repairs source-suite registration, not aggregate/runtime acceptance.

[`battle_profile_content_replay.py`](../../src/patcher/battle_profile_content_replay.py)
appends the remaining seventeen Vertical/Unit/Adjacent/Count native-destination
adapters after the complete pinned Tile replay chain. Full EAX/ECX and partial
AX/BL/DL destinations preserve all unaffected native register bits; incoming
flags are restored before the exact scalar tails. Independent whole-byte and
typed-operand reconstruction binds source blocks, receipts, hooks and the sole
selected HIGHLOW at `0x42F9CC`. The indexed neighbor-table tail checks captured
native EDI is eight-aligned and unsigned below 64 before the rebased table read.
The Unit owner tail checks captured native EDX against WORLD plus the captured
self offset from `UnitS[-28]`, separately from the neighboring payload index.
The Count owner tail relies on the parent draw-only numeric EDI receipt.

These late body adapters do not protect Count's earlier record reads at
`+4/+6/+2`. A separate entry guard at CALL `0x42F956` / return `0x42F95B`,
unsupported non-draw callers `0x426F95` / `0x431D7A`, and the WORLD+821 sentinel
still require explicit authority. All detected denial, malformed payload and
control/status loss terminate at real UD2 without native cleanup or loss writes.
The helper bounds are numeric CPU-model bounds, not native stack/mapping or
whole-chain capacity. No hook, candidate, provider or release lane is installed.
Post-return gates, primitive/line successors, provider/RLE lifetime/cancellation,
clipping, native ABI, input/camera/presentation/results/quit and healthy return
remain required. Live Thread RET/ESP, pre-existing paired controls, transient
writes and cross-thread mutation retain their explicit unproved limits.

The separate strict `tools/test_battle_profile_content_replay.py` runner is
registered in the aggregate and pinned-Unicorn Ubuntu/Windows workflow. Its
source geometries cover all 36 cells; its authored scalar CPU cross-product is
seventeen sites by four profiles, two bases and both modes at 800x600 only.
Additional tests separate self unit 21 from neighbor 7 and reject unsafe table,
owner and Count tails. These are synthetic instruction/receipt checks, never
native runtime, manual input, endurance, release acceptance or promotion.
The [2026-10-14 content checkpoint](../../reports/battle-content-replay-source-20261014.json)
records all twelve strengthened methods passing through the actual registration,
and all 22 collection methods passing, including the inherited 13-method
field-loss, ten-method Tile and 26-method matrix runners. The original 169-call /
167-key dispatch order stays unchanged within the extended 173-call / 171-key
collection. A separately retained mistyped test-selector failure is not relabeled
a pass. Genuine-original Modal Widgets/1080p construction passed in RAM with
mutable aliases disabled and no candidate written; none of these results is a
full aggregate evidence refresh, full 36-cell CPU/runtime matrix or release pass.

The subsequent [exact-original Count audit](../../reports/battle-count-native-ebp-blocker-20261014.json)
found an inherited admission incompatibility: at both Count body sites, genuine
live EBP contains neighbor-Y from `0x514504+EAX`, not the Unit frame pointer.
Frozen Content V2 checks the inherited Unit EBP twice. The saved Count EBP at
Count SP-24 remains a valid separate ancestor receipt. The 32 Count model cases
above used the inherited live value and are not native composability proof.
Do not install the current two Count-body hooks. A separate fresh successor
must bind the aligned, bounded live EAX table offset to the authenticated
neighbor-Y value while retaining all saved-EBP and control receipts. This
seventeen-body-site checkpoint supplies no fresh Count-entry guard; protection
of the early `+4/+6/+2` reads remains pending in this fresh chain. Tile-only
replay is unaffected. An all-outside neighbor case can bypass both body
sites; require occupied central and edge cases in later original-backed proof.

The separate [Adjacent-to-Unit audit](../../reports/battle-adjacent-unit-ebp-blocker-20261014.json)
also excludes the five current Unit body hooks from installation. The final
native caller at `0x42FF9F` / return `0x42FFA4` loads EBP from `0x523F70`
and calls Unit only when that value is signed negative. Unit saves it at
`UnitS[-12]`; frozen admission instead requires the nonnegative TileY.
The modeled TileY ancestry does not establish this final caller's compatibility.
A Count-only live-DY correction does not fix this separate saved-EBP contract.
Any future Count-entry clone reusing the frozen Unit admission would also
inherit that final caller's saved-EBP rejection. No fresh Count-entry adapter
or entry-only pass is provided by this checkpoint.
Require a source-authenticated, caller-specific successor and genuine final-call
proof; do not weaken the guard to accept arbitrary negative values. Tile-only
replay remains unaffected. No native execution or new runtime pass was produced
by either static audit.

The separate uninstalled [`battle_profile_count_entry.py`](../../src/patcher/battle_profile_count_entry.py)
prepares the draw-only CALL `0x42F956` before Count's early `+4/+6/+2` reads.
It clones the complete actual Unit prefix and private admission closure, then
requires a current numeric unit-record pointer and in-range unsigned16 record
coordinates. Native registers/flags and the real `0x42F95B` CALL word survive;
the adapter jumps to Count without discarding the word or fabricating a result.
Its [strict eleven-method checkpoint](../../reports/battle-count-entry-source-20261014.json)
passed all 36 source geometries and 96 authored-stub calls across four profiles,
two bases, both modes, initial Tile/Adjacent ancestry and records 0/7/21 at
800x600 only. All 23 registration-collection methods also passed, including
the actual strict Count-entry, content, field-loss, Tile and matrix runners.
The collection extends to 174 calls / 172 keys while preserving the original
169-call / 167-key golden order. This is not a full evidence refresh or release pass.
The initial no-op negative-hook fixture failure is retained separately.

No original Count body executes in those fixtures. Exact-original public
Modal Widgets/1080p construction passed in RAM without a candidate, but supplies
no native ABI/runtime proof. The downstream Count live-DY blocker and final
Adjacent saved-EBP blocker remain; the Count-entry clone inherits the latter.
Non-draw/sentinel input, installation, healthy return and all release gates
remain unfinished. Frozen content and Tile producers are unchanged.

The separate uninstalled [`battle_profile_count_body_v2.py`](../../src/patcher/battle_profile_count_body_v2.py)
corrects both inherited Count live-EBP checks using captured, bounded table
offset EAX and authenticated neighbor-DY. Saved Count EBP at `CountS-24`
remains a separate Unit ancestry receipt. A native-local audit also added
explicit before/after bounds and a shadowed scalar receipt for Count's input-X
local at `CountS-28`; callback mutation rejects before cached-object reads.
The two exact ECX/DL scalar adapters, six retained source ranges and ten
transform receipts have independent full byte/operand contracts. Frame784 and
the sixteen-row capacity are unchanged; those are numeric model limits, not
mapped/native stack or whole-chain proof.

The [Count-body source checkpoint](../../reports/battle-count-body-v2-source-20261014.json)
records all eleven methods passing across selected batches, 36 source cells,
228 healthy authored adapter calls and 32 rejection cases. The strict default
eleven-method run on the initial hash also passed without skips; its 37-file
source closure matched before and after. A subsequent one-byte EOF repair and
dependent literal-pin update preserve the producer AST. Fresh revalidation on
the current hashes passed all eleven strict methods without skips in 322.876
seconds, with the same 37-file closure before and after. All 24 collection
methods passed in 1362.060 seconds, including the actual strict content, Count
entry, field-loss, Tile and matrix runners. The original 169-call / 167-key
order remains intact within the extended 175-call / 173-key collection. This
is not a full aggregate evidence refresh. The smallest source RX headroom
remains 66,304 bytes at 4K, not native stack capacity. Environment failures
and the formatting-gate failure remain retained, not relabeled as passes.
Exact-original Modal Widgets/1080p construction passed in RAM without a
candidate or original Count instruction execution. The final `0x42FFA4`
Adjacent-to-Unit ancestry blocker remains; this Count-only correction does
not fix or establish that caller's compatibility. Native composition,
installation, provider/RLE lifetime, healthy return and all release gates remain
unfinished. Never install the frozen incompatible predecessor Count hooks.

The separate [`test_battle_profile_native_count_original.py`](../../tools/test_battle_profile_native_count_original.py)
adds an explicit local-only original-instruction CPU fixture. It authenticates
the exact user-owned original, complete 133-byte Count body, 64-byte neighbor
table, draw CALL and three HIGHLOW operands in RAM. Baseline untouched Count
is compared with the same Count instructions around the uninstalled entry and
two corrected body CALL windows. The original prologue, eight-neighbor loop
and RET0 execute without an inherited Count stub, result callback or native-read
shortcut. Unit/Tile/Field ancestry and Thread remain authored models.

The [compact CPU checkpoint](../../reports/battle-count-native-original-cpu-checks-20261014.json)
records all eleven final methods passing in 161.503 seconds: four authoring
and seven opt-in original-backed methods, with the exact 38-file source closure
and original unchanged. Healthy baseline/joined comparisons check GPRs,
EFLAGS, EIP, natural CALL/RET/ESP, independent semantic reads, all eight offsets
and world/owner/lease/stack/code/table canaries. Owner cases cover 0/1/254/255,
not every byte value. CPU geometry is 800x600: Classic supplies two bases, both
modes and direct/initial Adjacent ancestry; Modal Widgets supplies separate
allocation cases. This is not all-profile or all-36-cell native acceptance.

The retained setup and local-write oracle failures remain failures. The final
oracle distinguishes entry-helper scratch from native Count-local ownership,
requires exactly the original X initialization after authenticated Count entry,
then prohibits post-fault local writes and requires X xor 1 to survive at real
UD2. Cache/shadow/reread and no-native-return assertions remain enforced.
The final `0x42FFA4` caller is excluded; genuine Unit argument authority,
native mappings/lifetime/full ABI, healthy full-battle return and installation
remain unproved. No game/debugger, candidate, capture or proprietary export is
created by this CPU lane.

Default CLI, public `run_tests()`, aggregate registration and public CI run only
four stdlib authoring checks without opening the original or importing a CPU
interpreter. Four focused registration checks passed, including that actual
authoring runner, CLI output overrides and the unchanged original 169-call /
167-key order within 176 calls / 174 keys. The complete new 25-method collection
has not been run locally; the prior 24-method collection result remains separate.
No production runtime verifier or release cell is accepted by this registration.
The original-backed command is an explicit, separate local opt-in:

```powershell
python -B tools/test_battle_profile_native_count_original.py --original-backed C:/Clash/clash95.exe
```

[`battle_profile_routing.py`](../../src/patcher/battle_profile_routing.py)
prepares admission checks, private HUD target routing and native-size chrome
copies for those authenticated parents. It snapshots owner records, headers,
globals and arena geometry around its thread query. It owns no additional state
fields and emits only two uninstalled initial-target hook descriptions. The
synthetic pixel oracle covers the four frame edges, top/right sidebar and
bottom/right command slice while preserving field and interior bytes. These
buffers are not runtime captures. Field drawing, per-step presentation, input,
camera, dialogs/results and quit handling remain installation requirements.
Both lifecycle and routing exclude the complete 4096-byte state allocation
from dynamic surface, backing and battle ownership; unused page bytes cannot
become substitute heap receipts. Changed fixed owner/global receipts reject
before routing rereads cached heap headers after its thread query.

[`battle_profile_field.py`](../../src/patcher/battle_profile_field.py)
prepares separate terrain loops and coordinate queries for the authenticated
profile/routing chain. It checks the current world cell before calling the
original native tile routine, keeps 64-pixel tiles at `(32,16)`, and limits the
field to seven rows and the actual arena width. Drawing snapshots the complete
owner records, surface headers, globals and arena geometry around each tile
and ownership query. Receipt loss returns a distinct failure without another
tile call, presentation, native fallback or unauthorized target restoration.
These helpers install no hooks, clear no pixels and make no runtime claim.
The original tile's neighbor, unit/type and resource-provider accesses require
separate preconditions before atomic integration; a synthetic tile pattern
does not prove native artwork or array safety. Camera repair, clearing, HUD,
animation, input, presentation, dialogs/results and termination remain required.
The frozen v1 metadata overstates disabled native clipping. The original-backed
audit found seven Tile sprite sites with disabled clips, one Tile site with a
finite cell clip, and a finite 64-pixel cell clip on the ordinary Unit path.
Current v2 metadata records these separate cases. An arena adapter must
intersect existing clips with arena bounds; that integration remains unverified
and required before these loops can qualify a candidate. The v1 source remains
unchanged for reproducibility.
At 4K the frozen v1 Complete HD/Modal Widgets components occupy 112,481 bytes of
the authenticated 128 KiB RX reservation, leaving 18,591 bytes. Remaining
families need shared bounded helpers or a separately reviewed allocation
contract; an installer must reject overflow or missing families.

[`battle_profile_field_v2.py`](../../src/patcher/battle_profile_field_v2.py)
is a separate successor that preserves the frozen v1 emission and native
dependencies. It shares invocation capture/check helpers using the outer
stack frame. Each private helper consumes its own return address before the
outer loop handles failure; its private entrypoints require that frame and
cannot supply independent admission. Paired synthetic fixtures compare pixels,
coordinates, callback order, relocations and register/stack behavior across
all 36 geometries at two image bases, including ownership loss inside nested
calls. At 4K the complete chain uses 53,713 RX bytes for Classic/Framed and
72,993 for Complete HD/Modal Widgets, leaving 77,359 and 58,079 bytes
respectively in the same 128 KiB reservation. It installs no hooks and leaves
the same clipping, content, presentation and runtime requirements unfinished.

The matrix can authenticate these fixed source recipes separately from the
launcher-resolved recipes. Unadvertised presets, missing production verifiers
and missing expanded-battle evidence remain failures. The complete target is
all four profiles at all nine presets, with actual functional, composition,
human-input, continuity and endurance evidence on each final candidate. See
[the matrix contract](RESOLUTION_RELEASE_MATRIX.md) for the acceptance scope.

[`ordinary_map_read_replay.py`](../../tools/ordinary_map_read_replay.py) can
retain and replay every bounded ordinary-map read, including rereads and lease
checkpoints. Its context must come from the owning authenticated runtime host;
an artifact's own hashes and passing report flags cannot substitute. Successful
offline replay establishes recorded-byte consistency only. It keeps live lease,
native/manual input, full geometry, release and promotion claims false. Raw
records and failed-read diagnostics belong outside source control.
The hidden diagnostic can opt in with `--retain-raw-observations` only on an
independently reconstructed `--prepared-matrix-candidate` or
`--prepared-small-world-candidate` bundle. Legacy launcher hash receipts remain
outside this raw-retention path. See [Development](DEVELOPMENT.md) for its disk
allowance and evidence limits.

[`paused_surface_triple_replay.py`](../../tools/paused_surface_triple_replay.py)
prepares offline consistency checks for a new 39-read journal: three original
state/E0/full-header/pixel cohorts, each bracketed by retained native process,
status/count and QPC outputs. No current producer emits this protocol. Its only
representation is the controlled selected-stack-3/panel-stack-3 Army redraw
stop on Complete HD's physical E0. The legacy `prior` token means panel stack
at `0x514194`; previous stack at `0x511B5C` remains unobserved. General map
coherence, Framed and modal representations remain outside this scope.

The frozen helper (`60fbb1b8...`) and current fixture (`09a836ad...`) passed all
28 focused offline methods without skips on 2026-10-06 in 3.497 seconds and
received an independent source review. The earlier fixture (`d906e9f1...`)
passed locally and on Ubuntu, but its hosted Windows final reparse test failed:
the mock targeted the pre-resolution path rather than the canonical path
retained by the reader. The fixture correction proves both paths name the
same physical file and retains the rejection and original hash checks; the
helper is unchanged. Keep this historical CI diagnostic in
[`reports/paused-stack3-ci-fixture-failure-20261006.json`](../../reports/paused-stack3-ci-fixture-failure-20261006.json).
Supplied buffers exercise nonzero native BOOLs,
original-output retention, timing, complete headers/frames, bounded reads and
file identity/drift rejection. These synthetic results authenticate no native
execution. Only raw-artifact consistency can become true; all fourteen
authority flags, including `passed`, remain false. The helper is unregistered,
leaving all 14 missing production verifiers, candidate/probe reconstruction,
frame/footer/minimap/panel audits, runtime/input, endurance and promotion
requirements unfinished. Raw journals and failed reads belong outside Git.

[`complete_hd_paused_surface_recorder_v2.py`](../../tools/complete_hd_paused_surface_recorder_v2.py)
prepares a fixed dispatcher for this journal using an explicitly synthetic
adapter. The current recorder (`c73e6050...`) and fixture (`be44887d...`) passed
all 32 source/RAM methods without skips on 2026-10-06 in 1.511 seconds after
independent source review. The constructor binds the canonical directory to
the exclusively created directory's physical identity before storing its path;
publication and final checks retain their original identity and byte guards.
Two added methods cover ordinary and normalized paths, foreign-directory
rejection, and preservation after an admitted directory's identity changes.
The Windows normalization case is an explicitly synthetic spelling model,
not a measured Windows alias. The POSIX case requires its separate hosted run.
The older recorder (`c56bea73...`) and fixture (`1986a363...`) passed 30 methods
in 1.466 seconds; that receipt remains a historical result for different bytes.
All 39 read roles across three cohorts retain original-shaped buffers before
semantic checks, including failed or malformed outputs. The complete failed
packet and exact exception object remain available without invoking supplied
text methods. Full synthetic journals stay in RAM; bounded tiny-file fixtures
exercise publication identity separately. Capture allowance includes the
64-KiB manifest, retention sidecar and all 1,185 physical archive files.
The prior 27-method receipt is a historical diagnostic for different bytes.
Real owner and execution factories remain unavailable, the recorder is outside
the production registry, and every authority flag remains false. It supplies
no candidate/probe authentication, native process/stop provenance, actual
frames, cleanup, runtime, input, endurance, release or promotion evidence.

The ordinary-map pause client retains original acknowledgment read errors.
While waiting for readiness, pause or resume, missing files and replacement
permission errors may retry only within that request's original absolute
deadline, with retained-owner and host checks on every iteration. A late valid
acknowledgment cannot publish a receipt. An acknowledgment read failure during
an active paused interval immediately revokes its authority; it cannot retry or
resume from a cached acknowledgment. An atomic replacement of `request.txt`
denied with WinError 5 or 32 can retry for up to 250 ms inside the original
wait. Each retry retains the same request and checks the owner, host and
control session. Resume publication also requires the same paused
acknowledgment and an unexpired lease. The client invalidates read authority
before its first resume attempt. See the [mailbox checks](ORDINARY_MAP_OBSERVATION.md).
Synthetic CI failures remain historical diagnostics, separate from game input,
runtime, endurance and promotion evidence.

[`hidden_soak_process_lease.py`](../../tools/hidden_soak_process_lease.py)
prepares bounded retained-handle cleanup for a future hidden-soak producer.
The caller must independently authenticate its in-memory run authority;
artifact hashes and report flags cannot supply it. Process adoption checks the
PID, creation time, image identity and retained parent generation. Cleanup
attempts the debugger first and replays ordered source, adoption, termination,
wait, enumeration and close receipts. Unknown children of an exited parent,
PID reuse, incomplete receipts and native failures keep verification false.
The fixtures model Windows paths and API results; actual Windows behavior is
unverified. File-path hashing does not prove loaded candidate or probe bytes.
Complete host cleanup still requires the existing no-breakaway job host's
authenticated assignment, membership and drain receipts. This component
registers no production evidence lane and makes no runtime or release claim.

[`hidden_soak_frame_ledger.py`](../../tools/hidden_soak_frame_ledger.py)
prepares full-frame retention through caller-supplied read and storage adapters.
Its fixed map-idle schedule requires 241 periodic frames at 30-second intervals
from zero through two hours, followed by a separate terminal frame. Each
container retains original packed indexed8 bytes and typed read receipts;
failed reads and partial writes stay failures. Replay requires independently
retained run authority and collector bindings, checks every supplied byte, and
establishes archive consistency only. It supplies no native or filesystem
adapter. Coherent native capture, loaded candidate/probe identity, process
health, job cleanup and producer provenance remain required. Pending original
bytes after persistence failure remain in memory and are not durable evidence.
This host-monotonic schedule does not prove two hours of running time; a future
producer must measure running intervals and exclude capture pauses.
The budget includes all frames, an atomic temporary file, scratch, metadata
and external runtime assets, with the strict disk reserve checked before each
write. No endurance, runtime, manual-input or promotion claim is established.

[`hidden_soak_running_time.py`](../../tools/hidden_soak_running_time.py)
prepares a separate versioned transcript of supplied native QPC and debugger
pause/resume receipts. It credits only acknowledged GO intervals before a
break request, excludes command and held intervals, and debits each endpoint
by one counter tick. All 242 independently bound capture epochs and the full
two-hour running schedule are required; failed calls, missing transitions,
changed generations and shortened schedules fail. Original signed or unsigned
HRESULT values and QPC samples remain unchanged. This is receipt arithmetic,
not measured native endurance: producer provenance, host-awake coverage and
render/process health remain unverified. It adds 8 MiB for retained transcript
and atomic temporary bytes to the frozen frame-ledger budget; native-host and
other producer costs are additional. It installs no adapter or production
evidence lane and keeps runtime, manual-input and promotion claims false.

[`hidden_soak_loaded_image.py`](../../tools/hidden_soak_loaded_image.py)
prepares an initial-loader byte comparison for the four frozen all-preset
parent recipes, including Classic's distinct narrow and wide recipes. Public
admission reconstructs the exact candidate, typed metadata, canonical probe
and source closure privately; caller-selected spans or passing flags cannot
supply them. Replay requires every original PEB ImageBase, header and
executable-section read, complete HIGHLOW relocation fields and original
before/after query results in the held pre-probe epoch. Failed HRESULTs and
partial reads remain failures. Nonexecutable sections and alignment gaps are
explicitly excluded. Native read issuance, actual loader/header behavior,
runtime data and preferred/nonpreferred probe execution remain unverified.
This component supplies no reader, run or production evidence lane and keeps
loaded-candidate, whole-image, runtime, manual-input and promotion claims false.

[`battle_profile_stack_lease.py`](../../src/patcher/battle_profile_stack_lease.py)
prepares an uninstalled stack lease around the frozen V2 battle field. It binds
the owning thread, bounded native frame ancestry and exact CALL/RET operands,
copies primitive arguments and checks receipts after normal native return.
Fixed authorities and thread/control checks precede cached heap/world reads.
It preserves the original owner pages and RX reservation. A latched loss yields
outer status 2, but does not stop frozen V2's next Tile or unadapted native
continuations. Receiver/argument validity, physical-only clipping, standalone
callsite admission and RLE/provider cancellation remain unfinished. This is
source preparation without hooks, safe native replacement, runtime or promotion.

[`hidden_soak_loaded_read_session.py`](../../tools/hidden_soak_loaded_read_session.py)
prepares an adapter-only initial-loader read session. Canonical reconstruction
can precede launch through a privately issued, identity-bound read plan; copied
JSON or a caller-selected inventory cannot substitute. The original held-start
QPC tick remains fixed, including when preparation occurs after that tick.
The collector retains actual supplied owner sequences, all five ordered native
query results, breakpoint counts, architecture results and complete raw read
attempts before validation. A failed query with a stale zero, a partial read,
changed source or generation, or an expired 20-second hold stops collection.
Original failures and capacity debt remain retained; missing after-read phases
are never invented. Its raw/metadata allowance adds 33,619,971 bytes, including
an atomic metadata temporary, before native-host and other producer costs.
This supplies no native or storage adapter. Genuine initial-event, owner,
clock and coherent-read provenance remain unfinished. Source replay, pending
RAM and synthetic receipts cannot establish loaded-candidate, endurance,
runtime, manual-input, release or promotion acceptance.

[`hidden_soak_job_lease.py`](../../tools/hidden_soak_job_lease.py) prepares a
WIN64-only transcript of supplied native job receipts. It requires suspended
host creation, assignment and membership before resume; retained debugger and
candidate generations; complete original limit, PID and accounting buffers;
bounded termination/drain; and every owned handle close. Failed native calls,
unknown children, missing operations and cleanup debt remain failures, including
after a later successful retry. The complete original transcript is retained.
Its serialized transcript and atomic temporary add 8 MiB to other budgets.
The unchanged host does not emit this future protocol. Genuine native issuance,
per-frame/whole-run membership, durable storage and full no-breakaway cleanup
remain unfinished. The adapter must retain oversized originals before bounded
record construction. Replay establishes supplied-receipt consistency only and
keeps runtime, endurance, manual-input, release and promotion claims false.

[`hidden_soak_loader_native.py`](../../tools/hidden_soak_loader_native.py) prepares
a fixed x86 initial-loader read batch from privately reconstructed candidate
contracts. Its opaque request identities bind the exact source closure and read
inventory. The paired archive adapter retains original native callback, query,
QPC, generation and full-capacity read buffers, including failed and truncated
archives, before checking their supplied receipts. A separate Windows CI fixture
uses only a marked synthetic executable and requires actual initial-event reads
and independent target-handle adoption while that target still exists.

This preparatory batch executes no canonical probe, issues no GO, forces no game
callbacks and injects no input. Comparison takes place after termination, so it
cannot establish comparison during the native hold, whole-candidate loaded proof or healthy
runtime. Real instrumented ownership/job receipts, durable storage and integration
remain unfinished. The shared journal plus its complete known failure tail and
atomic metadata allowance adds 35,717,123 bytes. A second complete raw archive
copy needs its own additional allowance. Candidate/assets, compiler outputs,
independent receipts and unknown output debt are also excluded. Local source fixtures
launch no processes; native CI success cannot grant endurance, manual-input,
release or promotion acceptance.

[`hidden_soak_loader_expected.py`](../../tools/hidden_soak_loader_expected.py)
privately reconstructs the exact parent candidate, resolved recipe and canonical
probe before issuing opaque expected-image payloads. Narrow and wide Classic
keep distinct recipe identities. The bounded stream contains canonical metadata,
headers/RX chunks and whole selected HIGHLOW fields; no report boolean supplies
its byte authority. Fresh replay rejects resealed candidate/probe substitutions,
changed sources, capability clones and malformed or incomplete payloads. Source
loss after modeling publishes no chunks and retains the complete original.

Its exact maximum payload is 17,121,324 bytes. Payload plus atomic temporary,
existing native journal and a separate complete raw archive need 96,239,710 bytes
of known allowance. Assets, compiler, RAM, generation/job/clock receipts and
unknown original output remain additional costs. No filesystem/native adapter
or reserve bypass is installed. The preferred header ImageBase remains unchanged;
the PEB four-byte base read is independently mandatory. Nonexecutable data,
provider/RW/IAT regions and alignment gaps remain excluded.

The 2026-10-06 first audit reconstructed all 36 combinations at three modeled
addresses on its baseline source. After source-isolation and post-model rejection
repairs, five representative final-source admissions passed separately. These
RAM checks establish no genuine native generation, read coherence, comparison
during the hold, whole candidate/probe, cleanup, runtime, endurance, manual-input,
release or promotion acceptance. All broader claims remain false.

The synthetic debugger interpreter fixtures retain each pending case, exact
candidate and CRLF probe before launch under an explicit external CI artifact
directory. Original compiler outputs, stdout/stderr bytes and partial timeout
outputs remain separate from diagnostic text; unavailable output is distinct
from an observed empty buffer. The 35-second case deadline and native byte and
relocation comparisons remain unchanged. Fixed QPC/HRESULT boundaries locate
the last completed operation, and missing boundaries or failed clock/flush calls
fail the diagnostic. Logging failure cannot suppress the fallback termination
attempt. Eight pending small-world or seven pending Castle case names cannot
establish completion. All three inherited verifier workflows set their external
artifact directory in the execution step; it is not a job-level runner context.

PR #162 first exposed a Castle dependency failure before any native case ran,
then two workflows failed validation without creating jobs. Their diagnostics
remain retained outside the repository. The corrected source requires all five
Castle test methods and all seven distinct terminal case receipts; changing the
workflow does not turn either earlier failure into a pass.
The next head exposed LF-only diagnostic anchors on original Windows CRLF
output. The parser now accepts complete LF or CRLF lines while retaining their
original bytes and rejecting malformed or duplicate markers. Those failed run
reports remain failed; raw phase parsing after the fix is a separate check.
The Framed verifier emits one canonical identity header before its result. Both
are checked separately for identity, order and uniqueness; the header cannot be
mistaken for an extra result or omitted from its negative fixtures.

The retained PR #161 first-attempt timeout and its one unchanged successful rerun
are historical synthetic diagnostics, not proof of the timeout cause or game
health. These fixtures reserve 512 MiB for retained outputs plus 64 MiB for an
atomic write, above the strict free-space reserve; unknown oversized output
remains retention debt. Upload after hard runner loss is not guaranteed.
Production ownership, native cleanup and runtime acceptance remain separate.

[`battle_profile_content.py`](../../src/patcher/battle_profile_content.py)
prepares 28 fixed native body-site content reads around the authenticated stack
lease. It checks current terrain occupancy, unit indices/types, owner bytes and
unit coordinates after fixed owner, thread, stack and complete current field
receipts. Outside neighbors return the native empty sentinel without reading
occupancy or unit payload; malformed data returns a distinct failure. Coordinates
must fit the actual current arena, and owner bytes retain their full byte domain.
The value/status ABI preserves the other registers and flags but differs from
the original full or partial MOV destinations. Future adapters must handle failure
and restore those destinations before continuation; these helpers replay no
native instruction and install no hooks. Shared checks keep the same owner page
and RX reservation, leaving 50,001 bytes for Classic/Framed and 30,086 for
Complete HD/Modal Widgets at 4K. Count-entry reads, native continuation and
provider cancellation, clipping and atomic installation remain unfinished.
Synthetic body CALLs and in-memory reconstruction supply no runtime acceptance.

[`battle_profile_continuation.py`](../../src/patcher/battle_profile_continuation.py)
prepares the next uninstalled component: 28 original operand adapters, Count's
three early reads, 43 post-normal-return checks and two loss-aware field CALL
receipts. It restores the original full/subregister destinations and flags,
replays authenticated whole instructions and records all absolute relocations.
Complete pre-callback control snapshots prevent cached payload reads after
ownership loss; callback rejection preserves the captured incoming EAX. Unknown
control reaches an explicit UD2 endpoint and remains an installation gap.

At 4K it uses 20,260 continuation bytes for Classic/Framed and 20,319 for
Complete HD/Modal Widgets, leaving 29,740 and 9,761 bytes respectively in the
unchanged 128 KiB RX reservation. The final six-byte owner-CMP parser correction
changed no emitted bytes, relocation or immutable receipts across all 36 models.
Count's other callers and the native unit -1/type -1 predecessor paths are not
silently admitted: WORLD+821 overlaps header fields and is not a proven empty
unit record. Provider/RLE cancellation, receiver and argument validity, arena
clipping, full installation and healthy native return remain unfinished. No
hooks or expanded-battle candidates are installed by this preparation.

The separate `tools/hidden_soak_loader_compare_native.py` and
`tools/hidden_soak_loader_compare_native_adapter.py` v2 preparation compares the
immutable expected payload inside the original command-free loader hold. Its
shared private issuer registry rejects public inspectors, identical-binding
requests from other registries and reconstructed clones. Full requested native
read capacity and original HRESULT/count receipts precede each comparison.
Canonical headers, executable raw/zero extents and complete HIGHLOW fields are
checked at the separately read actual PEB base. Other image regions remain
excluded, and the preferred header ImageBase policy awaits native verification.

The earliest initial debugger callback supplies the sole 20-second epoch.
Comparison and the actual post-EndSession counter must fit that epoch; later
execution-status queries, waits, process times and closes do not acquire a new
deadline or complete lifecycle proof. Each journal frame retains original
WriteFile/FlushFileBuffers receipts. A footer cannot recursively attest its own
append/flush, and failed initial magic writes retain explicit output debt.

The known peak allowance is 112,870,182 bytes including request/payload atomic
temporaries, the failure-capable journal and a separate complete archive copy.
Compiler/source/object/binary outputs, candidate/assets, RAM, independent job
and generation receipts, and unknown native output debt require extra space.
The Windows CI fixture adds 256 MiB for its own compiler/report/source costs and
runs only a marked synthetic executable. Portable replay and that scoped fixture
establish no production producer provenance, full job/host cleanup, durable
storage, loaded-candidate/probe, map-ready, runtime/endurance, human-input,
release or promotion acceptance. No missing production verifier is registered.

`tools/hidden_soak_loader_v3.py` and its separate private adapter prepare a
versioned, terminate-only composition of the caller, suspended outer process
and x86 observer. The caller assigns the retained outer to a kill-on-close job
and reads back its membership before resuming it. At the initial debug event,
the observer requests adoption of the actual held target; the outer checks its
generation, ancestry and job membership before returning the bound adoption.
Full original PEB/header/executable reads follow that exchange. The earliest
callback's 20-second hold and the outer's 35-second launch deadline remain
unchanged; comparison and the actual post-EndSession counter must fit the hold.
The seven inherited observer handles have explicit restricted rights and
independent challenge/adoption read cursors. Failed native buffers and original
I/O errors remain diagnostics rather than successful cleanup or storage proof.

The separate hosted Windows fixture compiles public synthetic programs and
requires both explicit V3 engine opt-ins. It joins original caller, outer and
observer artifacts for eleven ordered success/rejection cases. Portable
fixtures run without compiling or launching a native process. The fixed known
preparation/retention allowance is 2,648,411,304 bytes, including a mandatory
512 MiB build allowance, plus independently declared runtime assets and any
unknown output debt. Every write still requires more than ten percent free
space after the pending allowance. This source composition installs no game
hook, runs no probe, sends no input and establishes no loaded-producer,
whole-candidate, map-readiness, runtime, endurance, human-input, release or
promotion acceptance. The frozen v2 remains reproducible; no missing production
verifier is registered by v3.

The six hosted attempts on 2026-10-06 remain historical diagnostics in
`reports/joined-loader-v3-ci-*-failure-20261006.json` and the first
`reports/joined-loader-v3-ci-failure-20261006.json`. The fifth attempt completed
all ten controlled-rejection replays, but its expected-success case failed the
caller's post-exit image-path query with native error 31. The outer and observer
completed narrower work; the full fixture did not complete. Retained original
copies and empty copy debt establish no independent storage durability or game
acceptance. The bounded successor binds caller exit observations to the latest
successful whole live path on the same retained handle, with fresh PID/times/
wait/exit observations and ordered close. WIN32/WIN64 Toolhelp decoders use the
SDK PID field, with architecture-specific layout assertions. V3 binding requires
all six original bootstrap/request/payload hash receipts in order; the frozen
V2 four-receipt interface stays unchanged. Source checks and replay of narrower
original components establish no repaired native chain or game acceptance.
The sixth attempt retained all eleven joins as failures. Three caller streams
omit fresh exit-generation observations after the successful finish wait;
the other eight reach a raw-core/decoded-core validation error. Its authenticated
originals and all 66 exact retained stream copies are recorded separately in
`reports/joined-loader-v3-ci-sixth-failure-20261006.json`. Missing exit cohorts
and failed joins remain failures; source repairs require a new native attempt.
The missing exit cohorts arise from scalar handle reuse: an earlier closed file
handle is mistaken for a later newly created process. The successor must bind
close/reissuance checks to the exact original process-handle issuance lifetime.
The bounded source repair verifies earlier closed file generations and each
original process issuance before checking later closes or reissued aliases.
It keeps parsed identity separate from wire clock bytes. Unexpected collection
exceptions remain source diagnostics and debt alongside later parser failures;
only the exact expected outer failure with fresh exit and independent native
failure packets can replay as a controlled negative. Full source checks alone
cannot accept the repaired chain.

The seventh hosted attempt on the exact `f2db8a603af940100681e46974db4d32b282fbff`
source head passes the expected synthetic success and all ten rejection cases;
all 43 exact-head checks pass, and PR #172 is merged. The archive and all 66
referenced original streams are independently authenticated in RAM. See
`reports/joined-loader-v3-ci-seventh-fixture-20261006.json` for the source,
artifact and narrow replay bindings. Modes 3, 5 and 9 retain partial/debt state;
a passing rejection test does not prove cleanup. The live private issuance
capabilities are not recoverable from an archive, so bounded offline checks do
not replay the entire private session. All broader game/runtime, human-input,
endurance, production-verifier and promotion claims remain unchanged and false.

`src/patcher/battle_profile_primitive_request.py` recomposes the baseline 74
continuation adapters and 13 primitive queries through one shared guarded
authority. The new owning thunk is 116 bytes with a separate 64-byte live
request; its 640-byte helper retains an 864-byte callback snapshot within a
1712-byte maximum stack extent. V2 field/lease frames and the protected owner
page stay unchanged. Original Tile/Unit/Tracking/Charge ancestry, whole argument
windows and native partial-register/flag outcomes remain authenticated.

Sprite requests preserve signed finite clips and the native all-minus-one
sentinel, with distinct malformed/empty/prepared status. Line requests preserve
native unsigned16 coordinates, Y-selected axis, plain inclusive and dashed
exclusive endpoints and absolute dash phase. Queries check the exact current
physical field receiver and reject literal primary state, but dereference no
sprite or provider payload and draw no pixels. Request records expire at their
own thunk RET; no arbitrary caller or previous frame padding supplies storage.

At 4K the recomposed RX totals are 106,495 bytes for Classic/Framed and 126,474
for Complete HD/Modal Widgets, leaving 24,577 and 4,598 bytes in the unchanged
128 KiB reservation. All hooks remain absent. Whole pre/post callsite integration,
native primitive replay, provider/allocation ownership, intracallback cancellation,
fatal shutdown and healthy restoration remain unfinished. Unknown control still
stops at exact UD2. Source/synthetic request acceptance is not installed expanded
battle, runtime, input, endurance, release or promotion proof.

`src/patcher/battle_profile_line_replay.py` prepares two direct calls to the
authenticated callback-free memory-line closure, while every installed hook
list remains empty. Its whole 8-byte and 11-byte call/cleanup windows replace
the overlapping planned post hooks at `430AD8` and `430B0A`. Clipped arguments
are duplicated for native RET8 without changing the original caller arguments;
native output registers and flags are retained before post-helper checks.
Both intrinsic paths require zero latched loss after complete thread/control
admission and before cached current-receipt reads. Unknown loss reaches UD2.
The public API captures a privately compiled canonical issuer and checks the
original SHA before reconstructing dependencies. Replacing public helper aliases
cannot choose its implementation; canonical source is checked before and after.

The final 4K RX totals are 106,941/126,920 bytes, leaving 24,131/4,152 bytes
within the same reservation and frame sizes. Source checks authenticate the
complete line/fill spans and memory vtable, and synthetic fixtures model pixel
writes and normal RET8. They do not execute the original native body or prove
Windows rendering. RLE/provider ownership, full battle installation, healthy
map return, runtime/input/endurance and promotion remain unfinished.

`tools/test_battle_profile_native_line_original.py` supplies a separate opt-in
CPU fixture. With the exact user-owned original, it executes the authenticated
line/fill instructions and relocated memory vtable at two image bases against
synthetic owned surfaces. It does not intercept the native line target or use
a callback to draw its pixels. Checks cover clipped arguments, native outputs,
flags, RET8, bounded stack ownership, small arenas, gutters and mutation paths.
Thread queries remain modeled and every production hook remains uninstalled.
Without `--original-backed` it runs only three authoring contracts and reports
`original_opcode_cpu_verified=False`; public CI uses that mode. The optional
local command below writes no candidate or capture and starts no Windows game
process. CPU proof supplies no sprite/provider lifetime,
Windows rendering, visual/input, endurance, release or promotion acceptance.

```powershell
python -B tools/test_battle_profile_native_line_original.py --original-backed C:/Clash/clash95.exe
```

Use the public boundary and cloud checks before focused source fixtures:

`tools/current_evidence_refresh.py` retains completed check results when a later
builder raises on missing or malformed local evidence. It records failed
collection diagnostics with the original exception and bounded traceback, then
continues the existing check order. An earlier collection exception remains
failed if a repeated check later succeeds. Missing private evidence stays a
failure; no approval, runtime observation or evidence document is synthesized.
The existing CLI overrides and default report/`--require-pass` exit policy are
unchanged. Focused collection fixtures mock the expensive builders; they do
not execute the aggregate or establish its actual evidence status.

```powershell
python -B tools/check-public-boundary.py
python -B tools/cloud_check.py --mode cloud
python -B tools/test_current_evidence_refresh_collection.py
python -B tools/test_classic_all_presets_candidate.py
python -B tools/test_framed_all_presets_candidate.py
python -B tools/test_modal_widgets_all_presets_candidate.py
python -B tools/test_resolution_release_matrix.py
python -B tools/test_matrix_release_evidence.py
python -B tools/test_resolution_recipe_authentication.py SourceTests
python -B tools/test_battle_profile_context.py
python -B tools/test_battle_profile_context_v2.py
python -B tools/test_battle_profile_lifecycle.py --require-machine-tools
python -B tools/test_battle_profile_lifecycle_v2.py --require-machine-tools
python -B tools/test_battle_profile_routing_v2.py
python -B tools/test_battle_profile_field_v3.py --require-machine-tools
python -B tools/test_battle_profile_stack_lease_v2.py --require-machine-tools
python -B tools/test_battle_profile_content_v2.py
python -B tools/test_battle_profile_tile_replay.py
python -B tools/test_battle_profile_content_replay.py
python -B tools/test_battle_profile_count_entry.py
python -B tools/test_battle_profile_count_body_v2.py
python -B tools/test_battle_profile_native_count_original.py
python -B tools/test_battle_profile_routing.py --require-machine-tools
python -B tools/test_battle_profile_field.py --require-machine-tools
python -B tools/test_battle_profile_field_v2.py --require-machine-tools
python -B tools/test_ordinary_map_read_replay.py
python -B tools/test_paused_surface_triple_replay.py
python -B tools/test_complete_hd_paused_surface_recorder_v2.py
python -B tools/test_hidden_soak_process_lease.py
python -B tools/test_hidden_soak_frame_ledger.py
python -B tools/test_hidden_soak_running_time.py
python -B tools/test_hidden_soak_loaded_image.py
python -B tools/test_hidden_soak_loaded_read_session.py
python -B tools/test_hidden_soak_job_lease.py
python -B tools/test_hidden_soak_loader_native.py
python -B tools/test_hidden_soak_loader_native_engine.py EngineSourceTests
python -B tools/test_hidden_soak_loader_expected.py
python -B tools/test_hidden_soak_loader_compare_native.py
python -B tools/test_hidden_soak_loader_compare_native_engine.py EngineSourceTests
python -B tools/test_hidden_soak_loader_v3.py
python -B tools/test_hidden_soak_loader_v3_engine.py EngineSourceTests
python -B tools/test_probe_engine_retention.py
python -B tools/test_framed_loaded_probe_engine.py ExecutableFixtureTests
python -B tools/test_battle_profile_stack_lease.py --require-machine-tools
python -B tools/test_battle_profile_content.py --require-machine-tools
python -B tools/test_battle_profile_continuation.py --require-machine-tools
python -B tools/test_battle_profile_primitive_request.py --require-machine-tools
python -B tools/test_battle_profile_line_replay.py --require-machine-tools
python -B tools/test_battle_profile_native_line_original.py
```

The optional original-backed constructor lane builds only in memory from a
user-supplied local executable. It supplies no runtime, loader, screenshot,
manual-input or promotion evidence. Keep every candidate bundle, runtime log
and capture outside the repository and preserve the disk reserve before use.

Keep game screenshots, runtime dumps, raw debugger sessions and private
evidence out of every revision and hosted download. Review the
[publication checklist](PUBLICATION.md) before sharing branches or tags.
A new checkout cannot establish what a host still retains from old revisions.


The separate [Unit-to-Count CPU slice](BATTLE_UNIT_COUNT_CPU.md) authenticates
selected canonical parent instructions and executes the genuine final caller,
Unit type-minus-one branch, Count argument preparation, body and RET in an
explicit opt-in RAM fixture. The 2026-10-27 local suite passes all 13 methods;
it stops before `0x42F95B` and exercises four override locations with synthetic
helper allocation and modeled outer ancestry/Thread. Its default five authoring
checks and the frozen prefix's four checks need no original executable.
The retained saved-ECX corruption counterexample remains failed; native ECX
pop-slot authority, historical callee preservation, later Unit continuation,
installation, Windows/runtime, input, endurance and promotion remain unproved.
See the [bounded result](../../reports/battle-unit-count-native-cpu-20261027.json).
