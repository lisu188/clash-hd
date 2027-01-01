"""Authenticated semantic review of selected native and HD world consumers.

Verified source spans establish the constraints described here. They do not
establish complete consumer coverage, install hooks, or admit an expanded map.
"""

from __future__ import annotations

import ast
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path, PurePosixPath
import re

from src.patcher.pe_extension import inspect_pe
from src.world200.native_audit import authenticate_original, audit_original, decode_span


SCHEMA = "clash95_world200_consumer_review_v1"
ROOT = Path(__file__).resolve().parents[2]
PARENT_CANDIDATE_SHA256 = "81804ba80e41eff45c5cb6ff0f6607306b1bddbf0494d85c3a45c27d2c2ce2ef"
# The private issuer now reuses compiled code by exact input bytes and path.
# All 175 source identities here use the repository's recorded line endings.
# They include the 168 of the previously reviewed c25d216b parent, unchanged.
PARENT_SOURCE_CLOSURE_SHA256 = "b0575830476052d85236d243009f446674bd2ff041780b90adfe511715a5dde7"
DOMAINS = frozenset(("lifetime", "terrain", "occupancy", "traps", "visibility",
                     "pathfinding", "minimap", "persistence", "input", "rendering"))


@dataclass(frozen=True)
class NativeConsumer:
    name: str
    domains: tuple[str, ...]
    start_va: int
    end_va_exclusive: int
    original_span_sha256: str
    behavior: str
    expansion_obligation: str

    def __post_init__(self):
        _identity(self.name, self.domains, self.behavior, self.expansion_obligation)
        if (type(self.start_va) is not int or type(self.end_va_exclusive) is not int
                or not 0 <= self.start_va < self.end_va_exclusive <= 2**32):
            raise ValueError("invalid native consumer range")
        _digest(self.original_span_sha256)


@dataclass(frozen=True)
class SourceConsumer:
    name: str
    domains: tuple[str, ...]
    path: str
    symbol: str
    behavior: str
    expansion_obligation: str

    def __post_init__(self):
        _identity(self.name, self.domains, self.behavior, self.expansion_obligation)
        _relative_source(self.path)
        if not isinstance(self.symbol, str) or not re.fullmatch(r"[A-Za-z_]\w*", self.symbol):
            raise ValueError("invalid source consumer symbol")


def _digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise ValueError("invalid consumer SHA-256")
    return value


def _identity(name, domains, behavior, obligation):
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", name):
        raise ValueError("invalid consumer name")
    if (type(domains) is not tuple or not domains
            or any(not isinstance(domain, str) for domain in domains)
            or len(set(domains)) != len(domains)
            or any(domain not in DOMAINS for domain in domains)):
        raise ValueError("invalid consumer domains")
    if any(not isinstance(value, str) or not value.strip() for value in (behavior, obligation)):
        raise ValueError("consumer interpretation and obligation are required")


def _relative_source(path):
    if (not isinstance(path, str) or "\\" in path or ":" in path
            or not path.startswith(("src/patcher/", "tools/")) or not path.endswith(".py")):
        raise ValueError("invalid parent source path")
    parsed = PurePosixPath(path)
    if parsed.is_absolute() or ".." in parsed.parts or str(parsed) != path:
        raise ValueError("parent source path is not canonical")
    return parsed


