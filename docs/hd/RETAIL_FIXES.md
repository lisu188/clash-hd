# Gameplay and save fixes for standard maps

The optional 1920×1080 build starts at the main menu. It applies the
version 5 fixes to the tactical window `de31739e` and uses a separate output
directory and shares the installation's normal save files. The automatic
1080p build `5dee95ea` centers the English **Campaign** label and dims
the map behind **Lead** and **Auto**. The optional gameplay build keeps
the earlier menu artwork and prompt. In both builds, **System** and **Map** stay at the
top left and **End Turn** at the top right. Use **W A S D**
or the arrow keys to scroll the adventure map. Press **E** by itself
to end one turn. Release it before the next press. Both builds also have
the [six other map shortcuts](LAUNCHER.md#adventure-map-shortcuts).
**F5** and **F9** open the usual dialogs. You still choose a slot and
confirm. The letters still enter text in the save dialog.
Enabling these fixes leaves the stable stage,
automatic presets and large200 private slots unchanged.

In both builds, the adventure map and battlefield accept orders as soon
as a single-player turn is ready. This also applies after a load or the
computer's turn. The game still asks whether to lead the battle and
whether to retreat. With two active humans the map and battle
announcements still wait for a click, even when the enemy is the computer.

## Try it

Back up the save folder first. Select 1920×1080 in the automatic launcher.
Open **Settings** → **Main settings** and check **Gameplay and save fixes (1080p)**.
Choose **Back to menu** and look for **1080p · Fixes on**. Alternatively,
run one of these commands from the repository root. The first inspects the
selection. The second builds the candidate without starting the game.

```powershell
python -B src/launcher/run.py --retail-fixes --describe-plan
python -B src/launcher/run.py --retail-fixes --prepare
```

Choose **Play** on the menu. The box starts unchecked each session.
Uncheck it in **Settings** to return to the usual rules. Use the same
build throughout a campaign. Changes to movement, random draws and AI
choices can change the outcome of future turns.

## What changes

| ID | Behavior in this build | First affected code (VA) |
| --- | --- | --- |
| 01 | Save and load use the painted rows. Separators ignore clicks. Changing rows cannot confirm a double-click. | `0x444F9C` |
| 02 | Stage both save files, check writes and closes, and report errors. Check the data read and facts load before entering play. | `0x44442F`, `0x4444C7` |
| 03 | Clamp castle satisfaction before storing the byte. Positive growth of 84 or 213 at full satisfaction leaves it at 100. | `0x43EF07` |
| 04 | Add fatigue before clamping. The Book of Plagues takes 78 fatigue to 100. | `0x41282E` |
| 05 | Check all twelve garrison slots in the three AI searches. Keep the original dispatch limits. | `0x455F46` |
| 06 | Give each temple or treasure entry exactly its configured number of draws. | `0x4401F2` |
| 07 | Delete at the end of a title leaves the title unchanged, even if it is blank. | `0x445165` |
| 08 | Use the two weakest distinct wall sections. At 20 and 100 health the unscaled defense is 60. | `0x41C43A` |
| 09 | Floor the melee attack multiplier at zero so an added unit cannot subtract allied attack. | `0x41C23C` |
| 10 | Search beyond the direct rectangle. A Peasant can take the 18-point detour in one order. | `0x414B2A` |
| 11 | Test the Y coordinate when applying the lower vertical bound to building effects. | `0x4165CE` |
| 12 | Clamp remaining wall strength to zero before storing it. A ram can no longer repair a wall or leave a destroyed gate closed. | `0x429A5C` |
| 13 | Include both ends of each axis in the army sight scan. Keep the existing distance test and map clipping. | `0x40F974`, `0x40F985` |

Items 08 through 11 and 13 use inferred behavior. Original design intent is
unconfirmed. Movement uses the original terrain and diagonal costs and the
native backtracker. Road conversion can add steps. If the cheapest route
exceeds the native 97-step limit before or after conversion, retry the
original search once. A long journey can still require intermediate orders.

## Unit behavior in version 2

The earlier optional build placed code in the last five records of the
unit table. The barracks scan all 40 slots and could offer IDs 37 to 39.
Version 2 inherits the existing Complete HD repair and verifies all 3,520
bytes against the original. The 35 populated records keep their ratings,
costs and requirements. The actual licence lists match the original in
both building modes, at all three technology levels and with four workshop
and smith combinations.

At the lowest wall tier, a fresh ram does 136 points of potential damage.
Subtracting this from 5 gave −131. Narrowing to a signed byte left 125.
The new code clamps before narrowing and still uses the normal destruction
path. Two Cannons, a Wizard and a ram take a section through 100, 65, 30,
5 and 0. The castle receives 0 after the battle.

On empty terrain away from the border, sight 3 now reveals 37 tiles
instead of 31. Sight 5 reveals 109 instead of 92. The original distance
test admits 105 and the existing gap filler adds four diagonals.
The extra tiles apply to all armies that use this scan. Ranged damage
retains the original formula. Its integer arithmetic ignores target
defence for stock units, and the intended balance is unknown.

## Save recovery

Each slot keeps its original `.dat` and `.fac` formats. The game first creates
an exclusive `save\N.tmp` directory for slot N, writes both files and closes
them. It parks the prior files there while installing the new pair. A failed
replacement attempts to put the old files back and leaves the dialog open.

An interruption between moves or a failed rollback can leave files in
different places. Stop the game and copy the whole save folder, including
the temporary directory, before recovery. Keep matching generations together.
`old.dat` and `old.fac` are previous versions. `new.dat` and `new.fac` can
be incomplete. Restore a known complete pair from backup if unsure. Existing
temporary directories block another overwrite of that slot.

The dialog checks that the data file reaches its expected last byte and the
facts file opens. A later read or parser failure stops entry into gameplay.
The native engine may already have torn down the previous running game.
There is no in-memory rollback or guarantee against power loss.

## Verification

```powershell
python -B tools/test_retail_fixes.py
python -B tools/verify_retail_fixes.py --original C:\Clash\clash95.exe
```

The first command needs no game. Install Unicorn to run the instruction tests.
The second requires a matching local original
and Unicorn 2.1.4. It rebuilds the full patch chain, checks byte replay, and
executes selected x86 routines in memory. It simulates file operations,
redraws, input and selected engine calls. The routing matrix checks 58
roadless cases against Dijkstra and two capacity fallbacks with roads.
The save checks include rollback failures, an existing recovery directory,
cross-row clicks, failed reads and caller cleanup. No save files are written.

The unit checks compare 24 recruitment lists, 1,200 gate strikes across
three wall tiers and four status levels, a low-AP refusal, the four-hit
wall sequence and 150 visibility scans. The latter cover three map sizes,
all four corners, mixed armies and repeat visits.

The parent candidate starts with `de31739e`. The patcher verifies all the
gameplay and save repairs against the version 2 executable SHA-256
`ede81a8481f99cf1beca6058852f0b377cf9aefe82c5721abe1cfd24b46d2e5a`.
It then installs eight checked map calls and the shared keyboard helpers.
It checks the resulting version 3 executable against SHA-256
`cf4b3ceb22d1011571f51ae21e4b9a4a78d6f5538acb64ea449295b98d40a3b3`.
Version 4 adds the End Turn shortcut at the same three sites as automatic
1080p and verifies the version 4 SHA-256
`d967678f7d7d1e6c1e00fdd6096155e63d417a8497766c0b1bc6e52fda088523`.
Version 5 adds the two announcement calls and their shared helper in
`src/patcher/retail_fixes_solo.py`. It verifies SHA-256
`6dfa1afae19bb5d3f5716f604bfb858f10b04395e372aa31b13c64784d759af8`.
The launcher adds two startup edits to skip the opening movies and keep
later movies enabled. It verifies the resulting `complete_hd_retail_menu_1080_v1`
build against SHA-256
`b5854e10d53c116744a5dcb2827885d74ce1dcf9d8e1f52d7bb24d2bfd33c6f9`.
The keyboard build `complete_hd_retail_hotkeys_1080_v1` adds four edits over this
menu build. The result must match SHA-256
`8b815acb6b22e4c596d68926f43445d694be07d3d0bbec7be28315ecc521dd8b`.
See the [map shortcut replay](../../reports/map-shortcuts-retail-fixes-20270101.json).
The launcher adds the [corner controls](../../reports/map-tabs-1080-20270101.json)
in `complete_hd_retail_tabs_1080_v1`. Its SHA-256 must match
`80224398b083e503371d3b809268de29cf9c1e001734c39a5a751a6e742ea2a4`.
The full stage ending in `-fix5-kb-validation` selects the keyboard build.
The full stage ending in `-fix5-ui-validation` selects the preceding menu build.
The full stages ending in `-box-fix4-validation` and `-box-fix5-validation`
still select the earlier versions. The original executable stays in place.

`src/patcher/retail_fixes.py` checks the original and parent identities,
expected instruction bytes and relocation coverage. The emitted candidate
metadata records each edit, address, offset, old and new bytes, and reason.
Gameplay repairs and merged relocations live in the read-only executable
`.fix95` section. The keyboard helpers use reserved space in the parent.
The version 2 Windows loader check matched 20,430 chunks before game entry.
See the [version 3 map replay](../../reports/map-wasd-retail-fixes-20270101.json),
[version 4 End Turn replay](../../reports/map-end-turn-retail-fixes-20270101.json)
and [version 5 turn replays](../../reports/solo-turns-retail-fixes-20270101.json)
for the hidden desktop results. Physical input, visible play, actual storage
errors and extended AI turns still need validation.
