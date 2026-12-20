"""Native World200 strategy-map routes for the dedicated Complete HD parent.

Replace Unit_MoveTrack with Dial's weighted shortest-path algorithm. All live
cells use the native merged-profile callback. A positive BYTE edge costs at
most floor(23*255/16) = 366 including diagonals, so 512 circular buckets can
represent the entire active distance window. Distances and indices stay DWORDs.
The engine gets only its existing reversed, cumulative, 404-byte path record.
"""

from __future__ import annotations

import struct

from src.patcher.partial_tile_clip import _Assembler
from .patch_plan import GAME_BYTES, GAME_DATA, OCCUPANCY, ROUTES, ROUTE_BYTES, TERRAIN, PatchPlan

ARMY = 0x23EE6
ARMIES = 500
STRIDE = 725
QUEUE = 316
LEGACY_QUEUE = 0x514C3257  # W2LQ, consumed once for a staged v2 empty queue.
BUILDINGS = 0x7C6EA
BUILDING_STRIDE = 467
BRIDGES = 0x52556C
SEARCH = 0x4147A0
GENERATION = ROUTES + ARMIES * 16
SCRATCH = ROUTES + ROUTE_BYTES
# Transient header relative to SCRATCH
# 00 pending native path pointer, 04 slot, 08 full step count, 0c busy,
# 10 pending descriptor, 20 stack pointer, 24 source index, 28 target index,
# 2c pending bucket members, 30 cursor distance, 34 X, 38 Y, 3c raw path.
PROFILE = 0x80
CELLS = 200 * 200
BUCKETS = 512
COST = 0x100
DIST = COST + CELLS
PRED = DIST + CELLS * 4
NEXT = PRED + CELLS * 4
PREV = NEXT + CELLS * 4
HEAD = PREV + CELLS * 4
TRACE = HEAD + BUCKETS * 4
END = SCRATCH + TRACE + CELLS * 4
# 414400 inserts up to one road corner per step and rejects 98 entries.
SEGMENT = 48
TILE, NEAR_TILE, BUILDING, NEAR_BUILDING, TEMPLE, PORT = range(1, 7)


class _Code(_Assembler):
    """Emit 32-bit displacements, rel32 transfers, and relocated operands."""

    def __init__(self, base: int, fields: list[int]):
        super().__init__(base)
        self.fields = fields

    def disp(self, op: str, offset: int) -> None:
        self.emit(op)
        self.u32(offset)

    def pointer(self, op: str, address: int) -> None:
        self.emit(op)
        self.fields.append(len(self.code))
        self.u32(address)

    def transfer(self, target: int, opcode: str = "e8") -> None:
        self.emit(opcode)
        self.u32(target - self.base - len(self.code) - 4)

    def jump(self, label: str) -> None:
        self.branch("e9", label)


def _costs(a: _Code) -> None:
    # EBP is a PUSHAD frame. The five args are EAX army id, EDX source X,
    # EBX source Y, ECX target X, [entry ESP+4] target Y. Callee pops one.
    a.emit("60 fc 89e5")
    a.pointer("8b35", GAME_DATA)
    a.emit("85f6")
    a.branch("0f84", "reject")
    a.disp("81c6", SCRATCH)
    a.emit("837e0c00")
    a.branch("0f85", "reject")
    a.emit("c7460c01000000 31c0 8906 894608 894610 894614 894618 89461c")
    a.emit("817d1cf4010000")
    a.branch("0f83", "fail")
    for offset in ("10", "14", "18", "24"):
        a.emit(f"817d{offset}c8000000")
        a.branch("0f83", "fail")
    a.emit("8b451c 894604 69c0d5020000")
    a.disp("8d9406", ARMY - SCRATCH)  # EDX = stack record
    a.emit("895620 66837a06ff")
    a.branch("0f84", "fail")
    a.emit("8a4204 3c05")
    a.branch("0f83", "fail")
    a.emit("884611 0fb702 3b4514")
    a.branch("0f85", "fail")
    a.emit("0fb74a02 3b4d10")
    a.branch("0f85", "fail")
    a.emit("69c0c8000000 01c8 894624")  # source = X * 200 + Y
    a.emit("8b4518 8b4d24 884612 884e13 69c0c8000000 01c8 894628 3b4624")
    a.branch("0f84", "fail")
    a.pointer("a1", BRIDGES)
    a.emit("85c0 0f954616")
    # Call sites are unique within the authenticated image. Other direct
    # callers include probes, which must never publish a pending descriptor.
    a.emit("c6461001")
    for ret, mode in ((0x415347, NEAR_TILE), (0x415661, BUILDING),
                      (0x415A91, NEAR_BUILDING), (0x43FC42, TEMPLE), (0x4433A8, PORT)):
        a.pointer("817d20", ret)
        a.emit(f"7504 c64610{mode:02x}")
    a.disp("8d86", PROFILE)
    a.transfer(0x413920)  # Native movement profile, EDX still holds the stack.
    # The source distance is seeded separately. Its own occupant can therefore
    # remain in place throughout traversal, including all early exits.
    a.emit("31ff")
    a.label("cost")
    a.emit("89f8 31d2 b9c8000000 f7f1 89c3 89d1 8b4620")
    a.disp("8d96", PROFILE)
    a.transfer(0x413F50)
    a.disp("88843e", COST)  # [ESI+EDI+COST] = AL
    a.emit("47 81ff409c0000")
    a.branch("0f82", "cost")
    a.emit("8b4628")
    a.disp("80bc06", COST)
    a.emit("00")
    a.branch("0f84", "fail")


