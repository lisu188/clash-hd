#!/usr/bin/env python3
"""Exercise the two fresh battle Line adapters against authentic x86 Line/fill code.

The CPU uses synthetic allocations, surfaces, caller frames and Thread callbacks.
No Windows process or candidate is created. The canonical allocation check is in
check_battle_line_replay_v2.py.
"""
import argparse
import gc
import hashlib
import json
from pathlib import Path
import struct
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher import battle_profile_line_replay_v2 as line
import test_battle_profile_native_line_original as native
import test_battle_profile_primitive_request_v2 as request


class LineMachine(request.Machine):
    def __init__(self, tools, profile, resolution, delta, spans, decoded):
        self.tracking_line = False
        self.decoded = decoded
        super().__init__(tools, profile, resolution, delta)
        for name, (pc, raw) in spans.items():
            contents = bytearray(raw)
            if name == "vtable":
                for offset in range(0, len(raw), 4):
                    target = struct.unpack_from("<I", raw, offset)[0]
                    struct.pack_into("<I", contents, offset, target + delta)
            self.cpu.mem_write(pc + delta, bytes(contents))
            self.cpu.ctl_remove_cache(pc + delta, pc + delta + len(raw))

    def on_code(self, cpu, address, size, data):
        pc = address - self.delta
        if self.tracking_line and (self.native_frames or pc == line.LINE_TARGET):
            # The parent handles Line using a callback model. Execute the actual
            # authenticated instructions instead, including all nested calls.
            raw = self.decoded.get(pc)
            native.require(raw is not None and len(raw) == size and bytes(cpu.mem_read(address, size)) == raw,
                           f"unexpected native instruction at {pc:#x}")
            sp = cpu.reg_read(self.regs["ESP"])
            if pc == line.LINE_TARGET:
                native.require(not self.native_frames and sp == self.request_s - 128, "unexpected Line stack")
                native.require(self.word(sp) == self.line_return and
                               cpu.reg_read(self.regs["EAX"]) == self.PHYSICAL, "unexpected Line call")
                self.native_frames.append((sp, self.line_return, 8))
                self.line_calls += 1
            if pc in native.NATIVE_CALLS:
                self.native_frames.append((sp - 4, address + size, 0))
            if pc in native.NATIVE_RETURNS:
                native.require(self.native_frames.pop() == (sp, self.word(sp), native.NATIVE_RETURNS[pc]),
                               "native return frame changed")
                if pc == 0x40403a:
                    self.native_outputs = {name: cpu.reg_read(reg) for name, reg in self.regs.items()}
            return
        if self.tracking_line and address == self.line_return:
            native.require(cpu.reg_read(self.regs["ESP"]) == self.request_s - 116,
                           "native RET 8 did not consume both arguments")
            self.line_returns += 1
        super().on_code(cpu, address, size, data)

    def check_line(self, index, coordinates, flags, expected_status):
        x, y, end_x, end_y = coordinates
        regs = self.setup_request(index, arguments=(end_y, flags))
        regs.update(EDI=line.MEMORY_VTABLE + self.delta, EDX=x, ECX=end_x, EBX=y)
        site = request.tool.REQUEST_SITES[index][0]
        old, adapter = self.post_planned[site]
        fixture_call = b"\xe8" + struct.pack("<i", adapter - site - 5) + b"\x90" * (len(old) - 5)
        self.cpu.mem_write(site + self.delta, fixture_call)
        self.cpu.ctl_remove_cache(site + self.delta, site + self.delta + len(old))
        expected_stop = 0x430831 + self.delta if index == 11 else self.word(self.tile_sp)
        self.stops = {expected_stop} | self.unsafe_vas
        self.native_stop = None
        self.request_records = []
        self.native_frames = []
        self.native_outputs = None
        self.line_calls = self.line_returns = 0
        self.line_return = self.continuation.line_native_returns[index - 11] + self.delta
        saved = {name: self.word(self.tile_sp - offset) for name, offset in
                 (("EBX", 4), ("ECX", 8), ("ESI", 12), ("EDI", 16), ("EBP", 20))}
        pixels, state = self.pixels(), self.record()
        callbacks = len(self.callbacks)
        for name, value in regs.items():
            self.cpu.reg_write(self.regs[name], value)
        self.cpu.reg_write(self.regs["EFLAGS"], 0xed7)
        self.tracking_line = True
        try:
            self.cpu.emu_start(site + self.delta, self.STOP + 1, count=3_000_000)
        finally:
            self.tracking_line = False
        native.require(self.native_stop == expected_stop, f"line {index} missed its caller continuation")
        drawn = int(expected_status == request.tool.PREPARED)
        native.require(self.line_calls == self.line_returns == drawn and not self.native_frames,
                       "wrong number of complete native Line calls")
        native.require(self.callbacks[callbacks:] == ["thread"] * (1 + drawn),
                       "unexpected modeled callback during Line replay")
        native.require(len(self.request_records) == 1 and self.request_records[0][-1] == expected_status,
                       "wrong clipping status")
        # Two columns are seeded in the synthetic world. Pixel bounds are
        # independently checked against the entire HD surface for every call.
        expected = native.pixel_oracle(pixels, self.width, 159, x, y, end_x, end_y, flags)
        native.require(self.pixels() == expected and self.record() == state, "pixel or state mismatch")
        outputs = self.native_outputs if drawn else regs | {"EFLAGS": 0xed7}
        for name in ("EAX", "ECX", "EDX", "EBX", "EBP", "EDI", "ESI"):
            expected_reg = saved[name] if index == 12 and name in saved else outputs[name]
            native.require(self.cpu.reg_read(self.regs[name]) == expected_reg, f"incorrect {name} on return")
        native.require(self.cpu.reg_read(self.regs["EFLAGS"]) & self.MASK == outputs["EFLAGS"] & self.MASK,
                       "arithmetic flags changed across Line cleanup")
        expected_sp = self.request_s + 12 if index == 11 else self.tile_sp + 4
        native.require(self.cpu.reg_read(self.regs["ESP"]) == expected_sp, "caller stack cleanup differs")
        native.require((self.word(self.request_s + 4), self.word(self.request_s + 8)) == (end_y, flags),
                       "native caller arguments were overwritten")
        return drawn


