"""World200 direct entry, balanced native free-game setup and private slot I/O.

Installed only by the authenticated Complete HD World200 patch plan. The native
X-major arrays are authoritative while running. The host owns validation and
atomic publication of the separate row-major .chdsav container. A private game
working directory is mandatory. Commit markers distinguish completed writes
from partial scratch files, but are not an authentication mechanism.
"""

from __future__ import annotations

from dataclasses import dataclass
import struct
from typing import Callable

from src.patcher.partial_tile_clip import _Assembler
from . import landscape, landscape_v4
from .generator import GeneratedWorld, validate_world
from .patch_plan import (FIXED_BYTES, FOG, GAME_BYTES, GAME_DATA, OCCUPANCY,
                         ROUTE_BYTES, ROUTES, TERRAIN, TRAPS, PatchPlan)

# In-process staging only. Both plane order and bit order differ from the
# public WorldBuffers contract. Seed precedes the persistent route records.
PLANES = ((0, FIXED_BYTES), (TERRAIN, 560000), (OCCUPANCY, 80000),
          (TRAPS, 40000), (FOG, 25000))
LABEL_BYTES = 16
SEED_OFFSET = LABEL_BYTES + sum(length for _, length in PLANES)
SLOT_BYTES = SEED_OFFSET + 4 + ROUTE_BYTES
# Only the private in-process slot uses the last reserved route DWORD.
# A zero value identifies the original v2 layout. Public .chdsav files
# carry the revision in the header and keep all route padding zero.
LAYOUT_TAGS = {landscape.REVISION: b"W2G3", landscape_v4.REVISION: b"W2G4"}
TAG_BYTES = 4
TAG_OFFSET = ROUTES + ROUTE_BYTES - TAG_BYTES
MARKER = b"W2OK"
SLOT_COUNT = 11
PLAYER_BASE, PLAYER_STRIDE = 140024, 1423
BUILDING_BASE, BUILDING_STRIDE = 509674, 467
ARMY_BASE, ARMY_STRIDE = 147174, 725

# The original Watcom file calls take EAX=buffer, EDX=item size, EBX=count,
# ECX=stream. Open uses EAX=path and EDX=mode. Close uses EAX=stream.
FOPEN, FCLOSE = 0x475CC8, 0x475DC3
FREAD, FWRITE = 0x4764B5, 0x475F8A
MEMSET = 0x473FD8
SCENARIO, LOAD, PLAY = 0x44D250, 0x444490, 0x40B660


