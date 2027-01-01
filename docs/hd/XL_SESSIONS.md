# Keeping 200 × 200 saves after play

The [skirmish launcher](LAUNCHER.md#how-to-play-a-200--200-map) keeps
completed games in `%LOCALAPPDATA%\ClashHD\saves\world200\`. The current
GUI and command line share the same collector. The in-game XL map selector
and switching between Standard and XL remain separate work.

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