def _buckets(a: _Code) -> None:
    # A discovered but unsettled node owns a single doubly-linked slot.
    # Never re-open a settled node, since all traversed edges are positive.
    a.emit("b8ffffffff")
    for start, count in ((DIST, CELLS), (HEAD, BUCKETS)):
        a.disp("8dbe", start)
        a.disp("b9", count)
        a.emit("f3ab")
    a.emit("8b5e24")
    a.disp("89849e", NEXT)
    a.disp("89849e", PREV)
    a.disp("899e", HEAD)
    a.emit("31c0 894630")
    a.disp("89849e", DIST)
    a.emit("c7462c01000000")
    a.label("pop")
    a.emit("837e2c00")
    a.branch("0f84", "fail")
    a.label("seek")
    a.emit("8b4630 25ff010000")
    a.disp("8bbc86", HEAD)
    a.emit("83ffff")
    a.branch("0f85", "found")
    a.emit("ff4630")
    a.jump("seek")
    a.label("found")
    a.emit("ff4e2c 3b7e28")
    a.branch("0f84", "trace")
    a.disp("8b94be", NEXT)
    a.disp("899486", HEAD)
    a.emit("83faff")
    a.branch("0f84", "neighbors")
    a.disp("c78496", PREV)
    a.u32(-1)
    a.label("neighbors")
    a.emit("89f8 31d2 b9c8000000 f7f1 894634 895638")
    for dx, dy in ((1, 0), (0, 1), (-1, 0), (0, -1), (1, 1), (-1, 1), (1, -1), (-1, -1)):
        skip = f"skip_{dx}_{dy}"
        for offset, delta in (("34", dx), ("38", dy)):
            if delta:
                a.emit(f"817e{offset}")
                a.u32(0 if delta < 0 else 199)
                a.branch("0f84", skip)
        a.disp("8d9f", dx * 200 + dy)  # EBX neighbor index
        a.disp("0fb6841e", COST)
        a.emit("85c0")
        a.branch("0f84", skip)
        if dx and dy:
            a.emit("6bc017 c1e804")  # native 23/16 diagonal tariff
        a.emit("034630")
        a.disp("3b849e", DIST)
        a.branch("0f83", skip)
        a.branch("e8", "relax")
        a.label(skip)
    a.jump("pop")

    # EBX neighbor, EDI predecessor, EAX improved distance. Remove an old
    # queue position before insertion, so memory stays O(cells), even on ties.
    a.label("relax")
    a.emit("55")
    a.disp("8b8c9e", DIST)
    a.emit("83f9ff")
    a.branch("0f84", "new")
    a.disp("8b949e", PREV)
    a.disp("8bac9e", NEXT)
    a.emit("83faff")
    a.branch("0f85", "middle")
    a.emit("81e1ff010000")
    a.disp("89ac8e", HEAD)
    a.jump("unlink")
    a.label("middle")
    a.disp("89ac96", NEXT)
    a.label("unlink")
    a.emit("83fdff")
    a.branch("0f84", "enqueue")
    a.disp("8994ae", PREV)
    a.jump("enqueue")
    a.label("new")
    a.emit("ff462c")
    a.label("enqueue")
    a.disp("89849e", DIST)
    a.disp("89bc9e", PRED)
    a.emit("25ff010000")
    a.disp("8b9486", HEAD)
    a.disp("89949e", NEXT)
    a.disp("c7849e", PREV)
    a.u32(-1)
    a.emit("83faff")
    a.branch("0f84", "first")
    a.disp("899c96", PREV)
    a.label("first")
    a.disp("899c86", HEAD)
    a.emit("5d c3")


