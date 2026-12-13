# Generated 200x200 adventure worlds

## Current status

**The larger world cannot run in Clash95 yet.** The source components below
are implemented and covered by synthetic tests. There is no world200 patch
candidate, native initializer, launcher selection, or runtime acceptance.
The existing native 100-tile guards and protected stable stage remain intact.

The agreed first playable release is Complete HD 1920x1080, a generated
200x200 world, one human versus one AI, connected land, balanced starts,
native conquest victory, and HD-only saves. Existing campaigns are not
resized. Native capacities remain 500 armies, 10 units per army, 100 buildings,
and 12 garrison units per building. The parent recipe is
`src/patcher/battle_hd_complete_army.py` (`543240de...`).

## Implemented source components

- `src/world200/model.py`: explicit column/row coordinates and separate terrain,
  occupancy, trap and five-player visibility buffers. At 200x200 these occupy
  560,000, 80,000, 40,000 and 25,000 bytes respectively. Complete HD geometry
  provides a one-pixel-per-tile minimap in a 214x214 footprint. Its rectangles
  are half-open; native inclusive drawing primitives require conversion.
- `src/world200/native_bank.py`: position-independent x86 initialization and
  checked address routines for a caller-owned 705,016-byte bank. CPU fixtures
  execute the emitted code at two code bases, check full-buffer initialization,
  asymmetric coordinates, all five visibility slots, register/stack/flag
  preservation, invalid inputs and surrounding canaries. These primitives are
  not installed hooks. Their caller must prove allocation ownership and handle
  session reset/admission before any engine consumer can use them.
- `src/world200/pathfinding.py`: bounded wide-cost search supplied with a
  caller-owned movement-edge callback, plus 404-byte native path segments.
  Segments contain at most 100 waypoints and avoid the native FFFE/FFFF cost
  sentinels. Persistent destinations identify both army slot and incarnation;
  replacement, stop, destruction, ownership change and split/merge require
  lifecycle integration. This Python reference does not execute native movement
  rules, bridge handling, AI decisions or turn progression.
- `src/world200/generator.py`: versioned deterministic seeds, mirrored plain
  and desert terrain, twelve oriented castle foundations, two equal starting
  castles and eight field armies. Both competitors receive the native human
  starting package, including 250 gold and 100 peasants. Castle-site tile IDs
  are minimal metadata; no stock maps or artwork are bundled. Structural
  connectivity is not native movement-cost proof. Initial visibility, unit
  statistics, object handles and live rules must be established by the future
  native initializer.
