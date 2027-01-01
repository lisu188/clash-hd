# Original and XL maps in one game

The experimental 1920×1080 build keeps the original game menu, 20 original
maps and campaigns. Open **Multi player** for [Valdoren XL and Kharadan XL](XL_PICKER.md).
Both maps use 200×200 tiles. Valdoren is selected on first opening. Later
openings remember the last successful New Game until the process exits.
Keep the [dedicated World200 game](WORLD200.md) available for comparison.

The [native constructor](XL_START.md) uses the existing five player controls.
Each active seat starts with a castle, 250 gold, 100 peasants, a builder and
a peasant in the garrison and four field armies. Computer players retain the
original difficulty and turn rules. The two landscapes are fixed across
player choices. See [terrain generation and starts](XL_GENERATOR.md).

Use the **Standard** and **XL** headings in either Load dialog to choose
between two sets of ten rows. Saving always uses the current type. The
[session](XL_SESSIONS.md) keeps the live files separate until the game ends.
Standard files keep their DAT and FAC layout. New XL maps use [CHDSAV v4](XL_ROSTER.md)
to retain the original players even after elimination. Older two-player
World200 v2 and v3 saves keep their existing readers.

## Integrated candidate on 1 January 2027

The [builder](../../src/world200/xl_candidate.py) authenticates the original
and its Complete HD keyboard parent `81804ba8`. The stage is
`complete-hd-map-keys-1920x1080-xl-validation`. It keeps the original menu
startup and the existing E, Tab, Space, N, B, F5 and F9 bindings. It adds
no keyboard assignment. [Session flow](XL_FLOW.md) owns cleanup and retries.
After a failed XL minimap allocation, the final LoadGame result must be zero.
This result is independent of the original Standard return convention.

The first pinned image `234506770c0ec0614a197e02073f285ff4e90a64fb5648ba0bb478046139b41b`
is 3,364,352 bytes. It has 791 native edits spanning 6,670 parent bytes
(6,294 byte values change), five header records and two added sections.
Code with relocations occupies 142,848 file bytes. The two terrain planes
and persistent state occupy 1,128,448 file bytes. The loader supplies
zero-filled working space for game construction and save verification.

Run the public checks before the optional private check.

```powershell
python -B tools/test_xl_candidate.py -v
python -B tools/test_xl_candidate.py --original $original --parent $parent -v
```

Six checks passed with local inputs. They include forward and reverse
edit replay, startup preservation, both embedded landscapes, invalid image
rejection and native restore with successful and failed minimap creation
at two image bases. The CPU test models the allocator, files and rules.

The preceding development image `ab597ab7` was tested on a hidden desktop
with non-presenting DirectDraw, private input and x86 CDB. A Valdoren game
saved, loaded Standard and returned to the new XL save. A second session
started Kharadan with five players, saved in the same numbered row as a
Standard game, and loaded Standard, Valdoren, Kharadan, Valdoren, Standard
and Kharadan. All seven Play entries used one stack address and one window.
Both turn files round-tripped through the launcher collector. These runs
predate the failed-start choice recovery change. They establish neither
physical input nor final wrapper composition. The protected stage is unchanged.

On `23450677`, run `turn-5ff5fb` loaded the collected five-seat Kharadan
save from the main menu in a new process. All 798 records matched at
startup. E advanced to day two. Each computer moved its original armies
and created a fifth. Saving and surrendering showed the XL defeat notice
and restored the same menu window. New Game still opened on Valdoren.
The launcher collector decoded the day-two v4 file with all five original
seats, and repacking reproduced both private streams exactly. Ordinary
map frames matched all four edge bands and six action cells. The top
pull-down and shaded defeat dialog were checked separately.

## Layout check on 1 January 2027

`complete-hd-map-keys-1920x1080-xl-layout-validation` starts with
Complete HD `81804ba8`. The two shared edits extend and initialize the
game allocation. The fixed 586,398-byte prefix keeps the original player,
army and building offsets. There are 733 choices between original and
expanded code. Each one saves ECX, checks a separate mode word without
changing flags, restores ECX and executes complete instructions. The
reveal-all loop stays together so its two back edges land on the correct
instructions. The selector writes only data. It accepts 0 or 1 and leaves
the current choice intact on any other input.

