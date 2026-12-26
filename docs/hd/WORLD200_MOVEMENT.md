# Movement on the experimental 200×200 world

[200 × 200 map guide](WORLD200.md) · [Player setup](INSTALL.md) · [Engineering guides](README.md#engineering-guides)

This note covers the dedicated Complete HD World200 patch plan. The protected
stable stage and its retail 100×100 layout are unchanged.

## Search and native callers

`src/world200/native_costs.py` retains the movement profile at `00413920`
and tile cost callback at `00413F50`. Each search builds one profile for
the moving army, then asks the game for each of the 40,000 tile costs. The
terrain, occupancy and trap records are X-major. The tile at `(x,y)` is
record `200*x+y`, including `(199,199)` at index 39,999. A zero cost blocks
entry. The source starts at distance zero with its occupant still in place.

`src/world200/native_routes.py` replaces the search entry at `004147A0`
and keeps its 32-bit calling convention.

| Input or result | Location |
| --- | --- |
| Army slot, 0 to 499 | EAX |
| Start X and Y as integers | EDX, EBX |
| Destination X and Y as integers | ECX, [ESP+4] |
| Result | EAX holds a heap pointer to a 404-byte queue or zero on failure |
| Stack cleanup | The callee pops the destination Y with `ret 4` |

The search checks the source against the live army record. Tile coordinates
run from 0 to 199. Waypoints store unsigned X and Y bytes. The engine's
native movement profile, bridge flags and corner formatting remain in use.

Weighted search uses Dial's algorithm with 512 buckets. The largest diagonal
cost is `floor(255*23/16) = 366`. This makes a 512-entry circular window
sufficient, with one doubly linked entry per unsettled tile. Indices,
distances and predecessors are 32-bit. Scratch space begins at
`gameData+0x152000` and is transient. A second search cannot re-enter an
active one. Scanning 40,000 cells per query can affect turn time. Performance
on a complete game turn still needs runtime measurement.

## Queues and continuation

An army still owns its 404-byte queue at byte 316. A 32-bit count precedes
up to 100 reversed waypoints, each containing X, Y and a cumulative 16-bit
action point cost. A search packs at most 48 base steps. The native corner
formatter at `00414400` can insert one step per diagonal and rejects 98
entries. At most 96 formatted steps fit under that limit. The largest
unformatted segment costs 17,568 action points.

The game commits a pending destination only when it copies the corresponding
search result to the matching army queue. A path preview or AI query cannot
commit an order. On reaching a segment endpoint, `004105B1` requests a new
path using the current terrain, obstacles and original order kind. Success
re-enters the native action point check at `004104ED`. A failed replan
clears the order. The near-target wrappers remove the final step only from
the last segment. A second click compares the intended goal with the existing
order. AI distance queries at `00453E60` count full-route steps including
corners, cap reachable lengths at 999 and keep 1000 for unreachable targets.

The map painter reads the reversed queue at `004184E9`. Its first entry
supplies the destination cross. For a live long order the painter now uses
the same validated goal as the click handler. A display-only cost of FFFF
selects the deferred cross until the final segment. All footprint directions
still use the actual adjacent steps of the current segment. Future segments
can change on replanning and are not drawn in advance. The hook preserves
the queue, the descriptor and the real movement cost.

The persistent route section starts at `gameData+0x150000`. It holds 500
records of 16 bytes, followed by a little-endian 32-bit generation counter
at relative offset `0x1F40`. The remainder of the 8192-byte region is
reserved. An inactive record contains zeroes.

| Relative bytes | Meaning |
| --- | --- |
| 0 | 1 tile, 2 near tile, 3 building, 4 near building, 5 temple, 6 port |
| 1 | Army owner |
| 2–3 | Final X, Y |
| 4–5 | Current queue endpoint X, Y |
| 6 | Bridge flag, 0 or 1 |
| 7 | Reserved zero |
| 8–11 | Generation, positive and at most the global counter |
| 12–15 | Building slot 0 to 99 for kinds 3 and 4, zero otherwise |

An explicit stop, replacement, destruction or successful split or merge
retires the affected continuation. The live checks reject an empty army,
changed owner, mismatched queue endpoint or invalid generation. A building
handoff also verifies the target coordinates and occupied building slot.
A replacement using the very same slot and coordinates cannot be distinguished
from the original building using those fields alone. The generation counter
never wraps. At exhaustion only short orders can still be issued.

For a migrated v2 route with no queued steps, the unused final waypoint
at army offset 716 holds the one-shot `W2LQ` marker. The first waypoint's
X and Y at offsets 320 and 321 match the current position. Only a matching
pending handoff may refill this empty queue. Ordinary zero-count orders
stay cancelled.

## Evidence and limits

Run the authored checks with `python -B tools/test_world200_native_costs.py`
and `python -B tools/test_world200_native_routes.py`. Add
`--parent <local-Complete-HD-PE>` for the CPU fixtures. These require the
authenticated parent and the optional Unicorn dependency. The fixtures build
a candidate in memory and execute selected x86 paths at the preferred
and relocated image bases. Nothing launches the game or writes a game file.

The local cost fixture checks the native callback grid over 40,000 cells.
The movement fixture exercises a diagonal order to (199,199) with successive
grants of 17, 90 and 120 action points. It checks the stops at (17,17) and
(107,107), then arrival at (199,199) with 28 points left. A winding path
crosses 19,000 steps and 65,535 cumulative points. Other cases include an
unreachable target, stale or cancelled orders, building replacement and a
migrated empty handoff.

The CPU fixtures use synthetic game data. Allocation and deallocation are
modeled. The route fixture also substitutes cursor handling, selection
synchronization, audio, rules fact linking, minimap drawing and scrolling.
A simulated second-click comparison does not exercise the physical mouse.
A few AI entries do not establish the behavior of a complete AI turn.
Runtime save and reload, a full skirmish, frame composition, human input
and stable-stage promotion each require separate evidence.

The reverse-direction fixture uses an independent binary heap to check
the native search on a weighted grid of roads, open terrain and traps.
It verifies every step of the recovered trace from (199,197) to (3,37).
Temple and port cases also check the first handoff and restoration of the
terrain temporarily changed by their native wrappers.

## Edge probes

`src/world200/native_neighbors.py` runs after the plane edits. It checks
the two axes independently. A flat array bounds check alone would miss a
probe of (40,200) that accidentally reads (41,0). At an edge, an outside
visibility or hiding probe advances the original loop. For example, the
short reveal loop resumes at `00444258`. The two-row road probe skips
the Y−2 building test at Y=1 and still checks the road at Y=0. Placement
checks the whole footprint before reading it, checks the current tile for
traps, and restores the active side even on a trap. The exclusion ring
and port collection checks skip only their outside neighbors.

Run `python -B tools/test_world200_native_neighbors.py` with the same
optional `--parent` argument. The local fixture observes effective memory
addresses for corner and edge probes, including a 2×2 footprint starting
at (198,198). The expected radii use the native integer distance convention
at `00415E40` checked for squared values 0 through 128. It verifies the
last valid army and building slots and rejects 500 and 100 respectively.
The hiding test enters at the native scan and stops before speech and
redraw. The port landing test checks which cells the game reads when all
neighboring tiles are occupied. Reinforcement creation remains untested.

Run `python -B tools/test_world200_native_coverage.py` with the same
optional `--parent` argument. It records every access to the four large
planes while the installed code runs. The castle facts, the army search,
the harbour search and the ageing of the roads have to visit every cell.
Harbour pictures, the animations in the view, sight, traps, the exit of a
castle and the search for an enemy under its walls have to stay at their
place, also at the edges of the map. The unpatched parent has to fail the
same check.
