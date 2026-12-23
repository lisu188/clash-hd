"""Read-only inventory of native world-size review sites.

This is a worklist producer, not a patch generator or a completeness gate.
An integer match does not establish a world access: for example, 100 also
appears in stack displacements. Linear decoding can encounter embedded data
and does not recover indirect references or arithmetic expressed as shifts.
The focused witnesses are checked in the SHA-authenticated original; they
establish concrete native constraints, not expanded-world support.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import hashlib
from typing import Iterable

from src.patcher.pe_extension import ORIGINAL_SHA256, inspect_pe


SCHEMA = "clash95_world200_native_inventory_v1"
CAPSTONE_VERSION = "5.0.9"
# The 5.0.9 wheel still identifies its Python API as 5.0.7.
CAPSTONE_BINDING = "5.0.7"
GAME_DATA_GLOBAL = 0x5202E4

# Exact values worth reviewing. These are deliberately not replacement rules.
REVIEW_VALUES = {
    13: "visibility_stride_13",
    100: "native_axis_or_path_limit_100",
    200: "occupancy_stride_or_map_file_axis_200",
    1300: "visibility_capacity_1300",
    1400: "terrain_stride_1400",
    20000: "occupancy_or_distance_capacity_20000",
    65536: "path_cost_capacity_65536",
    140000: "terrain_capacity_or_width_offset_140000",
    140004: "height_offset_140004",
    556374: "occupancy_offset_556374",
    576374: "trap_offset_576374",
    586398: "native_state_capacity_586398",
    GAME_DATA_GLOBAL: "game_data_global",
}


@dataclass(frozen=True)
class Operand:
    kind: str
    value: int
    base: str = ""
    index: str = ""

    def __post_init__(self):
        if self.kind not in ("immediate", "memory") or type(self.value) is not int:
            raise ValueError("unsupported operand")
        if not isinstance(self.base, str) or not isinstance(self.index, str):
            raise ValueError("invalid register identity")


@dataclass(frozen=True)
class Instruction:
    va: int
    size: int
    mnemonic: str
    operands: tuple[Operand, ...]
    decoded: bool = True


@dataclass(frozen=True)
class Witness:
    name: str
    va: int
    mnemonic: str
    kind: str
    value: int
    meaning: str


WITNESSES = (
    Witness("game_state_allocation", 0x4011A1, "mov", "immediate", 586398,
            "Game_Init requests the fixed native state capacity."),
    Witness("path_distance_allocation", 0x4148ED, "mov", "immediate", 20000,
            "The path search requests a native-sized distance buffer."),
    Witness("path_cost_allocation", 0x41491E, "mov", "immediate", 65536,
            "The path search separately requests its cost buffer."),
    Witness("save_state_length", 0x444455, "mov", "immediate", 586398,
            "The native saver writes a fixed game-state image."),
    Witness("load_state_length", 0x4444D3, "mov", "immediate", 586398,
            "The native loader reads a fixed game-state image."),
    Witness("map_import_cell_stride", 0x44AF36, "add", "immediate", 14,
            "The map loader advances each destination terrain cell by 14 bytes."),
    Witness("map_import_row_bound", 0x44AF46, "cmp", "immediate", 1400,
            "The import row ends after 100 fourteen-byte destination cells."),
    Witness("map_file_row_stride", 0x44AF50, "add", "immediate", 400,
            "The source map row advances by 200 two-byte entries."),
    Witness("map_import_total_bound", 0x44AF56, "cmp", "immediate", 140000,
            "The native terrain import ends after 100 destination rows."),
    Witness("minimap_scale_threshold", 0x40D34F, "cmp", "immediate", 2500,
            "Minimap creation selects scale using the native area threshold."),
)

# Explicit entry intervals are navigation aids, not inferred function bodies.
ROUTINES = (
    ("game_init", 0x4011A0, 0x4011F0),
    ("minimap_create", 0x40D330, 0x40D430),
    ("path_search", 0x4147A0, 0x415210),
    ("save_game", 0x4443E0, 0x444490),
    ("load_game", 0x444490, 0x444950),
    ("map_import", 0x44AE90, 0x44B2F0),
)


def authenticate_original(raw: bytes) -> str:
    if type(raw) is not bytes:
        raise ValueError("original executable must be immutable bytes")
    digest = hashlib.sha256(raw).hexdigest()
    if digest != ORIGINAL_SHA256:
        raise ValueError("unsupported original executable SHA-256")
    return digest


def _decoder():
    from importlib.metadata import PackageNotFoundError, distribution
    from pathlib import Path

    try:
        import capstone
        installed = distribution("capstone")
    except (ImportError, PackageNotFoundError) as error:
        raise RuntimeError(
            f"Native inventory requires task-local capstone=={CAPSTONE_VERSION}. "
            "Install tools/requirements-world200-audit.txt in an isolated environment."
        ) from error
    if installed.version != CAPSTONE_VERSION or capstone.__version__ != CAPSTONE_BINDING:
        raise RuntimeError(
            f"Expected capstone=={CAPSTONE_VERSION} with bindings {CAPSTONE_BINDING}, "
            f"found {installed.version} with bindings {capstone.__version__}"
        )
    # A different installation earlier on sys.path must not borrow this pin.
    module = installed.locate_file("capstone/__init__.py")
    if Path(capstone.__file__).resolve() != Path(module).resolve():
        raise RuntimeError("Capstone module and distribution come from different installations")
    decoder = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_32)
    decoder.detail = True
    decoder.skipdata = True
    return capstone, decoder


def decode_span(raw: bytes, va: int) -> Iterable[Instruction]:
    """Decode an explicit span; this low-level helper does not authenticate it."""
    if type(raw) is not bytes or type(va) is not int or not 0 <= va < 2**32:
        raise ValueError("invalid x86 span")
    if va + len(raw) > 2**32:
        raise ValueError("x86 span overflows address space")
    capstone, decoder = _decoder()
    consumed = 0
    for instruction in decoder.disasm(raw, va):
        if instruction.address != va + consumed or instruction.size < 1:
            raise ValueError("noncontiguous decoded span")
        consumed += instruction.size
        if instruction.id == 0:
            yield Instruction(instruction.address, instruction.size, "", (), False)
            continue
        operands = []
        for operand in instruction.operands:
            if operand.type == capstone.x86.X86_OP_IMM:
                operands.append(Operand("immediate", operand.imm & 0xFFFFFFFF))
            elif operand.type == capstone.x86.X86_OP_MEM:
                operands.append(Operand("memory", operand.mem.disp & 0xFFFFFFFF,
                                        instruction.reg_name(operand.mem.base) or "",
                                        instruction.reg_name(operand.mem.index) or ""))
        yield Instruction(instruction.address, instruction.size, instruction.mnemonic,
                          tuple(operands))
    if consumed != len(raw):
        raise ValueError("decoder did not account for the complete explicit span")


def review_hits(instruction: Instruction) -> tuple[tuple[str, Operand], ...]:
    if not instruction.decoded:
        return ()
    return tuple((REVIEW_VALUES[operand.value], operand) for operand in instruction.operands
                 if operand.value in REVIEW_VALUES)


def verify_witness(instruction: Instruction, witness: Witness) -> bool:
    return (instruction.decoded and instruction.va == witness.va
            and instruction.mnemonic == witness.mnemonic
            and any(operand.kind == witness.kind and operand.value == witness.value
                    for operand in instruction.operands))


def audit_original(raw: bytes, *, include_sites: bool = False) -> dict:
    """Produce static inventory only. Never changes the image or starts the game."""
    if type(include_sites) is not bool:
        raise ValueError("include_sites must be a boolean")
    digest = authenticate_original(raw)  # Reject before importing optional tooling.
    pe = inspect_pe(raw)
    counts = Counter()
    kinds = Counter()
    sites = []
    decoded = skipped = 0
    coverage = []
    observed_witnesses = {}
    routine_counts = {name: Counter() for name, _, _ in ROUTINES}
    routine_references = {name: 0 for name, _, _ in ROUTINES}
    witnesses_by_va = {witness.va: witness for witness in WITNESSES}
    absolute_global_sites = 0
    for section in pe.sections:
        if not section.characteristics & 0x20000000 or not section.raw_offset:
            continue
        start = pe.image_base + section.rva
        section_decoded = section_skipped = 0
        code = raw[section.raw_offset:section.raw_offset + section.raw_size]
        for instruction in decode_span(code, start):
            if not instruction.decoded:
                skipped += instruction.size
                section_skipped += instruction.size
                continue
            decoded += 1
            section_decoded += instruction.size
            if instruction.va in witnesses_by_va:
                witness = witnesses_by_va[instruction.va]
                if not verify_witness(instruction, witness):
                    raise ValueError(f"native constraint witness differs: {witness.name}")
                observed_witnesses[witness.name] = {
                    "name": witness.name, "va": witness.va,
                    "rva": witness.va - pe.image_base,
                    "file_offset": pe.file_offset(instruction.va - pe.image_base, instruction.size),
                    "instruction_size": instruction.size, "value": witness.value,
                    "original_bytes_sha256": hashlib.sha256(raw[
                        pe.file_offset(instruction.va - pe.image_base, instruction.size):
                        pe.file_offset(instruction.va - pe.image_base, instruction.size) + instruction.size
                    ]).hexdigest(),
                    "meaning": witness.meaning,
                }
            hits = review_hits(instruction)
            labels = {label for label, _ in hits}
            counts.update(labels)
            kinds.update(f"{label}:{operand.kind}" for label, operand in hits)
            is_global = any(operand.kind == "memory" and operand.value == GAME_DATA_GLOBAL
                            and not operand.base and not operand.index
                            for _, operand in hits)
            absolute_global_sites += is_global
            for name, first, end in ROUTINES:
                if first <= instruction.va < end:
                    routine_counts[name].update(labels)
                    routine_references[name] += is_global
            if include_sites and hits:
                sites.append({
                    "va": instruction.va, "rva": instruction.va - pe.image_base,
                    "file_offset": pe.file_offset(instruction.va - pe.image_base, instruction.size),
                    "instruction_size": instruction.size,
                    "matches": [{"label": label, "kind": operand.kind,
                                 "value": operand.value, "base": operand.base,
                                 "index": operand.index} for label, operand in hits],
                })
        coverage.append({"section": section.name.rstrip(b"\0").decode("ascii"),
                         "va": start, "file_offset": section.raw_offset,
                         "file_bytes": len(code), "decoded_bytes": section_decoded,
                         "undecodable_bytes": section_skipped})
    if set(observed_witnesses) != {witness.name for witness in WITNESSES}:
        raise ValueError("native constraint witnesses missing from decoded executable sections")
    result = {
        "schema": SCHEMA, "status": "inventory_only",
        "original_sha256": digest, "decoder": f"capstone-{CAPSTONE_VERSION}-x86-32",
        "decoder_binding": CAPSTONE_BINDING,
        "decoded_instruction_records": decoded, "undecodable_bytes": skipped,
        "sections": coverage, "instruction_match_counts": dict(sorted(counts.items())),
        "operand_match_counts": dict(sorted(kinds.items())),
        "absolute_game_data_reference_instructions": absolute_global_sites,
        "constraint_witnesses": [observed_witnesses[w.name] for w in WITNESSES],
        "entry_intervals": [{"name": name, "start_va": start, "end_va_exclusive": end,
                             "file_offset": pe.file_offset(start - pe.image_base, end - start),
                             "original_bytes_sha256": hashlib.sha256(raw[
                                 pe.file_offset(start - pe.image_base, end - start):
                                 pe.file_offset(start - pe.image_base, end - start) + end - start
                             ]).hexdigest(),
                             "instruction_match_counts": dict(sorted(routine_counts[name].items())),
                             "absolute_game_data_reference_instructions": routine_references[name]}
                            for name, start, end in ROUTINES],
        "native_consumer_coverage": "incomplete",
        "candidate_built": False, "game_runtime_executed": False,
        "expanded_world_safe": False, "promotion_ready": False,
        "limitations": [
            "Literal matches are review candidates, not proven world accesses or patch locations.",
            "Linear decoding does not establish reachable instruction boundaries or function bodies.",
            "Embedded data, indirect references, aliases and synthesized strides need separate review.",
            "This audits only the original executable, not generated HD adapters or a successor candidate.",
            "No native consumer has been changed or accepted by this inventory.",
        ],
    }
    if include_sites:
        result["review_sites"] = sites
    return result
