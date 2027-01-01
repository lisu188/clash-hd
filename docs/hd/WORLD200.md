# Generated 200x200 adventure worlds

To start from the [Windows ZIP](INSTALL.md), open **ClashHDLauncher.exe**,
select **1920×1080** and choose **200 × 200 skirmish…** on the main tab.
Use the game's original GOG installation. Keep HD saves separate from campaigns.

## Current status

The separate [XL menu experiment](XL_MAPS.md) tests both map layouts in
one process. The following instructions cover the dedicated skirmish.

**Experimental, 1920x1080 only.** A separate validation build starts a
200x200 generated adventure map, supports long orders, plays native AI turns
and resumes private HD saves. The protected stable stage, retail campaigns
and their 100-tile limits are unchanged. See the [v13 checks](#battle-choice-on-30-december-2026) and the
[longer matches on v10](#unit-table-parent-on-25-december-2026).

Use the [launcher skirmish dialog](LAUNCHER.md#how-to-play-a-200--200-map) or
`--world-mode large200`. Inspect with `--describe-plan` or `--dry-run` and
build without a launch using `--prepare`. The launcher verifies the original,
the exact Complete HD parent and the generated patch records. It uses a fresh
working directory per session. Static archives can share read-only cached
copies. All writable files, including the native slots, stay private.
The launcher waits for the process to exit before collecting completed slots.

New games now use generator v4 with closed woods, rocks and hills, lakes,
swamps, a river with bridges, dirt roads and treasures.
Resume loads the saved terrain and generator revision, including earlier
v2 and v3 games. The layout revision and the save format version are independent.
Use [the scenario inspector](#inspect-or-generate-scenario-inputs) to compare
the layouts for the same seed.

The agreed first playable release is Complete HD 1920x1080, a generated
200x200 world, one human versus one AI, connected land, balanced starts,
native conquest victory, and HD-only saves. Existing campaigns are not
resized. Native capacities remain 500 armies, 10 units per army, 100 buildings,
and 12 garrison units per building. The parent recipe is
`src/patcher/battle_hd_complete_shortcuts.py` (`81804ba8`).

## Single-player turns on 1 January 2027

Since v15 the adventure map opens directly on the next day.
In battles, **Lead** gives control without a second click. After the
computer moves you can give the next order straight away. The game
still asks before retreating. The check runs at each turn, so loading a
save does not require changing any settings.

The [turn checks](../../reports/solo-turns-world200-20270101.json)
compare the same seed on v14 and v15. To exercise both announcement
calls in the current local image, run
`python -B tools/test_solo_turns.py --world200 <candidate-folder> -v`
with Unicorn installed. The folder must contain the matching executable
and `world200.json`.

## Adventure map keys on 1 January 2027

With v16, **Tab** cycles your armies and **Space** centers the selected army.
**N** cycles eligible buildings and **B** opens construction when the army
has a builder. **F5** opens Save and **F9** opens Load. The dialogs use the
skirmish's private slots. Choose a slot and confirm, or cancel to return to
the map. See the [seed 13 replay](../../reports/map-shortcuts-world200-20270101.json).

Press **E** on the map in v15 and later to end your turn. Release it before
the next press. On seed 13 the previous build ignored E. In v15 each
of two presses gave Blue one turn. Red kept control on days 2 and 3
while the key was still down. The [End Turn replay](../../reports/map-end-turn-world200-20270101.json)
also compares all 762 skirmish edits with v14.

Recipe v14 introduced **W**, **A**, **S** and **D**
alongside the arrow keys on the adventure map. The standard map and
the 200×200 skirmish use the same keyboard helpers. See the [seed 13
comparison](../../reports/map-wasd-world200-20270101.json).

## Battle choice on 30 December 2026

Recipe v13 keeps the map visible and shaded behind **Lead** and **Auto**.
A muted match on seed 7 reached four encounters, including two in the
same computer turn on day 22. All 1,766,400 pixels outside each choice
matched the expected shade. All 38 ordinary map views retained four
frame edges and six action buttons.

The eight-unit army reached the tile beside the opposing castle on day 33.
The next player change led to a centered defeat scroll over a bright map.
Only the computer remained active. The run stopped before dismissal.
A human conquest win through ordinary play is still open.
See the [build and run measurements](../../reports/world200-battle-choice-20261230.json).

## Player name and the day 43 result on 28 December 2026

The turn card supplies its own word for the player. Recipe v12 uses
`Red` for the first seat in new games so the English card no longer
receives a second `Player`. An earlier save keeps its stored name. Before
accepting a generated build, verify both the name and its location after
the full terrain and occupancy arrays. That distinguishes v12 from v11,
which has the same parent and terrain generator. Run the candidate tests
with a local original. On v13 a fresh game showed **Player Red** at the next turn.
Loading an earlier slot restored day 51 and its stored name, `Player`.

In a separate muted virtual run on **v11**, the human side lost on day
43 of seed 7. The game completed 42 computer turns and showed six Auto
encounters on days 12, 27, 28 twice, 35 and 43. Only the computer player
remained active at the defeat scroll. The two global result flags were
still zero there. This check ends at the scroll and leaves a human
conquest victory and result dismissal open.

The 1920×1080 capture series contains 91 frames. All 43 ordinary map
views matched the four frame edges and six command buttons. The six
encounter prompts showed the computer's banner in that corner. Both
defeat frames matched the map edges and buttons. The run left live and
private saves unchanged. It used the virtual mouse and an isolated
display. Physical input and release qualification are separate.

- The candidate SHA-256 was `e23a6291c6e326014a4a42d099d0373130de6b23467dea1af55480b99a190d41`.
- The local result SHA-256 was `d6227f413765e1d2b6bae79fdd7c9c92b83e6eddb2df1959a8153fbf8c9a8306`.

## Native World200 integration

The `complete-hd-map-keys-1920x1080-world200-validation` stage uses
the game's own allocation and lifetime. The fixed 586398-byte prefix and the
500 army constructors retain their original offsets. The one allocation
grows to 0x550000 bytes. After the fixed records, native X-major terrain
starts at +0x90000 (2800 bytes per column), occupancy at +0x120000 (400),
traps at +0x134000 (200), and fog at +0x13E000 (25 per column, 5000 per
player). The route region begins at +0x150000. The file and Python formats
remain independent. The separately allocated row-major bank fixtures below
remain useful reference implementations and are outside this native route.

Recipes v16 through v11 use generator v4 and
`src/world200/native_end.py`. That module names the result on a scroll before
the program closes, in the language of the game. The v16 parent already
selects 8-bit graphics. World200 checks the instruction at `0x4013E7`
before registering its own edits. It still enters the skirmish directly.
Recipe v15 retains the `c25d216b` parent for
`complete-hd-wasd-end-turn-1920x1080-world200-validation`. Recipe v14 retains
the `8e007a53` parent for its original WASD stage. Recipe v13 retains
the `d5aaf685` battle choice parent. Recipes v12 and v11 bind
the earlier `de31739e` parent. Recipe v10 (stage
`complete-hd-unit-table-1920x1080-world200-validation`) uses `fa27547b` with
the same generator and ending. Recipe v9 (stage
`complete-hd-castle-build-1920x1080-world200-validation`) bound `f8017e64` with the
same sources. Recipe v8 (stage
`complete-hd-pages-1920x1080-world200-validation`) bound `cf7ccf40`, the same
generator and an earlier text. Recipe v7 (stage
`complete-hd-lightning-1920x1080-world200-validation`) bound `fe98e208` and
generator v4. Recipe v6 (stage `complete-hd-landscape-1920x1080-world200-validation`)
bound `a694dd9b` and generator v4. Recipe v5
(stage `complete-hd-map-menu-1920x1080-world200-validation`)
bound `a694dd9b` and generator v3. Recipe v4 bound `2735900f` and
recipe v3 `d803d70d`.
Recipe v2 bound the `543240de` parent, generator v3 and its extra source file.
Verification still accepts them, and recipe v1 with generator v2. Every check
regenerates the X-major terrain and compares all 560000 bytes against the
corresponding executable.
The last four bytes of the private slot's route area carry `W2G4` for
generator v4, `W2G3` for v3 and zero for v2. A load rejects other tags before
replacing the game state. The public `.chdsav` header identifies the
generator and its route padding stays zero.

`src/world200/patch_plan.py` requires the exact parent SHA-256, verifies
site preimages, rejects overlaps and split pointers, and rebuilds HIGHLOW
entries for two separate RX and RW sections. Full local edit records include
the stage, reason, old and new bytes, file offset, VA and RVA. Never publish
these local manifests or the generated images.

Run the following with the exact local `81804ba8` parent and the isolated
CPU dependencies to exercise the installed edits in memory.

```powershell
python -B tools/test_world200_native_memory.py --parent $parent
python -B tools/test_world200_native_costs.py --parent $parent
python -B tools/test_map_shortcuts.py --world200 $candidateFolder -v
```

The allocation case models the allocator return. It runs the actual game
constructors, expanded reset and player initialization at two image bases.
The movement case runs the native profile and cost callback across 40000
cells at both bases with selected bridge, trap, occupancy and visibility
fixtures. Without a local parent the commands run their source checks only.
Those fixtures cover allocation and movement costs. The
[movement implementation](WORLD200_MOVEMENT.md) covers native search,
army handoff and placement bounds.

## Landscape v4 checks on 23 December 2026

These are private x86 CDB runs of the landscape stage with the non-presenting
DirectDraw proxy and commands issued by the debugger. Physical input, a visible
window and promotion remain separate.

| Candidate and run | Observation | Log SHA-256 prefix |
| --- | --- | --- |
| `069b115c8d3e/pan01` | Seed 13, three camera positions. In two of them all 916 cells outside the minimap and the action bar equal the offline drawing of the generated layers, water by its animation group. | `3d4e7bb947f71fe4` |
| `2853b29ce0c2/scout01` | Seed 7. Twelve scout orders in six turns, saved in slot 3. | `17d846eb6f074de1` |
| `069b115c8d3e/auto01` | Seed 13 with the native AI on both sides. Stopped by hand on day 3: the treasure window of the human side waited for a click that the tool did not give. | `3e50dafc2f8ab491` |
| `069b115c8d3e/auto02` | The same match with that window answered. Thirty turns of both sides, four battles from day 9 on, saved on day 31. The computer then held the other start castle and two castles on sites. | `2774e9a2eb0bf7ce` |

One match shows that the computer finds its way on this layout. It measures
neither strength nor balance. Treasures are ordinary native treasure cells: the
game draws the find when a builder digs, and some draws are empty.
Reloads of v4 saves, conquests and other seeds followed on 24 December.

## Battle window parent on 26 December 2026

[Integration results](../../reports/completehd-window-integration-1080-20261226.json)
bind v11 to `de31739e`. For seed 42, all 2,549 changed bytes between v10
and v11 match the differences between their 1080p parents, including the
offsets. Each image passed with its own receipt. Exchanging receipts failed.

The launcher prepared a day-26 save from v10 seed 21 for private slot 10.
Decoding that slot reproduced the original HD save byte for byte. The hidden,
muted v11 process loaded day 26 at (87,81). A private virtual mouse moved
the camera by clicking the minimap. The center, all four corners and the
return to (87,81) had exact frame borders and six intact action buttons.

The next session used the in-game Save and Load dialogs with a virtual
keyboard and mouse. The first comparison of 14-byte records included
the game's timers and failed. On a repeat with a fresh slot, camera at
(87,81), the computer took a turn and the player reached day 27. Loading
the new slot restored day 26, five armies with their movement points,
five buildings, occupancy, traps and visibility. Comparing the three
terrain words per cell on all 40,000 cells accounted for water animation
and transient woodland overlays. The two saves held identical route
data for four routes. In the new save 78 water tiles differed only in
animation phase. Timer fields were measured separately.

On seed 13, a day-19 save placed the cavalry at (113,104). A minimap click
and a map order sent it toward (43,32). It spent 34 of 36 movement points
on seven steps, reaching (107,97). After saving, advancing to day 20 and
reloading day 19, all 41 remaining step positions and costs matched. The
occupancy, traps, fog and route table matched too. Only the first part of
the long order was exercised.

On a fresh v4 map with seed 7, the same private input method completed
50 consecutive turns. The game switched to the computer and returned to
the human player on every turn. Twenty short orders took the scout from
(59,75) to (18,107), reaching row 100 on day 16. The player chose Auto
on turns 12, 29, 30 and 34. All 51 daily map frames passed the tear check
and matched the four frame edges and six controls. The game wrote a fresh
save on day 51. Earlier stationary attempts ended in defeat before the
target. The successful run stopped before a victory or defeat.

On 29 December the [whole mouse catalogue](../../reports/world200-mouse-window-20261229.json)
played the v11 build of seed 13 (`0532e255`), and all 61 steps worked. Its new
group 8 covers what comes later in a game. A prepared army took the computer's
castle. The castle opened with three rooms, three units left it and walked back
in, and it still belonged to the player on the next day and in a loaded save. A
soldier ordered in the barracks was ready after two days and left the castle. One
army walked 157 cells from (53,84) to (174,172), one cell at a time, with 18
clicks on its goal. The tool rested it before every click.

The game runs below used earlier recipes.

## Unit table parent on 25 December 2026

Recipe v10 started from `fa27547b`, the 1080p default on 25 December. These images
inherit its repair of the barracks. A new castle with fresh barracks used to offer three
units that do not exist, and the third click on the list's lower arrow ended the game.

These runs used recipe v10 on the private desktop with x86 CDB, the non-presenting
DirectDraw proxy and debugger-supplied input, as described below. New games have
layout v4.

| Candidate and run | Seed and options | Observation |
| --- | --- | --- |
| `73cee21b83fe/entry01` | 13 | Day one with the camera at (39,74). |
| `73cee21b83fe/pan01` | 13, `--pan` | Camera origins (85,92) and (171,184). |
| `73cee21b83fe/navigate01` | 13, `--navigate` | Minimap clicks reached the center and all four corners. Four outside clicks were ignored. |
| `73cee21b83fe/castle-reveal01` | 13, `--castle --reveal` | The map click handler opened the castle. The partial last row came back on both surfaces. |
| `73cee21b83fe/keep-reveal01` | 13, `--castle --keep --reveal` | The same with a borrowed Keep kind. |
| `73cee21b83fe/slots01` | 13, `--slot-menu --save-slot 0` | Saved and reopened day one through the in-game dialogs. |
| `73cee21b83fe/turns01` | 13, `--turns 3` | Three computer turns. |
| `174a643f804e/scout02` | 7, `--scout --turns 6 --save-slot 3` | Twelve orders took the scout from (59,75) to (81,99) on day 7. |
| `7b1df1a95e99/home02` | 13, `--return-home --turns 3 --save-slot 5` with `308d33971852/scout01/3.chdsav` | Opened a save of recipe v5 and layout v3. The order from (113,104) back to (43,32) went on for three days. |
| `7b1df1a95e99/battle01` | 13, `--turns 2 --tactical` with `ae9479b77d18/day34/3.chdsav` | Opened a save of recipe v1 and layout v2. The human side retreated from the field battle and the map came back. |
| `6f0c755c5ed7/unitsa` | 777, `--turns 25 --save-slot 7 --autoplay` | Twenty-five days, saved on day 26. |
| `98c6e216baef/unitsb` | 777, `--until-conquest --autoplay` with that save | The game went on after the reload. It ended in a defeat on day 30, and the scroll said so. |
| `f226a2889851/unitsa` | 4242, `--turns 25 --save-slot 7 --autoplay` | Twenty-five days, saved on day 26. |
| `e34451942116/unitsb` | 4242, `--until-conquest --autoplay` with that save | Ended in a defeat on day 55, and the scroll said so. |

The [run record](../../reports/world200-unit-table-20261225.json) lists the digests
and the pixel counts. All map back surfaces match the frame bands, the footer and the
six action buttons. A further game on seed 7 had no winner after 50 days, where the probe
stops. Six more games on seeds 1, 2, 3, 5, 8 and 21 were saved on day 26 and continued in
a new process. Four of them ended on days 40, 42, 46 and 47. Seeds 2 and 5 had no winner on
day 76, where that probe stops. None of them crashed. These seven games are not in the record.

In a hidden game without a debugger the test built barracks in the first castle of seed 13
and went down the list by mouse. It offers peasants, light infantry, pikemen, highlanders
and builders, stops at the last one, and the game goes on.

## Castle parent on 24 December 2026

Recipe v9 started from `f8017e64`. Its images
inherited the repaired walls line of the castle menu and the new buildings that appear
inside the castle window. The recipe added two repairs of its own.

- The scroll for a lost game said that no castles and no troops were left. After a
  surrender they still stood beside it. It now says that the reign has come to an end.
  Every text has four lines. The two middle ones are short, because the paper is torn
  beside them.
- At the south end of the map the view shows 24 pixel rows below the last tile. Recipe
  v8 continued only the ground of explored tiles there. The ragged border of the
  unknown land now runs on to the frame too.

These runs used recipe v9 on the private desktop with x86 CDB, the non-presenting
DirectDraw proxy and debugger-supplied input, as described below. New games have
layout v4.

| Candidate and run | Seed and options | Observation |
| --- | --- | --- |
| `967ed22ad775/entry01` | 13 | Day one with the camera at (39,74). |
| `967ed22ad775/pan01` | 13, `--pan` | Camera origins (85,92) and (171,184). |
| `967ed22ad775/navigate01` | 13, `--navigate` | Minimap clicks reached the center and all four corners. Four outside clicks were ignored. |
| `967ed22ad775/castle-reveal01` | 13, `--castle --reveal` | The map click handler opened the castle. The partial last row came back on both surfaces. |
| `967ed22ad775/keep-reveal01` | 13, `--castle --keep --reveal` | The same with a borrowed Keep kind. |
| `967ed22ad775/slots01` | 13, `--slot-menu --save-slot 0` | Saved and reopened day one through the in-game dialogs. |
| `967ed22ad775/turns01` | 13, `--turns 3` | Three computer turns. |
| `fc4bbbaa3117/scout02` | 7, `--scout --turns 6 --save-slot 3` | Twelve orders took the scout from (59,75) to (81,99) on day 7. |
| `95960a7d284a/home02` | 13, `--return-home --turns 3 --save-slot 5` with `308d33971852/scout01/3.chdsav` | Opened a save of recipe v5 and layout v3. The order from (113,104) back to (43,32) went on for three days. |
| `95960a7d284a/battle01` | 13, `--turns 2 --tactical` with `ae9479b77d18/day34/3.chdsav` | Opened a save of recipe v1 and layout v2. The human side retreated from the field battle and the map came back. |
| `fc4bbbaa3117/castle11-end` | 7, `--until-conquest --autoplay` | A whole game. It ended in a defeat on day 45, and the scroll said so. |
| `653233a6a671/save25a` | 4242, `--turns 25 --save-slot 7 --autoplay` | Twenty-five days of another game, saved on day 26. |
| `b4bb1f16d250/save25b` | 4242, `--until-conquest --autoplay` with that save | The game went on after the reload. It ended in a defeat on day 61, and the scroll said so. |
| `2512c33a1bb5/save25a` | 777, `--turns 25 --save-slot 7 --autoplay` | Twenty-five days, saved on day 26. |
| `c58481a610b4/save25b` | 777, `--until-conquest --autoplay` with that save | Ended in a defeat on day 52, and the scroll said so. |

The [run record](../../reports/world200-castle-20261224.json) lists the digests
and the pixel counts. All map back surfaces match the frame bands, the footer and the
six action buttons.

Hidden games without a debugger covered the two repairs. Thirteen patterns of explored
land gave 338 cells at the south end. In each cell the rows below the last tile equal
the upper rows of that tile. A surrender, two victories and a defeat showed the right
scroll in English, Polish or German, and each program closed after a click. In the
castle two new buildings and better walls appeared inside the window.

## Page parent on 24 December 2026

Recipe v8 started from `cf7ccf40`.
Its images inherited the even shade behind Save, Load and Options, the moving water in
the partial last map row and the camera for **next castle** and for events. It also
named the result of a finished game on a scroll before the program closed, in the
language of the game.

These runs used recipe v8 on the private desktop with x86 CDB, the non-presenting
DirectDraw proxy and debugger-supplied input, as described below. New games have
layout v4.

| Candidate and run | Seed and options | Observation |
| --- | --- | --- |
| `7b2c6a66cb91/entry01` | 13 | Day one with the camera at (39,74). |
| `7b2c6a66cb91/pan01` | 13, `--pan` | Camera origins (85,92) and (171,184). |
| `7b2c6a66cb91/navigate01` | 13, `--navigate` | Minimap clicks reached the center and all four corners. Four outside clicks were ignored. |
| `7b2c6a66cb91/castle-reveal01` | 13, `--castle --reveal` | The map click handler opened the castle. The partial last row came back on both surfaces. |
| `7b2c6a66cb91/keep-reveal01` | 13, `--castle --keep --reveal` | The same with a borrowed Keep kind. |
| `7b2c6a66cb91/slots01` | 13, `--slot-menu --save-slot 0` | Saved and reopened day one through the in-game dialogs. |
| `7b2c6a66cb91/turns02` | 13, `--turns 3` | Three computer turns. |
| `f2ca90a02713/scout02` | 7, `--scout --turns 6 --save-slot 3` | Twelve orders took the scout from (59,75) to (81,99) on day 7. |
| `2b811008a71d/home03` | 13, `--return-home --turns 3 --save-slot 5` with `308d33971852/scout01/3.chdsav` | Opened a save of recipe v5 and layout v3. The order from (113,104) back to (43,32) went on for three days. |
| `2b811008a71d/battle02` | 13, `--turns 2 --tactical` with `ae9479b77d18/day34/3.chdsav` | Opened a save of recipe v1 and layout v2. The human side retreated from the field battle and the map came back. |
| `2b811008a71d/page-carry01` | 13, `--until-conquest --autoplay` with `e15af52564d1/bolt11/7.chdsav` | Opened a save of recipe v7 from day 51. The game ended in a defeat on day 55, and the scroll said so. |
| `8254bf0567f2/page11-end` | 777, `--until-conquest --autoplay` | A whole game. It ended in a defeat on day 46, and the scroll said so. |

The [run record](../../reports/world200-pages-20261224.json) lists the digests
and the pixel counts. All map back surfaces match the frame bands, the footer and the
six action buttons.

Water keeps moving in the partial last row while a castle or a Keep is open. The
audit therefore draws the eight pictures of each water cell in that row from the game
data, and the cell must show one of them. All other ground in the row must come
back unchanged. Recipes before v8 had still water there and keep the strict rule.

A finished game waits until somebody clicks the scroll. The probe keeps its picture
and its text, answers it, and the audit compares the text with the recipe. A run
with `--turns` stops there with `game_over_or_exit`.

## Lightning parent on 24 December 2026

Recipe v7 started from `fe98e208`.
Its images inherited the relative mouse, the frames around the castle panels and the
repairs for clicked castles, for the way out of a Keep, for menus and small windows
and for the battle lightning. The first `543240de` parent had neither the mouse
repair nor the frames.

These runs used candidate recipe v7 on the private desktop with x86 CDB, the
non-presenting DirectDraw proxy and debugger-supplied input, as described below.
New games have layout v4.

| Candidate and run | Seed and options | Observation |
| --- | --- | --- |
| `e15af52564d1/entry01` | 13 | Day one with the camera at (39,74). |
| `e15af52564d1/pan01` | 13, `--pan` | Camera origins (85,92) and (171,184). |
| `e15af52564d1/navigate01` | 13, `--navigate` | Minimap clicks reached the center and all four corners. Four outside clicks were ignored. |
| `e15af52564d1/castle-reveal01` | 13, `--castle --reveal` | The map click handler opened the castle. The partial last row came back unchanged on both surfaces. |
| `e15af52564d1/keep-reveal01` | 13, `--castle --keep --reveal` | The same with a borrowed Keep kind. |
| `e15af52564d1/slots01` | 13, `--slot-menu --save-slot 0` | Saved and reopened day one through the in-game dialogs. |
| `e15af52564d1/turns01` | 13, `--turns 3` | Three computer turns. |
| `c1f537b87d64/scout01` | 7, `--scout --turns 6 --save-slot 3` | Twelve orders took the scout from (59,75) to (81,99) on day 7. |
| `d23c0324fb57/home02` | 13, `--return-home --turns 3 --save-slot 5` with `308d33971852/scout01/3.chdsav` | Opened a save of recipe v5 and layout v3. The order from (113,104) back to (43,32) went on for three days. |
| `d23c0324fb57/battle01` | 13, `--turns 2 --tactical` with `ae9479b77d18/day34/3.chdsav` | Opened a save of recipe v1 and layout v2. The human side retreated from the field battle and the map came back. |

The [run record](../../reports/world200-lightning-20261224.json) lists the digests
and the pixel counts. All map back surfaces match the frame bands, the footer and the
six action buttons.

The scout probe walks a straight diagonal. On layout v4 a wood or a lake can
stop it. Seed 13 ends that way on day 3 with `scout_plan`, so the scout run uses
seed 7. The return probe needs a goal more than 48 cells away and took the older
save for that reason.

## Repaired 1080p parent on 23 December 2026

With candidate recipe v5, parent `a694dd9b` and layout v3, seed 13 gave
`308d33971852` for a new game and `bc804468b986` for a resumed one. The runs used
the same private desktop, debugger, proxy and input.

| Candidate and run | Options | Observation |
| --- | --- | --- |
| `308d33971852/entry01` | none | Day one with the camera at (29,22). |
| `308d33971852/pan01` | `--pan` | Camera origins (85,92) and (171,184), as on the first parent. |
| `308d33971852/navigate01` | `--navigate` | Minimap clicks reached the center and all four corners. Four outside clicks were ignored. |
| `308d33971852/castle-reveal01` | `--castle --reveal` | The map click handler opened the castle on its own 640x480 canvas. The partial last row came back unchanged on both surfaces, 39,936 pixels each. |
| `308d33971852/keep-reveal01` | `--castle --keep --reveal` | The same click with a borrowed Keep kind opened the small window in the middle of the map. The return restored the frame, the buttons and the last row. |
| `308d33971852/slots01` | `--slot-menu --save-slot 0` | Saved and reopened day one through the in-game dialogs. |
| `308d33971852/turns01` | `--turns 3` | Three computer turns. |
| `308d33971852/scout01` | `--scout --turns 18 --save-slot 3` | Under normal fog, 36 orders took the scout from (43,32) to (113,104) on day 19. |
| `bc804468b986/home01` | `--return-home --turns 3 --save-slot 5` with that save | Issued and continued the order to (43,32). |
| `bc804468b986/battle01` | `--turns 2 --tactical` with `ae9479b77d18/day34/3.chdsav` | Opened a save from the first parent and generator v2. The computer attacked, the human side retreated from the field battle and the map came back. |

The [run record](../../reports/world200-map-menu-20261223.json) lists the
digests and the pixel counts. Earlier records cover the same routes on
[`2735900f`](../../reports/world200-keep-return-20261223.json) and, except the Keep, on
[`d803d70d`](../../reports/world200-repaired-parent-20261223.json).
The audit also subtracts the back surface from the screen after every closed
window, and nothing but the pointer may remain. All map back surfaces match the four
frame bands, the footer and the six action buttons. The primary differs only
below the software cursor and in the footer of an order preview.

Repeat `--castle --reveal` after every change of the parent, with and without
`--keep`. A trial on `730d9ebc` passed the entry, pan, minimap and slot routes
and stopped in the castle, because that parent refuses a clicked one. On day
one the last row is still under fog, so the plain castle route cannot show
whether it is painted again. In a control run on `d803d70d` the debugger
skipped the repaint after the castle, and all 39,936 pixels differed on the
primary. In a second control it left the Keep through the former call. That
changed 37,206 frame pixels and all six action buttons.

A minimap click centers its tile on the new parent. The scout probe still aimed
at the upper left corner of the view and stopped at `scout_camera`. It and the
return probe now aim at the unit and the destination themselves.

These are hidden debugger results. A hand-moved mouse, the visible window and
promotion remain open.

## Woodland map checks on 20 December 2026

These are private x86 CDB runs of the 1920x1080 validation stage with a
non-presenting DirectDraw proxy. Each verified 4,037,632 bytes on entry.
They use debugger-driven commands and software surfaces. Physical input,
visible wrapper composition and promotion remain separate.

| Candidate and run | Observation | Log SHA-256 prefix |
| --- | --- | --- |
| `b3498d10d760/arrival02` | Seed 13 day one. All 560,000 terrain bytes and all 80,000 occupancy bytes matched the generated buffers. Slot 3 kept the v3 tag. | `ad213b0a942bb78e` |
| `f1e38cea36fd/resume02` | Reloaded through slot 10 and saved to slot 4. All four planes, native route book, FAC, seed, revision and map back surface matched. | `f8dba486108d78aa` |
| `f1e38cea36fd/legacy02` | Repeated the comparison with the v2 day-19 save from `ae9479b77d18/scout05`. Both orders and the older terrain survived. | `5cbd9daf3a6f4d1d` |
| `b3498d10d760/scout09` | Under normal fog, 36 orders took 73 steps and spent 440 points. Day 19 ended at (113,104) with 723 explored cells and two pending AI orders. | `d9b2368f3b4498cb` |
| `f1e38cea36fd/home08` | Issued a return order to (43,32). Saved on day 22 at (100,81), with 25 steps remaining in the current segment. | `faf68817fc81bce3` |
| `f1e38cea36fd/home09` | Reopened the order, continued through the segment handoff and saved on day 29 with 15 steps remaining. | `c2f7cb9a3f202a49` |
| `f1e38cea36fd/home11` | Reopened that final segment. The scout reached (43,32) on day 34. The day-35 save had an empty scout queue and 1,272 explored cells. | `ba3a04d4b3b57369` |
| `b9146e5417be/stress03` | Seed 2390. Fifty AI turns, four field encounters, one siege and a day-51 save. | `c90833f61ae9b023` |
| `7c848f4d1a97/conquest03` | Reloaded the day-51 save. One more field encounter on day 58, then AI conquest on day 59 with defeat 1, victory 0 and free-game cleanup. | `acc4cabb500b484a` |

The [six-run summary](../../reports/world200-landscape-20261220.json)
records the queue, controls and frame differences. In both chains each
reopened slot matched the previous save. The first two scout reloads
reproduced the map back surface exactly. The last scout reload differed
by 15 pixels. The day-51 reload differed by 70 pixels on the castle.
All map back surfaces matched the frame, footer and six action buttons.
Some primary surfaces include the software cursor on the top and left
edges and the active preview footer.

The first final-segment probe (`home10`) expected movement on every day.
On the successful replay, the scout had zero points on days 31 and 33
against a five-point next step. The probe requires the native comparison
at 00411FE6 and a refusal at 00409BCA before it can record such a wait.
The seed-13 conquest attempt (`conquest02`) reached day 51 without a win
and failed its 50-turn cutoff. Only seed 2390 establishes the v3 ending here.

Two failed probes informed these checks. The native map reset at 0044B20A
cleared the first layout tag in `e062d713bbdb/arrival01`. The current save
audit rejects that receipt. The two-step assumption in `scout08` rejected a
legitimate day-three detour. The measured queue in `scout09` took (49,40)
through (49,41) and (50,42) to (51,42) for cumulative costs 4, 9 and 15.
Two diagonal woodland steps cost 16. The replay now checks each adjacent
step, cumulative cost, destination, spent points, empty queue on arrival and
visibility in the save. The earlier scout results below lack per-step logs.

### Automated orders on both sides

The [automated match](../../reports/world200-autoplay-20261220.json) uses
`tools/world200_surface.py --autoplay` with `--turns` or `--until-conquest`.
This is a hidden test option. It calls the game's order routine at 00451F70
on the human turn and checks its stack after the prologue and on return.
The human and computer flags stay intact. The game still dispatches the
opponent normally, resolves battles, changes morale and evaluates conquest.

On seed 13, `b3498d10d760/duel03` reached day 29 after 28 turns per side.
The human side lost troops to desertion and faced two field battles on
day 23. The game displayed the troop panels, side labels and both choices.
The probe selected Auto. All four edges matched in the decision image,
with the computer turn indicator in the lower right. The day-29 map had
1050 explored tiles. Both surfaces matched all four borders, footer and
six buttons. Slot 3 preserved one long order.

The initial test missed the entry breakpoint at the exact address used to
transfer control. The second stopped at a day-19 desertion notice. The
current probe acknowledges the notice only from 00411748 on the day change
after the native morale roll. Neither earlier run qualifies as a pass.

### In-game save and reload

The [slot results](../../reports/world200-slots-20261220.json) cover the
first and last rows of the ten-row selector. The hidden debugger calls
the native Save and Load callbacks and substitutes button, coordinate and
key reads. The game selects the row, converts the three scan codes into
`200`, writes the slot and reads its name back before and after selection.
The normal play loop handles the reload, including rules and army relinking.
This tests the dialogs independently of physical input or launcher startup.

Run `tools/world200_surface.py` with `--slot-menu --save-slot 0` on a new
candidate or use `--slot-menu --save-slot 9 --resume-save <file.chdsav>`
on the matching resume candidate. The existing private root, candidate
SHA, unique run name and explicit `--execute` are still required.
`tools/audit_world200_surface.py` checks the slot, both render surfaces
and the label outlines. In both runs the restored fixed records, four
map planes and pending orders matched the private slot byte for byte
at 004444E9, before pointer relinking and animation. The full order table
still matched on the returned map. The comparison of all 500 army records
excludes only the four-byte runtime handle in each record.

* `b3498d10d760/menu08` saved and reopened seed 13 on day 1 at (29,22).
* `f1e38cea36fd/menu07` started from the day-22 `home08` save. It returned
  to (87,74) with three pending orders, 849 explored tiles and the scout at
  (100,81) still heading to (43,32). Its map pixels matched `home08`.

The first probe stalled on the unsigned empty selection. A subsequent
probe rejected the second rendering of the name. The current route requires
the unselected draw and the highlighted draw separately. The six map and
dialog back buffers in each run passed all border, footer and action-bar
checks. The primary cursor covers 190 top and 75 left border pixels.
Neither run establishes visible wrapper composition or a manual click.

## Hidden skirmishes on 20 December 2026

The local evidence root is `C:\ClashTests\world200-20261220`. Each row identifies
a SHA-256 prefix, run folder and debugger log digest prefix. The full image
digests and measured outcomes are in the [verification record](../../reports/world200-skirmish-20261220.json).
Keep the original, manifests, CDB logs, private saves and all captures local.

| Candidate and run | Seed | Result | Log SHA-256 prefix |
| --- | ---: | --- | --- |
| `ae9479b77d18/pan02` | 13 | Revealed the human view for inspection. Camera origins (85,92) and (171,184) crossed the old boundary and reached tile (199,199). | `8299f8fc9189b3d3` |
| `2268e954a0a7/mid02` | 13 | Resumed day 34 with two AI orders. Native field combat on day 35, human return and save on day 36. | `fffbd4b0b105c222` |
| `ae9479b77d18/conquest01` | 13 | Day 44 AI conquest. The native elimination check deactivated the last human. The game set defeat 1, victory 0 and took the free-game cleanup path. | `c991d8168eb881d0` |
| `fac4289104b0/stress02` | 2390 | Fifty consecutive AI turns, five automatic fights including a siege, 51 human map frames, final save in slot 3. | `333bcb6313163916` |
| `4f0ed9daa3b9/resume51` | 2390 | Reopened the day-51 save through private slot 10 and saved to slot 4. All four planes, FAC, seed and both orders matched. | `bdfd0e746a83c83f` |

The 1920x1080 runs used x86 CDB on a private desktop with the non-presenting
DirectDraw test proxy. Each verified 4,037,632 bytes at the initial breakpoint.
The harness bypasses device acquisition. It can set the human end-turn flag,
acknowledge a turn banner and castle warning, decline a proposal and choose
automatic combat. The native AI chooses its actions. The seed fixes the
generated map. Random events and combat can differ between runs.

On the inspected map back surfaces all four structural bands, the 324x15
footer and six lower-right cells matched their original local sprites. The far
view paints 24 clipped ground rows below the last complete tile without making
world Y=200 selectable. The first primary frame includes the software cursor,
covering 190 top and 75 left samples. The returned stress frame matched on
both surfaces. These are software-surface observations. Visible composition,
physical input and stable promotion remain unverified.

Two negative cases remain useful. The earlier day-34 recording
`ae9479b77d18/day34` wrote a valid slot but failed the event sequence check
because a debugger command continued early. The producer now continues once
at the end of the branch. Its independent saved data supplied the successful
`mid02` replay. The first `fac4289104b0/stress01` reached day 51 and exposed
sparse castle garrisons. The routine at `0043EB50` scans all 12 positions
independently. The reader now preserves gaps in garrisons and still rejects
gaps in field armies. Repeating the entire run passed the save gate.

### Minimap, castle and field battle

The [transition record](../../reports/world200-transitions-20261220.json)
uses the same stage, display, private desktop and software proxy as the
skirmishes. These runs exercise native game code with debugger substitutions.
They do not use the system cursor or send Windows input.

| Candidate and run | Reproduction options for `tools/world200_surface.py` | Native observation |
| --- | --- | --- |
| `ae9479b77d18/minimap01` | `--navigate` | A diagnostic reveal followed by minimap coordinate and button reads reached (85,92) and all four camera extremes. Four outside clicks kept the center view. The center and southeast back surfaces matched `pan02` byte for byte. |
| `ae9479b77d18/castle03` | `--castle` | After the panel exclusion check the map dispatcher accepted the visible castle at (43,30). The overview opened, acknowledged Escape and restored the day-1 map at (29,22). |
| `2268e954a0a7/battle02` | `--turns 2 --resume-save <day34-save> --tactical` | The day-35 attack reached a human-controlled 16x7 field at scroll (0,0). The retreat callback, confirmation, results and release ran before the day-36 return at (29,22). |

Use the full candidate SHA with `--sha256`, a new `--run` name and
`--execute` for a private run. The battle needs the matching slot-10 resume
build and local day-34 `3.chdsav`. Combat timing can vary. Run
`python -B tools/audit_world200_surface.py <run-folder> --tear` to recheck
the initial image, command and log digests, native event order, camera,
capture digests, palette conversion, frame and controls. The strict CLI
reports a nonzero exit for any map border mismatch on either surface.
The map back surfaces matched all four edges, footer and six action cells.
All map primary surfaces matched the footer and cells. The primary cursor
covered the usual top and left samples during navigation and 137 left samples
after the castle. Both returned battle surfaces matched every map check.

The 640x480 castle surface sits at (640,300) on the 1920x1080 primary.
All four outside edges were black. The two samples differed by 33 pixels
inside a small courtyard region. On the tactical field, all four edges were
painted and the five lower-right controls matched. The upper-right reference
differed by 158 pixels. The confirmation overlay changed the controls again.
These modal observations do not use the ordinary map action-bar test.
Earlier `battle01`, `castle01` and `castle02` diagnostics are retained locally.
They exposed a fixed field-width assumption, a sign-extended sentinel read
and an attempted full-display read of a castle-local surface, respectively.

### Human-side exploration under ordinary fog

The [scout receipts](../../reports/world200-scout-20261220.json) cover two
private sessions at the same stage, display and proxy. Use `--scout` with
`--turns` for the starting mounted unit in army slot zero. At each human
turn the debugger substitutes minimap and map reads, dispatches two orders
and signals end of turn. The game selects the unit, checks visibility, plans,
accepts a second click, spends movement points and updates the minimap.
There is no reveal, camera write or unit relocation. Replaying a fixed
itinerary can fail if a unit blocks the next tile or the scout is lost.

| Candidate and run | Extra arguments | Native result |
| --- | --- | --- |
| `ae9479b77d18/scout05` | `--scout --turns 18 --save-slot 3 --timeout 150` | From (43,32), crossed X=99 on day 15 and Y=99 on day 17. All 36 orders reached their destination. The day-19 save recorded (113,104), camera (98,95), and 720 revealed tiles. |
| `2268e954a0a7/scout06` | `--scout --turns 2 --resume-save <scout05/3.chdsav> --save-slot 4` | Reopened the exact day-19 save. Four more orders reached (119,112) on day 21. Camera (104,103), 786 revealed tiles. |

The returned day-19 back surface and the new process's initial back surface
matched byte for byte. The primary samples differed at 525 pixels around
the cursor. Every map back surface matched the four frame bands, footer and
six action cells. Both displayed returns also passed on the primary. During
route preview the primary matched all six cells but differed from the bare
footer by 1,523 pixels, with 134 top and 147 left border mismatches. The
returned back-surface tear ratios were 1.008 and 1.020. Physical clicks and
visible wrapper presentation still need separate evidence.

The reader compares the HD save to its private native slot. It checks the
saved turn, camera, scout ownership, empty movement queue, final occupancy
and exploration of every ordered tile. Keep the earlier diagnostic runs.
In `scout01` the debugger substituted a point during the end-turn poll.
`scout03` read the owner and adjacent direction together. `scout04` counted
a hover outside the command interval. The current probe restricts register
substitution to the active order and reads the one-byte owner.

### Long human return order and reload

The [return receipts](../../reports/world200-home-20261220.json) cover
the slot-10 resume image `2268e954a0a7` with normal fog. Each run uses
`--return-home --resume-save <source>`. The probe selects the scout, pans
the minimap to its original tile just below the castle and clicks the
destination. A second click confirms a new order. On later turns a single
click on the same destination continues the stored order. A fresh plan is
forbidden while the existing queue is active. The turn budget stops early
only on arrival. The AI continues to play during these runs.

| Run | Source and options | Result |
| --- | --- | --- |
| `home02` | `scout05/3.chdsav --turns 3 --save-slot 5` | Planned once at (113,104) for (43,32). On day 22 the scout was at (97,85) with 29 steps left toward (68,56), generation 37. |
| `home04` | `home02/5.chdsav --turns 7 --save-slot 6` | The reload matched the day-22 map back surface byte for byte. It continued the exact 29-step queue and destination. On day 27 the final two steps led into a new segment. Day 29 saved 16 steps toward (43,32) in the native queue alone. |
| `home05` | `scout07/3.chdsav --turns 16 --save-slot 7` | Departure on day 16 from (101,92). The scout arrived at (43,32) on day 26 after 11 confirmations. The day-27 save had the correct occupant and a cleared queue. |

`scout07` used seed 13 and 15 outward turns. The longer `home03`
diagnostic lost the expected scout state after a day-34 battle. The earlier
`home01` checker confused the descriptor's owner with its mode. Keep both
diagnostics. These runs verified native movement separately from the map
preview. The initial renderer on this candidate matched **0 of 281** local
destination-cross pixels on both surfaces in the three successful routes.
All map back surfaces passed the frame, footer and six-cell comparison.
The primary cursor and preview footer differences remain visible to the
strict audit. See `tools/world200_home.py` for the event contract.

### Destination cross after the renderer correction

The same seed-13 resume recipe with the `004184E9` painter hook produced
`c86bdf1a789955e2a960182a43a414cbd3b7e1e853171629bd45ba9598eb9afe`.
The 763 edits replayed from the pinned parent. Both private desktop runs
checked 4,037,632 bytes and used the same proxy, stage, resolution, device
bypass, inputs and source saves as the return tests above.

| Run and log SHA-256 prefix | Compared with | Preview result on both surfaces |
| --- | --- | --- |
| `home06` · `b307f30e65b0ba07` | `home02` | 281/281 destination pixels at (43,32). Exactly 281 pixels changed in the whole preview. |
| `home07` · `03fbec930fa08ceb` | `home04` | 281/281 on the restored order. Another 46 pixels differed inside the castle at inclusive bounds (986,476)–(997,488). |

Both returns matched their respective control frames byte for byte, on
both surfaces. The logged actions, four saved world planes, FAC and route
books matched as well. This comparison excludes runtime handles in the
fixed record. The back surfaces passed all four edges, footer and six action
buttons. The primary cursor and preview footer differences remain unchanged.
The `home06` preview tear advisory was clear (ratio 1.012). No physical or
visible evidence is claimed.

## Implemented source components

- `src/world200/model.py`: explicit column/row coordinates and separate terrain,
  occupancy, trap and five-player visibility buffers. At 200x200 these occupy
  560,000, 80,000, 40,000 and 25,000 bytes respectively. Complete HD geometry
  provides a one-pixel-per-tile minimap in a 214x214 footprint. Its rectangles
  are half-open; native inclusive drawing primitives require conversion.
- `src/world200/native_bank.py`: position-independent x86 initialization and
  checked address routines for a caller-owned 705,016-byte bank. CPU fixtures
  execute the emitted code at two code bases, check full-buffer initialization,
  asymmetric coordinates, all five visibility slots, register/stack/flag
  preservation, invalid inputs and surrounding canaries. These primitives are
  not installed hooks. Their caller must prove allocation ownership and handle
  session reset/admission before any engine consumer can use them.
- `src/world200/bank_lifecycle.py`: position-independent x86 binding operations
  for a caller-owned 32-byte controller and the separate bank. The controller
  authenticates native-owner and generation handles, revokes bindings before
  invalidating bank headers, and transfers the recorded pointer at most once
  on detach. It preserves generation across address reuse and rejects wraparound.
  Allocation, deallocation, caller quiescence and native hook installation are
  still the adapter's responsibility. `READY` establishes storage binding only.
- `src/world200/native_storage.py`: an uninstalled x86 storage owner that calls
  the original Windows allocation, release and thread-identity imports. A
  separate 64-byte owner record embeds the unchanged lifecycle controller and
  retains allocation receipts. Acquisition initializes the complete bank;
  release revokes and detaches before calling the matching OS deallocator.
  Failed release retains a pending receipt and blocks reuse. The caller still
  owns the wrapper, native-owner lifetime and transition ordering.
- `src/world200/pathfinding.py`: bounded wide-cost search supplied with a
  caller-owned movement-edge callback, plus 404-byte native path segments.
  Segments contain at most 100 waypoints and avoid the native FFFE/FFFF cost
  sentinels. Persistent destinations identify both army slot and incarnation;
  replacement, stop, destruction, ownership change and split/merge require
  lifecycle integration. This Python reference does not execute native movement
  rules, bridge handling, AI decisions or turn progression.
- `src/world200/generator.py`, `src/world200/landscape.py` (v3) and
  `src/world200/landscape_v4.py` implement deterministic terrain, twelve oriented castle foundations, two equal starting
  castles and eight field armies. Both competitors receive the native human
  starting package, including 250 gold and 100 peasants. Castle-site tile IDs
  are minimal metadata; no stock maps or artwork are bundled. Structural
  connectivity and native movement costs have separate tests. The native
  initializer establishes visibility, unit statistics, object handles and rules.
- `src/world200/persistence.py`: a bounded, versioned `.chdsav` container holding
  the 16-byte label, fixed native records, expanded arrays, FAC, seed and route
  continuation. Exact section lengths, checksum and known entity/FAC references
  are checked before a snapshot is returned. Unknown native fields and FAC
  rules are preserved without semantic validation. Historical construction,
  completion, scheme and site facts are not rewritten to match current owners
  or terrain; native retraction is deferred and fact duplication is configurable.
  Hidden armies still occupy their tiles, type-three buildings occupy one tile,
  and defeated participants can leave traps and empty type-zero buildings.
  Player zero remains human and player one remains AI, including after defeat.
  The game adapter reconstructs process-local handles and timers. File
  replacement is staged and flushed. Ordinary `.dat` paths are rejected.
  The launcher save root is `%LOCALAPPDATA%\ClashHD\saves\world200\`.
- `src/world200/live_slots.py` stages slots 0 through 10 in an isolated
  working folder and collects completed saves. A v3 save includes 8,192
  bytes of native route state. A v2 save is translated on entry. Reopening
  and saving can replace the 16-byte name and rebuild per-process handles
  at army byte 721 and building byte 463.
- `src/world200/candidate.py` replays the original-to-parent byte records,
  verifies all World200 edits, reconstructs the parent from the manifest
  and checks the entry mode and seed against the actual image. The
  94-source parent inventory was refreshed after the in-memory issuer
  change at `dcdce48a`. A full local rebuild matched the 2,093,056-byte
  `543240de` parent and its original probe digest. Recipe v3 binds the 141
  sources of `d803d70d`. They include those 94 unchanged. Recipe v4 binds
  these 141 and the two source files of `2735900f`.

## Coordinate and format revision 2

Original-backed renderer, path producer/consumer and map-loader instructions
establish that native first coordinates are horizontal **X**, despite some
recovered names calling them rows. Native terrain addresses X first with Y
contiguous. The expanded source buffers use conventional row-major storage.

| Boundary | Explicit contract |
| --- | --- |
| Public coordinates | X = screen column, Y = screen row |
| Expanded terrain/occupancy/traps | Cell index `Y * 200 + X` |
| Expanded visibility | `player * 5000 + Y * 25 + X / 8`, bit `X % 8` |
| Native map-file layers | Cell index `X * 200 + Y` |
| Native army record | X WORD at `+0`, Y WORD at `+2` |
| Native building record | X BYTE at `+0`, Y BYTE at `+1` |
| Native waypoint | X BYTE, Y BYTE, cost WORD; last stored tuple is next |
| Generator manifest | `row = Y`, `column = X`; FAC sites emit X then Y |

`world200_generator_v2` transposes the map export, emits X/Y site facts, and
stamps screen-oriented castle foundations. Save container version 2 corrects
native entity/occupancy validation and rejects the earlier version rather than
silently reinterpreting it. Asymmetric fixtures exercise these boundaries;
square dimensions and mirrored starts alone do not detect a transposition.
The original instruction spans and hashes are retained in the source audit
record. See the candidate-specific hidden runs above for runtime evidence.

The v2 seed-13 example is `C:\ClashTests\world200-20261213\seed13-v2`.
The earlier `seed13` directory remains historical evidence and uses the old
coordinate representation. A generated occupancy buffer describes the expected
final entity placement. The native initializer starts with empty occupancy,
constructs entities through native routines, then compares the result.

## Inspect or generate scenario inputs

The inspection tool defaults to the original generator (v2). Add
`--landscape` for v4 or `--landscape v3` for the layout before it. The
commands work without a game installation.

```powershell
python -B tools/world200_scenario.py --seed 13
python -B tools/world200_scenario.py --seed 13 --landscape
```

For a given seed, v3 keeps both starting castles, army rosters and the twelve
sites at the v2 coordinates. Shared grid corners join grass to sand. A separate
seeded stream places woods, tree crowns and grass variants. The opposite side
receives the same movement terrain rotated through 180 degrees. A clear ring
around every site keeps all four foundation pieces together.

Generator v4 draws the ground on the 201x201 shared corners and looks up every
tile by its four corners, so woods, shores, sand, swamps and hills always close.
It chooses its own starts, armies and sites: they differ from v2 and v3 for the
same seed. The starts face each other across a river. In the first hundred seeds
they lie 78-102 cells apart along one axis and 22-66 along the other; the way
between them costs about half as much as in v3. Four bridges cross the river,
and all sites can also be reached without a bridge. Movement costs are equal
under a half turn; the pictures are not. No shrine and no port is placed.
`python -B tools/test_world200_landscape_v4.py --report 20` prints the shares
of each kind of ground, the ways between the starts and the generation time.

`python -B tools/test_world200_landscape.py --parent <local-parent>` also
executes the native movement callback for every admitted terrain selector
and starting unit type at two image bases. This optional test uses the
authenticated Complete HD parent. Tile 7 serves as the impassable control.

An explicit new external directory can retain independently generated inputs:

```powershell
python -B tools/world200_scenario.py --seed 13 --output-dir C:\ClashTests\world200-seed13
```

The parent directory must exist. The tool preserves existing destinations,
rejects checkout outputs and link/reparse parents, and observes the disk
reserve. It produces `world.map`, `scenario.fac` and `scenario.json`; the JSON
binds both inputs by hash and carries player, army and building specifications.
These are **scenario inputs, not a save or runnable game**. The map file alone
does not contain starting entities. Its native 200-stride envelope is 280,001
bytes, but the original loader imports only the first 100x100 cells.

### Native map import adapter

`src/world200/native_map_import.py` adds a source-only reference converter and
an emitted x86-32 import routine for the complete 280,001-byte native envelope:

| Native input | Bytes | Expanded destination |
| --- | ---: | --- |
| Terrain WORD layer | 80,000 | Terrain record WORD at +0 |
| Overlay WORD layer | 80,000 | Terrain record WORD at +2 |
| Road WORD layer | 80,000 | Terrain record WORD at +4 |
| Trap byte layer | 40,000 | Expanded trap byte |
| Theme | 1 | Returned as EAX = theme + 1 |

All native layers use X-major cell index `X * 200 + Y`; the expanded arrays
use row-major index `Y * 200 + X`. The importer walks one expanded Y row at a
time and transposes every layer. The two DWORD terrain timers remain zero.
Bank initialization leaves occupancy empty (`FFFF`) and all five visibility
planes hidden; this routine deliberately does not manufacture entities, fog,
rules facts or process-local handles.

Before changing the destination, the emitted routine checks the exact input
length, non-null and non-overflowing ranges, bank alignment, source/destination
non-overlap and every trap mask's five-player bit bound. Only after that
preflight does it initialize the complete bank and copy the four data layers.
It preserves the caller's registers, EFLAGS and stack. EAX returns zero on
rejection and theme + 1 on success.

The public CPU fixture executes the emitted x86 at two code bases and compares
the entire expanded bank against the independent Python reference:

```powershell
python -B tools/test_world200_native_map_import.py -v
```

This is still an uninstalled helper. Its caller must provide mapped,
immutable-for-the-call input, exclusively owned writable bank storage, and
quiescent consumers. It does not patch `Map_LoadFromFile`, change the native
100-cell importer, publish a playable session or establish native entity/fog
initialization. Those remain separate integration work.

## Native audit and remaining integration

`tools/world200_native_init_cpu.py --original C:\Clash\clash95.exe` executes
the authenticated original `Game_Init`, array-constructor loop and army
constructor in an x86 emulator. Its dependencies are pinned in
`tools/requirements-world200-cpu.txt`. At both preferred and relocated image
bases, a modeled successful allocation executes 500 actual constructors and a
modeled NULL allocator return executes none. The latter does not execute the
real allocation wrapper's failure path, which invokes a fatal-error handler.
Only the allocator return is modeled. The fixture checks all
500 path-count writes, stack/register behavior and unchanged unrelated bytes.
It does not prove allocation/free behavior, full native initialization or an
installed expanded-world bank. The complete local result is
`C:\ClashTests\world200-20261213\native-init-cpu.json`.

An appended allocation alone would leave new data stale: the native map reset
and load routes touch only the old state image. Ownership, pre-reset admission
revocation and post-reset initialization are mandatory before native hooks.
The tile renderer also reconstructs coordinates from the terrain pointer
relative to `gameData`; redirecting direct reads alone would leave that path
using the wrong base and its old 100-cell divisor.

### Expanded-bank lifecycle and native reset

The authored lifecycle controller exposes six operations. Every entry preserves
registers other than its EAX result, the caller stack and EFLAGS. Controller,
native owner and bank ranges must be aligned, non-overflowing and disjoint.
Numeric checks do not prove that the caller owns live, mapped allocations.

| Operation | Required state and effect |
| --- | --- |
| `initialize` | Accepts a fresh, zero-filled 32-byte controller only; it cannot reset a used generation. |
| `prepare` | Requires `EMPTY`, invalidates bank magic, increments generation, then publishes `PREPARING`. |
| `publish` | Requires the current owner/generation and all four initialized bank-header words; publishes `READY`. |
| `resolve` | Requires `READY`, the current handle and a valid bank header; returns the bank pointer. |
| `revoke` | Publishes `REVOKED` before clearing bank magic; accepts preparing, ready or already revoked bindings. |
| `detach` | Requires `REVOKED`; clears the binding and publishes `EMPTY`, retaining generation. Returns the pointer only once and never accesses bank memory. |

The controller must outlive every handle. Its address, the native owner and a
nonzero generation identify a binding. Generation exhaustion rejects a new
binding instead of wrapping. All operations run on one serialized owner thread;
consumers must be quiescent before mutation. A pointer already returned by
`resolve` cannot be revoked retrospectively. Direct bank-address routines do
not authenticate generation, so future native consumers must use the binding
contract and cannot retain cell pointers across resets or callbacks.

The original-backed lifecycle fixture executes the authenticated native reset
request and its actual memset closure, surrounded by explicitly sequenced
controller operations:

```powershell
python -B tools/world200_native_lifecycle_cpu.py --original C:\Clash\clash95.exe
```

All four cases passed at preferred and relocated image bases with the incoming
direction flag clear and set. Each case executed 256,603 original instructions
and 146,601 native writes, covering all 586,398 native-state bytes exactly once.
The reset never accessed the controller or expanded bank. The fixture verified
revocation before reset, single detach, complete bank reinitialization, and
generation 1 rejection after the same owner and bank addresses were rebound as
generation 2. Full payload, redzone, caller-frame and unchanged-image checks
passed, along with authored register/flag preservation and the native reset's
separate output contract. The CPU fixture supplies the ordering; no hook
or native allocator/free call is installed or executed by this test.

Native lifecycle review also identified four separate integration constraints:
the allocation wrapper's fatal failure path, a terrain importer without a full
reset, independent player-visibility initialization, and native loading that
reads into live state without checking the read result. A successful native
load return cannot establish transactional replacement. Native gameData
deallocation and complete alias/caller coverage remain unproven; there is no
validated free hook. The
[lifecycle checkpoint](../../reports/world200-bank-lifecycle-20261213.json)
records the current source identities and evidence limits.

### Windows-owned allocation and release

The storage adapter uses three existing imports from `KERNEL32.dll`, bound by
the exact original image and the import DLL, symbol and IAT RVA:

| Import | Preferred IAT VA | Call contract |
| --- | --- | --- |
| `GetCurrentThreadId` | `004EA4E8` | Establish and check the serialized owner thread. |
| `VirtualAlloc` | `004EA5DC` | `NULL, 705016, MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE`. |
| `VirtualFree` | `004EA5E0` | The exact returned allocation base, zero size, `MEM_RELEASE`. |

The bank's logical size remains 705,016 bytes. Windows rounds its reservation
to pages. Allocation failure returns NULL; release has a separate BOOL result.
The exact base and zero-size release contract is specified by Microsoft's
[VirtualAlloc](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-virtualalloc)
and [VirtualFree](https://learn.microsoft.com/en-us/windows/win32/api/memoryapi/nf-memoryapi-virtualfree)
documentation. The bank never belongs to the native CRT heap and must not be
passed to the game's allocator/free routines.

The owner record keeps an allocation receipt separate from the embedded
32-byte lifecycle descriptor. A valid-looking descriptor alone cannot authorize
deallocation. Four callable entries own this boundary:

| Entry | Behavior |
| --- | --- |
| `initialize` | Accepts fresh zero-filled wrapper storage and binds its owner thread. |
| `acquire` | Checks the current native owner, allocates, prepares, initializes and publishes empty bank storage; returns its generation. |
| `resolve` | Checks wrapper state, owner, generation, receipt and current `gameData` identity before returning the bank. |
| `release` | Checks the recorded handle and receipt, revokes, detaches and calls `VirtualFree`; reports success only after successful OS release. |

NULL allocation leaves generation unchanged. An owner change during allocation
prevents publication and triggers cleanup of the valid new receipt. Release can
retire the recorded old owner after the live `gameData` global changes; cleanup
does not depend on that global still naming the old owner. Generation survives
normal release, so reusing the same owner and bank addresses does not revive an
old handle.

Before a release call, the active receipt is consumed and the detached pointer
is retained as pending ownership. Successful release clears it. A failed
release returns failure, retains the pending pointer and faults the wrapper;
later acquisition and implicit release retries are blocked. No bank access is
allowed after the release call. Invalid numeric allocation results are rejected
without treating unrelated storage as owned memory.

The wrapper must be its sole state writer. All calls are serialized, and the
owner thread must outlive the wrapper: a thread ID is not a permanent lifetime
identity. The busy flag rejects reentry; it does not make concurrent consumers
safe. Caller-owned wrapper/native allocations must be live and mapped, consumers
must be quiescent during release, and old raw pointers must no longer be used.
Numeric bounds and known-overlap checks do not prove arbitrary memory provenance
or protect against a replaced OS import. The runtime import bindings and Windows
API contract are trusted prerequisites.

The opt-in original-backed storage fixture authenticates the imports and
executes the authored storage/lifecycle/bank code around the real native reset:

```powershell
python -B tools/world200_native_storage_cpu.py --original C:\Clash\clash95.exe
```

Its Windows API boundary is explicitly modeled. Original reset instructions
execute in the CPU emulator; the fixture does not establish actual Windows
allocation behavior, installed hooks or complete native reset/load coverage.
The [storage checkpoint](../../reports/world200-native-storage-20261213.json)
records the source identity, completed checks and remaining integration work.

### Original inventory and integration order

`tools/audit_world200_native.py` accepts only the supported original SHA-256
`500055d77d03d514e8d3168506bd10f67cd8569bcc450604ff8192f46cdaf3ae`.
Its optional decoder is pinned in `tools/requirements-world200-audit.txt`;
install that dependency in an isolated environment, not a shared interpreter.
The inventory reads the original without writing or starting it:

```powershell
python -B tools/audit_world200_native.py --original C:\Clash\clash95.exe
```

Use `--include-sites --output <new-external-path.json>` for the detailed local
review worklist. Keep detailed reverse-engineering output outside source control.

The 2026-12-13 original-backed inventory verified ten instruction witnesses
and six explicit entry intervals. It observed 1,891 absolute references to the
gameData global, 202 occupancy-offset matches and 50 terrain-stride matches.
These are review candidates, not a count of semantically proven map consumers.
Linear decoding encountered 22 undecodable bytes and does not resolve indirect
access, synthesized strides or reachable instruction boundaries. No native
consumer is accepted by the inventory.

There is no single shared native map accessor. Expanding one dimension check
or import loop would leave direct accesses addressing other game records.
The initial integration checklist below describes the unmodified parent.
The dedicated build uses a checked direct new-game entry and a private
save loader. Retail file import and campaign scripts remain outside it.

1. Storage ownership, initialization and cleanup beginning at `004011A0`;
   retain existing fixed-record offsets and own expanded arrays separately.
2. The complete `0044AE90` import/reset route, then every native and emitted HD
   terrain, occupancy, trap, visibility, selection and neighbor consumer.
3. `004147A0` path search, wrappers, bridge-corner formatting, army lifecycle
   and AI callers; translate the reference search/continuation contract into
   actual x86 integration with original-byte checks and CPU fixtures.
4. Minimap creation/content/fog/outline/dirty updates and clicks beginning at
   `0040D330`; install the scale-one contract consistently.
5. Save/load at `004443E0` and `00444490`, rules/handle reconstruction, isolated
   save routing, and transactional live-state replacement.
6. Bind the launcher selection to the exact candidate, probe and source
   closure. Keep `--map-size` inspection-only.

Each native edit must verify input SHA and old bytes, record VA/RVA/file offset,
and belong to a distinct validation-stage successor. Original-backed CPU
fixtures must distinguish executed native code from modeled callbacks. A full
consumer audit cannot be replaced by literal substitution or a report flag.

## Reviewed native and HD consumers

The optional consumer review adds **35 authenticated native spans** and
**15 Complete HD source obligations** to the literal inventory:

```powershell
python -B tools/audit_world200_native.py --original C:\Clash\clash95.exe --consumer-contracts
```

Use the existing `--include-sites --output <new-external-path.json>` options
to retain the full local worklist. Each native entry verifies its original
bytes by SHA-256, file-backed executable range and complete decoding. It
records the observed constraint and the change required before expansion.
The selected parent is `2735900f...`; all 143 source files in its declared
closure are authenticated before and after the review. Three of the layers
added since `543240de` test the map size: the camera conversion, the southern
frame fill and the minimap focus. The first two skip a 200x200 world on
purpose. World200 admits the third with last origins 171 and 184. Named source
functions also receive hashes of their complete physical lines, including decorators and
original line endings. Hashes bind the reviewed material, not its completeness.
Changing the parent or any bound source makes this optional review fail as
stale until it is reviewed again. The original inventory command is unchanged.

| Consumer | Verified constraint and integration consequence |
| --- | --- |
| Terrain import | All three WORD layers use native X-major file coordinates and fixed 100-cell destination columns. Each must translate to the expanded Y-major buffers. |
| Tile renderer | It recovers coordinates from `(tile_pointer-gameData)/14`, then divides by 100. Direct pointer redirection alone cannot preserve coordinates. |
| Occupancy and traps | Rendering, minimap and trap routines use native X-major indexing, including strides synthesized through shifts and additions. Trap query with player `-1` returns the complete mask; trap clear removes the whole byte. |
| Visibility | Native fog is at `gameData+140081+player*1423+X*13+Y//8`, bit `Y%8`. The expanded bank uses `player*5000+Y*25+X//8`, bit `X%8`. Reads, writes, reveal-all and neighbor classification need coordinated translation; player-record stride stays 1423. |
| Minimap | Native pixel painting contains a scale-one branch, but creation selects two or four and the HD outline rejects one. Backing, content, fog, cursor conversion and dirty updates remain separate obligations. |
| HD admission | Ordinary input, the private selected-army input copy, the army owner gate, army drawing, partial painting and minimap outline have separate limits. The bounded installer replaces some earlier gates; source membership alone does not identify the installed owner. |
| Native path segments | The 404-byte buffer and 100-waypoint limit are fixed record capacities and must remain intact. Bridge-corner terrain lookups need adaptation separately from the search. |
| Reset and persistence | Native reset and file I/O cover the fixed 586398-byte state. Expanded storage must be revoked, initialized or transactionally replaced with the native records. |
| Allocation failure | The native wrapper calls a fatal-error handler on NULL; its behavior is not a recoverable allocation API. Heap ownership and thread lifecycle require separate integration. |
| Other mutation routes | Terrain import at `0044AA70` omits the full reset, and player initialization at `0044AD60` clears embedded fog independently. Both need their own caller and lifetime review. |
| Load reconstruction | The native loader at `00444490` mutates live state without checking the read result. Returning one cannot authorize an expanded-bank publication. |

The catalog deliberately excludes the Classic-only terrain emitter from the
selected Complete HD obligations. Pure geometry oracles, overwritten gates,
the 100-pixel AP meter and tactical-field experiments are not additional active
adventure-array consumers. Complete HD still uses a 29-by-16 full-tile viewport;
those screen dimensions must not be changed to 200.

Original-backed CPU checks execute the renderer inverse slice and the complete
fog getter at both preferred and relocated image bases:

```powershell
python -B tools/world200_native_consumers_cpu.py --original C:\Clash\clash95.exe
```

All **244 cases** passed: 20 renderer cases and 224 visibility cases. They
cover asymmetric coordinates, all five player slots, set and clear fog bits,
opposite-valued transposed decoys, and negative/100/200 coordinates rejected
against modeled native 100-by-100 dimensions. Exact instruction execution,
read/write traces, register outputs, caller stack and image/heap canaries are
checked. Allocation, globals, visibility bytes and caller frames are fixture
setup; no native function call is substituted. The renderer case is a
mid-function slice, not a full draw. Neither fixture tests an expanded adapter.

The [consumer-review checkpoint](../../reports/world200-consumer-audit-20261213.json)
retains the earlier 31-span source identity and results. The
[lifecycle checkpoint](../../reports/world200-bank-lifecycle-20261213.json)
extends the catalog to 35 spans and 1,045 decoded instructions. The complete
literal inventory still contains 3,291 review sites: 131 lie inside the current
catalog spans and 3,160 lie outside.
These are navigation counts, not counts of accepted or rejected world accesses.
Native alias/caller coverage, actual emitted successor instructions and runtime
integration remain incomplete. **No larger-world candidate is admitted by this
review.**

## Verification

The [source and static-audit record](../../reports/world200-source-audit-20261213.json)
separates the implemented components from the incomplete native integration.

The thirteen `tools/test_world200_*.py` suites run in `tools/cloud_check.py --mode
cloud` without Capstone or original game inputs. They cover 100 fixed seeds,
row/column transposition, 99/100 and 127/128 boundaries, final tile 199,
indexes beyond 32,767, a long winding route, native path packing, continuation,
save corruption/truncation/failed replacement, and generated-input publication.
The symlink test skips explicitly when Windows disallows unprivileged symlinks.
The authored x86 bank, lifecycle and storage-owner tests require Unicorn; they run in the hosted HD CPU lane
and explicitly skip when that optional package is unavailable locally.
The consumer-review and CPU-authentication rejection suites also run in the
Linux and Windows HD source workflow, including the 17 lifecycle tests and four
native-lifecycle authentication/dependency tests. They use synthetic inputs only; public
CI does not read or download the original. The live parent-closure pin is
checked by the optional audit, rather than imposed on unrelated source changes
by the synthetic suite.

The storage-owner and native-storage authentication suites also run in that
matrix. Their public OS-call fixtures enforce argument/stack contracts and
failure/reentry behavior without an original game image. The original-backed
storage/reset command remains a separate local check with modeled OS services.

The hidden skirmishes above cover the AI playing across tile 99, automatic
combat, a resumed game with pending orders, an AI conquest and a separate
50-turn stress scenario. The launcher reproduced both the seed-13 new game
and day-51 seed-2390 resume image digests from the original executable.
Private slot 10 matched the day-51 snapshot, including both pending orders.
These prepare-only checks did not start a visible game.

Track human movement and conquest, far-edge building operations, minimap
interaction, castle and tactical battle returns separately. Inspect all four
frame edges and six map action cells. Physical input, visible composition and
stable promotion retain their own approval and evidence requirements.

### Play test with a hand-like mouse

`tools/world200_play/` plays the real game without a debugger. A test
`dinput.dll` hands the game relative mouse steps, buttons and single keys, so the
pointer takes the way a hand would take. Everything runs on a private desktop, no
Windows input is sent and nobody moves a real mouse. Where a step needs a prepared
situation, the tool writes it into the memory of its own game and the note says
`poke`.

```powershell
$env:CLASH_PLAY_HOME = 'C:\ClashTests\play'
$env:CLASH_PLAY_SESSION = '<a 200x200 session folder that the launcher has prepared>'
.\scripts\build\build_hand_input.ps1 -Out "$env:CLASH_PLAY_HOME\libraries"
python -B tools\world200_play\catalogue.py --exe <clash95_world200.exe>
```

The eight groups cover far marches, splitting and joining armies, traps, treasures,
buildings at the far edge, castles and their rooms, every menu, saving and
loading, both kinds of battle, computer turns over many days, the bottom edge of
the map, and what comes later in a game: a taken castle, a trained soldier and an
order over more than 100 cells. Every step ends with a verdict and a picture. A verdict needs the right
values in the game's memory, an undamaged frame and the six exact action buttons.
Group 7 compares the 200x200 game with the standard 1080p build (`--hd-exe`) and
also needs `CLASH_PLAY_ASSETS`, a folder with the game data.

On 26 December the [combined validation](../../reports/completehd-window-integration-1080-20261226.json)
resumed a v1 save on day 34 with v11 candidate `c952ff66`. The computer
attacked on day 35. The private mouse selected unit 8 at (1,3), ordered
(3,3) and verified that same unit there with 14 of its original 24 points.
All eight opposing units advanced. The player confirmed retreat and the map
returned at (29,22) on day 36. All four edges and six ordinary controls
matched the reference before and after combat. This run used the hidden
startup debugger and the catalogue's `lead_field` routine. Audio was off.

The [25 December record](../../reports/world200-mouse-unit-table-20261225.json)
reported 51 passing steps on `73cee21b83fe`. Its movement check accepted any
change of cell. It recorded (1,5) to (1,1) for a horizontal order. That
record demonstrates motion only. The driver now reads the live dimensions,
aims at tile centers, checks the selected unit and requires the requested
destination. The same limitation applies to earlier results from that check.

On 24 December 2026 all 51 steps of the first five groups worked on candidate
`967ed22ad775`. The [step record](../../reports/world200-mouse-castle-20261224.json) lists
them with their measured values.

The [record of recipe v8](../../reports/world200-mouse-20261224.json) has the same steps.


## Supplemental direct-call inventory — 14 December 2026

The original-bound supplemental inventory can be reproduced with GNU Binutils:

```powershell
python -B tools/audit_world200_transition_callers.py --original C:\Clash\clash95.exe
```

The [retained direct-call report](../../reports/world200-transition-callers-20261214.json)
records 23 direct callers of the full-reset transition at `0044AE90`, six
callers of player visibility initialization at `0044AD60`, three callers of
native load reconstruction at `00444490`, and one caller of `Game_Init` at
`004011A0`. The terrain-only importer at `0044AA70` has no direct CALL
reference in this disassembly. Its dispatch path therefore remains unresolved;
zero direct callers is not proof of no callers.

The tool authenticates the original SHA-256 and verifies each reported
near-CALL relative target against its five instruction bytes. This is a
supplemental candidate inventory, not a complete call graph: indirect calls,
jump tables, callbacks and data-driven dispatch are not resolved, and linear
disassembly can decode embedded data as instructions. Every callsite still
requires semantic review. No hook is admitted by this report.