NATIVE_CONSUMERS = (
    NativeConsumer("state_allocation", ("lifetime",), 0x4011A0, 0x4011E8,
                   "485f1e530ababc745c805698944848922ce1dd48868cc25292715b078e3a53e9",
                   "Requests 586398 bytes and constructs 500 army records at fixed offsets.",
                   "Keep fixed records stable; separately own expanded arrays and their failure/cleanup paths."),
    NativeConsumer("map_reset_request", ("lifetime",), 0x44AE9D, 0x44AEBA,
                   "c4693b2149ee94104f5f39661731a452026ce62ead59cc1911405be6f31375f8",
                   "Calls the native fill helper with gameData, zero, and 586398 bytes.",
                   "Revoke expanded-bank admission before reset and initialize the bank after reset."),
    NativeConsumer("map_base_import", ("terrain",), 0x44AF20, 0x44AF5E,
                   "c0ed521160ae6da452448aca360b147454950641d9fa5e3bc0b460bf42d4c0be",
                   "Copies base tile WORDs from 200-cell file columns into 100-cell native columns with 14-byte cells.",
                   "Import all 200x200 cells with explicit native X-major to expanded Y-major translation."),
    NativeConsumer("map_overlay_import", ("terrain",), 0x44AF80, 0x44AFBE,
                   "6bb11206bf807a9405cec2d75e67104f0dbf2bdedde48405e62ef81c70b009f0",
                   "Copies overlay WORDs into terrain cell offset 2 with the same native 100-cell limits.",
                   "Translate the overlay layer alongside the base layer and preserve empty-tile sentinels."),
    NativeConsumer("map_road_import", ("terrain",), 0x44AFE0, 0x44B021,
                   "27c3daa3748f81543529e76887dc5ff7d9f2fd5458ddd0aa7be973e01f3b49a8",
                   "Copies road WORDs into terrain cell offset 4 with the same native 100-cell limits.",
                   "Translate the road layer and review post-import native terrain reconstruction."),
    NativeConsumer("map_occupancy_traps_reset", ("occupancy", "traps", "lifetime"),
                   0x44B220, 0x44B274,
                   "5aece34b24351645e8393a018f1eb35ff3d09e0c13ed61ac1321b07c9cc5d0f1",
                   "Writes FFFF occupancy and zero traps over the fixed 100x100 native arrays.",
                   "Initialize all expanded cells; create native entities against empty occupancy before admission."),
    NativeConsumer("renderer_inverse_coordinates", ("terrain", "rendering"),
                   0x416865, 0x41689A,
                   "a33c29bf3c64c78d05b196d0cf86341d32c24616a068ca38ff5a92117f50b966",
                   "Recovers X and Y from (terrain_pointer - gameData) / 14 using divisor 100 and remainder.",
                   "Replace pointer-to-coordinate recovery as well as direct terrain accesses; expanded rows reverse the native quotient/remainder roles."),
    NativeConsumer("renderer_trap_lookup", ("traps", "rendering"), 0x416AE5, 0x416B0C,
                   "fa1c10b02adf670220d627e15beb1ab96959ba39decea12ed7962901dec72954",
                   "Reads traps from gameData + 576374 + X*100 + Y.",
                   "Use the expanded trap bank with Y*200+X and preserve native trap-bit meaning."),
    NativeConsumer("renderer_occupancy_lookup", ("occupancy", "rendering"),
                   0x416B5E, 0x416B88,
                   "2d890fd2db1c9d4f929976a5d137df5695ea7c5854fdd087a459e745e5dac53a",
                   "Synthesizes X*200 and reads a WORD at gameData + 556374 + X*200 + Y*2.",
                   "Redirect occupancy with Y*200+X; literal-stride searches alone cannot identify this arithmetic."),
    NativeConsumer("visibility_get", ("visibility",), 0x40F060, 0x40F0BF,
                   "b12fcb058365c575558b97f0c0bdd941e85b1cdc8d53ba5028307954fd8279dd",
                   "Reads player fog at gameData + 0x22331 + player*1423 + X*13 + Y//8, bit Y%8.",
                   "Translate to player*5000 + Y*25 + X//8, bit X%8; retain the fixed native player stride."),
    NativeConsumer("visibility_reveal_all", ("visibility", "minimap"), 0x40ED70, 0x40EDDF,
                   "52e37248044fedfe7826cf55ed5d489e5d5c60ca93427aa1f96f3af71699f721",
                   "Reveals 100 native columns using 13-byte fog columns and then requests minimap redraw.",
                   "Reveal the complete expanded player plane and update minimap content without changing unrelated player fields."),
    NativeConsumer("visibility_write", ("visibility",), 0x40EE20, 0x40EE58,
                   "d861fd7f0d6b2fc79e335d9f1bcbcbebd76b1784355f57a5699397c1975c99c0",
                   "Sets one native X-major fog bit for a selected player.",
                   "Use the same explicit coordinate and bit translation as the getter for every visibility writer."),
    NativeConsumer("path_distance_allocation", ("pathfinding",), 0x4148ED, 0x4148FC,
                   "9015811fd00543762418b05b656985e932777680b349e71af352bf6a47324d7a",
                   "Requests the 20000-byte native path-distance allocation.",
                   "Provide expanded wide-distance storage and review its indexing, initialization and lifetime together."),
    NativeConsumer("path_cost_allocation", ("pathfinding",), 0x41491E, 0x414938,
                   "f41d44f5be28950a71f65c77e77b3a1eec5b93dde3d3c32ac91881f020649a43",
                   "Requests a separate 65536-byte native cost allocation.",
                   "Preserve native movement costs and sentinels while replacing bounded search storage and route continuation."),
    NativeConsumer("save_state_write", ("persistence",), 0x444450, 0x444466,
                   "3d7c5925bd369da7e7814dcf2bf50dd42285d910fb6dfd4fc29753deba23bc87",
                   "Writes one 586398-byte gameData image through the native writer.",
                   "Route expanded sessions through the HD container, including arrays and route state, without changing ordinary saves."),
    NativeConsumer("load_state_read", ("persistence", "lifetime"), 0x4444CC, 0x4444E2,
                   "7cf6f75d76992fa4710603d40c5568f5cd54476cfd35b5d7b5c9c583130e3dfc",
                   "Reads one 586398-byte image into live gameData before native reconstruction.",
                   "Validate and stage native records plus expanded arrays before replacement; reconstruct runtime handles before admission."),
    NativeConsumer('visibility_neighbor_classification', ('visibility',), 0x40f0e3, 0x40f1a6,
                   '645d39de93b42166eeaa9b6b58f955db200dcb22e4ea1a6b004f8c62168d07d9',
                   "Builds an eight-neighbor visibility mask through calls to 0x40f060 at X/Y offsets -1, 0, +1. Native getter rejects coordinates outside the map.",
                   "Retain all eight-neighbor meanings and rejection at world edges; test asymmetric corners and 99/100 crossings. This span is the mask producer, not the full fog-overlay classifier."),
    NativeConsumer('minimap_creation_scale_1', ('minimap',), 0x40d334, 0x40d35d,
                   'f63e8d4df5a943dd376c093537790134d96f8828fe1ca409af0aed1d2adc0798',
                   "Selects minimap scale 2 for world area greater than 2500 and scale 4 otherwise.",
                   "Select scale one for World200 and bind backing size, origin and HD dimensions consistently; existing HD guards must separately admit the new world and scale."),
    NativeConsumer('minimap_creation_scale_2', ('minimap',), 0x40d35d, 0x40d3b6,
                   '5e810b807decfff64a5800299a606a12e848175f05a6b18bbd900a01ed7e33a6',
                   "Computes backing dimensions as world dimensions times scale plus 14 and anchors the original right edge at 608 with top 16.",
                   "Select scale one for World200 and bind backing size, origin and HD dimensions consistently; existing HD guards must separately admit the new world and scale."),
    NativeConsumer('minimap_terrain_cell', ('terrain', 'minimap'), 0x40d8e9, 0x40d92f,
                   '1b3a0a1d2c9dde2151d518891c99f0f04d66a23e65737a97d154246c0837a018',
                   "Synthesizes X*1400+Y*14 through shifts and adds, then reads the road/bridge WORD at terrain cell offset 4 for minimap color.",
                   "Replace the synthesized native addressing with the expanded terrain bank. This does not rely on a literal 1400 operand."),
    NativeConsumer('minimap_occupancy_cells_1', ('occupancy', 'minimap'), 0x40d951, 0x40d97b,
                   'ca89d27ce3772d8521572b4869ea7454457f0d418b13a630a05ca627df612e03',
                   "One of three minimap occupancy reads using gameData+556374+X*200+Y*2 before fixed-record ownership/visibility checks.",
                   "Redirect every occupancy read while retaining existing fixed army/building record capacities and ownership semantics."),
    NativeConsumer('minimap_occupancy_cells_2', ('occupancy', 'minimap'), 0x40d9bf, 0x40d9e2,
                   '4f33681eface6f734c3cca79cd220f200edb77500cf8d48457a7b2763fe534ff',
                   "One of three minimap occupancy reads using gameData+556374+X*200+Y*2 before fixed-record ownership/visibility checks.",
                   "Redirect every occupancy read while retaining existing fixed army/building record capacities and ownership semantics."),
    NativeConsumer('minimap_occupancy_cells_3', ('occupancy', 'minimap'), 0x40da19, 0x40da42,
                   'cbd6e7477e5a5f81296c32018dc2d613f60e0cfdf8ea072dc34d68aebea87d59',
                   "One of three minimap occupancy reads using gameData+556374+X*200+Y*2 before fixed-record ownership/visibility checks.",
                   "Redirect every occupancy read while retaining existing fixed army/building record capacities and ownership semantics."),
    NativeConsumer('minimap_visibility_and_scale_one_1', ('visibility', 'minimap'), 0x40da76, 0x40da8f,
                   '598feb912fb22421ef0a51929ece9e461b7fb0133ad228bfdc5131c9f7593a7b',
                   "Queries visibility through the native getter at 0x40F060 before minimap cell painting.",
                   "The scale one pixel path exists, but does not establish a safe expanded minimap: creation, terrain, occupancy, fog, outline, dirty rectangles and cursor transforms remain separate obligations."),
    NativeConsumer('minimap_visibility_and_scale_one_2', ('visibility', 'minimap'), 0x40da8f, 0x40dab6,
                   '084eb0080187c6d5a43cb9aa6b4b6421cb6cd9c36ed647a11b9cf69627f546af',
                   "An existing native scale-one branch writes one pixel at (X+7,Y+7) into the backing surface.",
                   "The scale one pixel path exists, but does not establish a safe expanded minimap: creation, terrain, occupancy, fog, outline, dirty rectangles and cursor transforms remain separate obligations."),
    NativeConsumer('minimap_cursor_to_scroll', ('input', 'minimap'), 0x40dc10, 0x40dd2b,
                   'efc84e280a1845d15f51687db427964017c8d1ba8e3c8b40adcf7964303bb576',
                   "Transforms native mouse accumulators by their device shift, subtracts minimap origin and 7, divides by scale, then uses original 9-column/7-row scroll clamps before redraw.",
                   "Use HD viewport dimensions and scale one with both clamp paths covered; bound click coordinates and preserve native redraw semantics. Current emitted HD successors are separate source obligations."),
    NativeConsumer('traps_query', ('traps',), 0x42b730, 0x42b76e,
                   'a27da57528ef8669e5183888470d87d91604f70019452fc3930af49543c8bd04',
                   "Reads gameData+576374+X*100+Y. Player -1 returns the entire byte; other player values return the matching bit mask. The function itself has no coordinate bounds check.",
                   "Redirect to the expanded trap array while preserving the all-owner sentinel and return-value convention; prove coordinate/player validation at adapter boundary."),
    NativeConsumer('traps_clear', ('traps',), 0x42b680, 0x42b696,
                   '392e56f7957a3e8a2b6bbba3c8910218dd0b45ac702fcc1711c5bbdaaa54b243',
                   "Writes zero to gameData+576374+X*100+Y without local coordinate checks.",
                   "Clear the expanded cell and prove valid coordinates before entry; do not confuse this byte clear with clearing one owner bit."),
    NativeConsumer('traps_create_mask', ('traps',), 0x42b581, 0x42b5bf,
                   '221b89dc6c9f6d2be39d54e6956fc2312796d829326f4e55da39180d8bf496de',
                   "Computes X*100 and writes one owner-bit byte into the native trap array, deriving the owner from a fixed 725-byte army record.",
                   "Redirect only the trap storage calculation; retain army-record layout, ownership semantics, and surrounding placement/recruitment lifecycle."),
    NativeConsumer('path_bridge_neighbor_terrain', ('pathfinding', 'terrain'), 0x4144c8, 0x41455b,
                   '77969ac435fb466eaa9aaca7388df9cec603f9d32f4ce9e5e445a0ce8006e9a3',
                   "Reads road/bridge overlay WORDs at native terrain X*1400+Y*14+4 for queued waypoints and diagonal corner combinations.",
                   "Adapt all cross-coordinate terrain lookups used in bridge-corner generation; movement search alone does not close this path. Preserve waypoint ordering and native movement-cost callbacks."),
    NativeConsumer('path_bridge_segment_capacity', ('pathfinding',), 0x414420, 0x41445b,
                   'edc4abf27d876b9df9e87d70a27f906333643682e7bfbf6878ecab4147dd55b1',
                   "Allocates 404 bytes for a native path segment and compares its waypoint count against 100. This 100 is a segment capacity, not a world-axis limit.",
                   "Keep the native 404-byte segment contract and 100-waypoint limit; continue long routes through the separate World200 continuation adapter instead of replacing this constant."),
    NativeConsumer("allocation_wrapper_failure", ("lifetime",), 0x461C00, 0x461C6F,
                   "0c6970c804420d173f373df153f265e17c6e57e3073241b4d89030b1add64f38",
                   "Calls the underlying allocator at 0x473FF0; a null result invokes the native fatal-error handler at 0x401D90 and a CRT exit fallback.",
                   "Do not treat this wrapper as a recoverable nullable allocation API. Bind a suitable allocator and its real heap/thread lifecycle before adding native bank allocation."),
    NativeConsumer("map_layers_without_full_reset", ("terrain", "lifetime"), 0x44AA70, 0x44AD59,
                   "124606f2cafdbe65170a1d1a26b474f60c534492905cfb999fb54825ca1a4a67",
                   "Imports terrain layers and updates world dimensions without the full gameData clearing operation used by the other map importer.",
                   "Establish indirect callers and revoke or rebuild expanded storage on this mutation path as well as the full-reset importer."),
    NativeConsumer("player_visibility_initialization", ("visibility", "lifetime"), 0x44AD60, 0x44AE05,
                   "208ffbc2692d5a0aab1200b847f0621eb1f46bef36cf4aad579c824caddb8024",
                   "Initializes a fixed player record and clears its embedded 1300-byte visibility plane independently of whole-map reset.",
                   "Review every caller and clear the corresponding expanded visibility plane while retaining the fixed 1423-byte player-record layout."),
    NativeConsumer("native_load_reconstruction", ("persistence", "lifetime"), 0x444490, 0x4446A0,
                   "6c342511bbfafdd0e88d75ba1782622932cd898ec37a1dbf808689cc232c3bd3",
                   "Returns on open failure, but after a successful open reads directly into live gameData without checking the read result, reconstructs state and returns one.",
                   "Stage and validate an HD snapshot before destructive replacement; native return value one cannot authorize transactional load success or expanded-bank publication."),
)