def _trace(a: _Code) -> None:
    # Backtrack to the source before choosing the first segment. Even the
    # most expensive 48-step segment costs at most 17,568 AP, below FFFE.
    a.label("trace")
    a.emit("31db")
    a.label("walk")
    a.emit("3b7e24")
    a.branch("0f84", "pack")
    a.emit("81fb409c0000")
    a.branch("0f83", "fail")
    a.disp("89bc9e", TRACE)
    a.disp("8bbcbe", PRED)
    a.emit("43")
    a.jump("walk")
    a.label("pack")
    # Refuse a long order before returning a path to the native AI if the
    # next continuation could not be committed. Short paths need no tag.
    a.disp("81fb", SEGMENT)
    a.branch("0f86", "allocate")
    a.disp("83be", GENERATION - SCRATCH)
    a.emit("ff")
    a.branch("0f84", "fail")
    a.label("allocate")
    a.emit("895e08 b894010000")
    a.transfer(0x461C00)
    a.emit("85c0")
    a.branch("0f84", "fail")
    a.emit("89463c 89c7 31c0 b965000000 f3ab 8b7e3c 8b5e08 89d9")
    a.disp("81f9", SEGMENT)
    a.branch("0f87", "split")
    a.emit("c6461000")
    a.jump("write")
    a.label("split")
    a.disp("b9", SEGMENT)
    a.label("write")
    a.emit("890f 8d3c8f")
    a.label("waypoint")
    a.emit("4b")
    a.disp("8b849e", TRACE)
    a.disp("8b9486", DIST)
    a.emit("66895702 31d2 51 b9c8000000 f7f1 59 8807 885701 83ef04 49")
    a.branch("0f85", "waypoint")
    a.emit("8b4620 8b563c")
    a.transfer(0x414400)  # Native flying-unit bypass and bridge corners.
    a.emit("85c0")
    a.branch("0f84", "fail")
    a.emit("8906 668b4804 66894e14")
    a.jump("result")
    a.label("fail")
    a.emit("31c0")
    a.label("result")
    a.emit("c7460c00000000")
    a.jump("return")
    a.label("reject")
    a.emit("31c0")
    a.label("return")
    a.emit("89451c 61 c20400")


def _search(va: int, fields: list[int]) -> bytes:
    a = _Code(va, fields)
    _costs(a)
    _buckets(a)
    _trace(a)
    return a.finish()


def _approach_planes(plan: PatchPlan) -> None:
    # Near-tile and building wrappers temporarily vacate the target footprint,
    # then restore it. Their pre/post accesses must use the same live planes.
    for va in (0x4152E4, 0x4153C0, 0x41549A, 0x4154DD, 0x41551B, 0x4156D8,
               0x415719, 0x415772, 0x4159B2, 0x4159FD, 0x415A3A, 0x415B07,
               0x415B48, 0x415B8A):
        op = ("8d34f500000000", "69f61000000090") if va == 0x415B8A else (
            "8d04c500000000", "69c01000000090")
        plan.edit(va, *map(bytes.fromhex, op), "Double approach occupancy stride")
    for dy, sites in (
        (0, (0x4152F4, 0x4152FC, 0x4153D4, 0x4154B2, 0x4154EB, 0x4156F1,
             0x41573D, 0x4159D2, 0x415A0A, 0x415B1F, 0x415B5C)),
        (2, (0x4154FD, 0x415528, 0x41574F, 0x415781, 0x415A1C, 0x415A47,
             0x415B6C, 0x415B97)),
    ):
        for va in sites:
            plan.edit(va, struct.pack("<I", 0x87D56 + dy), struct.pack("<I", OCCUPANCY + dy),
                      "Move approach occupancy change or restoration into World200")
    # Terrain arithmetic starts from X*25. 112*25 gives the new stride.
    for va, old, op in (
        (0x415540, "8d04c500000000 89c2 8d04c500000000 29d0", "6bc070 05"),
        (0x415597, "8d04c500000000 8d0cc500000000 29c1", "6bc870 81c1"),
        (0x4155D6, "8d04c500000000 89c2 8d04c500000000 29d0", "6bc070 05"),
        (0x415797, "8d04c500000000 89c2 8d04c500000000", "6bc070 05"),
        (0x4158E7, "8d04c500000000 8d1cc500000000 29c3", "6bd870 81c3"),
        (0x415928, "8d34f500000000 89f0 8d34f500000000", "6bf670 81c6"),
    ):
        before = bytes.fromhex(old)
        after = bytes.fromhex(op) + struct.pack("<I", TERRAIN)
        plan.edit(va, before, after.ljust(len(before), b"\x90"), "World200 building approach terrain")
    for va, old in ((0x4157AD, "29d0"), (0x415939, "29c6")):
        plan.edit(va, bytes.fromhex(old), b"\x90\x90", "Use computed approach terrain row")


