# Expanded battle controls at the top and bottom edges

This guide covers the 1280×720 path. At 1920×1080 the
[Windows player build](INSTALL.md) places commands beside the field in
a centered window. Compare the [current battle results](RELEASE_1080P_200X200.md)
before applying any edge coordinates to a different size.

## Playable Classic 1280×720 successor

The launcher selects the Framed map with expanded battles at 1280×720.
Use `--battle-hd` for the separate Classic variant described here. Preparing
it builds the candidate and installs the user's local wrapper in its own
`battle/expanded_battle_edge_native_input_v1/1280x720` directory. The GUI
Play button or the CLI's explicit launch confirmation starts it.

```powershell
python -B src/launcher/run.py --battle-hd --describe-plan
python -B src/launcher/run.py --battle-hd --prepare
python -B src/launcher/run.py --battle-hd --launch --yes-launch
```

The [successor constructor](../../src/patcher/battle_hd_edge_input.py)
authenticates the original and the complete published edge-controls candidate.
It reinstates the two native-input hooks and both corresponding helpers from
the current expanded-battle predecessor. Every other byte of the edge-controls
candidate is preserved. The resulting executable has SHA-256
`d4c95f68f21396f4b818d3e8f077944a6715c424b870e04b6a1810b00c03af98`.
It retains the 17-column capacity, seven-row battlefield, game-drawn units,
native commands, map-return cleanup and separate top/bottom sidebar anchors.
The [20-column terrain renderer](TACTICAL_BATTLE_HD.md) has its own validation
scope. The selectable battle candidate supports 1280×720 only.

The [hidden lifecycle receipt](../../reports/battle-edge-input-hidden-20261204.json)
records the launcher-produced executable entering combat from slot zero,
showing both units, executing results and the post-free map-clear hook, and
returning to the calling army action and map poll. The hidden CDB fixture
forced input acquisition, test attack, retreat, results dismissal and a map
redraw. The non-presenting proxy exposed the physical and primary surfaces.

At the first presentation, the physical surface contained the battlefield and
upper statistics. At the first native command poll, the primary contained
all five lower controls. Their 12,222 opaque pixels matched the local
`GFX/BATTLE/BUTTONS.S32` artwork at the five expected origins. The top
control matched 3,892 of 4,050 pixels. Its differences occupied
`(1145,24)..(1172,29)`. After the forced map redraw the castle and units
returned. The primary still had black right/bottom areas and lacked the six
lower-right adventure controls. Ordinary battle input, the final wrapper
composition, and visual acceptance of the returned adventure map remain open.

## Framed map with the playable 1280×720 battle

The same-save comparison located the missing lower-right controls in Classic’s
ordinary layout. Its forced native map redraw before battle and the previous
tactical candidate’s forced native map redraw after battle matched in every
pixel right of x=639 and below y=479. Across the two primary surfaces, 4,867 of
921,600 indices differed. This comparison used the same saved game, map owner
and nonpresenting proxy.

The separate Framed battle recipe generates the source-owned map renderer after
the native battle code. It carries the 13 Framed map drawing and input hooks,
the original map sprites and six command descriptors, bounded-world paint and
input, and the repaired minimap intersection. The exact battle predecessor is
`d4c95f68f21396f4b818d3e8f077944a6715c424b870e04b6a1810b00c03af98`. The two
shared mouse hooks and their helpers retain the dedicated battle implementation.

The first arrangement preserved the preceding battle command-poll primary
pixel for pixel. Upon return, the adventure primary contained two exact
buttons, a complete right edge and the exact footer. Its software surface
contained four exact buttons. Result updates and final unit sprite draws occur
after the native GUI reload. The return repair hooks the final epilogue of
each graphical unit or building attack, checks ownership and reload state, and
redraws the active map controls and frame. Four border bands and the command
rectangle are presented separately, preserving primary tooltip pixels.
[Initial indexed comparison](../../reports/battle-framed-map-return-initial-20261204.json)

