"""Build the opt-in Complete HD menu with Standard and XL in one process.

A user-supplied original and the existing, independently authenticated
shortcut parent are required. No file is opened for writing by this module.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path

from src.patcher.pe_extension import ORIGINAL_SHA256
from . import (candidate, xl_dialogs, xl_end, xl_flow, xl_generator, xl_layout,
               xl_pairs, xl_picker, xl_start)
from .native_start import _hook
from .patch_plan import PARENT_SHA256

STAGE = "complete-hd-map-keys-1920x1080-xl-validation"
REVISION = "complete_hd_xl_1080_v1"
RESOLUTION = "1920x1080"
CANDIDATE_SHA256 = "0eff212f59949a87a2fa725b0c73ea085047ce136b28937d522bd4ba8383fcb3"
SOURCES = ("persistence", "xl_candidate", "xl_dialogs", "xl_end", "xl_files",
           "xl_flow", "xl_generator", "xl_layout", "xl_notice", "xl_pairs", "xl_picker",
           "xl_slots", "xl_start")


@dataclass(frozen=True)
class Candidate:
    image: bytes
    plan: xl_layout.LayoutPlan


def source_hashes() -> dict[str, str]:
    """Reuse the pinned parent inventory, including the shared native code."""
    root = Path(__file__).resolve().parent
    return candidate.source_hashes() | {
        f"src/world200/{name}.py": hashlib.sha256((root / (name + ".py")).read_bytes()).hexdigest()
        for name in SOURCES
    }


def _finish_load(a, s) -> None:
    # The XL minimap builder can return early after a failed allocation.
    # Do not let LoadGame's unconditional success reach the Play loop.
    a.imm("b8", 1)
    a.ptr("833d", s["xl_mode"])
    a.emit("01")
    a.branch("0f85", "done")
    a.ptr("833d", xl_start.MINIMAP)
    a.emit("00 0f95c0")
    a.label("done")


def _assemble(original: bytes, parent: bytes) -> xl_layout.LayoutPlan:
    plan = xl_pairs.prepare(original, parent)
    plan.stage = STAGE
    catalog = xl_generator.CATALOG
    if (tuple(item.map_id for item in catalog) != (20, 21)
            or tuple(item.name + " XL" for item in catalog) != xl_picker.XL_NAMES
            or len({item.seed for item in catalog}) != 2):
        raise ValueError("the two menu entries must match the generated XL maps")
    for module in (xl_start, xl_flow, xl_picker, xl_end, xl_dialogs):
        module.install(plan)
    _hook(plan, 0x444692, "b801000000", lambda a: _finish_load(a, plan.symbols),
          "Reject XL restore when minimap creation failed", resume=True)
    return plan


def build_candidate(original: bytes, parent: bytes) -> Candidate:
    """Return one deterministic image with the menu as its only startup path."""
    plan = _assemble(original, parent)
    image = plan.build()
    if len(image) > 4 * 1024 * 1024 or hashlib.sha256(image).hexdigest() != CANDIDATE_SHA256:
        raise ValueError("the reviewed integrated XL image changed")
    for va, size in ((0x4013E7, 5), (0x40141E, 5), (0x40155A, 10), (0x401595, 5)):
        offset = plan.pe.file_offset(va - plan.pe.image_base, size)
        if image[offset:offset+size] != parent[offset:offset+size]:
            raise ValueError("the Complete HD menu startup was replaced")
    return Candidate(image, plan)