def _building_guard(va: int, fields: list[int], before: bytes) -> bytes:
    a = _Code(va, fields)
    a.emit("60 3df4010000")
    a.branch("0f83", "invalid")
    a.emit("83fa64")
    a.branch("0f83", "invalid")
    a.pointer("a1", GAME_DATA)
    a.disp("69d2", BUILDING_STRIDE)
    a.disp("8d8410", BUILDINGS)
    a.emit("b9c8000000 8a5004 80fa03")
    a.branch("0f87", "invalid")
    a.emit("feca 80fa01 7701 49")
    # Footprints of kinds 1 and 2 require space for X+1 and Y+1.
    a.emit("3808")
    a.branch("0f83", "invalid")
    a.emit("384801")
    a.branch("0f83", "invalid")
    a.jump("good")
    a.label("invalid")
    a.emit("61 31c0 c3")
    a.label("good")
    a.emit("61")
    a.code.extend(before)
    return a.finish()


def _approach_guards(plan: PatchPlan) -> None:
    before = bytes.fromhex("5351565755")
    for site in (0x415450, 0x415970):
        fields = []
        plan.hook(site, before, lambda va: _building_guard(va, fields, before),
                  "Guard army, building, and complete footprint before temporary writes", fixups=fields)
    # Near approaches remove the final step. Do so only on the last segment,
    # or the native stop-short rule would drop each segment's handoff tile.
    for site, old, cleanup in (
        (0x415347, "89c285c0745b", 0x4153A8), (0x415661, "89c185c07449", 0x4156B0),
        (0x415A91, "89c185c07453", 0x415AEA), (0x4433A8, "89c185c07450", 0x4433FE),
    ):
        fields = []

        def body(va):
            a = _Code(va, fields)
            a.emit(old[:8])  # MOV result,EAX; TEST EAX,EAX
            a.transfer(cleanup, "0f84")
            a.emit("50")
            a.pointer("a1", GAME_DATA)
            a.disp("80b8", SCRATCH + 16)
            a.emit("00 58")
            a.transfer(cleanup, "0f85")
            return a.finish()

        plan.hook(site, bytes.fromhex(old), body, "Preserve an intermediate approach segment", fixups=fields)


def _slot(a: _Code, reject: str) -> None:
    # Input EDI = queue address. Return EBP=gameData, EAX=army id, ECX=slot.
    # This also rejects temporary stack records used in movement previews.
    a.pointer("8b2d", GAME_DATA)
    a.emit("85ed")
    a.branch("0f84", reject)
    a.emit("89f8 29e8")
    a.disp("2d", ARMY + QUEUE)
    a.emit("31d2")
    a.disp("b9", STRIDE)
    a.emit("f7f1 85d2")
    a.branch("0f85", reject)
    a.disp("3d", ARMIES)
    a.branch("0f83", reject)
    a.emit("89c1 c1e104")
    a.disp("8d8c0d", ROUTES)


