# XL starting participants and saves

The experimental five-seat revision is `world200_xl_generator_v1`. Its public
save container is version 4. This source increment defines and tests the
container contract. It does not expose a new map, generate a playable world,
install native hooks, or change an existing standalone recipe. The separate
[XL generator](XL_GENERATOR.md) now supplies frozen landscapes and checked
opening records for integration; it does not install a game entry path.

## Why membership is explicit

The older World200 revisions know that seats 0 and 1 originally participated:
seat 0 is human and seat 1 is a computer. Their v2 and v3 readers allow a
defeated participant's `gameinfo` fact to be absent while retaining their
controller fields, historical traps and empty buildings. Those rules remain
unchanged. The regression fixture removes that fact after structurally
eliminating the computer and still round-trips both versions.

A five-seat reader cannot reuse that fixed two-seat assumption. Taking the
current active bits would discard eliminated players. Taking only the remaining
FAC `gameinfo` records would equate a missing eliminated-player record with a
seat that never joined. These fixed player fields are not an independent
starting-membership record:

| Field | Closed seat | Eliminated religious human |
| --- | --- | --- |
| Active, `+0` | 0 | Cleared to 0 |
| Name, `+4`, 11 bytes | Editable; need not be unique | Preserved |
| Camera, `+15/+19` | Not a membership flag | Saved live camera |
| Minimap shown, `+23` | 0 after reset | Can be 0 after Hide or Toggle |
| Human controller, `+27` | 1 after reset | Preserved as 1 |
| Difficulty, `+31` | 0 after reset | 0 for the menu's human choices |
| Religion, `+39` | 1 after reset | Preserved as 1 |

The source trace uses `PlayerRuntimeState_ResetDefaults` at `0x44AD60`, the
menu's temporary-record producer before `0x448217`, `MiniMap_ToggleVisibility`
at `0x40DD30`, `MiniMap_Hide` at `0x40DEA0`, and elimination at `0x450FD0`.
It was cross-checked against local `clash-disassembly` commit
`246966565c132d01715434079028c1496513e6be`. The synthetic fixture models those
field writes and demonstrates equal settings for the two histories. It is not
a recording of native execution. Exploration, prisoner and other runtime state
are not declared immutable roster metadata either; this contract does not infer
participation from their contents.

`Rules_LogMissionSetupInfo` at `0x451EC0` emits setup facts for initially active
players. The reviewed native elimination code does not retract those facts.
No observation here claims that an intact original-game writer naturally drops
them. The reason for v4 is to give the reader a separate, explicit membership
value against which missing or contradictory facts can be checked, without
tightening the old accepted formats or relying on incidental live state.

## Public v4 contract

`SaveSnapshot.participants` is an integer mask. Bits 0 through 4 identify the
seats that joined at setup. It must name two to five seats, including an original
human. It remains unchanged when activity changes. A later save may contain only
one active player. An empty active set is rejected, and both turn and view owners
must be active.

The canonical JSON header adds exactly one key, `participants`. The section
order is the existing v3 order:

```text
label, native_state, terrain, occupancy, traps, visibility, fac, native_routes
```

The native route book is required and remains 8,192 bytes. Its padding after the
generation counter stays zero, including the final eight bytes. The entire
container retains its existing digest, bounds and section checks. Version 4 is
accepted only with `world200_xl_generator_v1`; that revision cannot be mislabeled
as v2 or v3. Legacy revisions cannot carry the new participant mask.

For every original participant, including an eliminated one, the native
controller, difficulty, religion, camera and terminated name must be valid.
Every participant must have exactly one matching `gameinfo` fact. Closed seats
cannot own active armies, buildings, traps, schemes, destroyed-building events
or pending routes. Eliminated participants may retain historical traps, scheme
and destruction facts, and empty type-zero buildings; they may not retain live
armies, castles or garrisons. Unit owners and exact occupied footprints remain
checked independently of player numbering. Unknown FAC forms remain preserved;
this is not a full CLIPS semantic validator.

