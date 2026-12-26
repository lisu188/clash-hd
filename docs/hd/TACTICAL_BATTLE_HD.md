# Tactical battle HD: horizontal viewport and edge controls

The [current 1080p launcher](INSTALL.md) uses a compact battle window.
The field and commands are centered together over the dimmed adventure map.
See [the 14- and 16-column checks](../../reports/completehd-battle-window-1080-20261226.json).
The September design below records an earlier approach to the controls.

On **2026-09-06**, the user selected: **“Use more screen width, keep crisp
native-size sprites, and anchor controls to the edges.”** This is the design
direction for a new validation stage. It is not stable-stage promotion.

The implemented [geometry model](../../src/patcher/framed_battle_viewport.py)
is currently **uninstalled**: it changes no game bytes. Its
[six focused fixture groups](../../tools/test_framed_battle_viewport.py) passed
on 2026-09-06. This document distinguishes that geometry and native source
inspection from the rendering, input, animation, and runtime work still needed.

## Geometry contract

Keep the field origin at `(32,16)`, with native `64×64` cells and **seven
actual arena rows**. Retain the battle's actual column count, which is at most
20. Define a separate visible-column count:

```text
visible_columns = min(world_columns, floor((width - 32 - 160) / 64))
max_scroll_x = world_columns - visible_columns
field = (32,16)..(31 + 64 * visible_columns,463), inclusive
```

| Resolution | Visible columns when the arena has 20 | Actual rows |
| --- | ---: | ---: |
| 640×480 | 7 | 7 |
| 800×600 / 802×602 | 9 | 7 |
| 1024×768 | 13 | 7 |
| 1280×720 / 1280×960 | 17 | 7 |
| 1920×1080 | 20 | 7 |

Whole cells avoid introducing partial-cell rendering in this first lane.
Space below the field and any gap before the HUD are decorative and inert;
they do not add combat rows or columns. Reject coordinates outside the exact
field rectangle **before** calculating an index into native battle arrays.
Clamp every scroll origin to `0..max_scroll_x`, including saved player views,
keyboard/drag movement, selected-unit centering, and ranged-attack centering.

The geometry model gives the 160-pixel HUD its own native backing. Its source
and destination rectangles are inclusive, with no scaling:

| Native HUD source | Destination | Purpose |
| --- | --- | --- |
| `(480,0)..(639,367)` | `(W-160,0)..(W-1,367)` | Top widget and unit statistics |
| `(480,368)..(639,479)` | `(W-160,H-112)..(W-1,H-1)` | Bottom command panel |

The intervening vertical gap has no native descriptor coordinates. Input maps
each admitted HUD slice back to its original coordinates; it must not pass
padding through to a widget. Native battle content reaches x623/624. Therefore
the proposed outer frame uses a **16-pixel right band**, 32-pixel left band,
and 16-pixel top/bottom bands. These are geometry contracts only. A source-pixel
composition recipe must still define edge and corner ownership. Painting the
ordinary map's 32-pixel right frame over the HUD would cover its content.

## Native source and byte observations

The inspection used the user's local `clash95.asm`, `clash95.c`, and executable
on 2026-09-06. The executable was read only and has SHA-256
`500055d77d03d514e8d3168506bd10f67cd8569bcc450604ff8192f46cdaf3ae`.
Decompiler names are hints; the register ABI, assembly, bytes, and asset headers
take precedence. No proprietary source or asset is added by this document.

The inspected 1024×768 framed modal-canvas candidate has SHA-256
`c09940fac48e903538dd3a35688efb5ca5a65edaa6ad42cf6c804ca1c008d18d`.
It still has the inherited centered battle presentation and input wrappers.
It is not a tactical HD candidate.