SOURCE_CONSUMERS = (
    SourceConsumer('map_key_selection', ('input', 'occupancy'),
                   'src/patcher/map_shortcuts.py', '_selection',
                   "Checks a selected army against both live map extents before centering or testing for a builder.",
                   "Retain the 500 army records and unsigned coordinate checks through tile 199 on both axes."),
    SourceConsumer('map_key_building', ('input',),
                   'src/patcher/map_shortcuts.py', '_building',
                   "Scans 100 building records for an eligible owned building before dispatching Next Building.",
                   "Keep the record count independent of map dimensions and accept building coordinates above 127."),
    SourceConsumer('terrain_cell_pointer', ('terrain', 'rendering'),
                   'src/patcher/partial_tile_clip.py', 'emit_edge_dispatch',
                   "Reads gameData dimensions at +0x222E0/+0x222E4; rejects outside 1..100; combines camera X/Y at +0x222E8/+0x222EC; then forms gameData+1400*X+14*Y before native tile call.",
                   "Provide separately admitted expanded-bank addressing Y*200+X, coordinated native tile pointer-to-coordinate recovery and callbacks. Keep original guarded 100-tile path for native worlds. Audit cell and edge callers, not just emitted entry."),
    SourceConsumer('render_admission', ('rendering', 'lifetime'),
                   'src/patcher/framed_bounded_paint.py', 'emit_helpers',
                   "admit_world rejects dimensions outside 1..100 and clamps camera. Returns 1 for fitting full viewport, 2 for small world. bounded_full traverses ceil viewport through cell helper only for status 2.",
                   "New large-world admission must prove bank lifetime before admitting 200. Existing status 1 continues into the native full-renderer; that renderer must also be adapted before admission."),
    SourceConsumer('ordinary_and_private_input', ('input',),
                   'src/patcher/framed_bounded_input.py', 'world_gate',
                   "Reads dimensions and scroll; retains <=100 in both ordinary map gate and selected-army private copy. Small-world integration changes only minimum-viewport rejection.",
                   "Install large200 successor gate at both emitted copies after native selection/click/minimap consumers are ready. Keep pixel exclusion, owner/camera rejection and native-world admission."),
    SourceConsumer('minimap_outline', ('minimap',),
                   'src/patcher/framed_minimap.py', 'emit_minimap_bundle',
                   "Accepts only scale two or four; uses area 2500 threshold; dimensions 1..100; verifies backing world*scale+14 and 6px inset. Active native hook 0x40D633 follows native backing repair.",
                   "Admit scale one consistently with newly adapted creation/content/fog/dirty/click routines. Preserve target/backing ownership and physical clipping. Outline alone cannot admit 200 or prove content."),
    SourceConsumer('selected_army_draw_admission', ('rendering', 'occupancy'),
                   'src/patcher/framed_army_draw.py', 'emit_army_draw',
                   "Selected native army pointer is gameData+147174+slot*725; checks slot<=499, owners and dimensions 1..100, signed native X/Y coordinates.",
                   "Retain fixed army layout/capacity and owner guards. Replace 200-world dimension admission only after expanded storage/selection is valid; test selected armies beyond 99 and border coordinates."),
    SourceConsumer('selected_army_input_admission', ('input', 'occupancy'),
                   'src/patcher/framed_army_input.py', 'emit_army_input',
                   "owner_state validates fixed native army pointer and X/Y against dimensions 1..100. Embeds private frozen_input bundle; hd_multires_bounded patches that private gate separately.",
                   "Update owner_state separately from the private pixel guard; preserve army slot/incarnation/owner checks and native command dispatch. Test current selection across map/battle/castle return."),
    SourceConsumer('input_native_dependencies', ('input', 'minimap'),
                   'src/patcher/framed_input.py', 'emit_input_bundle',
                   "Context reads fixed player records, invokes native 0x40DD60 minimap action and native 0x4608F0 click predicate; map dimension block is replaced by bounded world_gate.",
                   "Bind transitive native minimap/selection consumers and BOTH copied source instances. Do not count overwritten original world gate as a separate installed gate. Preserve player 1423 stride and player flags."),
    SourceConsumer('full_redraw_native_continuation', ('terrain', 'rendering'),
                   'src/patcher/framed_full_paint.py', 'append_full_entry',
                   "Original dimension/camera gate is overwritten by hd_multires_bounded. Successful fitting-world admission still invokes native full renderer 0x418709.",
                   "Bind rewritten admission and native full-body array accesses/aliases; do not only change guarded partial-cell dispatcher. Preserve whole native body and fallback audit."),
    SourceConsumer('initial_redraw_native_continuation', ('terrain', 'rendering', 'lifetime'),
                   'src/patcher/initial_map_paint.py', 'emit_hook_bundle',
                   "Original admission gate is overwritten by hd_multires_bounded; hook performs native UI then 0x418700 full paint and restores renderer.",
                   "Adapt initial-load/reset admission consistently; forbid stale/uninitialized expanded bank before first full paint. Treat overwritten <=100 source guard as historical, not an extra active occurrence."),
    SourceConsumer('bounded_installation_routes', ('rendering', 'input'),
                   'src/patcher/hd_multires_bounded.py', 'integrate',
                   "Authenticates entry metadata/old bytes; replaces full+initial camera gate and both ordinary/private selected-army pixel world gates; appends 481-byte bounded painter.",
                   "New successor must bind exact installed spans and predecessor candidate, maintain old-byte/relocation/overlap checks, and cover all four owners plus cell/minimap/army owner guards."),
    SourceConsumer('viewport_native_scalars', ('rendering', 'input', 'minimap'),
                   'src/patcher/framed_recipe.py', '_recipe',
                   "Source-declared scalar edits affect native full redraw, scroll/center helpers, saved-scroll cave and minimap anchor. They use viewport counts 29x16 for 1920x1080, not array dimensions.",
                   "Do not change viewport counts 29x16 or fixed records to 200. Audit native world-access continuations separately; preserve dynamic world dimensions and map-surface/save-return ownership."),
    SourceConsumer('map_composition_fixed_records', ('rendering',),
                   'src/patcher/partial_tile_clip.py', 'emit_map_composition',
                   "Reads current player and fixed player record stride 1423; dispatches checked terrain cells and retains camera transforms. It clones a native turn-banner prefix with relocation metadata.",
                   "Keep player records at fixed offsets; bind both original and cloned/transitively called code. Audit incremental world-to-screen transforms without treating player flags as fog arrays."),
    # Of the layers added after the 543240de parent, these three test the map size.
    SourceConsumer('native_camera_conversion', ('rendering', 'persistence'),
                   'src/patcher/complete_center_camera.py', 'coordinate_edits',
                   "Converts the camera between native 9x7 and HD 29x16 origins at map entry, player handoff, end turn and save. Leaves the copied value alone unless both dimensions are 1..100.",
                   "Keep the skip. World200 stores HD origins, so converting them again would shift every restored view by 10 columns and 5 rows."),
    SourceConsumer('southern_frame_fill', ('rendering',),
                   'src/patcher/complete_center_south.py', 'coordinate_edits',
                   "Fills the 24 pixels below the last row with frame artwork at the southern camera limit. Requires dimensions from one full viewport through 100.",
                   "Keep the skip. The World200 south edge hook draws the revealed ground there."),
    SourceConsumer('minimap_focus', ('minimap', 'input'),
                   'src/patcher/complete_center_map_focus.py', '_focus',
                   "Centers the HD view on the clicked minimap tile and clamps to the last legal origin. Ignores the click unless both dimensions are 1..100 or when the view would not move.",
                   "Admit exactly 200 on both axes with last origins 171 and 184. Keep the shared ignore path and redraw."),
)