The [builder](../../src/world200/xl_layout.py) authenticates the original,
parent and resulting image. Its local records include each replaced span
and both appended sections. The image is 2,210,304 bytes with SHA-256
`8c954190b4408e76679b74bbe7a0bf4eac4c027cce73a554eef6de5a290b5a96`.
The 735 native edits cover 6,322 parent bytes. Added instructions and
alignment occupy 45,979 bytes before the relocation table.

Run the public fixtures first. For the private comparison, supply the
installed original and the verified Complete HD keyboard build. Use
Capstone 5.0.6 and Unicorn 2.1.4 for that command.

```powershell
python -B tools/test_xl_layout.py
python -B tools/test_xl_layout.py --original $original --parent $parent --extended -v
```

The [40 local checks](../../tools/test_xl_layout.py) passed. On each of
the two image bases, 0x400000 and 0x2400000, one CPU instance visited a
100×100 map, a 200×200 map, then the original size again. The camera
clamped to (71, 84), (171, 184), then (71, 84). Each step matched the
corresponding Complete HD or World200 v16 fixture for register results,
flags, stack, terrain costs, temporary occupancy, player five's visibility
and the full game allocation. Mixed dimensions were rejected. A valid
map narrower or shorter than the viewport retained the original return
code of 2. Altering the occupancy displacement failed the image check.

The suite also checked 347 displaced transfers, replay back to the parent,
40,000-cell scans, orders, minimap and software drawing with synthetic
inputs. These are isolated CPU checks. Neither the choice of a map in
the menu nor the lifetime of a complete match was exercised here.
The protected stable stage is unchanged.

## Private save pairs

The [session marker](../../src/world200/xl_slots.py) binds one save to
one facts file. The two sets of ten numbered rows use different names
in a private `slots` directory. For example, Standard row 3 has
`s30.dat` and `s30.fac` in bank 0. Its next save goes to bank 1.
The same XL row uses `x30.bin` and `x30.fac` in bank 0. A new session
stages existing saves at generation 0. The generation's low bit selects
the bank. Slot 10 is reserved.

Each 52-byte `.ok` file contains the 16-byte label, `XLS1`, map type,
slot, generation, binary length and CRC32, facts length and CRC32, then
the CRC32 of the preceding 48 bytes. The integers are little-endian
32-bit values. The CRCs detect accidental mismatches. The launcher
still checks the game records. Neither public save format receives this
marker. Run `python -B tools/test_xl_slots.py` for the framing tests.

The [PE writer](../../src/world200/patch_plan.py) can reserve up to 8 MiB
of zero-filled working memory after the 4 MiB limit for initialized data.
It preserves the backing file size and the existing read/write, non-executable
permissions. The loader maps the extra bytes through the virtual section
size. No third section is needed.

The extended layout run now passes 42 checks. Reserving 1,299,611 bytes
for the largest private save and 4,194,305 bytes for facts, including one
byte each for detecting overlong inputs, kept the layout image at
2,210,304 bytes. Both test bases had zeros throughout the working area.
Rebuilding the [standalone v16 seed 13 image](../../reports/map-shortcuts-world200-20270101.json)
without those reservations reproduced all 4,117,504 bytes exactly.

The [native file routines](../../src/world200/xl_files.py) construct the
same four filenames as the [launcher](XL_SESSIONS.md) from the executable
path. They reject invalid rows, long paths and redirected slot directories.
A read requires the exact size measured on the same handle. The parser can
hold a read-only handle that excludes writes and deletion. A new file
requires an unused name and a complete write, flush and close.

`python -B tools/test_xl_files.py -v` checks the 160 paths, CRC32 against
zlib, read sharing and failures at open, seek, transfer, flush, delete and
close. Five tests passed with Unicorn 2.1.4. They model the Windows calls
and do not establish physical storage behavior. The save transaction and
native dialogs have separate checks.

## Interrupted saves and rejected loads

`complete-hd-map-keys-1920x1080-xl-pairs-validation` combines the verified
layout with [five save and restore hooks](../../src/world200/xl_pairs.py).
The CPU image is 2,219,520 bytes with SHA-256
`0376933c93e3c97f500f9464520c6590b0b7b89941a7795931ead2257b0bfe95`.
It is a local test fixture. It does not expose a launcher choice.