| Native boundary | Observed behavior and required expansion |
| --- | --- |
| `0042E9E0` battle runner | Allocates battle state at `[00532048]`. State `+800` is assigned 7 rows; `+804` is the actual column count inferred from arena data, up to 20. `+808/+812` are scroll X/Y. Do not enlarge the combat-world fields to represent viewport dimensions. |
| `00430C20` full redraw | Selects `[005202E0]` as `g_RenderDevice`. `00430C39` loads EDI=7, shared by **both** column and row loops. Replacing this one immediate would incorrectly expand rows. The X addition at `00430C4F` and Y addition at `00430C66` need separate treatment. |
| `0042FFB0` tile draw | Computes screen X/Y from world coordinates minus scroll, scaled by 64, plus `(32,16)`. Uses the current render device and per-cell clipping for layered artwork. Reuse native sprite scale and tile composition; do not enlarge the art. |
| `0042C0F0` visibility | Native X limit uses `ADD EBX,7` at `0042C104`; the separate Y limit remains seven rows. Visibility must match the new field for animation and selected-unit routing. |
| `00430B20` incremental redraw | X `ADD ESI,7` is at `00430B33`; Y's identical instruction is at `00430B46`. This path redraws a cell and copies/presents its native-size rectangle. Updating only full redraw would leave animated/newly changed columns stale. |
| `0042C840` pan/drag | Right-key X limit is at `0042C942`; drag X limit is at `0042CAA5`, followed by the old `world_columns-7` clamp. The corresponding Y limits stay unchanged. At `0042C870`, native mouse-to-cell conversion precedes an unchecked occupancy lookup: add field admission before that lookup, including on calls during movement animation. |
| `0042CB50` tactical hit | X `CMP EBP,7` is at `0042CBAA`; Y `CMP EAX,7` is at `0042CBB3`. The native division truncates signed values; explicit pixel bounds must precede division so pixels just left/above the field cannot become cell zero. |
| `00426E20` center on unit | Uses X minus 3 and clamps to `world_columns-7`; replace the X center/clamp together. Preserve Y behavior. |
| `00428880` shot animation | Has a separate midpoint-centering block with X minus 3 and `world_columns-7`. It does not exclusively use `00426E20`. The expanded visibility and this fallback centering must agree. |
| `0042E9E0` / `0042E3C0` saved player views | Initial player origins at state `+3934+2*player` use `world_columns-7`; turn entry restores them into `+808`. Normalize these origins against the current visible-column count. |

`00430C20` also clips and copies to the primary around the software cursor.
Its right exclusive bound is 480 and inclusive bound is 479. All matching X
copy/clip bounds must become the expanded field bounds, while 463 remains the
last field row. This includes the no-cursor-overlap copy branch at `00430E5E`;
changing only the tile loop would still present the original seven columns.

Do not perform a numeric search-and-replace for 640/480/7. For example,
`00426FC0` contains 640 as a combat-effectiveness threshold, not a viewport
dimension. Combat rules, formations, terrain arrays, and attack outcomes remain
outside this layout change.

## HUD ownership and native composition

The supported `minimum.res` contains LLRS member `GFX/BATTLE/FRAME.S32` at
offset **380010**, length **137759**, with SHA-256
`e169a8df7d3247dda1d5a96d408684eb154ea617ac4a209c2d3739cca6cdb9b4`.
The source inspection followed its directory and decoded sprites in memory;
it wrote no extracted asset. Sprites 0–3 have sizes `335×243`, `305×243`,
`335×237`, `305×237` and native placements `(0,0)`, `(335,0)`, `(0,243)`,
`(335,243)`. This is the battle frame, distinct from the ordinary map frame.

`0042E8B0` is the battle redraw owner. It draws frame pieces to the primary
`0051D4C0`, draws the command descriptors, calls `00430F80` and `00430C20`,
then applies the palette. The initial runner has its own frame-draw sequence.

`00430F80` is not already an isolated HUD renderer. It changes
`g_RenderDevice` to `[005202E0]`, redraws frame sprites 1 and 3 starting at
**x335**, draws statistics near x498–624, and copies/presents HUD content.
Widening the field while leaving these writes in place would damage newly
visible columns. `0042DEC0` additionally animates HUD overlays directly on the
primary, using coordinate pairs at `00514DA4`; `0042E160` checks fixed native
statistic-hover rectangles. Both belong in the HUD routing inventory.

The command list begins at `00514B78` and uses 53-byte descriptors:

| Descriptor VA | Native position | Callback | Proposed anchor |
| --- | --- | --- | --- |
| `00514B78` | `(498,370)` | `0042D4E0` | Right and bottom |
| `00514BAD` | `(561,370)` | `0042D3A0` | Right and bottom |
| `00514BE2` | `(498,401)` | `0042D5B0` | Right and bottom |
| `00514C17` | `(498,432)` | `0042D670` | Right and bottom |
| `00514C4C` | `(561,401)` | `0042D560` | Right and bottom |
| `00514C81` | `(505,0)` | `0042D6F0` | Right and top |

Apply `(W-640,H-480)` to the first five widgets and `(W-640,0)` to the last.
Rendering, hover, descriptor dispatch, and native callback coordinates must
use the same transform. Do not shift the whole list vertically.

The existing `0042F2F5` call targets centering wrapper `0051BA00`. That wrapper
copies E0's native 640×480 rectangle to the primary, clears E0, copies that
primary rectangle back into E0 at the centered offset, and presents. It runs
at the initial boundary, not every battle
update. An expanded stage must replace this behavior and preserve subsequent
native composition. Likewise, inherited input wrappers at `0051BAA0` and
`0051BAF0`, reached from `0042E4ED` and `0042E501`, subtract whole-screen
centering offsets; they are not suitable for the proposed field/HUD split.

Despite its decompiler name, `Render_FillRect 004024E0` is a rectangle-copy
boundary: EAX is source, EDX is destination, and a null surface resolves to the
primary. Existing field, HUD, cursor, and overlay calls must be classified by
ownership before installing any shared copy hook.

## Proposed validation implementation and evidence

Keep the expanded field on a correctly sized memory surface. Isolate native
HUD drawing in a real 640×480 backing with a 640-byte indexed pitch, then copy
the two admitted HUD slices to their edge anchors. A native HUD backing alone
is insufficient: scoped draw/copy routing must also cover primary-only frame
setup, descriptors, HUD animation, hover, and presentation. Preserve and restore
surface/render pointers and owner-thread identity across nested calls. The
castle canvas's lifetime and state must remain independent.

Reuse the existing checked assembler, relocation metadata, original SHA checks,
old-byte verification, explicit RX code/RW state separation, and synthetic x86
ABI fixtures. The existing PE builders authenticate specific input stages;
they do **not** automatically accept a new extension of the modal-canvas
candidate. A new builder needs exact reconstruction, hook/relocation checks,
and Windows image-admission verification for its own candidate. Do not bypass
their checks or silently reuse a stable-stage identifier.

Before claiming implementation, capture and authenticate the current battle
baseline, including the primary where battle chrome is composed. Then verify
the new candidate's complete field draw and presentation, right and bottom
controls, all four frame edges, and source-pixel native-size sprite geometry.
Exercise incremental animation beyond column seven, both scroll limits,
selected-unit and shot centering, turn-restored views, hover/callback routes,
and battle exit restoring the map. Geometry fixtures alone prove none of those
runtime claims.

Show actual screenshots during this work and label resolution, candidate,
capture path, bottom-right control result, and all four frame-edge results.
Hidden CDB/software evidence remains separate from final visible composition,
manual input, and promotion. Preserve the resolved historical battle
click-to-callback proof; it does not require reopening, and it does not prove
the new HD layout. Follow [AGENTS.md](../../AGENTS.md) for runtime approval and
original-executable protections. No stable promotion or automatic commit/push
is authorized by this design choice.

## Offline preparation on 2026-09-06

The pure `src/patcher/framed_battle_viewport.py` geometry and uninstalled
`src/patcher/framed_battle_coordinates.py` helpers have six passing fixture
groups each; the coordinate suite executes the emitted x86 with register,
flags, stack and memory-canary checks. No helper is installed in a candidate.

`tools/framed_battle_initial_probe.py` and `framed_battle_initial_trace.py`
prepare and validate one disclosed slot0 unit0/unit4 baseline. Their8/9
fixture groups pass. They support only the initial centered E0 software
capture, not primary composition or expanded battle acceptance. The new
`scripts/cdb/run_framed_battle_initial_capture.ps1` is still an untested host
draft and must not be executed yet.

