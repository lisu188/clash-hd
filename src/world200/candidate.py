"""Compose and authenticate the dedicated World200 validation image in memory.

All paths start from a user-supplied original. The optional retained parent
has one admitted SHA-256. A scenario has its own identity because its seed,
terrain and initial entity descriptors are embedded in the resulting image.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
from types import ModuleType
from typing import NamedTuple

from src.patcher import battle_hd_complete_army as army
from src.patcher import battle_hd_complete_castle_build as castle_build
from src.patcher import battle_hd_complete_castle_click as castle_click
from src.patcher import battle_hd_complete_keep_return as keep_return
from src.patcher import battle_hd_complete_lightning as lightning
from src.patcher import battle_hd_complete_map_menu as map_menu
from src.patcher import battle_hd_complete_pages as pages
from src.patcher import battle_hd_complete_unit_table as unit_table
from src.patcher import battle_hd_complete_window as window
from src.patcher import battle_hd_complete_choice as choice
from src.patcher import battle_hd_complete_wasd as wasd
from src.patcher import battle_hd_complete_end_turn as end_turn
from src.patcher import battle_hd_complete_shortcuts as parent
from src.patcher.pe_extension import ORIGINAL_SHA256, _old_relocations, inspect_pe
from . import (landscape, landscape_v4, native_costs, native_draw, native_end, native_memory, native_neighbors,
               native_planes, native_routes, native_start)
from .consumer_audit import PARENT_SOURCE_CLOSURE_SHA256
from .generator import GENERATOR_REVISION, HUMAN_NAME, generate_world
from .native_audit import authenticate_original
from .patch_plan import PARENT_SHA256, STAGE, PatchPlan

REVISION = "world200_completehd_1080_v16"
RESOLUTION = "1920x1080"
SCHEMA = "clash95_world200_validation_v1"
FILENAME = "clash95_world200.exe"
MANIFEST = "world200.json"
_FIRST_MODULES = (native_memory, native_costs, native_planes, native_neighbors, native_draw,
                  native_start, native_routes)
MODULES = (*_FIRST_MODULES, native_end)
_FIRST_SOURCES = ("__init__", "candidate", "consumer_audit", "generator", "model",
                  "native_audit", "patch_plan", *(m.__name__.rsplit(".", 1)[-1] for m in _FIRST_MODULES))
_WOODLAND_SOURCES = (*_FIRST_SOURCES, "landscape")
_LANDSCAPE_SOURCES = (*_WOODLAND_SOURCES, "landscape_v4")
SOURCES = (*_LANDSCAPE_SOURCES, "native_end")


class Recipe(NamedTuple):
    """Identity that a local receipt of one recipe revision has to declare."""
    stage: str
    parent: ModuleType
    parent_closure: str
    generator: str
    sources: tuple[str, ...]
    human_name: str = "Player"


_WINDOW = (window, "68e067945606a649203837503d669720cc56cbe08d944e7e276e98ff0f0939c0", landscape_v4.REVISION, SOURCES)
_MAP_MENU_CLOSURE = "4b95c8bc281d65a527797d40e003724a3abe9024fac2309f132b9156f928678f"
_ARMY = ("complete-hd-army-1920x1080-world200-validation", army,
         "4fd9ee412e52203c92d9df062733de0d80ea28d3d5ce2a7b8de550aa7f0c52b2")
# New images use only the last recipe. The others keep older local receipts checkable.
RECIPES = {
    "world200_completehd_1080_v1": Recipe(*_ARMY, GENERATOR_REVISION, _FIRST_SOURCES),
    "world200_completehd_1080_v2": Recipe(*_ARMY, landscape.REVISION, _WOODLAND_SOURCES),
    "world200_completehd_1080_v3": Recipe(
        "complete-hd-castle-click-1920x1080-world200-validation", castle_click,
        "9cc59b3f7148cae558c593b58cc4a1a9b1f0dc41d90fbfb9a33014e487294022", landscape.REVISION, _WOODLAND_SOURCES),
    "world200_completehd_1080_v4": Recipe(
        "complete-hd-keep-return-1920x1080-world200-validation", keep_return,
        "48d0b1394f1f91446dd6e4fc88430200c3de9f8938bfdaabe2e1ebbfba99957d", landscape.REVISION, _WOODLAND_SOURCES),
    "world200_completehd_1080_v5": Recipe(
        "complete-hd-map-menu-1920x1080-world200-validation", map_menu,
        _MAP_MENU_CLOSURE, landscape.REVISION, _WOODLAND_SOURCES),
    "world200_completehd_1080_v6": Recipe(
        "complete-hd-landscape-1920x1080-world200-validation", map_menu,
        _MAP_MENU_CLOSURE, landscape_v4.REVISION, _LANDSCAPE_SOURCES),
    "world200_completehd_1080_v7": Recipe(
        "complete-hd-lightning-1920x1080-world200-validation", lightning,
        "74a67ccf51640219d0052f95cccfe38a776b9f78c65b306ce8b7756bc326003d", landscape_v4.REVISION, _LANDSCAPE_SOURCES),
    "world200_completehd_1080_v8": Recipe(
        "complete-hd-pages-1920x1080-world200-validation", pages,
        "4a5a7e20c6c65eb7834fe791828e9016fa03d1f946db900b96e0b6fa5eec4a83", landscape_v4.REVISION, SOURCES),
    "world200_completehd_1080_v9": Recipe(
        "complete-hd-castle-build-1920x1080-world200-validation", castle_build,
        "93f943ea3a81056e49d63cbb5d0233931112683fa3077052ef060ee463972e41", landscape_v4.REVISION, SOURCES),
    "world200_completehd_1080_v10": Recipe(
        "complete-hd-unit-table-1920x1080-world200-validation", unit_table,
        "e1bd86ac3c4b82ae52bed28735bc7d95b3b2345f432ecff073a10c11e41dc330", landscape_v4.REVISION, SOURCES),
    "world200_completehd_1080_v11": Recipe(
        "complete-hd-battle-window-1920x1080-world200-validation", *_WINDOW),
    "world200_completehd_1080_v12": Recipe(
        "complete-hd-battle-window-turn-name-1920x1080-world200-validation", *_WINDOW, HUMAN_NAME),
    "world200_completehd_1080_v13": Recipe(
        "complete-hd-battle-choice-1920x1080-world200-validation", choice,
        "0a07ffcd889ef25a341bf088b3f622704830c5821616ef02921ed4813cfc82f2", landscape_v4.REVISION, SOURCES, HUMAN_NAME),
    "world200_completehd_1080_v14": Recipe(
        "complete-hd-wasd-1920x1080-world200-validation", wasd,
        "dfc5cff5ec5eae9f086ad87d4a80b0a94cb80094c26c945c0d5314bdfeaf2091", landscape_v4.REVISION, SOURCES, HUMAN_NAME),
    "world200_completehd_1080_v15": Recipe(
        "complete-hd-wasd-end-turn-1920x1080-world200-validation", end_turn,
        "8a483671e28859886b82c4bb72bee5c86e5bd0d33e37375e836c13129265994e", landscape_v4.REVISION, SOURCES, HUMAN_NAME),
    REVISION: Recipe(STAGE, parent, PARENT_SOURCE_CLOSURE_SHA256, landscape_v4.REVISION, SOURCES, HUMAN_NAME),
}


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def source_hashes() -> dict[str, str]:
    inherited = parent.source_hashes()
    if parent.CANDIDATE_SHA256 != PARENT_SHA256 or _digest(_json(inherited)) != PARENT_SOURCE_CLOSURE_SHA256:
        raise ValueError("the reviewed World200 parent sources have changed")
    root = Path(__file__).resolve().parent
    return inherited | {f"src/world200/{name}.py": _digest((root / (name + ".py")).read_bytes())
                        for name in SOURCES}


def _probe(image: bytes) -> dict:
    """Check all inherited startup reads, the PE headers, and both new sections.

    The native import directory contains loader-resolved external addresses.
    It is intentionally excluded. DGROUP covers the parent's sparse data
    checks, and HD state is compared before any game code runs.
    """
    view = inspect_pe(image)
    if (len(view.sections) != 16 or view.sections[-2].name.rstrip(b"\0") != b".w2code"
            or view.sections[-1].name.rstrip(b"\0") != b".w2data"):
        raise ValueError("missing World200 code or data section")
    reads = [{"rva": 0, "bytes": view.headers_size}]
    for section in view.sections:
        if (section.characteristics & 0x20000000 or section.name.rstrip(b"\0") in
                (b"DGROUP", b".hdstate", b".hdbstat", b".w2data")):
            reads.append({"rva": section.rva, "bytes": section.raw_size})
    return dict(schema="clash95_world200_loaded_v1", initial_breakpoint_required=True,
                relocation_aware=True, checked_ranges=reads,
                checked_bytes=sum(row["bytes"] for row in reads),
                acceptance_marker=f"WORLD200_LOADED_BYTES_OK candidate_sha256={_digest(image)}",
                runtime_observation_protocol=False)


def _check_manifest(image: bytes, metadata: dict, recipe: Recipe) -> None:
    """Reconstruct the pinned parent from the recorded edits in the local receipt."""
    inventory = metadata.get("source_hashes")
    if not isinstance(inventory, dict) or not all(
            isinstance(k, str) and isinstance(v, str) and len(v) == 64
            and all(c in "0123456789abcdef" for c in v) for k, v in inventory.items()):
        raise ValueError("Invalid World200 source digests")
    parents = {k: v for k, v in inventory.items() if not k.startswith("src/world200/")}
    if (_digest(_json(parents)) != recipe.parent_closure
            or inventory.keys() - parents.keys() != {f"src/world200/{n}.py" for n in recipe.sources}):
        raise ValueError("World200 source inventory or parent digest changed")
    pe = inspect_pe(image)
    if [section.name.rstrip(b"\0") for section in pe.sections[-2:]] != [b".w2code", b".w2data"]:
        raise ValueError("Missing World200 sections")
    code, data = pe.sections[-2:]
    recovered = bytearray(image[:code.raw_offset])
    edits = metadata.get("stage_edits")
    if not isinstance(edits, list) or not 2 <= len(edits) <= 4096:
        raise ValueError("Invalid World200 edit list")
    ranges = []
    appended = []
    for edit in edits:
        if (type(edit) is not dict or edit.get("stage") != recipe.stage
                or not isinstance(edit.get("reason"), str) or not edit["reason"].strip()
                or any(type(edit.get(n)) is not int for n in ("file_offset", "rva", "va"))
                or any(type(edit.get(n)) is not str for n in ("old_hex", "new_hex"))):
            raise ValueError("Invalid World200 patch record")
        offset, rva = edit["file_offset"], edit["rva"]
        before, after = bytes.fromhex(edit["old_hex"]), bytes.fromhex(edit["new_hex"])
        end = offset + len(after)
        if (not after or offset < 0 or rva < 0 or end > len(image)
                or edit["va"] != pe.image_base + rva
                or offset != (rva if rva < pe.headers_size else pe.file_offset(rva, len(after)))
                or image[offset:end] != after):
            raise ValueError("Mismatched World200 patch bytes or address")
        ranges.append((offset, end))
        if offset < code.raw_offset:
            group = "world200-pe" if offset < pe.headers_size else "world200-native"
            if edit.get("group") != group or end > code.raw_offset or len(before) != len(after):
                raise ValueError("Invalid World200 parent edit")
            recovered[offset:end] = before
        else:
            if before or edit.get("group") != "world200-sections":
                raise ValueError("Invalid World200 extension record")
            appended.append((offset, len(after)))
    ranges.sort()
    if (any(right > left for (_, right), (left, _) in zip(ranges, ranges[1:]))
            or appended != [(section.raw_offset, section.raw_size) for section in (code, data)]
            or data.raw_offset + data.raw_size != len(image)
            or _digest(recovered) != recipe.parent.CANDIDATE_SHA256):
        raise ValueError("World200 edits do not recover the authenticated parent")

    seed, slot = metadata.get("seed"), metadata.get("resume_slot")
    symbols = metadata.get("symbols")
    if (type(seed) is not int or not 0 <= seed <= 0xFFFFFFFF or "resume_slot" not in metadata
            or slot is not None and (type(slot) is not int or not 0 <= slot <= 10)
            or type(symbols) is not dict or type(symbols.get("world200_seed")) is not int):
        raise ValueError("Invalid World200 startup selection")
    seed_rva = symbols["world200_seed"] - pe.image_base
    if (not data.rva <= seed_rva <= data.rva + data.raw_size - 4
            or struct.unpack_from("<I", image, pe.file_offset(seed_rva, 4))[0] != seed):
        raise ValueError("World200 seed differs from the executable")
    # A revision label alone cannot distinguish the layouts. Recreate
    # the complete X-major terrain from the declared generator and seed.
    address = symbols.get("world200_initial_terrain")
    if type(address) is not int:
        raise ValueError("Missing embedded World200 terrain")
    terrain_rva = address - pe.image_base
    world = generate_world(seed, revision=metadata["generator_revision"])
    buffers = world.to_world_buffers()
    terrain = native_start.transpose_cells(buffers.terrain, 14)
    if not data.rva <= terrain_rva <= data.rva + data.raw_size - len(terrain):
        raise ValueError("World200 terrain is outside the data section")
    terrain_start = pe.file_offset(terrain_rva, len(terrain))
    if image[terrain_start:terrain_start+len(terrain)] != terrain:
        raise ValueError("World200 terrain differs from the declared generator and seed")
    # v11 and v12 share terrain and parent. Bind the first 11-byte name
    # to its actual slot after the two whole, 16-byte aligned cell planes.
    stride = len(terrain) + len(buffers.occupancy)
    start = terrain_start + stride
    label = recipe.human_name.encode("ascii").ljust(11, b"\0")
    names = symbols.get("world200_player_names")
    if (type(names) is not int or names != address + stride
            or address + stride + len(label) > pe.image_base + data.rva + data.raw_size
            or image[start:start + len(label)] != label):
        raise ValueError("World200 player name differs from the declared recipe")
    site = 0x40155A
    offset = pe.file_offset(site - pe.image_base, 5)
    entry = site + 5 + struct.unpack_from("<i", image, offset + 1)[0]
    prefix = b"" if slot is None else b"\xb8" + struct.pack("<I", slot)
    target = native_start.SCENARIO if slot is None else native_start.LOAD
    start = pe.file_offset(entry - pe.image_base, len(prefix) + 5)
    if (image[offset] != 0xE9 or symbols.get("hook_0040155a") != entry
            or image[start:start+len(prefix)+1] != prefix + b"\xe8"
            or entry + len(prefix) + 5 + struct.unpack_from("<i", image, start+len(prefix)+1)[0] != target):
        raise ValueError("World200 entry differs from the declared New or Resume mode")


def _identity(image: bytes, metadata: dict) -> dict:
    if type(image) is not bytes or type(metadata) is not dict:
        raise ValueError("World200 candidate and metadata are required")
    revision = metadata.get("recipe_revision")
    if type(revision) is not str or revision not in RECIPES:
        raise ValueError("World200 candidate identity mismatch")
    recipe = RECIPES[revision]
    required = dict(schema=SCHEMA, stage=recipe.stage, resolution=RESOLUTION,
                    profile="completehd", parent_sha256=recipe.parent.CANDIDATE_SHA256,
                    base_sha256=ORIGINAL_SHA256, original_sha256=ORIGINAL_SHA256,
                    parent_stage=recipe.parent.STAGE, parent_probe_sha256=recipe.parent.PROBE_SHA256,
                    generator_revision=recipe.generator,
                    world_size=[200, 200], candidate_sha256=_digest(image), candidate_bytes=len(image),
                    validation_stage_only=True, runtime_verified=False, manual_input_proof=False,
                    promotion_ready=False)
    if any(type(metadata.get(k)) is not type(v) or metadata.get(k) != v for k, v in required.items()):
        raise ValueError("World200 candidate identity mismatch")
    _check_manifest(image, metadata, recipe)
    contract = _probe(image)
    if (_json(metadata.get("probe_contract")) != _json(contract)
            or metadata.get("probe_sha256") != _digest(_json(contract))):
        raise ValueError("World200 loaded-byte probe mismatch")
    return contract


def verify_loaded(image: bytes, metadata: dict, base: int, dumps: dict[int, bytes]) -> dict:
    """Verify exact CDB initial-breakpoint bytes at the observed image base."""
    contract = _identity(image, metadata)
    view = inspect_pe(image)
    if (type(base) is not int or base <= 0 or base % 65536
            or base + view.image_size > 2**32):
        raise ValueError("invalid observed World200 image base")
    ranges = {row["rva"]: row["bytes"] for row in contract["checked_ranges"]}
    if (type(dumps) is not dict or set(dumps) != set(ranges)
            or any(type(rva) is not int for rva in dumps)):
        raise ValueError("missing or unexpected World200 initial dump")
    expected = bytearray(image)
    for rva in _old_relocations(image, view)[1]:
        offset = view.file_offset(rva, 4)
        value, = struct.unpack_from("<I", image, offset)
        relocated = value + base - view.image_base
        if not 0 <= relocated < 2**32:
            raise ValueError(f"World200 relocation overflow at RVA {rva:08X}")
        struct.pack_into("<I", expected, offset, relocated)
    for rva, size in ranges.items():
        data = dumps[rva]
        if type(data) is not bytes or len(data) != size:
            raise ValueError(f"wrong World200 dump length at RVA {rva:08X}")
        start = view.file_offset(rva, size) if rva else 0
        if data != expected[start:start + size]:
            diff = next(i for i, byte in enumerate(data) if byte != expected[start + i])
            raise ValueError(f"World200 loaded bytes differ at RVA {rva + diff:08X}")
    return dict(verified_bytes=contract["checked_bytes"], loaded_base=base,
                marker=contract["acceptance_marker"], candidate_sha256=metadata["candidate_sha256"])


def _replay(original: bytes, parent_image: bytes, image: bytes, edits: list[dict]) -> None:
    # First check a complete reconstruction from the original's known bytes.
    view = inspect_pe(parent_image)
    records = parent.generic.records
    rows = records.byte_records(original, parent_image, view)
    if records.apply_records(original, rows, expected_base_sha256=ORIGINAL_SHA256, view=view) != parent_image:
        raise ValueError("World200 predecessor replay mismatch")
    replay = bytearray(parent_image)
    for row in edits:
        offset = row["file_offset"]
        before = bytes.fromhex(row["old_hex"])
        if replay[offset:offset + len(before)] != before or (not before and offset != len(replay)):
            raise ValueError("World200 staged replay preimage mismatch")
        replay[offset:offset + len(before)] = bytes.fromhex(row["new_hex"])
    if replay != image:
        raise ValueError("World200 final replay mismatch")


def build_candidate(original: bytes, *, seed: int, resume_slot: int | None = None,
                    parent_image: bytes | None = None) -> tuple[bytes, dict]:
    authenticate_original(original)
    world = generate_world(seed, revision=landscape_v4.REVISION)
    sources = source_hashes()
    if parent_image is None:
        parent_image, ancestry, probe = parent.build_candidate(original, RESOLUTION)
        if (ancestry["candidate_sha256"] != PARENT_SHA256
                or ancestry["probe_sha256"] != parent.PROBE_SHA256
                or _digest(probe.encode("ascii")) != parent.PROBE_SHA256):
            raise ValueError("World200 parent authentication failed")
        del ancestry, probe
    plan = PatchPlan(parent_image, world=world, resume_slot=resume_slot)
    for module in MODULES:
        module.install(plan)
    image = plan.build()
    edits = plan.records(image)
    _replay(original, parent_image, image, edits)
    contract = _probe(image)
    meta = dict(schema=SCHEMA, stage=STAGE, recipe_revision=REVISION, profile="completehd",
                resolution=RESOLUTION, world_size=[200, 200], seed=seed, resume_slot=resume_slot,
                generator_revision=world.generator_revision, base_sha256=ORIGINAL_SHA256,
                original_sha256=ORIGINAL_SHA256, parent_sha256=PARENT_SHA256,
                parent_stage=parent.STAGE, parent_probe_sha256=parent.PROBE_SHA256,
                candidate_sha256=_digest(image), candidate_bytes=len(image),
                probe_contract=contract, probe_sha256=_digest(_json(contract)),
                source_hashes=sources, stage_edits=edits, symbols=plan.symbols,
                validation_stage_only=True, runtime_verified=False, manual_input_proof=False,
                promotion_ready=False)
    if sources != source_hashes():
        raise ValueError("World200 sources changed during construction")
    _identity(image, meta)
    return image, meta
