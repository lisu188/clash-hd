# Original New Game list with XL maps

`src/world200/xl_picker.py` prepares the original 1920×1080 New Game list
for the integrated Standard/XL build. It is an installer, not a playable
recipe. Install [the session flow](XL_FLOW.md) first so the picker can read
`xl_last_map`. No launcher option or protected stage changes here.

The main New Game dialog keeps its 20 original rows and appends **Valdoren XL**
and **Kharadan XL**, IDs 20 and 21. Their names are identical in Polish,
English and German. The original names stay in the game's own table. The
installer changes the name lookup and count without replacing the native
row renderer, font selection, list geometry, player controls or Start button.

On the first opening, ID 20 is highlighted with the list scrolled to row 11,
so both XL rows are visible. A later opening uses the flow's last successfully
started map. Both XL choices use the same final page; a Standard choice uses
`max(id - 10, 0)`. Canceling or selecting another row does not change the
remembered map. Failed starts and Load behavior are owned by the session flow.

An accepted XL Start keeps a private 60-byte copy of the five native controller
bytes and five 11-byte names. If layout selection or construction fails, the
next main-picker opening restores those fields once, after the original code
has reset controllers and assigned random names. Closed seats, both human
religion choices, computer difficulty and the exact native name bytes survive.
This does not change the remembered map: that still records successful New
Game setup only. The copy is not part of a save or a persistent launcher setting.

The flow's `xl_new_failed` outcome distinguishes a failed New Game from a later
failed Load after a successful start. Canceling, a successful New Game, and
opening again after the one-time restoration use the original defaults. The
native Start button already leaves invalid rosters in the current dialog:
without a human or two active players it changes neither choices nor names.
No recovery or snapshot is triggered by that rejected button press.

The shared secondary setup dialog retains IDs 0–19. Main dialog closure clears
the XL-picker flag before game setup, and secondary opening clears it again.
Its selection path therefore cannot hand an XL ID to the original constructor.
The list has 11 visible rows. Scrolling stops at top row 11 for the main dialog
and 9 for the secondary dialog. The final selection checks the absolute ID,
the current scroll range, and whether the ID belongs to that visible page.
Invalid values leave the prior selection intact.

## Verification on 1 January 2027

```powershell
python -B tools/test_world200_xl_picker.py -v
python -B tools/test_world200_xl_picker.py --parent $parent -v
```

The optional local parent must have SHA-256
`81804ba80e41eff45c5cb6ff0f6607306b1bddbf0494d85c3a45c27d2c2ce2ef`.
The test authenticates every displaced instruction, composes picker and flow
in RAM, and runs at preferred base `0x400000` and relocated base `0x2400000`.
Source-only checks run without the parent; original-backed tests are skipped.

All 15 checks passed with Unicorn 2.1.4 and the authenticated parent. The CPU
replay covers all 22 main-list selections and all 20 secondary selections in
each language. It executes the parent's list renderer and its three input
paths with drawing, sound and pointer callbacks modeled. Highlighting, row
coordinates, exact added labels, cancellation, remembered selection, scroll
limits and invalid values are checked separately. The original blank-row
sequence at top row 19 selects nonexistent Standard ID 20; the installed
secondary picker rejects that sequence and clamps the scroll to 9.

The failed-start regression composes the real flow and picker adapters, fails
the constructor or layout callback, then executes the original reopening
sequence from `0x447E92`. Native controller writes execute directly; memory
fill and randomized-name callbacks are modeled. Before the fix, the five
controller bytes reverted to `(3,0,2,1,5)` and the edited names disappeared.
Both image bases now preserve all 60 bytes for the first retry and restore
normal defaults on another opening. Success, Cancel and a later failed Load
do not revive the snapshot. Another test executes the original Start callback
at `0x448E10` for rejected and accepted rosters without changing their fields.

No Windows game, screen, physical input or actual drawing callback is used by
these checks. Rendered text fit, native controls, constructor behavior and a
complete integrated session still require hidden runtime validation. Raw
disassembly and any later captures remain outside the repository.
