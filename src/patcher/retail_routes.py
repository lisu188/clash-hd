"""Cost-aware standard-map routes, retaining the native path format and ABI."""

from .partial_tile_clip import _Assembler


def _transfer(a, opcode, target):
    a.emit(opcode)
    a.u32(target - a.base - len(a.code) - 4)


def _search(p, va):
    # The original just filled both arrays, set the source distance to zero
    # and computed the target offsets. Its 64 KiB cost allocation uses only
    # [0, 100*256) on standard maps. Use [0x6400, 0xb220) as a FIFO of
    # 10,000 packed X:Y words and [0xb400, 0xdb10) as one queued byte/cell.
    # No extra allocation, game-state field or change to the saved queue.
    a = _Assembler(va)
    e, branch = a.emit, a.branch

    def pointer(value):
        p.relocate(va + len(a.code))
        a.u32(value)

    e("898424bc000000")  # displaced target Y offset
    e("60 8d6c2420 83ec20")  # PUSHAD, EBP = native ESP, 32 bytes of locals
    e("a1")
    pointer(0x5202E4)
    for field, local in ((140000, "d4"), (140004, "d0")):
        e("8b90")
        a.u32(field)
        e("4a 83fa63")  # require 1..100 in both dimensions
        branch("0f87", "native")
        e("42 8955" + local)

    # Keep one native event pump before the bounded in-memory search.
    e("b8")
    pointer(0x544CD8)
    e("31d2 8bb584000000")
    _transfer(a, "e8", 0x4605D0)
    _transfer(a, "e8", 0x40AE80)

    # Clear all queue flags. Native costs are X-major, stride 256. Word
    # distances use stride 100. Keep a direct pointer to the goal distance.
    e("8b7578 8dbE00b40000 31c0 b9c4090000 fc f3ab")
    e("8b7d74 8b85b8000000 0385bc000000 01f8 8945cc")
    e("8b4560 c1e008 0b4564 66898600640000")  # first packed node
    e("31c0 8945dc b002 8945d8")  # head, tail in bytes

    a.label("pop")
    e("8b45dc 3b45d8")
    branch("0f84", "finished")
    e("0fb7940600640000 83c002 3d204e0000 7502 31c0 8945dc")
    e("0fb6ca c1ea08 8955c8 894dc4")  # X and Y
    e("6bc264 01c8 c6840600b4000000 0fb70447 8945c0")
    e("8b55cc 663b02")  # no positive edge can improve the goal from here
    branch("0f83", "pop")
    e("31db")

    a.label("neighbor")
    e("8b93")
    pointer(0x513334)
    e("0355c8 3b55d4")
    branch("0f83", "next")
    e("8b8b")
    pointer(0x513338)
    e("034dc4 3b4dd0")
    branch("0f83", "next")
    e("89d0 c1e008 01c8 0fb60406 85c0")  # entry cost, zero blocks
    branch("0f84", "next")
    e("3b55c8")
    branch("0f84", "cardinal")
    e("3b4dc4")
    branch("0f84", "cardinal")
    e("6bc017 c1e804")  # native diagonal truncation: 23 * cost / 16

    a.label("cardinal")
    # Positive costs and strict improvement guarantee termination. A cell
    # already queued uses its newest distance when popped. Never truncate
    # a sum into either reserved sentinel (0xfffe and 0xffff).
    e("0345c0 81f8feff0000")
    branch("0f83", "next")
    e("52 6bd264 01ca 663b0457")
    branch("0f83", "restore")
    e("66890457 80bc1600b4000000")
    branch("0f85", "restore")
    e("c6841600b4000001 5a c1e208 01ca")
    e("8b45d8 6689940600640000 83c002 3d204e0000 7502 31c0 8945d8")
    branch("e9", "next")
    a.label("restore")
    e("5a")
    a.label("next")
    e("83c308 83fb40")
    branch("0f82", "neighbor")
    branch("e9", "pop")

    a.label("finished")
    # Tag the unused rectangle-expansion budget so an overlong optimal
    # route can retry the original search once. Keep stock backtracking.
    e("c78594000000 ffffffff 83c420 61")
    _transfer(a, "e9", 0x414CE6)
    a.label("native")
    e("83c420 61")
    _transfer(a, "e9", 0x414B31)
    return a.finish()


def _retry(a):
    # Both capacity failures arrive with the original scratch buffers live,
    # the source occupancy cleared and the discarded waypoints already freed.
    a.emit("8b7c2474 b8feff0000 b910270000 fc 66f3ab")  # reset 100x100 words
    a.emit("6b44246064 03442464 8b7c2474 66c704470000")  # source = 0
    a.emit("c784249400000019000000")
    _transfer(a, "e9", 0x414B31)


def _overflow(va):
    # The native backtracker rejects paths which exceed its fixed capacity.
    # A cheaper detour must not hide a shorter, representable native route.
    a = _Assembler(va)
    a.emit("89e8")
    _transfer(a, "e8", 0x461C70)  # free discarded waypoint buffer
    a.emit("83bc2494000000ff")
    a.branch("0f85", "give_up")
    _retry(a)
    a.label("give_up")
    _transfer(a, "e9", 0x414F5C)
    return a.finish()


def _finish_route(va):
    # The native road conversion can insert extra waypoints after a successful
    # backtrack. Run it once between occupancy restoration and scratch cleanup,
    # while we can still retry the stock search if the expanded route is full.
    a = _Assembler(va)
    a.emit("85ed")  # no raw route
    a.branch("0f84", "cleanup")
    # EAX still points to gameData + 200*sourceX + 2*sourceY. The converter
    # preserves EDI, consumes the raw path and frees it itself on overflow.
    a.emit("89c7 8b44247c 89ea")  # save source base, EAX = unit, EDX = path
    _transfer(a, "e8", 0x414400)
    a.emit("89c5 85ed")
    a.branch("0f85", "cleanup")
    a.emit("83bc2494000000ff")  # only retry the cost-aware search
    a.branch("0f85", "cleanup")
    a.emit("66c787567d0800ffff")  # clear occupancy until 0x414F96 restores it
    _retry(a)
    a.label("cleanup")
    a.emit("8b442474 31ff")  # displaced scratch cleanup
    _transfer(a, "e9", 0x414FA3)
    return a.finish()


def build(p):
    # Install after initializing both offsets. The one-time fallback branches
    # straight to the old loop after resetting the native source distance.
    p.hook(0x414B2A, "898424bc000000", lambda va: _search(p, va),
           "10 Relax reachable tiles outside the direct rectangle using native movement costs")
    p.hook(0x414F55, "89e8 e814cd0400", _overflow,
           "10 Retain a representable native route if the cheapest detour exceeds the waypoint limit")
    p.hook(0x414F9D, "8b442474 31ff", _finish_route,
           "10 Retry stock pathfinding if road conversion exhausts the waypoint capacity")
    p.replace(0x414FB9, "85ed 7438", bytes.fromhex("eb3a 9090"),
              "10 Skip the old road conversion site after converting before scratch cleanup")