def _publish(a: _Code) -> None:
    # EDI=army queue, ESI=native 404-byte result about to be copied (zero
    # cancels). Commit only that same search result, never an AI distance probe.
    a.emit("9c 60")
    _slot(a, "done")
    a.emit("31d2 8911 895104 895108 89510c 85f6")
    a.branch("0f85", "copy")
    a.emit("8917")
    a.jump("done")
    a.label("copy")
    a.disp("8d9d", SCRATCH)
    a.emit("3933")
    a.branch("0f85", "done")
    a.emit("8913 394304")
    a.branch("0f85", "done")
    a.emit("807b1000")
    a.branch("0f84", "done")
    a.emit("833e00")
    a.branch("0f84", "done")
    a.emit("668b4604 663b4314")
    a.branch("0f85", "done")
    # Keep the native building ID as well as coordinates, so a replacement
    # at the same location cannot be mistaken for the original target.
    a.emit("8a4310 2c03 3c01")
    a.branch("0f87", "generation")
    a.emit("0fb64312 69c0c8000000 0fb65313 01d0")
    a.disp("0fb78445", OCCUPANCY)
    a.emit("2d00800000 83f864")
    a.branch("0f83", "reject")
    a.emit("89431c")
    a.label("generation")
    a.disp("8b85", GENERATION)
    a.emit("40")
    a.branch("0f84", "reject")
    a.disp("8985", GENERATION)
    a.emit("894318 8d7310 89cf b904000000 fc f3a5")
    a.jump("done")
    a.label("reject")
    a.emit("c70600000000")  # Do not silently downgrade an invalid long order.
    a.label("done")
    a.emit("61 9d c3")


def _live(a: _Code, invalid: str) -> None:
    # The independent owner, generation, and endpoint checks also protect
    # restored routes before the first AP can be consumed.
    a.emit("6683bf")
    a.u32(6 - QUEUE)
    a.emit("ff")
    a.branch("0f84", invalid)
    a.emit("8a5101")
    a.disp("3a97", 4 - QUEUE)
    a.branch("0f85", invalid)
    a.emit("8b5108 85d2")
    a.branch("0f84", invalid)
    a.disp("3b95", GENERATION)
    a.branch("0f87", invalid)
    a.emit("668b5104 663b5704")
    a.branch("0f85", invalid)


def _check_order(a: _Code, publish: int, refill: int) -> None:
    # ESI army pointer. Untagged native orders remain untouched.
    a.emit("9c 60")
    a.disp("8dbe", QUEUE)
    _slot(a, "done")
    a.emit("803900")
    a.branch("0f84", "done")
    a.emit("833f00")
    a.branch("0f85", "queued")
    # Ordinary empty orders are cancellations. Only a v2 migration record
    # has the explicit one-shot marker in its unused final waypoint.
    a.disp("81bf", 400)
    a.u32(LEGACY_QUEUE)
    a.branch("0f85", "invalid")
    a.disp("c787", 400)
    a.u32(0)
    a.transfer(refill)
    a.jump("done")
    a.label("queued")
    a.emit("833f64")
    a.branch("0f87", "invalid")
    _live(a, "invalid")
    a.jump("done")
    a.label("invalid")
    a.emit("31f6")
    a.transfer(publish)
    a.label("done")
    a.emit("61 9d c3")


def _refill(a: _Code, publish: int) -> None:
    # ESI army pointer. Only an exhausted, matching segment may issue a new
    # search. Re-enter the actual native wrapper for the saved kind of goal.
    a.emit("60 c744241c00000000")
    a.disp("8dbe", QUEUE)
    _slot(a, "done")
    a.emit("833f00")
    a.branch("0f85", "done")
    a.emit("803900")
    a.branch("0f84", "done")
    _live(a, "cancel")
    a.emit("0fb65104 663916")
    a.branch("0f85", "cancel")
    a.emit("0fb65105 66395602")
    a.branch("0f85", "cancel")
    a.emit("0fb65102 81fac8000000")
    a.branch("0f83", "cancel")
    a.emit("0fb65903 81fbc8000000")
    a.branch("0f83", "cancel")
    # The target can disappear or be replaced while an army is travelling.
    a.emit("803906")
    a.branch("0f87", "cancel")
    a.branch("0f85", "building")
    a.disp("3b95", 0x8F286)
    a.branch("0f85", "cancel")
    a.disp("3b9d", 0x8F28A)
    a.branch("0f85", "cancel")
    a.label("building")
    a.emit("803903")
    a.branch("0f82", "ready")
    a.emit("803904")
    a.branch("0f87", "ready")
    a.emit("83790c64")
    a.branch("0f83", "cancel")
    a.emit("50")
    a.disp("69410c", BUILDING_STRIDE)
    a.disp("8d8405", BUILDINGS)
    a.emit("3810")
    a.branch("0f85", "wrong")
    a.emit("385801")
    a.branch("0f85", "wrong")
    a.emit("69c2c8000000 01d8")
    a.disp("0fb78445", OCCUPANCY)
    a.emit("2d00800000 3b410c")
    a.branch("0f85", "wrong")
    a.emit("58")
    a.jump("ready")
    a.label("wrong")
    a.emit("58")
    a.jump("cancel")
    a.label("ready")
    a.pointer("ff35", BRIDGES)
    a.emit("50 0fb64106")
    a.pointer("a3", BRIDGES)
    a.emit("58")
    for mode, target in ((NEAR_TILE, 0x415210), (BUILDING, 0x415450),
                         (NEAR_BUILDING, 0x415970), (TEMPLE, 0x43FBA0), (PORT, 0x443240)):
        a.emit(f"8039{mode:02x}")
        a.branch("0f85", f"after_{mode}")
        if mode in (BUILDING, NEAR_BUILDING):
            a.emit("8b510c")
        a.transfer(target)
        a.jump("got")
        a.label(f"after_{mode}")
    a.emit("53 89d1 0fb716 0fb75e02")
    a.transfer(SEARCH)
    a.label("got")
    a.pointer("8f05", BRIDGES)
    a.emit("85c0")
    a.branch("0f84", "cancel")
    a.emit("89c6")
    a.transfer(publish)
    a.emit("833e00 0f9544241c b965000000 fc f3a5")
    a.transfer(0x461C70)
    a.jump("done")
    a.label("cancel")
    a.emit("31f6")
    a.transfer(publish)
    a.label("done")
    a.emit("61 c3")