The separate pure `tools/framed_primary_surface.py` helper has13 passing
fixture groups for paired primary/backend/COM/palette reads, native Lock
observations, source-pinned proxy identity and readable pixel bounds. It is
not integrated with a live host and establishes no runtime or visual result.
The latest user request shifted runtime work to the
[selected-army portrait diagnostic](UNIT_SELECTION_HD.md); tactical runtime
and expanded-layout implementation remain unfinished.

## Headless terrain rendering on 2026-12-04

`battle-terrain-viewport-validation` renders a selected local arena through
the emitted `draw_full` x86 adapter. It runs the original MAB dimension scan
at `0042EE32`, complete Tile routine at `0042FFB0`, indexed sprite routine
at `00402E80`, and rectangle transfer at `004024E0` in Unicorn. The 800-byte
MAB supplies the terrain indices. The caller supplies an empty unit/overlay
state, a cursor outside the field, validated S32 descriptors and two independent
emulated memory surfaces.

With the project's Python dependencies and Unicorn available, generate a
local PNG using a new filename in an existing external capture directory:

```powershell
python -B tools/render_battle_terrain_viewport.py --game-dir C:\Clash --arena FAJNE3.MAB --theme 1 --width 1920 --height 1080 --png C:\ClashCaptures\battle-terrain.png
python -B tools/check_battle_terrain_viewport.py --game-dir C:\Clash
```

The renderer checks both full surfaces against a separate S32 decoder. A
distinct padding value on the source surface catches transfers outside the
field. The displayed PNG uses the indexed primary output and the archive
`GFX/MAP.PAL` preview palette. The live attached palette, frame edges, HUD,
interactive input, active units, and game-owned surface lifetime still need
runtime evidence. The CLI writes its optional image locally and never
installs a candidate.

The [verification receipt](../../reports/battle-terrain-viewport-20261204.json)
records six complete renders and 588 native Tile calls. Retail maps exercised
14 and 16 columns, all three terrain themes, 800×600 at both scroll endpoints,
1920×1080, 2560×1440 and 3840×2160. An authored 20×7 map exercised the
maximum 140 cells at 1920×1080. The supplied `MAPS.RES` has 109 root MAB
entries. Of these, 106 have 16 occupied columns, two have 14, and one is empty.

## Framed 1920×1080 tactical gameplay

The separate `expanded_battle_framed_1080_v1` recipe installs a 20×7-capacity
native tactical viewport at (32,16), 64-pixel tiles, and a 160-pixel sidebar
at the right edge. The game supplies each arena's actual dimensions. The
unused area stays clear and rejects tactical cell input. Both the field and the
sidebar fit the 1920×1080 primary without scaling the sprites.

On December 4, 2026, the hidden x86 CDB run entered a genuine 16×7 battle from
slot 0, exercised a native battle command, retreated, acknowledged results and
returned to the adventure map. The original software primary showed both armies
and the stats sidebar. All four tactical borders and all 12,222 opaque pixels
across five lower command sprites matched the original artwork. The upper
command matched 3,892 of its 4,050 pixels, with differences in the 28×6 stats
overlay area. The first natural map poll restored all six actions, the footer,
and all four frame edges exactly. The next redraw produced the same primary.

The [source and capture receipt](../../reports/battle-framed-1080-20261204.json)
binds candidate `60b4b8f5c878e0ea79d85d86a9e61a3d2e044e25a7f81217cc600d808aefc4c2`
and probe `cb22babf4f6f2f502af0651aeebc1f4d90d85bb2b7dfab378d3eed8bab7ffd2b`.
The original executable and local captures are user-supplied. The forced native
callbacks establish this hidden route. Visible wrapper presentation, manual
mouse use, a full turn of combat and long-session endurance remain open.

Run the two source suites with `python -B -m unittest tools.test_battle_hd_1080_core tools.test_battle_hd_1080`.
With Unicorn available, the core suite exercises all 140 cells of an authored
20×7 arena and verifies the cursor boundaries. Setting
`CLASH_HD_BATTLE_1080_ORIGINAL` to an explicit local executable enables the
optional original-to-final replay test. The dedicated hidden runner and pixel
auditor are `tools/check_battle_1080_hidden.py` and `tools/audit_battle_1080.py`.

## Complete HD 1920×1080 tactical gameplay