The corrected candidate is
`03d198d4e8d28c087f948467169b04e0a65a0334d1ed87d46d64840bf6a04ecc`.
The x86 debugger observed the graphical unit-attack epilogue, ordinary owner
admission, frame painting, command painting and presentation. At the first
map poll, **before the debugger requested a map update**, every checked pixel
of all four primary borders, the footer and all six adventure buttons matched
the original artwork. The subsequent map update retained six exact buttons.
Its primary showed the native 29×27 magnifying glass at (4,359). All 265
opaque cursor pixels matched the source, accounting for all 262 raw border
differences. The software surface retained exact border and footer pixels.
The early and later battle surfaces contain the gameplay units and terrain;
the five lower command buttons still match all 12,222 opaque source pixels.

The native route uses a private slot-zero save and debugger-controlled battle
entry, retreat and results callbacks. The building-attack epilogue has
source-only x86 coverage. Visible-wrapper output, physical-device input,
other saves and endurance remain separate qualifications.
[Corrected return metrics and capture hashes](../../reports/battle-framed-map-return-20261204.json)

The separate `expanded_battle_edge_controls_v1` recipe builds a 1280x720
successor to the existing expanded-battle experiment. Its stage is:

```text
gameplay-menu640-centered-map12-dynorigin-mapsurface-scrollclamp-presentbounds-minimapright-dynvswitch-castlecenter-all-battlehd-edgecontrols-validation
```

The previous experiment centered the whole native sidebar in the vertical
interval `[120,600)`. This successor follows the user's requested edge
anchoring: statistics and the top button start at the top edge; the five lower
commands stay at the bottom edge. Artwork and sprites retain native pixel size.
The battlefield keeps the inherited half-open bounds `(32,136)-(1120,584)`,
17-column capacity, seven real rows, camera bounds and combat rules. It is still
independent of the Complete HD and modalwidgets candidates.

## Composition and input contract

| Native sidebar source | Final destination | Purpose |
| --- | --- | --- |
| `(480,0)-(640,368)` | `(1120,0)-(1280,368)` | Top button, portraits and statistics |
| `(480,368)-(640,480)` | `(1120,608)-(1280,720)` | Bottom command backing |

Two 16-pixel native border strips continue the sidebar's left and right edges
through the intervening vertical interval. The middle of that gap remains
black and contains no descriptor or stat-hover target. Full frame construction
still clears the primary first, copies only frame/sidebar rectangles, and
mirrors the result to the allocated software surface. A stats refresh copies
only the top sidebar background; it cannot overwrite the battlefield, lower
commands or the gap.

The actual six 53-byte descriptors beginning at `00514B78` become:

| Index | Displayed origin | Original callback |
| --- | --- | --- |
| 0 | `(1138,610)` | `0042D4E0` |
| 1 | `(1201,610)` | `0042D3A0` |
| 2 | `(1138,641)` | `0042D5B0` |
| 3 | `(1138,672)` | `0042D670` |
| 4 | `(1201,641)` | `0042D560` |
| 5 | `(1145,0)` | `0042D6F0` |

Only their two coordinate fields change. Their native draw callback, click
callback, sprite indices, text, availability and other descriptor bytes stay
unchanged. Native `004191F0` drawing and `00419B80` hit testing read these same
fields. The descriptor-list dispatch at `0042E501` retains the original call;
there is no global mouse-coordinate rewrite affecting the battlefield.

Stat hover `0042E160`, icon draw/restore coordinates at `00514DA4`, native stats
`00430F80`, its present/cursor rectangle, and morale animation `00430E90` use
the top slice's native Y coordinates with the already widened X positions.
Shared result dialogs and battle teardown keep their earlier behavior.

## Source and binary integrity

`src/patcher/battle_hd_edge_controls.py` checks the original SHA and pinned
predecessor sources, reconstructs all 283 inherited patches, and requires the
unchanged expanded-battle SHA
`7d04fe9005515dad4e618df507103946265d7e2a6421287281c1fc5f112d1e47`.
The September 24 input repair changed the current expanded-battle output to
`0edef38dac3c5036c6012adde248bc57736273cc1bbcbb9fd05e5867a1946ca0`.
This edge recipe preserves its published predecessor and final output. A
private compatibility adapter first requires that exact current image, restores
the two complete 38-byte inherited input hooks, and clears only the new 53-byte
cursor-bounds and 81-byte relative-input helpers. Each edit checks its file
offset, RVA, VA and old bytes; the restored image must match the full `7d04fe90…`
SHA above. Unknown current images or incomplete restorations fail closed.
The manifest records these four current-to-frozen edits separately, then
replays all 283 original-to-frozen patch records to verify their contents.
The general patcher's current-stage installation guard remains unchanged.
Consequently this frozen edge candidate retains its historical input behavior;
it does not inherit the separate September 24 input repairs or their evidence.

