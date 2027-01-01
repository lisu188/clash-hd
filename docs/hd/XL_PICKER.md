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

All 13 checks passed with Unicorn 2.1.4 and the authenticated parent. The CPU
replay covers all 22 main-list selections and all 20 secondary selections in
each language. It executes the parent's list renderer and its three input
paths with drawing, sound and pointer callbacks modeled. Highlighting, row
coordinates, exact added labels, cancellation, remembered selection, scroll
limits and invalid values are checked separately. The original blank-row
sequence at top row 19 selects nonexistent Standard ID 20; the installed
secondary picker rejects that sequence and clamps the scroll to 9.

No Windows game, screen, physical input or actual drawing callback is used by
these checks. Rendered text fit, native controls, constructor behavior and a
complete integrated session still require hidden runtime validation. Raw
disassembly and any later captures remain outside the repository.