def _call(va: int, target: int) -> bytes:
    return b"\xe8" + struct.pack("<i", target - va - 5)


def _routine(plan: PatchPlan, name: str, emit, *args) -> int:
    fields = []

    def body(va):
        a = _Code(va, fields)
        emit(a, *args)
        return a.finish()

    return plan.code("world200_route_" + name, body, fixups=fields)


def _handoff(plan: PatchPlan, publish: int) -> None:
    refill = _routine(plan, "refill", _refill, publish)
    check = _routine(plan, "check", _check_order, publish, refill)
    # ESI is the selected army and still points at the same record on the
    # zero-count exit. A successful handoff re-enters at the native cumulative
    # cost reset and AP test, so partial-turn AP cannot be charged twice.
    before = bytes.fromhex("8d863c010000")
    for site in (0x410389, 0x411A34):
        plan.hook(site, before, lambda va: _call(va, check) + before,
                  "Validate the army and generation before consuming a queued order")
    plan.hook(0x411F90, bytes.fromhex("8b903c010000"),
              lambda va: bytes.fromhex("56 89c6") + _call(va + 3, check) + bytes.fromhex("5e 8b903c010000"),
              "Resolve a migrated queue before testing the first step AP")

    def resume(va):
        a = _Code(va, [])
        a.transfer(refill)
        a.emit("85c0")
        a.transfer(0x4104ED, "0f85")
        a.emit("89f0")
        a.transfer(0x40FA20)
        return a.finish()

    plan.hook(0x4105B1, bytes.fromhex("89f0 e868f4ffff"), resume,
              "Continue at a consumed World200 segment before clearing ready flags")


# Registers ESI=source and EDI=army queue at each 101-DWORD copy. The
# following call is relocated, with its old displacement checked separately.
COPY_FREE = (
    0x40900B, 0x40913E, 0x4095F8, 0x409AB3, 0x424E83, 0x424F44,
    0x4531E8, 0x45337E, 0x453534, 0x4536C5, 0x453864, 0x4539DF,
    0x453C30, 0x453E0B, 0x454086, 0x4543D6, 0x454649, 0x454909,
    0x454DC7, 0x457B80, 0x457BEA, 0x4583E9, 0x4584F0, 0x458BB1,
)
COPY_EXECUTE = (0x41AE9F, 0x41B921, 0x422D07)


def _copies(plan: PatchPlan, publish: int) -> None:
    for target, sites in ((0x461C70, COPY_FREE), (0x410330, COPY_EXECUTE), (0x40FA50, (0x41F5EE,))):
        for site in sites:
            def body(va, call=target):
                return _call(va, publish) + b"\xf3\xa5" + _call(va + 7, call)

            plan.hook(site, b"\xf3\xa5" + _call(site + 2, target), body,
                      "Bind the committed queue to its World200 destination")
    for sites, old, fields in (
        ((0x406EC5, 0x4092A7, 0x40B446), "f3a5 a1581b5100", (8,)),
        ((0x457918,), "f3a5 668b44240e", ()),
        ((0x45798B,), "f3a5 8b442404", ()),
    ):
        for site in sites:
            before = bytes.fromhex(old)
            plan.hook(site, before, lambda va, b=before: _call(va, publish) + b,
                      "Bind the selected army queue on native movement copy", fixups=fields)
    # The hospital scan can now find a second, cheaper route beyond the old
    # search radius. Its destination is embedded in an army, never heap-owned.
    plan.edit(0x45796F, _call(0x45796F, 0x461C70), b"\x90" * 5,
              "Replace an inline hospital queue without freeing the army record")