- `src/world200/persistence.py`: a bounded, versioned `.chdsav` container holding
  the 16-byte label, fixed native records, expanded arrays, FAC, seed and route
  continuation. Exact section lengths, checksum and known entity/FAC references
  are checked before a snapshot is returned. Unknown native fields and FAC
  rules are preserved without semantic validation. Historical construction,
  completion, scheme and site facts are not rewritten to match current owners
  or terrain; native retraction is deferred and fact duplication is configurable.
  Hidden armies still occupy their tiles, type-three buildings occupy one tile,
  and defeated participants can leave traps and empty type-zero buildings.
  Player zero remains human and player one remains AI, including after defeat.
  The game adapter must
  reconstruct process-local handles and timers. File replacement is staged and
  flushed; ordinary `.dat` paths are rejected. The intended launcher save root
  is `%LOCALAPPDATA%\ClashHD\saves\world200\`, not the original save folder.

The HD container is a source contract, not an installed save/load feature.
No generated native-state image is manufactured from guessed defaults.

## Coordinate and format revision 2

Original-backed renderer, path producer/consumer and map-loader instructions
establish that native first coordinates are horizontal **X**, despite some
recovered names calling them rows. Native terrain addresses X first with Y
contiguous. The expanded source buffers use conventional row-major storage.

| Boundary | Explicit contract |
| --- | --- |
| Public coordinates | X = screen column, Y = screen row |
| Expanded terrain/occupancy/traps | Cell index `Y * 200 + X` |
| Expanded visibility | `player * 5000 + Y * 25 + X / 8`, bit `X % 8` |
| Native map-file layers | Cell index `X * 200 + Y` |
| Native army record | X WORD at `+0`, Y WORD at `+2` |
| Native building record | X BYTE at `+0`, Y BYTE at `+1` |
| Native waypoint | X BYTE, Y BYTE, cost WORD; last stored tuple is next |
| Generator manifest | `row = Y`, `column = X`; FAC sites emit X then Y |

`world200_generator_v2` transposes the map export, emits X/Y site facts, and
stamps screen-oriented castle foundations. Save container version 2 corrects
native entity/occupancy validation and rejects the earlier version rather than
silently reinterpreting it. Asymmetric fixtures exercise these boundaries;
square dimensions and mirrored starts alone do not detect a transposition.
The original instruction spans and hashes are retained in the source audit
record. Neither version has native runtime acceptance.

The current seed-13 example is `C:\ClashTests\world200-20261213\seed13-v2`.
The earlier `seed13` directory remains historical evidence and uses the old
coordinate representation. A generated occupancy buffer describes the expected
final entity placement. The future initializer must start with empty occupancy,
construct entities through adapted native routines, then compare the result.

## Inspect or generate scenario inputs

No game installation is needed for this command:

```powershell
python -B tools/world200_scenario.py --seed 13
```

An explicit new external directory can retain independently generated inputs:

```powershell
python -B tools/world200_scenario.py --seed 13 --output-dir C:\ClashTests\world200-seed13
```

The parent directory must exist. The tool preserves existing destinations,
rejects checkout outputs and link/reparse parents, and observes the disk
reserve. It produces `world.map`, `scenario.fac` and `scenario.json`; the JSON
binds both inputs by hash and carries player, army and building specifications.
These are **scenario inputs, not a save or runnable game**. The map file alone
does not contain starting entities. Its native 200-stride envelope is 280,001
bytes, but the original loader imports only the first 100x100 cells.

## Native audit and remaining integration

`tools/world200_native_init_cpu.py --original C:\Clash\clash95.exe` executes
the authenticated original `Game_Init`, array-constructor loop and army
constructor in an x86 emulator. Its dependencies are pinned in
`tools/requirements-world200-cpu.txt`. At both preferred and relocated image
bases, allocator success executes 500 actual constructors and allocator failure
executes none. Only the allocator return is modeled. The fixture checks all
500 path-count writes, stack/register behavior and unchanged unrelated bytes.
It does not prove allocation/free behavior, full native initialization or an
installed expanded-world bank. The complete local result is
`C:\ClashTests\world200-20261213\native-init-cpu.json`.

An appended allocation alone would leave new data stale: the native map reset
and load routes touch only the old state image. Ownership, pre-reset admission
revocation and post-reset initialization are mandatory before native hooks.
The tile renderer also reconstructs coordinates from the terrain pointer
relative to `gameData`; redirecting direct reads alone would leave that path
using the wrong base and its old 100-cell divisor.

`tools/audit_world200_native.py` accepts only the supported original SHA-256
`500055d77d03d514e8d3168506bd10f67cd8569bcc450604ff8192f46cdaf3ae`.
Its optional decoder is pinned in `tools/requirements-world200-audit.txt`;
install that dependency in an isolated environment, not a shared interpreter.
The inventory reads the original without writing or starting it:

```powershell
python -B tools/audit_world200_native.py --original C:\Clash\clash95.exe
```

Use `--include-sites --output <new-external-path.json>` for the detailed local
review worklist. Keep detailed reverse-engineering output outside source control.

The 2026-12-13 original-backed inventory verified ten instruction witnesses
and six explicit entry intervals. It observed 1,891 absolute references to the
gameData global, 202 occupancy-offset matches and 50 terrain-stride matches.
These are review candidates, not a count of semantically proven map consumers.
Linear decoding encountered 22 undecodable bytes and does not resolve indirect
access, synthesized strides or reachable instruction boundaries. No native
consumer is accepted by the inventory.

There is no single shared native map accessor. Expanding one dimension check
or import loop would leave direct accesses addressing other game records.
Native integration must cover these dependencies before a launcher option:

1. Storage ownership, initialization and cleanup beginning at `004011A0`;
   retain existing fixed-record offsets and own expanded arrays separately.
2. The complete `0044AE90` import/reset route, then every native and emitted HD
   terrain, occupancy, trap, visibility, selection and neighbor consumer.
3. `004147A0` path search, wrappers, bridge-corner formatting, army lifecycle
   and AI callers; translate the reference search/continuation contract into
   actual x86 integration with original-byte checks and CPU fixtures.
4. Minimap creation/content/fog/outline/dirty updates and clicks beginning at
   `0040D330`; install the scale-one contract consistently.
5. Save/load at `004443E0` and `00444490`, rules/handle reconstruction, isolated
   save routing, and transactional live-state replacement.
6. Only then add the planned `--world-mode large200`, seed/resume controls and
   GUI selection, package the exact candidate/probe/source closure, and execute
   hidden runtime acceptance. Keep `--map-size` inspection-only.

Each native edit must verify input SHA and old bytes, record VA/RVA/file offset,
and belong to a distinct validation-stage successor. Original-backed CPU
fixtures must distinguish executed native code from modeled callbacks. A full
consumer audit cannot be replaced by literal substitution or a report flag.

## Verification

The [source and static-audit record](../../reports/world200-source-audit-20261213.json)
separates the implemented components from the incomplete native integration.

The seven `tools/test_world200_*.py` suites run in `tools/cloud_check.py --mode
cloud` without Capstone or original game inputs. They cover 100 fixed seeds,
row/column transposition, 99/100 and 127/128 boundaries, final tile 199,
indexes beyond 32,767, a long winding route, native path packing, continuation,
save corruption/truncation/failed replacement, and generated-input publication.
The symlink test skips explicitly when Windows disallows unprivileged symlinks.
The authored x86 bank tests require Unicorn; they run in the hosted HD CPU lane
and explicitly skip when that optional package is unavailable locally.

Outstanding native acceptance includes initial visibility, ordinary movement
and AI beyond tile 99, far-edge buildings and combat, minimap input, castle and
battle returns, save/reload mid-route, one full skirmish through victory and a
separate 50-turn AI stress scenario. Inspect all four frame edges and six map
action cells. Hidden results do not establish physical input or visible
composition; visible sessions and stable promotion retain their own approval
and evidence requirements.