The Complete HD recipe retains the adventure map, army and castle code from
the Complete HD profile. It installs the tactical drawer and its two private
state words in separate PE sections. On leaving battle, the original game
calls Complete HD's map redraw routines.

The first candidate reached retreat, results, the adventure map and the castle
school. Its primary surface showed an extra copy of terrain in the gap between
the battlefield and the commands. The v2 recipe restores the original physical
presentation call and two native input dispatch calls. With v2, the entire gap
was clear, the 16×7 arena and native controls were present, and the next two
map frames were identical. The school still showed the underlying map outside
its centered canvas on the primary surface.

The [initial capture](../../reports/battle-completehd-1080-initial-20261204.json),
[v2 capture](../../reports/battle-completehd-1080-native-present-20261204.json)
and [native dispatch checks](../../reports/battle-completehd-1080-dispatch-20261204.json)
identify the exact candidates, probes and evidence paths. The dispatch checks
exercise the first and last cell and exterior coordinates for three arena
widths, plus all six original command descriptors. They stop before command
side effects. The lifecycle capture uses debugger-selected callbacks on an
isolated saved game. Manual mouse input and full-turn combat need separate
validation.

The combined recipe `complete_hd_facilities_list_tactical_1080_v1` builds on
the Complete HD castle primary, Peasants controls and destination-list
repairs. It preserves 22 native castle hook sites and the five existing map,
modal, army and slot sections. The intermediate combination cleared all four
school margins after retreat. The final combination returned to the adventure
map with six exact action cells, its original footer and four frame edges.
The first Peasants primary then matched the original 640×480 raster centered
in the 1920×1080 display and the game's own cursor. The comparison covered all
2,073,600 pixels, including ten controls and seven quantity fields. The next
map redraw differed only at the two observed cursor positions.

The [school capture](../../reports/battle-completehd-facilities-school-20261204.json),
[final Peasants capture](../../reports/battle-completehd-facilities-list-peasants-20261204.json)
and [final native dispatch checks](../../reports/battle-completehd-facilities-list-dispatch-20261204.json)
identify the separate recipes and the source of each comparison. The
final executable SHA-256 begins `1a163630` and its initial-image probe
begins `96fb5640`. These captures end on the facility's first presentation.

On the [native AI victory route](../../reports/battle-completehd-ai-victory-20261204.json),
both original AI controllers played on the tactical field. The initial
one-group armies took four AI turns. The attacker survived, the defender's
last group was eliminated, and the original results function returned zero.
After both controller flags were restored, the adventure map recovered all
six action cells, its footer and four edges. Its natural and repeated frames
were pixel-identical. The original next-player function advanced player
zero to player one on day one. The harness placed the armies adjacent in
memory, asked the game to begin the fight and called next-player on return.
The game's AI controlled every tactical turn and determined the outcome.

### Returning from Peasants after a tactical battle

The 1920×1080 Complete HD mouse-repaired candidate `7b2cd099` kept all six
native command sprites on the adventure-map backing surface after Peasants,
but four were missing on the DirectDraw primary. Its
[castle-return measurements](../../reports/battle-completehd-mouse-castle-map-20261204.json)
preserve the failed primary comparison.

The separate `complete_hd_tactical_castle_panel_1080_v1` validation stage
(`31e2078d`) calls the existing adventure-map compositor when the game
releases the castle canvas. The compositor checks the map owner, rebuilds
the current command sprites and publishes the action rectangle. The original
four-band presenter runs afterward. The five-byte call and ten-byte
relative dispatcher use the previous stage's existing executable section.

The hidden run followed a tactical retreat through the results screen, map
and Peasants. The first facility primary matched the entire centered retail
screen and its cursor. The original callbacks incremented the first quantity
from zero to one and returned to the overview. The probe selected the native
overview exit. All six action cells reached the primary during the castle
return and stayed correct after four and five ordinary map redraws. Both
samples retained the original frame edges and footer. Their 51 changing
indices belong to consecutive frames 4 and 5 of the original castle flag
sprite at (344,284). The raw captures and live palette came from the private
software display path. [Facility measurements](../../reports/battle-completehd-castle-panel-peasants-20261204.json)
and [map return measurements](../../reports/battle-completehd-castle-panel-map-20261204.json).