def _unique_names(consumers):
    names = [consumer.name for consumer in consumers]
    if len(set(names)) != len(names):
        raise ValueError("duplicate consumer identity")


def _verify_native_spans(raw, pe, consumers):
    _unique_names(consumers)
    rows = []
    for consumer in consumers:
        size = consumer.end_va_exclusive - consumer.start_va
        rva = consumer.start_va - pe.image_base
        matches = [section for section in pe.sections
                   if section.characteristics & 0x20000000 and section.raw_offset
                   and section.rva <= rva and rva + size <= section.rva + section.raw_size]
        if len(matches) != 1:
            raise ValueError("consumer span is not unique file-backed executable code: " + consumer.name)
        offset = pe.file_offset(rva, size)
        data = raw[offset:offset + size]
        if len(data) != size or hashlib.sha256(data).hexdigest() != consumer.original_span_sha256:
            raise ValueError("native consumer span differs: " + consumer.name)
        instructions = tuple(decode_span(data, consumer.start_va))
        if (not instructions or any(not instruction.decoded for instruction in instructions)
                or sum(instruction.size for instruction in instructions) != size):
            raise ValueError("native consumer span is not fully decoded: " + consumer.name)
        rows.append(dict(name=consumer.name, domains=list(consumer.domains),
                         start_va=consumer.start_va, end_va_exclusive=consumer.end_va_exclusive,
                         rva=rva, file_offset=offset, size=size,
                         original_span_sha256=consumer.original_span_sha256,
                         decoded_instructions=len(instructions), behavior=consumer.behavior,
                         expansion_obligation=consumer.expansion_obligation,
                         world200_adapted=False))
    return rows


