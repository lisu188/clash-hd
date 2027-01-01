# Two fixed five-seat XL landscapes

`src/world200/xl_generator.py` supplies source-only inputs for the integrated
game. It does not expose a menu entry or install the native constructor. The
new revision is `world200_xl_generator_v1`; its separate public save contract
is [version 4](XL_ROSTER.md). The older two-player generators retain their
frozen v2, v3 and landscape-v4 encodings.

## Catalog and interface

| Native map ID | Name | Seed DWORD | Geography |
| --- | --- | --- | --- |
| 20 | Valdoren XL | `0x56414C44` | Central lake and scattered wet ground |
| 21 | Kharadan XL | `0x4B484152` | Traversable central sand basin and more hills |

Both names contain eight ASCII bytes before ` XL`. Each native name record
occupies 13 bytes including zero padding. Neither base name occurs in the
installed original executable or the reviewed disassembly source. Pixel width
in the Polish, English and German picker still requires its own font check.

`CATALOG` contains immutable `MapEntry(map_id, name, seed)` records. `entry(id)`
accepts only integer IDs 20 and 21. `generate_layout(id)` returns an immutable
`Layout` with these fields:

| Field | Contract |
| --- | --- |
| `map_id`, `name`, `seed`, `generator_revision` | Exact catalog identity |
| `starts` | Five `(row, column)` pairs indexed by player seat |
| `castle_sites` | Ten `(row, column)` pairs, two near each seat |
| `terrain`, `overlay`, `roads` | Each 80,000 immutable bytes; row-major WORDs |
| `traps` | 40,000 zero bytes |
| `theme` | Integer zero |

The five castle anchors are `(28,100)`, `(77,169)`, `(155,143)`, `(155,57)`
and `(77,31)`, in seat order. Terrain never depends on which players join.
Each seat has the same 47-by-47 local landscape, including two unclaimed
castle sites, two treasures, two approach roads and an optional bridge.
The center and intervening landscape are independently drawn from the seed.
No stock map, map image or game artwork is copied into these inputs.

`Layout.to_world_buffers()` returns 560,000 row-major terrain bytes, all-empty
occupancy, zero traps and five empty fog planes. It creates no entities and
does not reveal a map. `Layout.to_map_bytes()` supplies the native X-major
280,001-byte envelope. Native consumers must transpose every cell layer and
translate `(row,column)` to `(X=column,Y=row)` explicitly.

`generate_world(map_id, players)` accepts exactly five immutable
`generator.PlayerStart` records. It returns an existing `GeneratedWorld` with
the new revision, selected players, and expected buildings and armies. Its
`to_world_buffers()` contains **expected final occupancy**, which must be
compared with the result of native construction; it must not be used as the
initial empty occupancy. The old `generator.generate_world(seed)` does not
accept the XL revision or silently generate a two-player substitute.

## Pre-construction checks

`normalize_players()` runs before terrain generation or native construction.
It requires ordered seat IDs 0–4, actual booleans for activity and controller,
difficulty 0–2, religion 0–1, two to five active players, and at least one active
human. Native names contain at most ten non-control bytes; the Python string
uses Latin-1 code points to preserve those bytes, not to choose the game's
localized encoding. Encode with `latin1`, terminate and pad to 11 bytes.

Active computers receive alternating religion 1, 0, 1, 0 in seat order.
Humans and closed seats do not advance that sequence. Their selected fields
remain intact. This matches the setup rule at `0x44D250`; it does not copy
the stock computer's stronger starting army.

Every active participant receives exactly the same human starting assets:

- One completed type-2 castle, 250 gold and 100 peasants.
- Garrison unit types `(17, 0)`.
- Four field stacks at deltas `(2,0)`, `(2,1)`, `(3,1)`, `(-1,2)` from the
  castle in `(row,column)` order, with unit types `(5,)`, `(1,9,1,15)`,
  `(17,9)`, and `(16,16,1,1,1,1,1,1)` respectively.

Castle IDs and army IDs are dense in active-seat order. For active ordinal
`k`, castle ID is `k` and army IDs are `4k` through `4k+3`. With seats 2, 4
and 5 active, owners are 1, 3 and 4 while castle IDs are 0, 1 and 2. Field
reinforcements form one temporary stack in the next column; the fourth field
stack forms it in the preceding column. The garrison's temporary cell is the
next column inside its future castle footprint. Native construction must free
that temporary stack before allocating the following permanent stack.

`participant_mask(players)` is the original five-seat mask for the v4 save
contract. Set the private mask and `W2X1` only after successful native setup.
Do not derive membership again from activity after an elimination. The native
constructor owns allocation, grouping, reveal, rules callbacks, camera setup
and a failure route that releases partial resources.

## Reproducible checks and measured limits

The [source report](../../reports/xl-generator-20270101.json) records layer
digests and complete ordinary-unit route matrices. Native-envelope digests:

| ID | SHA-256 |
| --- | --- |
| 20 | `48089320c5af08180b2bd85ad5a8db6070b6e9e6eeef2e0dfd31a911d6924b9d` |
| 21 | `c1062830cd7cf04c6f5c286dad2bf93316cc31ff80b71d99a8f2286937269c9d` |

The 12-method suite accepts exactly 6,742 of the 7,776 menu controller
combinations. It checks all 26 sets of active seats on both maps, including
nonconsecutive seats and seat five. With occupied castle cells removed,
every passable land cell, active field stack and expansion remains connected.
Terrain, corner joins, woods, shores, roads and all five three-piece bridges
pass the existing full landscape validator. Invalid names, types, assets,
seeds, axes and altered layers fail before native construction.

Each seat's two local expansion approaches cost 50 ordinary-unit movement
points; its local treasure approaches cost 76 and 35. With all five seats
active, nearest-opponent costs differ by less than six percent. These
measurements use eight-neighbor movement and the game's integer diagonal
factor, and treat all five starting castle footprints as blocked. They are
terrain route comparisons, not an AI simulation or a claim that every sparse
roster has equal distances to its remaining opponents. Foresters and highland
units have native terrain advantages; those cell costs are checked separately.

```powershell
python -B tools/test_world200_xl_generator.py -v
python -B tools/test_world200_xl_generator.py --parent <verified-81804ba8-parent> -v
```

The first command passed 11 methods with its explicit native-input skip. The
second passed all 12 using Capstone 5.0.6 and Unicorn 2.1.4. At image bases
`0x400000` and `0x2400000`, genuine native movement callbacks agreed for every
authored cell-selector triple and all seven opening unit types. The fixture
then loaded each complete transposed 200-by-200 terrain and checked every
seat's field cells, sites, treasures, road access and bridge cells. Terrain
remained byte-identical after those calls. This is native cell-cost execution
with synthetic runtime records; it does not run native route search,
constructors, AI turns, combat, saves or the game window.

The aggregate cloud run used a Python without PyPNG and failed its unrelated
existing surface fixture; every other lane passed. With the installed
dependency path, all 36 surface fixture methods passed. Keep that environment
failure distinct from generator results. Public-boundary, workflow-input and
repository-shape checks passed separately.

Native construction and its failure cases, actual gameplay for all supported
controllers, name rendering, integrated save/load, hidden composition and
input remain open integration work. Nothing here changes the protected stage
or establishes visible/manual acceptance.