`native_route_summary(book, native, participants=mask)` admits an active owner
in any originally participating seat, including seat 5. Omitting that keyword
keeps the previous two-player contract. `validate_snapshot` supplies it from the
snapshot. A new revision with no explicit mask fails rather than falling back.

## Private transport reserved for the integrated builder

The following values are reserved for the native writer and `live_slots` reader.
This increment does not enable that transport. Their implementation and native
load gates must land before the integrated game can produce or load v4 saves.

| Value | Offset in route book | Offset in private `.bin` | Offset from game data |
| --- | --- | --- | --- |
| Original participant mask, little-endian DWORD | 8,184 | 1,299,602 | `0x150000 + 8184` |
| Layout tag `W2X1` | 8,188 | 1,299,606 | `0x150000 + 8188` |

The private binary stays 1,299,610 bytes: label 16; native prefix 586,398;
terrain 560,000; occupancy 80,000; traps 40,000; visibility 25,000; seed 4;
routes 8,192. The seed begins at 1,291,414 and the route book at 1,291,418.

Only `W2X1` interprets the preceding DWORD as a participant mask. A reader must
remove both private values before validating the public route book, restore the
new revision and pass the mask explicitly. The zero legacy tag and `W2G3`/`W2G4`
retain their old rules, including a zero preceding DWORD. Do not extend the
standalone native loader's accepted tags without adding the matching roster
checks. Set the mask from the successful starting roster; never derive it anew
from active flags during save or load.

## Checks and remaining evidence

Run the source fixtures:

```powershell
python -B tools/test_world200_xl_roster.py -v
python -B tools/test_world200_persistence.py -v
python -B tools/test_world200_live_slots.py -v
python -B tools/check-public-boundary.py
python -B tools/cloud_check.py --mode cloud
```

The 17-test XL suite includes the legacy omission, unchanged legacy encoding, sparse
seats, two humans and a computer, non-ASCII native name bytes, five distinct
visibility planes, a hidden army with an order owned by seat 5, eliminated-player
history, and rejected closed owners, missing facts, duplicate facts, changed
headers, public padding and inactive routes. It round-trips all 26 starting-seat
sets with mixed controllers and with every participating seat human. Its initial run failed all twelve
new-contract cases because the snapshot lacked explicit participants; the three
legacy/source cases passed. The implementation then passed those cases and the
private-offset contract check.

The public boundary check and all 48 source-only cloud lanes passed locally.
The preceding persistence suite ran 23 tests and the live-slot suite 27. The
Windows host lacks permission for unprivileged symlink fixtures; the cloud
command also reports its explicit private-input skips. The authenticated slot
CPU check below runs the supplied-parent lane separately.

The unchanged fixture digests are:

| Legacy fixture | SHA-256 |
| --- | --- |
| v2 reference | `b843911868e84819b46bc93b5e2d8e8ffe339010076faf6f375fcf051a8b9d8a` |
| v3 live, empty continuation book | `58b6ec91aed44a6d4e939512a313ac286c71f86636f17544830909c304df873a` |

The existing slot CPU suite also passed against the authenticated
`81804ba80e41eff45c5cb6ff0f6607306b1bddbf0494d85c3a45c27d2c2ce2ef`
parent at image bases `0x400000` and `0x900000`. It covers v2/v3 reference
endpoints, host staging, the emitted native load/save hooks, modeled file and
rules callbacks, and reconstructed images. It does not run the game or prove
live filesystem, AI or input behavior. Reproduce locally with:

```powershell
python -B tools/test_world200_slot_cpu.py --parent <verified-81804ba8-parent> -v
```

These are synthetic serialization and emulator results, not gameplay acceptance.
The integrated v4 writer, transactional pair publication,
and a hidden original-engine replay through elimination, save, reload, another
turn and save remain separate gates. The replay must compare the exact original
roster, every camera and fog plane, and the next order. The generator and menu
must remain unavailable until their own gates pass. Visible/manual evidence and
stable promotion remain separate.