Generation zero denotes an unchanged input staged at launch. A first
save to a previously empty row starts at generation one in bank 1.
This matters on exit. The earlier writer tagged that save as zero,
so collection retained the run and reported a changed input instead of
publishing the new turn. A regression saves to empty Standard and XL rows,
collects both files and opens the results in a second private session.

The writer verifies the last committed pair before clearing the *other*
bank's marker. It writes the binary and asks the original game to serialize
its facts there. It checks both streams, flushes them, reads both back and
verifies a temporary marker before renaming it to `.ok`. A failed operation
leaves the previous generation available. The private directory belongs to
one running process. Competing launchers publish through the separate
[collection path](XL_SESSIONS.md).

Preflight checks the label, dimensions, mission, turn and view owners,
player fields, XL generation tag and original participants. It freezes the
marker before teardown. The loader requires that exact marker and checks
both streams again under the new layout. It reads the binary from memory
and holds a read-only handle on the facts until the native parser returns.
The loader never selects the next newest generation on a failed read.

```powershell
python -B tools/test_xl_pairs.py -v
python -B tools/test_xl_pairs.py --original $original --parent $parent -v
```

The full run exercises twelve tests. All 104 failed replacements, covering two
layouts and two image bases, retained the earlier turn both immediately
and in a fresh CPU instance. The optional run exercises the actual save
and reload bodies, including Standard camera conversion, native army scans
and object relinking calls. It checks loaded fog, five-seat order ownership,
legacy layouts, a second save after defeat and rejection before redraw.
File services and the rules engine are modeled. This does not demonstrate
physical storage failure, real Windows sharing, dialog interaction or
gameplay. The [session flow](XL_FLOW.md) and [picker](XL_PICKER.md) have
their own integration checks.

The separate saved-order check uses the same layout and pair image:

```powershell
python -B tools/test_xl_pair_orders.py -v
python -B tools/test_xl_pair_orders.py --original $original --parent $parent -v
```

Its source check validates the v2, v3 and v4 fixture framing. The optional
run adds eight CPU replays across the two image bases. A native order is
partially consumed, saved, framed in each public version and loaded after
a Standard save. Native movement crosses the restored queue's endpoint,
refills it and survives another save and Standard-to-XL load before reaching
the original destination. Final world planes, route bytes and the moving
army match uninterrupted execution with identical action-point grants.
Only the moving player's fog expands; the other four planes stay unchanged.
The v4 cohort retains all five original seats and setup facts after modeled
defeats of seats zero and two. The remaining order belongs to seat four's
army seven. A separate v2 empty-queue case consumes its one-time staging
marker and replans without a replacement order.

These [results](../../reports/xl-pair-orders-20270101.json) execute original
save, load and movement bodies with authored layout and route hooks. The
elimination history is synthetic, and allocation, file calls, rules and
presentation remain modeled. They do not prove native elimination, the
outer turn loop, Windows persistence or gameplay acceptance.

## Dialog decisions

The [native handlers](../../src/world200/xl_dialogs.py) keep the type
being browsed separate from the active world. The in-game dialogs start
on the active type. Save cannot switch views. A rejected load keeps the
selected row and the old match. A failed save leaves the title editable.
Both failures report the problem in the selected language. Only a
successful preflight queues a transition.

Load offers two controls above the list. Choosing Standard or XL clears
the selection and redraws all ten titles. Save shows just the current type.
The controls reuse a blank row of the game's own dialog and its selected
and unselected fonts. A click on a separator leaves the selection alone.
Changing rows cannot also confirm the new choice. Titles render literally,
including percent signs.

Run `python -B tools/test_xl_dialogs.py --original $original --parent $parent -v`.
Seven checks passed at both image bases. The tests exercise the original
OK handlers and input loops, including Load with only XL available, matching
labels in the same numbered row, canceling a view change, a failed save
rename and retry, tab edges, row boundaries and pointer restoration.
Without the control changes the first painted pixel missed row zero and
the XL tab left the previous selection unchanged. These are CPU checks
with modeled graphics and message callbacks. They do not measure text
clipping or demonstrate a visible window.