def check_cell(tools, profile, resolution, spans, decoded):
    values = request.previous.parent.emit(profile, resolution)
    emission = line._raw_emit(*[values[i] for i in (0, 3, 4, 5, 6, 7)], *values[-3:],
                              request=request.tool, continuation=request.previous.tool, **request.previous.arguments())
    calls = cases = 0
    with patch.dict(request.CACHE, {(profile, resolution): (values, emission)}):
        for delta in (0, 0x30000):
            for mode in (0, 1):
                machine = LineMachine(tools, profile, resolution, delta, spans, decoded)
                machine.prepare(columns=2).begin(mode)
                for index, coordinates, flags, status in (
                    (11, (0, 20, 200, 20), 7, request.tool.PREPARED),
                    (11, (0, 21, 200, 21), 0x109, request.tool.PREPARED),
                    (12, (41, 0, 41, 500), 11, request.tool.PREPARED),
                    (12, (43, 0, 43, 500), 0x10d, request.tool.PREPARED),
                    (11, (0, 15, 200, 15), 15, request.tool.EMPTY),
                    (12, (160, 0, 160, 500), 17, request.tool.EMPTY),
                ):
                    calls += machine.check_line(index, coordinates, flags, status)
                    cases += 1
                del machine
                gc.collect()
    return dict(profile=profile, resolution=resolution, cases=cases, native_calls=calls,
                synthetic_emission_va=emission.base_va,
                synthetic_emission_sha256=hashlib.sha256(emission.code).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-backed", type=Path, required=True, metavar="ORIGINAL_PATH")
    parser.add_argument("--profile", choices=request.previous.tool.PROFILES)
    parser.add_argument("--resolution", choices=request.previous.tool.RESOLUTIONS)
    args = parser.parse_args()
    if sys.flags.optimize:
        parser.error("the shared CPU fixture requires Python assertions")
    native.source_contract()
    closure = request.source_closure()
    original = args.original_backed.read_bytes()
    spans = native.authenticate_original(original)
    request.CPUTests.setUpClass()
    tools = request.CPUTests.tools
    decoded = native.decode_native(tools, spans)
    rows = []
    for profile in (args.profile,) if args.profile else request.previous.tool.PROFILES:
        for resolution in (args.resolution,) if args.resolution else request.previous.tool.RESOLUTIONS:
            rows.append(check_cell(tools, profile, resolution, spans, decoded))
            print(f"Checked native Line CPU {profile} {resolution}", file=sys.stderr, flush=True)
    native.require(closure == request.source_closure(), "CPU fixture dependencies changed during verification")
    native.require(hashlib.sha256(args.original_backed.read_bytes()).hexdigest() == native.ORIGINAL_SHA,
                   "original changed during verification")
    print(json.dumps(dict(schema="clash95_battle_line_v2_cpu_v1", original_sha256=native.ORIGINAL_SHA,
                          source_sha256=hashlib.sha256((ROOT / line.SOURCE).read_bytes()).hexdigest(),
                          verifier_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                          cells=rows, load_base_deltas=[0, 0x30000], draw_modes=[0, 1],
                          synthetic_allocations=True, synthetic_caller_frames=True,
                          thread_callback_modeled=True, battle_installed=False, release_accepted=False), indent=2))


if __name__ == "__main__":
    main()