def _cancellations(plan: PatchPlan, publish: int) -> None:
    def cancel(site, old, *queue_addresses):
        before = bytes.fromhex(old)

        def body(va):
            a = _Code(va, [])
            for address in queue_addresses:
                a.emit("9c 60 " + address + " 31f6")
                a.transfer(publish)
                a.emit("61 9d")
            a.code.extend(before)
            return a.finish()

        plan.hook(site, before, body, "Cancel continuation on stop, replacement or army lifecycle change")

    for modrm, sites in (("02", (0x409B21,)), ("28", (0x409C27,)), ("01", (0x453280,)),
                         ("06", (0x453426, 0x4535D9, 0x453751, 0x453909, 0x453A7B, 0x454966)),
                         ("03", (0x453E3A,)), ("07", (0x45412F, 0x45447C, 0x4546EC))):
        for site in sites:
            cancel(site, f"c784{modrm}2240020000000000", f"8dbc{modrm}22400200")
    for site, modrm in ((0x453C65, "02"), (0x454BF1, "01"), (0x454E21, "02")):
        cancel(site, f"c784{modrm}3c01000000000000", f"8dbc{modrm}3c010000")
    cancel(0x4108BE, "89bc0122400200", "8dbc0122400200")
    for site in (0x41095A, 0x410CBB, 0x412508, 0x43E56E):
        cancel(site, "c70000000000", "89c7")
    # Apply lifecycle cancellation on successful mutation, never on a failed
    # split/merge request. Unit_Kill also retires the merged-away source.
    cancel(0x40F4FA, "c7813c01000000000000", "8db93c010000")
    for site in (0x40F730, 0x40F800):
        cancel(site, "53515289c1", "8db83c010000")
    cancel(0x422D95, "c685d002000000", "8dbd3c010000")
    cancel(0x42321D, "c685d002000000", "8dbd3c010000", "8dbb3c010000")


def _destination(a: _Code) -> None:
    # EDI points at the active queue. A second human click and AI order
    # comparisons need the final destination, not an intermediate endpoint.
    a.emit("9c 8b4704 60")
    _slot(a, "done")
    a.emit("803900")
    a.branch("0f84", "done")
    _live(a, "done")
    a.emit("668b4102 668944241c")
    a.label("done")
    a.emit("61 9d c3")


def _draw_step(va: int, destination: int) -> bytes:
    """Translate only the cross in the reversed queue, preserving native footprints."""
    a = _Code(va, [])
    # 004184E9 walks EDX from the queue base at [ESP+40h]. Its first
    # entry is the endpoint. Later entries and all neighbour reads still
    # need the real local path to compute adjacent footprint directions.
    a.emit("8b4a04 3b542440")
    a.branch("0f85", "store")
    a.emit("50 57 89d7")
    a.transfer(destination)
    a.emit("5f 39c8")
    a.branch("0f84", "restore")
    # Use the deferred marker while another segment is needed. Only the
    # painter sees this cost. The next click and queue retain their real AP.
    a.emit("89c1 81c90000ffff")
    a.label("restore")
    a.emit("58")
    a.label("store")
    a.emit("894c2444")
    return a.finish()