def _closure_digest(sources):
    if type(sources) is not dict or not sources:
        raise ValueError("parent source closure is empty or malformed")
    for path, digest in sources.items():
        _relative_source(path)
        _digest(digest)
    return hashlib.sha256(json.dumps(sources, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _source_records(root, sources, consumers):
    _unique_names(consumers)
    bodies = {}
    for relative, expected in sorted(sources.items()):
        path = root.joinpath(*_relative_source(relative).parts)
        if path.resolve() != path or not path.is_file():
            raise ValueError("parent source is missing or redirected: " + relative)
        body = path.read_bytes()
        if hashlib.sha256(body).hexdigest() != _digest(expected):
            raise ValueError("parent source changed while reading: " + relative)
        bodies[relative] = body
    rows = []
    for consumer in consumers:
        if consumer.path not in bodies:
            raise ValueError("consumer source is outside the active parent closure: " + consumer.name)
        body = bodies[consumer.path]
        parsed = ast.parse(body, filename=consumer.path)
        definitions = [node for node in parsed.body
                       if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                       and node.name == consumer.symbol]
        if len(definitions) != 1:
            raise ValueError("consumer symbol is absent or ambiguous: " + consumer.name)
        definition = definitions[0]
        first = min([definition.lineno] + [item.lineno for item in definition.decorator_list])
        last = definition.end_lineno
        symbol_bytes = b"".join(body.splitlines(keepends=True)[first - 1:last])
        rows.append(dict(name=consumer.name, domains=list(consumer.domains), path=consumer.path,
                         symbol=consumer.symbol, first_line=first, last_line=last,
                         source_sha256=sources[consumer.path],
                         symbol_sha256=hashlib.sha256(symbol_bytes).hexdigest(),
                         symbol_hash_definition="Raw physical source lines including decorators and original line endings.",
                         behavior=consumer.behavior, expansion_obligation=consumer.expansion_obligation,
                         world200_adapted=False))
    return rows


def audit_parent_sources():
    from src.patcher import battle_hd_complete_shortcuts as parent

    if parent.CANDIDATE_SHA256 != PARENT_CANDIDATE_SHA256:
        raise ValueError("World200 parent candidate changed; consumer review is stale")
    sources = parent.source_hashes()
    closure_digest = _closure_digest(sources)
    if closure_digest != PARENT_SOURCE_CLOSURE_SHA256:
        raise ValueError("World200 parent source closure changed; consumer review is stale")
    rows = _source_records(ROOT, sources, SOURCE_CONSUMERS)
    if parent.source_hashes() != sources:
        raise ValueError("World200 parent sources changed during consumer review")
    return dict(candidate_sha256=PARENT_CANDIDATE_SHA256, source_count=len(sources),
                source_closure_sha256=closure_digest, source_hashes=sources,
                reviewed_source_consumers=rows, emitted_candidate_audited=False)


def audit_consumers(raw: bytes, *, include_sites: bool = False) -> dict:
    if type(include_sites) is not bool:
        raise ValueError("include_sites must be a boolean")
    digest = authenticate_original(raw)
    parent = audit_parent_sources()
    pe = inspect_pe(raw)
    native = _verify_native_spans(raw, pe, NATIVE_CONSUMERS)
    inventory = audit_original(raw, include_sites=True)
    sites = inventory.pop("review_sites")
    inside = Counter()
    outside = []
    for site in sites:
        owners = [consumer.name for consumer in NATIVE_CONSUMERS
                  if consumer.start_va <= site["va"]
                  and site["va"] + site["instruction_size"] <= consumer.end_va_exclusive]
        inside.update(owners)
        if not owners:
            outside.append(site)
        if include_sites:
            site["catalog_spans"] = owners
    if audit_parent_sources() != parent:
        raise ValueError("World200 parent sources changed during native inventory")
    result = dict(
        schema=SCHEMA, status="constraints_reviewed_integration_pending",
        original_sha256=digest, native_consumers=native, parent=parent,
        inventory=inventory,
        coverage=dict(status="incomplete", literal_review_sites=len(sites),
                      sites_inside_catalog_spans=len(sites) - len(outside),
                      sites_outside_catalog_spans=len(outside),
                      span_site_counts=dict(sorted(inside.items())),
                      interpretation="Span membership is navigation context, not proof that a literal is a world access or an accepted patch site."),
        native_consumer_coverage="incomplete", candidate_built=False,
        game_runtime_executed=False, expanded_world_safe=False, promotion_ready=False,
        remaining_obligations=[
            "Resolve native pointer aliases, indirect callers and synthesized arithmetic beyond the reviewed spans.",
            "Review all native lifetime, object/AI, neighbor, fog, minimap and save/load consumers before installing hooks.",
            "Audit actual emitted HD helper instructions and their native callees in the exact successor candidate.",
            "Implement expanded-bank lifetime, native adapters and initialization with original-byte checks and CPU fixtures.",
            "Complete movement, AI, save/load, full-skirmish and endurance runtime acceptance separately.",
        ],
        limitations=[
            "Exact hashes bind the reviewed original and sources; they do not prove semantic completeness.",
            "Catalog entries identify constraints requiring adaptation, not functioning World200 hooks.",
            "Uncatalogued literal sites may be unrelated constants; catalogued spans may contain unrelated instructions.",
            "Parent source membership does not establish that every function is emitted or reachable.",
            "No executable is modified, constructed, written or launched by this audit.",
        ],
    )
    if include_sites:
        result["review_sites"] = sites
    return result
