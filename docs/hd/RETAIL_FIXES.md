# Gameplay and save fixes for standard maps

The optional `complete_hd_retail_fixes_1080_v1` build uses the Complete HD
1920×1080 entry-footer candidate as its parent. It has a separate output
directory and shares the installation's normal save files. It leaves the
stable stage, automatic presets and large200 private slots alone.

## Try it

Back up the save folder first. In the automatic launcher, select 1920×1080
and check **Gameplay and save fixes (1080p)** for the session. Alternatively,
run one of these commands from the repository root. The first inspects the
selection. The second builds the candidate without starting the game.

```powershell
python -B src/launcher/run.py --retail-fixes --describe-plan
python -B src/launcher/run.py --retail-fixes --prepare
```

To play, use the checked option and **Play**. Uncheck it to return to the
usual rules. Use the same build throughout a campaign. Changes to movement,
random draws and AI choices can change the outcome of future turns.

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

Items 08 through 11 use inferred behavior. Original design intent is
unconfirmed. Movement uses the original terrain and diagonal costs and the
native backtracker. Road conversion can add steps. If the cheapest route
exceeds the native 97-step limit before or after conversion, retry the
original search once. A long journey can still require intermediate orders.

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

The first command needs no game. The second requires a matching local original
and Unicorn 2.1.4. It rebuilds the full patch chain, checks byte replay, and
executes selected x86 routines in memory. It simulates file operations,
redraws, input and selected engine calls. The routing matrix checks 58
roadless cases against Dijkstra and two capacity fallbacks with roads.
The save checks include rollback failures, an existing recovery directory,
cross-row clicks, failed reads and caller cleanup. No save files are written.

`src/patcher/retail_fixes.py` checks the original and parent identities,
expected instruction bytes and relocation coverage. The emitted candidate
metadata records each edit, address, offset, old and new bytes, and reason.
The new code and merged relocations live in the read-only executable
`.fix95` section. The Windows loader, interactive play, actual storage errors,
visual results and extended AI turns still need native validation.