def _distance(a: _Code) -> None:
    # Rules_GetPathDistanceToObject returns *steps*, not AP. Its temporary
    # path is freed by the caller and must never commit a continuation.
    a.emit("8b10 60")
    a.pointer("8b35", GAME_DATA)
    a.disp("81c6", SCRATCH)
    a.emit("3906")
    a.branch("0f85", "done")
    a.emit("c70600000000 807e1000")
    a.branch("0f84", "done")
    a.emit("8b6e08 807e1002")
    a.branch("0f85", "corners")
    a.emit("4d")  # Near-tile wrapper stops short of an occupied tile.
    a.label("corners")
    a.emit("8b4620")
    a.transfer(0x422BA0)
    a.emit("85c0")
    a.branch("0f85", "cap")
    # Count the native road corner that would be inserted on each diagonal
    # of the full trace. COST still contains the wrapper's temporary vacancies.
    a.emit("31ff")
    a.label("step")
    a.disp("8b84be", TRACE)
    a.disp("8b9486", PRED)
    a.emit("89d1 29c1 bb01000000")
    for delta in (201, -199):  # predecessor.Y == current.Y + 1
        a.disp("81f9", delta)
        a.branch("0f84", "diagonal")
    a.emit("bbffffffff")
    a.disp("81f9", 199)
    a.branch("0f84", "diagonal")
    a.disp("81f9", -201)
    a.branch("0f85", "next")
    a.label("diagonal")
    for reg in ("c8", "ca"):
        a.emit(f"6b{reg}0e")
        a.disp("6683bc0e", TERRAIN + 4 - SCRATCH)
        a.emit("ff")
        a.branch("0f84", "next")
    a.emit("01d8 29da")
    for sib, reg, skip in (("06", "c8", "other"), ("16", "ca", "next")):
        a.disp("80bc" + sib, COST)
        a.emit("00")
        a.branch("0f84", skip)
        a.emit(f"6b{reg}0e")
        a.disp("6683bc0e", TERRAIN + 4 - SCRATCH)
        a.emit("ff")
        a.branch("0f85", "extra")
        if skip == "other":
            a.label("other")
    a.jump("next")
    a.label("extra")
    a.emit("45")
    a.label("next")
    a.emit("47 3b7e08")
    a.branch("0f82", "step")
    a.label("cap")
    # Native AI uses 1000 as the unreachable sentinel.
    a.emit("81fde7030000 7605 bde7030000 896c2414")
    a.label("done")
    a.emit("61 c3")


def _targets(plan: PatchPlan) -> None:
    destination = _routine(plan, "destination", _destination)
    plan.hook(0x4184E9, bytes.fromhex("8b4a04 894c2444"),
              lambda va: _draw_step(va, destination),
              "Draw the selected army's cross at the verified final destination")
    for sites, old, setup, restore in (
        ((0x409B9E,), "29c0 8b448204", "29c0 57 89d7", "5f"),
        ((0x415CD6,), "29c9 8b448804", "29c9 57 89c7", "5f"),
        ((0x453220, 0x453B37, 0x4540EF, 0x4546AC), "8b849040010000", "57 8db83c010000", "5f"),
        ((0x4533BD, 0x453A17, 0x453D18), "8b848240010000", "57 8dba3c010000", "5f"),
        ((0x4536FA,), "8b9c9040010000", "50 57 8db83c010000", "5f 89c3 58"),
    ):
        for site in sites:
            def compare(va, pre=setup, post=restore):
                prefix = bytes.fromhex(pre)
                return prefix + _call(va + len(prefix), destination) + bytes.fromhex(post)

            plan.hook(site, bytes.fromhex(old), compare, "Compare queued destination across segments")
    # Cached lengths describe one segment. A long order always takes the
    # native query's fresh-search branch, without changing its live queue.
    old = bytes.fromhex("8b940722400200")
    body = old + bytes.fromhex("50 89f0 c1e004 80bc07") + struct.pack("<I", ROUTES) + bytes.fromhex(
        "00 58 7402 31d2")
    plan.hook(0x453E99, old, lambda _: body, "Avoid a segment-only AI distance cache hit")
    distance = _routine(plan, "distance", _distance)
    plan.hook(0x453FC9, bytes.fromhex("8b10 e8a0dc0000"),
              lambda va: _call(va, distance) + _call(va + 5, 0x461C70),
              "Report full route length to native strategic AI and discard probe")


def install(plan: PatchPlan) -> None:
    """Requires native_costs.install on the same World200 plan."""
    if END > GAME_BYTES or GENERATION + 4 > SCRATCH:
        raise ValueError("World200 route storage does not fit gameData")
    fields = []
    plan.hook(SEARCH, bytes.fromhex("565581ecfc000000"), lambda va: _search(va, fields),
              "Weighted 40,000-cell search with native path records", fixups=fields, resume=False)
    _approach_planes(plan)
    _approach_guards(plan)
    publish = _routine(plan, "publish", _publish)
    _handoff(plan, publish)
    _copies(plan, publish)
    _cancellations(plan, publish)
    _targets(plan)
