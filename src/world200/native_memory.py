"""Own World200 planes with the game's lifetime allocation and fixed prefix.

The sole Game_Init allocator call and the standard teardown still own the
same pointer. The player initializer also accepts temporary lobby records,
so only exact, live player pointers can clear expanded exploration.
"""

from __future__ import annotations

import hashlib
import struct

from .patch_plan import (
    FOG, GAME_BYTES, GAME_DATA, OCCUPANCY, ROUTES, TERRAIN, TRAPS, PatchPlan,
)

PLAYERS = 140024
PLAYER_BYTES = 1423
FOG_BYTES = 5000
PLAYER_COUNT = 5
CELLS = 40000


def _dword(value: int) -> bytes:
    return struct.pack("<I", value)


def _fill(offset: int, length: int, *, empty: bool = False) -> bytes:
    """ESI is gameData. Clear or fill only a DWORD-aligned region."""
    if offset < TERRAIN or offset % 4 or length % 4 or length <= 0 or offset + length > GAME_BYTES:
        raise ValueError("invalid World200 initialization region")
    return (b"\x8d\xbe" + _dword(offset)             # lea edi,[esi+offset]
            + b"\xb9" + _dword(length // 4)
            + (b"\x83\xc8\xff" if empty else b"\x31\xc0")
            + b"\xf3\xab")                         # rep stosd


def allocation_body() -> bytes:
    # Preserve the allocator return, caller flags, and the incoming DF.
    # The 500 army constructors still run at their original offsets.
    return (b"\x9c\x60\xfc\x89\xc6"                 # pushfd / pushad / cld / mov esi,eax
            + _fill(TERRAIN, GAME_BYTES - TERRAIN)
            + _fill(OCCUPANCY, CELLS * 2, empty=True)
            + b"\x61\x9d")


def _player_body(va: int) -> bytes:
    # ECX holds the exact incoming record. Reject pointers below the first
    # player with an unsigned range test, and aliases by testing the remainder.
    body = bytearray(b"\x9c\x60\x8b\x35" + _dword(GAME_DATA))
    body += b"\x85\xf6"                            # test esi,esi
    branches = [len(body)]
    body += b"\x74\x00"
    body += b"\x8d\x81" + _dword(2**32 - PLAYERS)  # lea eax,[ecx-PLAYERS]
    body += b"\x29\xf0\x3d" + _dword((PLAYER_COUNT - 1) * PLAYER_BYTES)
    branches.append(len(body))
    body += b"\x77\x00"
    body += b"\x31\xd2\xbb" + _dword(PLAYER_BYTES) + b"\xf7\xf3\x85\xd2"
    branches.append(len(body))
    body += b"\x75\x00"
    body += b"\x69\xc0" + _dword(FOG_BYTES) + b"\x01\xc6\xfc"
    body += _fill(FOG, FOG_BYTES)
    for branch in branches:
        body[branch + 1] = len(body) - (branch + 2)
    body += b"\x61\x9d"
    # Preserve the ordinary 1300-byte player record initialization too.
    body += b"\xe8" + struct.pack("<i", 0x473FD8 - (va + len(body) + 5))
    return bytes(body)


def install(plan: PatchPlan) -> None:
    plan.edit(0x4011A1, bytes.fromhex("b8 9ef20800"), b"\xb8" + _dword(GAME_BYTES),
              "Allocate the fixed prefix, all X-major planes, and route workspace together")
    before = bytes.fromhex("53 bb 30ed5000")
    prefix = allocation_body()
    plan.hook(0x4011BE, before, lambda _: prefix + before,
              "Initialize expanded storage on the allocator success branch only",
              fixups=(len(prefix) + 2,))
    plan.hook(0x44ADE0, bytes.fromhex("e8 f3910200"), _player_body,
              "Clear one live player's 5000-byte fog without affecting temporary records",
              fixups=(4,))

    # The new-game entry runs the options and unit reset suffix at 0044B0F5.
    # Replace the two nested 100x100 loops, including both increment tests.
    before = plan.read(0x44B20A, 0x44B274 - 0x44B20A)
    if hashlib.sha256(before).hexdigest() != (
            "f050edc72c7cb6a7e9627d645adb43e7afc3894fee00c5357b5241b6f7abaa6a"):
        raise ValueError("unexpected World200 occupancy reset preimage")
    body = (b"\x9c\x60\xfc\x8b\x35" + _dword(GAME_DATA)
            + _fill(OCCUPANCY, CELLS * 2, empty=True)
            + _fill(TRAPS, CELLS)
            + _fill(FOG, PLAYER_COUNT * FOG_BYTES)
            + _fill(ROUTES, GAME_BYTES - ROUTES)
            + b"\x61\x9d")
    plan.edit(0x44B20A, before, body.ljust(len(before), b"\x90"),
              "Reset all 40000 occupancy and trap cells, fog and pending orders after import",
              fixups=(5,))