class _Body(_Assembler):
    def imm(self, opcode: str, value: int) -> None:
        self.emit(opcode)
        self.u32(value)

    def ptr(self, opcode: str, address: int) -> None:
        self.emit(opcode)
        self.absolute(address, "world200 session")

    def transfer(self, address: int, opcode: str = "e8") -> None:
        self.emit(opcode)
        self.u32(address - (self.base + len(self.code) + 4))

    def checked(self, address: int) -> None:
        self.transfer(address)
        self.emit("85c0")
        self.branch("0f84", "fail")

    def copy(self, size: int) -> None:
        """Copy exactly size bytes from ESI to EDI and advance both."""
        self.imm("b9", size // 4)
        self.emit("f3a5")
        if size & 2:
            self.emit("66a5")
        if size & 1:
            self.emit("a4")

    def result(self) -> None:
        """Exit a pushad-framed routine with EAX=1 on success or 0 on failure."""
        self.emit("61 b801000000 c3")
        self.label("fail")
        self.emit("61 31c0 c3")


def _body(emit: Callable[[_Body], None]):
    fixups = []

    def make(base: int) -> bytes:
        a = _Body(base)
        emit(a)
        fixups[:] = [r.offset for r in a.relocations]
        return a.finish()

    return make, fixups


def _hook(plan: PatchPlan, va: int, before: str, emit: Callable[[_Body], None],
          reason: str, *, resume: bool = False) -> int:
    body, fixups = _body(emit)
    return plan.hook(va, bytes.fromhex(before), body, reason, fixups=fixups, resume=resume)


def _code(plan: PatchPlan, name: str, emit: Callable[[_Body], None]) -> int:
    body, fixups = _body(emit)
    return plan.code("world200_" + name, body, fixups=fixups)


def transpose_cells(layer: bytes, stride: int) -> bytes:
    """Convert 200-square records between public Y-major and native X-major."""
    if type(layer) is not bytes or type(stride) is not int or stride not in (1, 2, 14) or len(layer) != 40000 * stride:
        raise ValueError("invalid World200 cell layer")
    pitch = 200 * stride
    result = bytearray(len(layer))
    for column in range(200):
        begin = column * pitch
        for field in range(stride):
            result[column * stride + field::pitch] = layer[begin + field:begin + pitch:stride]
    return bytes(result)


def _unit(a: _Body, kind: int, owner: int, x: int, y: int, slot: int) -> None:
    # Unit_Create at 0040F510 is callee-clean for Y. It returns BOOL, not
    # a stack ID. Prove the allocator chose the expected slot before using it.
    a.imm("68", y)
    a.imm("b8", kind)
    a.imm("ba", owner)
    a.imm("b9", x)
    a.emit("31db")
    a.checked(0x40F510)
    a.imm("66 81bd", OCCUPANCY + 2 * (200 * x + y))
    a.emit(struct.pack("<H", slot).hex())
    a.branch("0f85", "fail")


def _group(a: _Body, units: tuple[int, ...], owner: int, slot: int,
           x: int, y: int, temporary_dx: int) -> None:
    # Preserve the free-map starter's reveal, temporary-stack destruction,
    # movement-point initialization and rules callbacks. Mirroring the field
    # stacks reverses the side from which reinforcements join their group.
    _unit(a, units[0], owner, x, y, slot)
    for kind in units[1:]:
        _unit(a, kind, owner, x + temporary_dx, y, slot + 1)
        a.imm("b8", slot + 1)
        a.imm("ba", slot)
        a.emit("31db")
        a.checked(0x422BE0)  # Unit_AddToGroup(source, target, 0)


def _balance_initial_fog(a: _Body) -> None:
    # Native reveal is anchored at the top-left cell of each 2x2 castle.
    # Rotating those anchors leaves an asymmetric ring around the starts.
    # Union only the two *initial* footprints under the 180-degree mapping.
    # Both planes have 40000 contiguous bits, exactly 1250 DWORDs apiece.
    a.emit("60")
    a.imm("8db5", FOG)
    a.imm("8dbd", FOG + 5000)
    a.emit("31c0")
    a.imm("ba", 39999)
    a.label("mirror")
    a.emit("0fa306")  # bt [esi],eax
    a.branch("0f82", "reveal")
    a.emit("0fa317")  # bt [edi],edx
    a.branch("0f83", "next_cell")
    a.label("reveal")
    a.emit("0fab06 0fab17")  # bts [esi],eax / bts [edi],edx
    a.label("next_cell")
    a.emit("40 4a")
    a.branch("0f89", "mirror")
    a.emit("61")


def _dirty_minimap(a: _Body, seeding: int) -> None:
    # Free-game grouping destroys temporary armies. Its dirty-rectangle
    # presenter dereferences the back surface before PlayGame has created
    # it on the direct startup route. The native full 0040D850 rebuild at
    # 0040B723 follows surface setup and covers every deferred cell.
    a.emit("9c")
    a.ptr("803d", seeding)
    a.emit("00")
    a.branch("0f84", "normal")
    a.emit("9d c3")
    a.label("normal")
    a.emit("9d 56575583ec0c")
    a.transfer(0x40D6D6, "e9")


def _start(a: _Body, world: GeneratedWorld, terrain: int, expected: int, names: int,
           seeding: int) -> None:
    a.emit("60 fc")
    a.ptr("c605", seeding)
    a.emit("01")
    a.ptr("8b2d", GAME_DATA)
    a.emit("85ed")
    a.branch("0f84", "fail")
    a.emit("89e8 31d2")
    a.imm("bb", GAME_BYTES)
    a.transfer(MEMSET)
    a.ptr("be", terrain)
    a.imm("8dbd", TERRAIN)
    a.copy(560000)
    # The validated generator emits no traps. Occupancy starts empty and is
    # populated only through the game's own construction and grouping calls.
    a.imm("8dbd", OCCUPANCY)
    a.emit("83c8ff")
    a.imm("b9", 20000)
    a.emit("f3ab")
    a.transfer(0x451E20)  # Rules_ResetEngineOnLoad
    for field in (140000, 140004):
        a.imm("c785", field)
        a.u32(200)
    a.imm("c685", 140016)
    a.emit(f"{world.theme:02x}")
    a.branch("e8", "native_map_tail")
    # The reset at 0044B20A clears the entire route area during the map
    # suffix. Set the private layout tag only after that suffix returns.
    if world.generator_revision in LAYOUT_TAGS:
        a.imm("c785", TAG_OFFSET)
        a.code.extend(LAYOUT_TAGS[world.generator_revision])
    # The native tail copies a 27-byte local options record verbatim. Some
    # installations contain a directory name in these two boolean fields.
    # Keep real player choices, but do not turn path bytes into debug labels.
    # This applies to new maps only and never modifies the source options.
    for field in (0x23ECF, 0x23ED3):
        a.imm("83bd", field)
        a.emit("01 760a")  # cmp dword [ebp + field], 1, then jbe past mov
        a.imm("c785", field)
        a.u32(0)
    for p in world.players:
        base = PLAYER_BASE + PLAYER_STRIDE * p.id
        a.imm("8d85", base)
        a.transfer(0x44AD60)  # PlayerRuntimeState_ResetDefaults(record)
        a.ptr("be", names + 11 * p.id)
        a.imm("8dbd", base + 4)
        a.copy(11)
        for offset, value in ((0, p.active), (23, p.human), (27, p.human),
                              (31, p.intelligence), (39, p.religion)):
            a.imm("c785", base + offset)
            a.u32(int(value))

    a.transfer(0x40D330)  # MiniMap_CreateSurface, before reveal callbacks
    for castle in world.buildings:
        x, y, owner = castle.column, castle.row, castle.owner
        first = 4 * owner
        _group(a, castle.garrison, owner, first, x, y, 1)
        # 0044D428..0044D452 passes a forced type-two castle, a temporary
        # native name, then the merged stack. Building_New pops both args.
        a.emit("6a01")
        a.ptr("68", 0x4FAC53)
        a.imm("b8", x)
        a.imm("ba", y)
        a.imm("b9", castle.kind)
        a.imm("bb", first)
        a.checked(0x41D030)
        base = BUILDING_BASE + BUILDING_STRIDE * castle.id
        a.imm("8db5", base)
        a.emit("66c746100000")  # Complete construction.
        # The stock AI gets 300/250 instead of the human package. Keep the
        # real controller for rules and equalize the two economic fields only.
        a.imm("c786", 438)
        a.u32(castle.gold)
        a.imm("66 81a6", 430)
        a.emit("00f0")
        a.imm("66 818e", 430)
        a.emit(struct.pack("<H", castle.peasants).hex())
        a.emit("89f0")
        a.transfer(0x41E730)  # Unit_UpdatePerTurn
        a.emit("89f0")
        a.transfer(0x41D930)  # Building_LogBuiltCastleFacts, including scheme
        for army in world.armies[first:first + 4]:
            side = -1 if army.id % 4 == 3 else 1
            _group(a, army.units, owner, army.id, army.column, army.row,
                   -side if owner else side)

    a.ptr("be", expected)
    a.imm("8dbd", OCCUPANCY)
    a.imm("b9", 20000)
    a.emit("f3a7")
    a.branch("0f85", "fail")
    _balance_initial_fog(a)
    a.transfer(0x451EC0)  # Rules_LogMissionSetupInfo reads mission -1 and roles.
    a.transfer(0x44C2A0)  # Game_InitPlayerViewState
    a.emit("61 b801000000")
    a.branch("e9", "finish_seed")
    a.label("fail")
    a.emit("61 31c0")
    a.label("finish_seed")
    a.ptr("c605", seeding)
    a.emit("00 c3")
    a.label("native_map_tail")
    # Match the saved registers/local bytes of Map_LoadFromFile, then reuse
    # its actual port/site scans, sprite setup, empty entity sentinels, option
    # copy and free-game defaults. The whole suffix returns to our CALL.
    a.emit("53 51 52 56 57 55 83ec78")
    a.transfer(0x44B0F5, "e9")


def _entry(a: _Body, slot: int | None, *, reload: bool = False) -> None:
    if reload:
        a.checked(LOAD)  # Pending slot already in EAX.
    elif slot is None:
        a.checked(SCENARIO)
    else:
        a.imm("b8", slot)
        a.checked(LOAD)
    a.transfer(PLAY)
    a.label("fail")
    a.transfer(0x40BACA if reload else 0x401564, "e9")


@dataclass(frozen=True)
class _Files:
    seed: int
    snapshot: int
    marker: int
    marker_paths: int
    fac_error: int
    read: int
    write: int
    probe: int
    exists: int


def _checked_close(a: _Body) -> None:
    # Preserve the Watcom stream error bit before fclose destroys the FILE.
    # Bit 20h is the transfer error (00476054/004765DE), bit 10h is EOF.
    a.emit("52 0fb6500c 83e220 52")
    a.transfer(FCLOSE)
    a.emit("5a 09d0 5a c3")


def _io(a: _Body, close: int, *, write: bool = False, exact: bool = True) -> None:
    """EAX=path, EDX=buffer, EBX=byte count. Preserve all but BOOL EAX."""
    a.emit("60")
    a.ptr("ba", 0x4F94AF if write else 0x4F94B2)  # wb / rb
    a.checked(FOPEN)
    a.emit("89c6 89c1 8b442414 8b5c2410 ba01000000")
    if write:
        # A zero-byte write truncates a marker before touching the payload.
        a.emit("31ff 85db")
        a.branch("0f84", "close")
    elif exact:
        # The staging buffers each have an extra byte for long-file detection.
        a.emit("43")
    a.transfer(FWRITE if write else FREAD)
    a.emit("89c7")
    a.label("close")
    a.emit("89f0")
    a.transfer(close)
    a.emit("85c0")
    a.branch("0f85", "fail")
    a.emit("3b7c2410")
    a.branch("0f85", "fail")
    a.result()


def _marker_path(a: _Body, paths: int) -> None:
    # Preformatted, sixteen bytes per slot, in a private working directory.
    a.emit("c1e004")
    a.ptr("05", paths)


def _exists(a: _Body, paths: int, marker: int, read: int) -> None:
    a.emit("60 83f80a")
    a.branch("0f87", "fail")
    _marker_path(a, paths)
    a.ptr("ba", marker)
    a.imm("bb", LABEL_BYTES + len(MARKER))
    a.checked(read)
    a.ptr("813d", marker + LABEL_BYTES)
    a.code.extend(MARKER)
    a.branch("0f85", "fail")
    a.result()


def _any_slot(a: _Body, files: _Files) -> None:
    # Match the retail menu, which presents slots 0..9. Slot 10 is reserved.
    a.emit("51 31c9")
    a.label("again")
    a.emit("89c8")
    a.transfer(files.exists)
    a.emit("85c0")
    a.branch("0f85", "done")
    a.emit("41 83f90a")
    a.branch("0f82", "again")
    a.label("done")
    a.emit("59 c3")


def _label(a: _Body, files: _Files) -> None:
    a.emit("60 fc")
    a.transfer(files.exists)
    a.emit("89d7 85c0")
    a.branch("0f84", "absent")
    a.ptr("be", files.marker)
    a.copy(LABEL_BYTES)
    a.emit("c60700 61 31c0 c3")
    a.label("absent")
    a.emit("c707 2d2d2d00 61 31c0 c3")  # Native empty-slot placeholder.


def _snapshot(a: _Body, files: _Files, *, save: bool) -> None:
    # Both original callers have a 100-byte local path. PUSHAD captures the
    # incoming slot (EDI) at [esp], with the path now at [esp+32].
    a.ptr("8b2d", GAME_DATA)
    a.emit("85ed")
    a.branch("0f84", "fail")
    if save:
        a.emit("8b742408")  # EBP saved by pushad is the original label.
        a.ptr("bf", files.snapshot)
        a.copy(LABEL_BYTES)
    else:
        a.emit("89e8 31d2")
        a.imm("bb", GAME_BYTES)
        a.transfer(MEMSET)  # Discard transient search state as well.
        a.ptr("be", files.snapshot + LABEL_BYTES)
    for offset, length in PLANES:
        a.imm("8db5" if save else "8dbd", offset)
        a.copy(length)
    a.ptr("be" if save else "bf", files.seed)
    a.copy(4)
    a.imm("8db5" if save else "8dbd", ROUTES)
    a.copy(ROUTE_BYTES)


def _publish(a: _Body, files: _Files, *, commit: bool) -> None:
    a.emit("8b0424")
    _marker_path(a, files.marker_paths)
    a.ptr("ba", files.marker)
    a.imm("bb", LABEL_BYTES + len(MARKER) if commit else 0)
    a.transfer(files.write)


def _save(a: _Body, files: _Files) -> None:
    # The original prologue has just stored the viewed player's camera and
    # formatted the private .bin path. Its epilogue owns the caller's frame.
    a.emit("60 fc 83ff0a")
    a.branch("0f87", "fail")
    _snapshot(a, files, save=True)
    _publish(a, files, commit=False)
    a.emit("85c0")
    a.branch("0f84", "fail")
    a.emit("8d442420")
    a.ptr("ba", files.snapshot)
    a.imm("bb", SLOT_BYTES)
    a.checked(files.write)
    a.emit("8b0424 8d542420")
    a.transfer(0x4443D0)
    a.ptr("c705", files.fac_error)
    a.u32(-1)
    a.emit("8d442420 ba02000000 31db")
    a.checked(0x47B4C0)  # Rules_SaveFactsToFile(path, all scopes, NULL)
    a.ptr("833d", files.fac_error)
    a.emit("00")
    a.branch("0f85", "fail")
    a.ptr("be", files.snapshot)
    a.ptr("bf", files.marker)
    a.copy(LABEL_BYTES)
    a.emit("c707")
    a.code.extend(MARKER)
    _publish(a, files, commit=True)
    a.emit("85c0")
    a.branch("0f84", "revoke")
    a.emit("61 b801000000")
    a.transfer(0x444484, "e9")
    a.label("revoke")
    _publish(a, files, commit=False)
    a.label("fail")
    a.emit("61 31c0")
    a.transfer(0x444484, "e9")


def _load(a: _Body, files: _Files) -> None:
    # The launcher validated the original .chdsav. Never let the native
    # unchecked fread route partially replace a live image. Recheck staging
    # size, slot identity, mandatory fields and FAC presence before mutation.
    a.emit("60 fc")
    a.checked(files.exists)
    a.emit("8b0424 8d542420")
    a.transfer(0x4443C0)
    a.emit("8d442420")
    a.ptr("ba", files.snapshot)
    a.imm("bb", SLOT_BYTES)
    a.checked(files.read)
    a.ptr("be", files.snapshot)
    a.ptr("bf", files.marker)
    a.emit("b904000000 f3a7")
    a.branch("0f85", "fail")
    # ESI now points at the fixed game image.
    a.imm("8b86", SLOT_BYTES - LABEL_BYTES - TAG_BYTES)
    a.emit("85c0")
    a.branch("0f84", "revision_ok")
    for tag in LAYOUT_TAGS.values():
        a.emit("3d")
        a.code.extend(tag)
        a.branch("0f84", "revision_ok")
    a.branch("e9", "fail")
    a.label("revision_ok")
    for offset, value in ((140000, 200), (140004, 200), (140017, -1),
                          (PLAYER_BASE + 27, 1), (PLAYER_BASE + PLAYER_STRIDE + 27, 0),
                          *((PLAYER_BASE + PLAYER_STRIDE * n, 0) for n in (2, 3, 4))):
        a.imm("81be", offset)
        a.u32(value)
        a.branch("0f85", "fail")
    for offset in (147139, 147143):
        a.imm("8b86", offset)
        a.emit("83f801")
        a.branch("0f87", "fail")
        a.imm("69c0", PLAYER_STRIDE)
        a.imm("83bc06", PLAYER_BASE)
        a.emit("01")
        a.branch("0f85", "fail")
    a.emit("8b0424 8d542420")
    a.transfer(0x4443D0)
    a.emit("8d442420")
    a.ptr("ba", files.snapshot + SLOT_BYTES)
    a.imm("bb", 1)
    a.checked(files.probe)
    _snapshot(a, files, save=False)
    # Resume in the original loader after fclose. It requires the extra
    # saved EBX, updates the owner, resets rules, links every army, clears
    # per-unit state and reconstructs the castle handles before FAC parsing.
    a.emit("61 53")
    a.transfer(0x4444E9, "e9")
    a.label("fail")
    a.emit("61 31c0")
    a.transfer(0x4444B3, "e9")


def _timers(a: _Body) -> None:
    a.ptr("8b15", GAME_DATA)
    a.imm("81c2", TERRAIN)
    a.imm("b9", 40000)
    a.emit("31c0")
    a.label("cell")
    a.emit("894206 89420a 83c20e 49")
    a.branch("0f85", "cell")
    a.transfer(0x44461E, "e9")  # Native loop pops the saved EBX here.


def _fac_load(a: _Body) -> None:
    a.transfer(0x47B890)
    a.emit("85c0")
    # A rejected fact stream must skip rendering and PlayGame entirely.
    a.transfer(0x4444B3, "0f84")


def _fac_close(a: _Body, close: int, error: int | None) -> None:
    a.transfer(close)
    if error is not None:
        a.ptr("a3", error)  # Preserve the result past native cleanup.
    else:
        a.emit("85c0")
        a.transfer(0x47B8F6, "0f85")


def _install_slots(plan: PatchPlan) -> None:
    for site, old, ext in ((0x4443C1, "6897944f00", "bin"), (0x4443D1, "68a3944f00", "fac")):
        path = plan.data("world200_format_" + ext, b"world200\\%d." + ext.encode("ascii") + b"\0")
        plan.edit(site, bytes.fromhex(old), b"\x68" + struct.pack("<I", path),
                  "Keep all native slot paths inside the private World200 work directory",
                  fixups=(1,))
    seed = plan.data("world200_seed", struct.pack("<I", plan.world.seed))
    snapshot = plan.data("world200_snapshot", b"", reserve=SLOT_BYTES + 1)
    marker = plan.data("world200_marker", b"", reserve=LABEL_BYTES + len(MARKER) + 1)
    paths = plan.data("world200_markers", b"".join(
        f"world200\\{slot}.ok".encode("ascii").ljust(16, b"\0") for slot in range(SLOT_COUNT)))
    error = plan.data("world200_fac_error", b"\xff" * 4)
    close = _code(plan, "close", _checked_close)
    read = _code(plan, "read_exact", lambda a: _io(a, close))
    write = _code(plan, "write_exact", lambda a: _io(a, close, write=True))
    probe = _code(plan, "read_prefix", lambda a: _io(a, close, exact=False))
    exists = _hook(plan, 0x444750, "5283ec6489e2", lambda a: _exists(a, paths, marker, read),
                   "Only expose slots with an exact completion marker")
    files = _Files(seed, snapshot, marker, paths, error, read, write, probe, exists)
    _hook(plan, 0x4446A0, "515283ec64", lambda a: _any_slot(a, files),
          "Scan only completed World200 user slots")
    _hook(plan, 0x4446E0, "565783ec64", lambda a: _label(a, files),
          "Display the committed World200 label or the empty-slot placeholder")
    _hook(plan, 0x44442F, "baaf944f00", lambda a: _save(a, files),
          "Stage all World200 planes and routes, publishing the marker after FAC close")
    _hook(plan, 0x44449A, "89e2e81fffffff", lambda a: _load(a, files),
          "Check the complete World200 slot before native object reconstruction")
    # Keep the original loop head a valid entry for the old back edge.
    _hook(plan, 0x4445AF, "a1e4025200", _timers,
          "Clear both runtime timers in every expanded terrain record on reload")
    _hook(plan, 0x44467E, "e80d720300", _fac_load,
          "Reject load when native FAC reconstruction fails", resume=True)
    _hook(plan, 0x47B599, "e825a8ffff", lambda a: _fac_close(a, close, error),
          "Carry FAC save stream errors through native rules cleanup", resume=True)
    _hook(plan, 0x47B8E8, "e8d6a4ffff", lambda a: _fac_close(a, close, None),
          "Reject a FAC read or close failure before reporting success", resume=True)


def install(plan: PatchPlan) -> None:
    """Install only into a dedicated, checked World200 candidate."""
    world = plan.world
    validate_world(world)
    if plan.resume_slot is not None and (type(plan.resume_slot) is not int or
                                         not 0 <= plan.resume_slot < SLOT_COUNT):
        raise ValueError("invalid World200 resume slot")
    buffers = world.to_world_buffers()
    terrain = plan.data("world200_initial_terrain", transpose_cells(buffers.terrain, 14))
    expected = plan.data("world200_expected_occupancy", transpose_cells(buffers.occupancy, 2))
    names = plan.data("world200_player_names", b"".join(
        p.name.encode("ascii").ljust(11, b"\0") for p in world.players))
    _install_slots(plan)
    seeding = plan.data("world200_seeding", bytes(1))
    _hook(plan, 0x40D6D0, "56575583ec0c", lambda a: _dirty_minimap(a, seeding),
          "Defer minimap presentation until the first full draw after free-game seeding")
    _hook(plan, SCENARIO, "5351565755", lambda a: _start(a, world, terrain, expected, names, seeding),
          "Build the validated mirrored free game through native object and rules calls")
    # The native rule engine has already loaded at 004013C5. Use the existing
    # direct game's WorldMap_Initialize and cleanup, irrespective of retail
    # command-line mode. No campaign or retail load menu is reachable here.
    # 00404715 publishes the indexed back surface only for 8 bpp. The
    # skipped movie/menu path normally switches out of the 16-bit mode.
    plan.edit(0x4013E7, bytes.fromhex("bb10000000"), bytes.fromhex("bb08000000"),
              "Create the indexed gameplay back surface before entering the direct world route")
    plan.edit(0x40141E, bytes.fromhex("80f9727574"),
              b"\xe9" + struct.pack("<i", 0x401555 - 0x401423),
              "Enter the dedicated World200 world bootstrap after strategic rules setup")
    _hook(plan, 0x40155A, "e8a1ae0400e8fca00000", lambda a: _entry(a, plan.resume_slot),
          "Start or resume the selected world and enter PlayGame only on success")
    _hook(plan, 0x40BAC0, "e8cb890300e896fbffff", lambda a: _entry(a, None, reload=True),
          "Return to cleanup on a rejected in-game World200 load")
    for va, before, after in ((0x44C2E1, "83e804", "83e80e"),
                              (0x44C313, "83e809", "83e81d"),
                              (0x44C338, "83ea03", "83ea08"),
                              (0x44C36A, "83e807", "83e810")):
        plan.edit(va, bytes.fromhex(before), bytes.fromhex(after),
                  "Center and clamp each player's initial camera for 29 by 16 full tiles")
