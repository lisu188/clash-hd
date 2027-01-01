# Keeping 200 × 200 saves after play

The [skirmish launcher](LAUNCHER.md#how-to-play-a-200--200-map) keeps
completed games in `%LOCALAPPDATA%\ClashHD\saves\world200\`. The current
GUI and command line share the same collector. The experimental
[integrated game](LAUNCHER.md#standard-and-xl-in-one-game) uses the same
numbered XL files and stages Standard saves from your game folder.

## What the player sees

* Save to one of the ten ordinary rows. When resuming an existing, renamed
  or recovered `.chdsav`, the launcher uses private slot 10 to open it.
  An unexpected write to that private slot becomes a separate recovered
  save. It cannot replace `10.chdsav`.
* A changed, deleted or unreadable numbered save is left alone. Look for
  the new turn in **Resume** or open its `recovered-slot-…chdsav` file
  with **Other file…**. The numbered file remains the one in that row.
* If several earlier sessions contain turns for the same row, the launcher
  tries the newest valid turn for that row first. This comparison uses each
  completed save's own marker time. Saving later in another row gives that
  other row no priority here. Equal times use the session path as a tie break.
* If another launcher is still collecting after 30 seconds, the private
  session stays in place. A later start can try again.

## Preparing the integrated experiment

The [launcher adapter](../../src/launcher/xl_game.py) verifies the local
installation, the exact 1080p parent and the candidate digest. It replays
the recorded XL edits against the parent before writing an executable.
The local `xl-manifest.json` includes the source digests, symbols, offsets,
addresses and before/after bytes. Keep this file with the private build.

The game uses the installation as its working directory. Only the verified
candidate, wrapper, windowed INI, private saves and launch records belong
in the new session folder. The direct-start skirmish can reuse its verified
1080p parent cache. Both modes collect earlier inactive sessions before
staging numbered saves. The adapter starts no process. Run
`python -B tools/test_launcher_xl_game.py` for the synthetic deployment,
tampering and restart checks.

## Staging for the integrated experiment

The [session adapter](../../src/launcher/xl_sessions.py) places both
sets of ten rows in a fresh `slots` directory beside the running game.
Standard and XL can use the same label and row number. Each committed
pair starts in bank 0 at generation 0 with its own [marker](XL_MAPS.md#private-save-pairs).
The game can continue using these files across map switches. A second
staging attempt cannot replace them.

The launch record ties each row to the private directory, installation
save directory and HD profile. It distinguishes missing files from damaged
or unreadable entries. A pending Standard `N.tmp` folder, a lone file or
a hard link blocks the row. The original files stay untouched. Standard
staging checks file sizes and the game records described below. XL also uses
the public save validator.

### Standard DAT and FAC checks

The [record validator](../../src/world200/persistence.py) checks free games
and missions 0–19. It requires the same mission in both files and compares
the original player facts with player roles, intelligence and religion in
the DAT. The turn and view must belong to active players. It checks each
saved camera against the map dimensions, allowing native views close to
the edge. A Standard DAT still uses a 100-cell column stride on small maps.

The validator checks unit owners, building footprints, occupancy, queued
waypoints, terrain references, trap masks, ports and known fact references.
For example, a mission objective must refer to the current mission and a
valid player or building number. Historical events can refer to objects
that have since disappeared. The checks run both before staging and when
choosing a private bank, even if the private checksum matches.

Standard files have no shared generation marker. These checks cannot
prove that a DAT and FAC came from the same turn, or that the game's
rules engine will accept every fact. An inconsistent pair stays in its
original folder. Its row is unavailable for automatic replacement.

`read_slot` chooses the highest verified generation in that row. It reports
an interrupted write or a mismatched pair even when another generation
can be recovered. Within a row, moving an older file to a new date cannot
make it the current generation. The executable path must round-trip through
Windows ANSI and fit in 240 bytes so the game can construct the sibling
paths. Run `python -B tools/test_launcher_xl_sessions.py` for the synthetic
staging and interrupted-write fixtures. This adapter does not launch a game.

### Loading a copy into one row

The session adapter can use a renamed or recovered save for one launch.
Choose a Standard `.dat` alongside its matching `.fac`, or an XL
`.chdsav`, and a slot from 0 to 9. Slot 0 is the first row in the
selected Load view. The adapter checks the chosen files again immediately
before staging and stops if their contents changed.

The copy occupies that row only inside this game. Closing the game
without saving leaves the numbered original alone. Starting another
game uses the normal rows again. Saving to the same slot during play
can replace the numbered original after exit if it still matches the
preparation record. A damaged or changed original stays in place and
the new turn goes to a recovery file or folder.

### Publishing a Standard turn after exit

The [Standard collector](../../src/launcher/xl_standard.py) accepts a
completed private generation after the game exits. It can replace an
unchanged pair or fill a row that was empty at launch. If a pair was
skipped, changed or deleted, or a different writer holds `save\N.tmp`,
the launcher keeps the new turn separately. The recovery directory is
`%LOCALAPPDATA%\ClashHD\saves\standard\recovered-slot-N-<digest>\`.
It contains both `N.dat` and `N.fac`. Keep them together.

The collector verifies the new files before claiming `N.tmp`, the same
exclusive directory as the optional [retail save fix](RETAIL_FIXES.md).
It moves the old DAT out of view first, backs up the old FAC, installs
the new FAC and publishes the new DAT last. Both backups stay in place
until the collector has verified the new pair and recorded its receipt.
An ordinary write error triggers rollback. If the launcher stops during
the moves, the next collection can resume from each verified step.

Two separate files cannot appear atomically at the numbered destination.
After an interruption the row may be temporarily absent. Preserve the
private session and `N.tmp` until collection finishes. Another writer's
temporary folder or an unexpected change to the backups prevents the
launcher from taking control of those files. Run
`python -B tools/test_launcher_xl_standard.py` for synthetic process exits
at each move, failed writes, conflicts and recovery.

### Collection and retry for integrated sessions

The [combined collector](../../src/launcher/xl_collection.py) handles
Standard and XL rows independently under the same profile lock. It first
checks each run's original staging record. It chooses the newest completed
generation within each run, then compares those turns by the marker time
for that particular row and map type across the inactive runs. A later
Standard save cannot give an older XL save priority. The joint sweep
compares direct-start skirmish and integrated XL markers in the same
queue. Running the two collectors in sequence would favor whichever
format ran first, even if the other had a newer turn in that row.

An immutable receipt in the private `slots` directory identifies the run,
map type, row, generation, private pair and exact published contents.
Numbered and separately recovered copies have different receipts. If a
numbered copy changes or disappears before cleanup, the collector can
recover the private turn separately. It leaves the numbered path alone.
An interrupted newer bank is reported even if the earlier generation
was collected. The run stays available for inspection.

Run `python -B tools/test_launcher_xl_collection.py` for retries, two runs
with opposite save order in the same row, v2 and v4 saves, and interrupted
receipt writes. The launcher must check that a run is inactive before
passing it to the collector.

### Game lifetime and cleanup

Each integrated run has a separate directory under
`Candidates\xl-sessions\`. The [run manager](../../src/launcher/xl_runs.py)
binds `xl-run.json` to that directory, the installation, the save profile,
the original staging record and the deployed files. It tracks the launcher
and game by process number and creation time, and checks whether the executable
is still in use. A game can keep running after its launcher closes.

The checksummed launch record marks a new deployment as pending. The
launcher compares every program file and private row again just before
starting the game. A cancelled start can be discarded only when those
files still match. If a row changed before launch, the private copy stays
available for inspection. Recovery on a later start also skips that run.

The manager leaves `prepare-…` directories alone. It collects `play-…`
directories after exit, or on a later start if the launcher stopped early.
It checks the published copies again before removing a play directory.
Unexpected files, links, altered program files, an incomplete bank or a
failed receipt prevent automatic cleanup. Run
`python -B tools/test_launcher_xl_runs.py` for the process and ownership tests.
The child-process fixture waits on a pipe and never starts the game.

## How the launcher protects a completed turn

The operating system locks the empty `.world200.collection.lock` file
beside the save directory. Leave the file there. Exiting a process releases
its lock. The launcher holds this lock when staging inputs and when comparing,
publishing, verifying and recording completed turns. Startup recovery and
cleanup use the same lock. A game itself holds no collection lock during play.
Launchers built before this change and unrelated programs do not participate
in the lock. The checks still protect against changes observed at collection.

The collector reads earlier `W200SL01` session fingerprints. Once it keeps a
turn, it records a `W200SL02` receipt in that private session. A receipt
identifies each collected slot as numbered or recovered and records the
exact file digest. Unchanged staged inputs need no new copy. The public
`.chdsav` format and native slot layout stay the same.

A recovery name includes the slot and the SHA-256 digest of the encoded
turn. Both kinds of saves use a same-directory temporary file, an explicit
flush to disk and an atomic replacement. If collection stops before recording
a recovery, retrying checks the exact bytes at that name. A different file
there blocks publication and the private copy stays in place. Before removing
a play folder, the launcher checks the recorded copies again. It can recover
a missing copy from the private turn during the next sweep.

## Five-seat saves in private slots

The XL adapter writes the original participant mask to route-book bytes
8184–8187 and the tag `W2X1` to bytes 8188–8191. They fit inside the
existing 1,299,610-byte private slot. The adapter restores zero padding
in the public route book and validates the mask against the player records,
orders and facts before export. A player losing a match does not free
that player's original seat for another participant.

The older direct-start skirmish cannot load this revision. It leaves these
files out of its private slots and explains why in **Resume**. A new turn
written to the same numbered row is kept separately. The adapter alone
does not enable five-seat native play.

## Source checks

```powershell
python -B tools/test_world200_live_slots.py
python -B tools/test_world200_xl_roster.py
python -B tools/test_launcher_world200.py
```

The synthetic tests start a competing Python collector at the final numbered
replacement, exit a lock holder abruptly, interrupt a recovery receipt and
remove or change a copy before cleanup. They also cover two sessions with
opposite save order across two rows and an import alongside a managed
`10.chdsav`. They do not launch the game, validate the native overwrite
sequence or establish that a native binary and its facts came from the
same turn.
