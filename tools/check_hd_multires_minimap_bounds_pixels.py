#!/usr/bin/env python3
"""Replay enabled minimap redraws on original-backed indexed memory surfaces."""
from __future__ import annotations

import argparse
import gc
import json
from pathlib import Path
import sys

import check_hd_multires_partial_tile_pixels as partial
from minimap_viewport_audit import expected_outline, perimeter
from src.patcher import hd_multires_minimap_bounds as bounds


class EnabledMinimap(partial.PixelMachine):
    """Run the installed draw code and native blit/outline with controlled surface storage."""

    BACKING_OWNER, BACKING_PIXELS, ITERATORS = 0x32000000, 0x32001000, 0x34000000

    def prepare(self):
        self.plane_size = self.width * self.height
        self.cpu.mem_map(self.PLANE, (self.plane_size+4095)//4096*4096)
        self.cpu.mem_map(self.BACKING_OWNER, 4096)
        self.cpu.mem_map(self.BACKING_PIXELS, 0x30000)
        self.cpu.mem_map(self.ITERATORS, 4096)
        self.watched = {partial.clip.NATIVE_TARGETS[n]+self.delta: n for n in ("tile", "minimap", "blit", "outline", "fill")}
        self.live = {}

    def observe_write(self, cpu, access, addr, size, value, user):
        if any(start <= addr and addr+size <= end for start, end in (
                (self.STACK, self.STACK+self.STACK_SIZE), (self.PLANE, self.PLANE+self.plane_size))):
            return
        if size == 4 and addr in (self.SURFACE+184, partial.clip.RENDER_DEVICE_GLOBAL+self.delta):
            return
        partial.require(any(start <= addr and addr+size <= start+n for start, n in self.live.items()),
                        "minimap wrote outside a live surface, stack or iterator")

    def observe(self, cpu, pc, size, user):
        if self.incremental and pc == self.entries["cell"]+self.delta:
            partial.require(self.cell_return is None, "incremental update entered the map cell twice")
            sp = self.reg("ESP")
            self.cell_return = self.word(sp)
            self.cell_sp = sp+4
            self.cell_regs = {n: self.reg(n) for n in ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP")}
        elif self.incremental and pc == self.cell_return:
            partial.require(self.reg("ESP") == self.cell_sp and all(self.reg(n) == v for n, v in self.cell_regs.items()),
                            "installed map cell did not restore its calling frame")
            self.returned = True
            cpu.emu_stop()
            return
        super().observe(cpu, pc, size, user)

    def seed_minimap(self, world, scale, scroll):
        self.seed(world=world, scroll=scroll, minimap=True)
        bw, bh = (size*scale+14 for size in world)
        mx, my = self.width-32-bw, 16
        for va, value in ((0x523344, mx), (0x523346, my), (0x523348, bw), (0x52334A, bh)):
            self.glob(va, value, 2)
        self.glob(0x52334C, self.BACKING_OWNER)
        self.glob(0x523F54, scale, 1)
        self.glob(partial.clip.RENDER_DEVICE_GLOBAL, self.SURFACE)
        self.glob(0x51D4B8, 0x50EF24+self.delta)
        self.put(self.SURFACE+4, self.PLANE)
        self.put(self.BACKING_OWNER, bw, 2)
        self.put(self.BACKING_OWNER+2, bh, 2)
        self.put(self.BACKING_OWNER+4, self.BACKING_PIXELS)
        self.put(self.BACKING_OWNER+184, partial.clip.MEMORY_VTABLE+self.delta)
        raw = bytes(2+(x+3*y)%53 for y in range(bh) for x in range(bw))
        self.cpu.mem_write(self.BACKING_PIXELS, raw)
        if self.profile == "classic":
            left, top = mx+6+scale*scroll[0], my+6+scale*scroll[1]
            outline = [left, top, left+1+9*scale, top+1+7*scale]
        else:
            outline = expected_outline(self.width, self.height, scale=scale, world=world, scroll=scroll,
                                       minimap_origin=(mx, my), minimap_size=(bw, bh))["rect"]
        return (mx, my, bw, bh), raw, outline

    def draw(self, rect, *, world, scale, scroll, from_cell=False):
        (mx, my, bw, bh), raw, outline = self.seed_minimap(world, scale, scroll)
        l, t, r, b = rect
        expected = bytearray([0xA7])*self.plane_size
        self.cpu.mem_write(self.PLANE, bytes(expected))
        self.visited, self.live = set(), {}
        self.next_iterator, self.returned = self.ITERATORS, False
        self.incremental, self.cell_return = from_cell, None
        sp = self.STACK+0xC000
        regs = dict(EAX=l, EDX=t, EBX=r, ECX=b, ESI=0x11223345, EDI=0x778899AA, EBP=0x22334455,
                    ESP=sp, EFLAGS=0x202)
        entry = partial.clip.NATIVE_TARGETS["minimap"]
        if from_cell:
            col, row = (l-32)//64, (t-16)//64
            partial.require((l,t,r,b) == (32+64*col,16+64*row,95+64*col,79+64*row), "expected aligned map cell")
            regs.update(EAX=scroll[0]+col, EDX=scroll[1]+row)
            entry = 0x418A90  # native world-space incremental update
            if not (l >= mx and b < my+bh):
                for y in range(t, b+1):
                    expected[y*self.width+l:y*self.width+r+1] = bytes([1])*(r-l+1)
        self.put(sp, self.STOP)
        for name, value in regs.items():
            self.cpu.reg_write(self.regs[name], value)
        self.cpu.emu_start(entry+self.delta, self.STOP+1, count=2_000_000)
        partial.require(self.returned and not self.live, "minimap did not return or release its iterator")
        if from_cell:
            partial.require(self.cell_return is not None, "incremental update did not return from its installed map cell")
        else:
            partial.require(self.reg("ESP") == sp+4 and all(self.reg(n) == regs[n] for n in ("ESI", "EDI", "EBP")),
                            "minimap return differs")
        partial.require(self.word(partial.clip.RENDER_DEVICE_GLOBAL+self.delta) == self.SURFACE and
                        self.word(self.SURFACE+184) == partial.clip.MEMORY_VTABLE+self.delta, "render state differs")
        overlap = l < mx+bw and r >= mx and t < my+bh and b >= my
        if overlap:
            start_x, end_x = max(l,mx), min(r+1,mx+bw)
            for y in range(max(t,my), min(b+1,my+bh)):
                source = (y-my)*bw+start_x-mx
                expected[y*self.width+start_x:y*self.width+end_x] = raw[source:source+end_x-start_x]
            for x, y in perimeter(outline):
                expected[y*self.width+x] = 76
        actual = self.cpu.mem_read(self.PLANE, self.plane_size)
        different = 0 if actual == expected else sum(a != b for a,b in zip(actual, expected))
        return dict(mismatched_pixels=different, callbacks_match=("blit" in self.visited) == overlap and
                    ("outline" in self.visited) == overlap and ("tile" in self.visited) == from_cell,
                    native_entries=sorted(self.visited))


def exercise(image, meta, *, before=False):
    rows = []
    for delta in (0, 0x30000):
        cpu = EnabledMinimap(image, meta, delta=delta)
        cpu.prepare()
        if meta["profile"] != "classic":
            x = 32+64*((cpu.width-128)//64)
            # 100x57 chooses scale 2. Backing rows cover y=16..143. The
            # following map cell begins exactly at the exclusive lower end.
            for row in (1, 2, 3):
                y = 16+64*row
                result = cpu.draw((x,y,x+63,y+63), world=(100,57), scale=2, scroll=(10,0), from_cell=True)
                rows.append(dict(image_base=0x400000+delta, route="native_incremental_through_cell_return", row=row, **result))
        if before:
            continue
        for world, scale in (((100,100),2), ((50,50),4)):
            bw, bh = (n*scale+14 for n in world)
            mx, my = cpu.width-32-bw, 16
            rt, bt = mx+bw-1, my+bh-1
            cases = dict(inside=(mx+20,my+10,mx+83,my+73),
                         across_sides=(mx-8,my+9,rt+9,my+23), last_row=(mx+9,bt,mx+43,bt),
                         bottom_at_exclusive=(mx+9,bt-5,mx+43,bt+1),
                         first_disjoint_row=(mx+9,bt+1,mx+43,bt+14),
                         across_top=(mx+12,my-6,mx+63,my+4), above=(mx+12,0,mx+63,my-1),
                         right=(rt+1,my+3,rt+8,my+13))
            for name, rect in cases.items():
                result = cpu.draw(rect, world=world, scale=scale, scroll=(0,0))
                rows.append(dict(image_base=0x400000+delta, route="dirty_rectangle", scale=scale, case=name, **result))
        gc.collect()
    return rows


def compact(report):
    def counts(rows):
        bases = {}
        for row in rows:
            data = bases.setdefault(hex(row["image_base"]), dict(cases=0, passed=0, mismatched_pixels=0))
            data["cases"] += 1
            data["passed"] += int(row["callbacks_match"] and row["mismatched_pixels"] == 0)
            data["mismatched_pixels"] += row["mismatched_pixels"]
        return bases
    fields = ("cell", "revision", "stage", "base_sha256", "candidate_sha256", "predecessor_sha256",
              "probe_sha256", "source_closure_sha256", "passed")
    return {name: report[name] for name in fields} | dict(
        predecessor_incremental=counts(report["normal_predecessor_cases"]), successor=counts(report["cases"]),
        limits="Framed-family native incremental updates execute through the installed cell return. "
               "Direct dirty-rectangle checks exercise the enabled memory backing and original outline. "
               "The fixture sets game/surface state, supplies a patterned backing and models iterator allocation.",
        game_executed=False, promotion_ready=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", required=True, type=Path)
    parser.add_argument("--cell", required=True, help="supported profile/resolution")
    parser.add_argument("--compact", action="store_true", help="emit counts by image base and candidate identities")
    args = parser.parse_args(argv)
    try:
        profile, resolution = args.cell.split("/")
        original = partial.qualification.read_file(args.original, 4*1024*1024)
        image, meta, probe = bounds.build_candidate(original, resolution, profile=profile)
        parent = meta["predecessor"]
        previous = bounds.predecessor.records.apply_records(original, parent["patch_records"],
                       expected_base_sha256=bounds.predecessor.ORIGINAL_SHA256, view=bounds.pe.inspect_pe(image))
        partial.require(partial.qualification.sha(previous) == parent["candidate_sha256"], "parent record replay differs")
        before, after = exercise(previous, parent, before=True), exercise(image, meta)
        passed = all(row["callbacks_match"] and row["mismatched_pixels"] == 0 for row in after)
        report = dict(schema="hd_multires_minimap_bounds_surface_cpu_v1", cell=args.cell,
              revision=bounds.REVISION, stage=meta["stage"], base_sha256=meta["base_sha256"],
              candidate_sha256=meta["candidate_sha256"], predecessor_sha256=parent["candidate_sha256"],
              probe_sha256=partial.qualification.sha(probe.encode()),
              source_closure_sha256=partial.qualification.sha(partial.qualification.canonical(meta["source_hashes"])),
              normal_predecessor_cases=before, cases=after, passed=passed, runtime_launched=False,
              manual_input_verified=False, promotion_ready=False)
        print(json.dumps(compact(report) if args.compact else report, indent=2))
        return int(not passed)
    except (OSError, ValueError, KeyError, TypeError, ImportError) as err:
        print(f"Minimap bounds CPU check failed: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
