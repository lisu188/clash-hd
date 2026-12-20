#!/usr/bin/env python3
"""Compare the user's original and the 1080p controls build on an emulated x86 CPU.

This local-only test runs the game's pointer, mask-read and poll code. A pair
of modeled DirectInput devices supply relative packets and refusal responses.
No host window, Windows input, debugger, game process or capture is used.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import random
import struct
import sys

import unicorn as uc
from unicorn import x86_const as x

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_controls as recipe

BASE, BACKEND, POINTER = 0x400000, 0x545198, 0x544CD8
SETUP, POLL, UPDATE = 0x47BD10, 0x47BFD0, 0x460A50
ROOT, MOUSE, KEYS = 0x1000000, 0x1000010, 0x1000020
STOP, STACK = ROOT + 0x8000, ROOT + 0x1F000
LOST, REFUSED, ABSENT = 0x8007001E, 0x80070005, 0x8007000C
KEYS_DOWN = bytes(0x80 if i in (28, 57, 203) else 0 for i in range(256))
MOVING = (7, -5, 0x80, 0x80, 0x80, KEYS_DOWN)
RELEASED = (0, 0, 0, 0, 0, bytes(256))


def require(condition, what):
    if not condition:
        raise ValueError(what)


class Machine:
    def __init__(self, raw):
        require(recipe.pe._sha(raw) in (recipe.BASE_SHA256, recipe.CANDIDATE_SHA256),
                "CPU checks require the original or the exact controls build")
        view = recipe.pe.inspect_pe(raw)
        self.cpu = cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(BASE, 0x250000)
        cpu.mem_map(ROOT, 0x20000)
        for section in view.sections:
            if section.raw_offset:
                at = section.raw_offset
                cpu.mem_write(BASE + section.rva, raw[at:at + section.raw_size])
        cpu.mem_write(BACKEND, bytes(0x140))
        self.held = set()
        self.blocked = set()
        self.error = ABSENT
        self.delta = MOVING[:2]
        self.calls = []
        self.methods = {}
        # Distinct bounded vtables. Only the creation call is replaced, and
        # only in emulator memory. Exercise the original device setup paths.
        setup = 0x47BD22
        create = ROOT + 0x3000
        require(cpu.mem_read(setup, 1) == b"\xe8", "unexpected DirectInput create dispatch")
        cpu.mem_write(setup + 1, struct.pack("<i", create - setup - 5))
        cpu.mem_write(create, bytes.fromhex("c21000"))
        self.methods[create] = (None, 0)
        for number, device in enumerate((ROOT, MOUSE, KEYS)):
            table = ROOT + 0x100 + number * 0x100
            self.write(device, table)
            methods = {3: 16, 4: 20} if device == ROOT else {7: 4, 8: 4, 9: 12, 11: 8, 13: 12}
            for slot, cleanup in methods.items():
                entry = ROOT + 0x1000 + number * 0x400 + 16 * slot
                self.methods[entry] = (device, slot)
                self.write(table + slot * 4, entry)
                cpu.mem_write(entry, b"\xc2" + struct.pack("<H", cleanup))
        cpu.hook_add(uc.UC_HOOK_CODE, self.device_call, begin=ROOT + 0x1000, end=create)
        cpu.mem_write(STOP, b"\x90")

    def read(self, at):
        return struct.unpack("<I", self.cpu.mem_read(at, 4))[0]

    def write(self, at, value):
        self.cpu.mem_write(at, struct.pack("<I", value))

    def device_call(self, cpu, address, size, data):
        device, index = self.methods[address]
        arg = cpu.reg_read(x.UC_X86_REG_ESP) + 4
        status = 0
        if not device:
            self.write(self.read(arg + 8), ROOT)
        else:
            require(self.read(arg) == device, "wrong device receiver")
            if device == ROOT and index == 3:
                kind = {0x51CA18: MOUSE, 0x51CA28: KEYS}[self.read(arg + 4)]
                self.write(self.read(arg + 8), kind)
            if index == 7:
                if device in self.blocked:
                    status = REFUSED
                else:
                    self.held.add(device)
            if index == 8:
                self.held.discard(device)
            if index == 9:
                if device not in self.held:
                    # Windows need not change the supplied buffer on failure.
                    status = self.error
                else:
                    packet = (struct.pack("<iii4B", *self.delta, 0, 128, 128, 128, 0)
                              if device == MOUSE else KEYS_DOWN)
                    require(self.read(arg + 4) == len(packet), "wrong input packet size")
                    cpu.mem_write(self.read(arg + 8), packet)
        self.calls.append((device, index, status))
        cpu.reg_write(x.UC_X86_REG_EAX, status)
        cpu.reg_write(x.UC_X86_REG_EDX, 0xABC123)
        cpu.reg_write(x.UC_X86_REG_ECX, 0xDEF123)

    def invoke(self, site, *, stop=STOP, **regs):
        cpu = self.cpu
        cpu.mem_write(STACK - 256, b"\xD7" * 256)
        self.write(STACK, stop)
        for name, value in (dict(EAX=BACKEND, ESP=STACK, EBP=71, ESI=72, EDI=73, ECX=74, EBX=75, EDX=76)
                            | regs).items():
            cpu.reg_write(getattr(x, "UC_X86_REG_" + name), value & 0xFFFFFFFF)
        self.calls.clear()
        cpu.emu_start(site, stop, count=10000)
        require(cpu.reg_read(x.UC_X86_REG_EIP) == stop, "routine did not reach expected continuation")
        require(cpu.reg_read(x.UC_X86_REG_ESP) == STACK + (4 if stop == STOP else 0), "unbalanced stack")
        return cpu.reg_read(x.UC_X86_REG_EAX)

    def packet(self):
        delta = struct.unpack("<ii", self.cpu.mem_read(BACKEND + 16, 8))
        return (*delta, *(self.read(BACKEND + n) for n in (40, 44, 48)),
                bytes(self.cpu.mem_read(BACKEND + 52, 256)))

    def start(self):
        self.invoke(SETUP, EDX=BASE, EBX=0x1008)
        require(self.read(BACKEND + 4) == KEYS and self.read(BACKEND + 8) == MOUSE, "device creation failed")


def test_devices(raw):
    cases = 0
    for lost in ((KEYS,), (MOUSE,), (KEYS, MOUSE)):
        for phase in ("initial", "lost", "released", "refused"):
            game = Machine(raw)
            if phase == "initial":
                game.blocked.update(lost)
            game.start()
            if phase != "initial":
                game.invoke(POLL)
                require(game.packet() == MOVING, "live device state lost")
                if phase == "released":
                    game.invoke(0x47BF80)
                    game.blocked.update(lost)
                    game.invoke(0x47BF30)
                else:
                    game.blocked.update(lost)
                    game.held.difference_update(lost)
            for i in range(4):
                game.error = (LOST if phase == "lost" and i == 0 else
                              REFUSED if phase == "refused" else ABSENT)
                game.invoke(POLL)
                keys = RELEASED[-1] if KEYS in lost else KEYS_DOWN
                mouse = RELEASED[:-1] if MOUSE in lost else MOVING[:-1]
                require(game.packet() == (*mouse, keys), f"stale or dropped input on {phase} failure {i}")
                for device in lost:
                    require(game.calls.count((device, 7, REFUSED)) == 1, "failed input did not retry exactly once")
            game.blocked.clear()
            game.invoke(POLL)
            require(game.packet() == (*mouse, keys), "reacquisition reused stale input")
            game.invoke(POLL)
            require(game.packet() == MOVING and all(i != 7 for _, i, _ in game.calls), "input did not recover")
            cases += 1
    return cases


def pointer_run(raw, deltas):
    game = Machine(raw)
    game.start()
    game.write(0x54512C, 6)
    for off, value in ((16, 1), (20, 1), (24, 1890), (28, 1052), (36, 960), (40, 540)):
        game.write(POINTER + off, value << 6)
    game.write(POINTER + 32, 64)
    game.write(POINTER + 0x454, 6)
    result = []
    for dx, dy in deltas:
        game.delta = dx, dy
        game.invoke(UPDATE, EAX=POINTER)
        result.append((game.read(POINTER + 36), game.read(POINTER + 40)))
    return result


def slider(raw):
    game = Machine(raw)
    speeds = []
    for position in range(17):
        game.cpu.mem_write(ROOT + 0x4019, bytes((position,)))
        game.invoke(0x44A9FC, stop=0x44AA10, ESI=ROOT + 0x4000)
        speeds.append(game.cpu.reg_read(x.UC_X86_REG_EDX))
    return speeds


def limits(raw):
    game = Machine(raw)
    game.write(0x54512C, 6)
    game.write(0x5199D8, 0x4617A0)
    game.write(0x532048, 0)
    shapes = []
    for shape in range(0x5196A0, 0x519921, 0x28):
        for off, value in ((36, 1100 << 6), (40, 700 << 6), (60, shape), (0x454, 6)):
            game.write(POINTER + off, value)
        game.write(shape + 12, 38)
        game.write(shape + 16, 38)
        game.invoke(0x460E11, stop=0x460E37, EAX=shape, EDX=shape, ESI=POINTER)
        bounds = [game.read(POINTER + off) >> 6 for off in (16, 20, 24, 28)]
        hot_x, hot_y = game.read(shape + 20), game.read(shape + 24)
        require(bounds == [hot_x + 1, hot_y + 1, 1920 + hot_x - 39, 1080 + hot_y - 39],
                "pointer bounds disagree with cursor hotspot and 38 by 38 footprint")
        require(game.read(POINTER + 36) == 1100 << 6 and game.read(POINTER + 40) == 700 << 6,
                "shape change displaced cursor")
        shapes.append(tuple(bounds))
    return len(shapes), sorted(set(shapes))


def check(original, candidate):
    recipe.pe._identity(original, recipe.BASE_SHA256, "retail executable")
    recipe.pe._identity(candidate, recipe.CANDIDATE_SHA256, "controls candidate")
    rng = random.Random(1080)
    moves = [(rng.randint(-92, 92), rng.randint(-54, 54)) for _ in range(512)]
    moves.extend([(4000, 4000), (-6000, -6000), (0, 0), (959, 539), (1, -1)])
    reference = pointer_run(original, moves)
    require(pointer_run(candidate, moves) == reference and len(set(reference)) > 150, "pointer differs from native")
    speeds = slider(candidate)
    require(speeds == [3 * speed for speed in slider(original)], "unexpected speed scaling")
    count, bound = limits(candidate)
    inside = [(0, 0), (639, 0), (0, 479), (639, 479)] + [(rng.randrange(640), rng.randrange(480)) for _ in range(2048)]
    outside = [(-1, 0), (0, -1), (640, 0), (0, 480), (-1, 1), (640, 1), (-640, -300), (1279, 779),
               (1250, 496), (0x7FFFFFFF, 2), (1, -0x80000000)]
    pixels = bytes((i * 197 + 41) & 255 for i in range(640 * 480))
    surface = ROOT + 0x5000
    for raw in (original, candidate):
        game = Machine(raw)
        game.cpu.mem_map(0x2000000, len(pixels))
        game.cpu.mem_write(0x2000000, pixels)
        game.cpu.mem_write(surface, struct.pack("<HHI", 640, 480, 0x2000000))
        for col, row in inside:
            require(game.invoke(0x403F50, EAX=surface, EDX=col, EBX=row) == pixels[row * 640 + col],
                    "in-bounds mask mismatch")
    game.write(surface + 4, 0x70000000)  # Deliberately unmapped. No pixel read is permitted.
    for col, row in outside:
        require(game.invoke(0x403F50, EAX=surface, EDX=col, EBX=row) == 0, "nonzero outside mask")
    return dict(candidate=recipe.CANDIDATE_SHA256, device_cases=test_devices(candidate), relative_steps=len(moves),
                positions=len(set(reference)), sliders=len(speeds), shapes=count, bounds=bound,
                mask_inside=len(inside), mask_outside=len(outside), host_input=False, emulated=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", required=True, type=Path)
    parser.add_argument("--candidate", required=True, type=Path)
    options = parser.parse_args()
    print(json.dumps(check(options.original.read_bytes(), options.candidate.read_bytes())))