The four battle dependency files (`battle_hd_hud.py`, `battle_hd_core.py`,
`battle_hd_layout.py` and
`battle_hd_section.py`) have two explicitly enumerated source identities:
the reviewed Windows CRLF source and corresponding LF source. Their complete bytes
were compared independently; removing only CRLF carriage returns reproduces
the Git blob exactly. No other source variation is accepted. The other three
dependencies keep a single exact identity. Verification hashes the actual
bytes without normalization, and the manifest records the actual observed
hash for each file. A mixed or changed source that matches neither identity
fails. Predecessor reconstruction and the exact candidate SHA remain required.

The successor appends one RX helper section using the checked PE extension
builder, preserving the eight inherited section headers and old relocation
table. Fifty-three explicit equal-length edits check their predecessor bytes:
the six descriptor coordinate pairs, six icon pairs, 31 native Y instructions,
eight trampoline Y immediates, and two complete helper prologues. The prologue
replacements tail-delegate to the new frame and stats helpers. No new mutable
state or gameplay/input API is added.

The manifest records every inherited patch and successor edit with file
offset, RVA, VA, old/new bytes and purpose. It retains exact sources, candidate
ancestry and loaded-probe identity. The generated read-only startup contract
checks the final bytes of every inherited patch, both generated code sections,
headers, descriptors and relevant native draw/input routines. It does not
supply an initial map route or an accepted runtime observation. Preserving old
HIGHLOW entries does not establish relocation completeness of the older
battle experiment; its preexisting relocation limitations remain separate.

## Reproduction and current verification

Prepare a new bundle with the dedicated builder, or use preflight to construct
it only in memory:

```powershell
python -B tools/build_battle_hd_edge_candidate.py --original C:/Clash/clash95.exe --preflight
python -B tools/build_battle_hd_edge_candidate.py --original C:/Clash/clash95.exe --output C:/ClashTests/battle-edge-validation/battle-edge-1280x720.exe
python -B tools/test_battle_hd_edge_controls.py --source-exe C:/Clash/clash95.exe --toolchain-path C:/ClashTests/battle-hd-tools/python --require-machine-tools -v
```

Outputs require a new absolute `.exe` path under `C:/ClashTests`, outside the
checkout; existing bundle members are never overwritten. The builder starts
no game or debugger. The old patcher/launcher stage choices remain unchanged.

The initial 2026-09-24 revision passed 15 focused fixtures without skips in
1.410 seconds. After integrating the separate input repairs, all 19 focused
fixtures passed without skips in 2.137 seconds. The four added fixtures verify
exact predecessor restoration and inherited metadata replay, and reject unknown
input, incorrect expected bytes, missing or altered restorations, and incomplete
hook inventories. The portable source-only invocation passed five tests and
skipped the original-backed class because its optional local inputs were absent.
Original-backed x86 fixtures executed the actual native descriptor draw/hit,
stat-hover, morale-animation and stats-present instruction paths. They verify
all six unchanged callback targets, descriptor drawing without scaling, three
cursor scales (0, 2 and 6), gap/boundary rejection, exact native copy rectangles,
register/stack/flags preservation, complete byte replay and relocation
preservation. The source compatibility fixtures exercise both enumerated EOL
forms, verify actual manifest hashes and unchanged candidate/probe bytes, and
reject non-EOL changes and unlisted mixed endings. Resource queries, input-query
results, rendering sinks and game
callbacks are explicitly stubbed in these CPU fixtures. They are not game,
artwork or natural/manual-input evidence.

The final in-memory preflight candidate SHA is
`26fa4f69095f8d47480b325e22c70bffb3f6c098760de04164ebd09fb93038e3`.
Fresh matching runtime and pixel evidence remains necessary: initial and
refreshed command artwork, top/bottom frame edges, all enabled commands and
hover regions, native entry/exit, the restored HD map, and final visible
composition. No old battle report is relabeled for this successor. The
September 19 capture's missing command artwork and failed hidden device reads
remain recorded. The protected stable stage, manual-input boundary and
promotion decision are unchanged.
