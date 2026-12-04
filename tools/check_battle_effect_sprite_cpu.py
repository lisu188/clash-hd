#!/usr/bin/env python3
"""Replay the original finite-clip battle effect Tile branch against local S32 assets.

The owner branch, loader, descriptor constructor, Tile branch, lookup, sprite
decoder, iterators and owner release execute original code. File I/O, logging,
allocator, calling frame and destination surface are modeled in the emulator.
"""
import argparse
import gc
import hashlib
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher import pe_extension
from hd_layout_asset_composition import RESOURCE_SHA256, decode_sprite
from modal_primary_surface_audit import resource_member
from test_battle_profile_native_line_original import ORIGINAL_SHA, pe_layout, require

TILE, LOOKUP, SPRITE, RETURN = 0x4306e8, 0x405ec0, 0x402e80, 0x430736
DESCRIPTOR_CTOR, MEMORY_VTABLE = 0x406260, 0x50ee24
TABLE_GLOBAL, INDEX_GLOBAL = 0x5320fc, 0x532100
TILE_CELLS = ((0, 0), (19, 6))
TABLE, DESCRIPTOR, MEMBER = 0x2000000, 0x2003000, 0x2010000
FILE = 0x2040000
SURFACE, PIXELS, STACK, HEAP = 0x2100000, 0x2200000, 0x3000000, 0x3010000
MEMBERS = {
    "EXPL1.S32": "b14fb9b9f244ec1d4c5993b2187cb70f4f87526a31e749b2192ee4f27ee81f18",
    "EXPL3.S32": "86138d35b8fa1af861c8f752af88811c713648d60ab4ed96c898ea07f3c10634",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def align(size):
    return (size + 4095) & ~4095


class Fixture:
    def __init__(self, original, name, member, delta, width, height):
        import unicorn
        from unicorn import x86_const

        self.width, self.height, self.delta, self.member = width, height, delta, member
        self.name = name
        self.cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        self.regs = {n: getattr(x86_const, "UC_X86_REG_" + n) for n in
                     ("EAX", "EBX", "ECX", "EDX", "EDI", "ESI", "ESP", "EBP", "EIP", "EFLAGS")}
        pe = pe_extension.inspect_pe(original)
        base = pe.image_base + delta
        self.image_start, self.image_end = base, base + pe.image_size
        self.cpu.mem_map(base, align(pe.image_size))
        for section in pe.sections:
            if section.raw_offset and section.raw_size:
                self.cpu.mem_write(base + section.rva, original[section.raw_offset:section.raw_offset + section.raw_size])
        for rva in pe_layout(original)[2]:
            if delta:
                self.put(base + rva, self.word(base + rva) + delta)
        for addr, size in ((TABLE, 0x1010), (DESCRIPTOR, 4096), (MEMBER, len(member)-4096), (FILE, 4096),
                           (SURFACE, 188), (PIXELS, width * height), (STACK, 0x4000), (HEAP, 4096)):
            self.cpu.mem_map(addr, align(size))
        self.put(FILE, FILE+0x100)
        self.put(FILE+0x114, FILE+0x200)
        self.cpu.mem_write(SURFACE, struct.pack("<HHI", width, height, PIXELS))
        self.put(SURFACE + 184, MEMORY_VTABLE + delta)
        self.put(0x511230 + delta, SURFACE)
        # 00401A42..00401A57 installs this exact fallback iterator at startup.
        self.put(0x51d4b8 + delta, 0x50ef24 + delta)
        self.allocator_end = HEAP
        self.live = {}
        self.next_descriptor = DESCRIPTOR
        self.phase = "load"
        self.file_open = False
        self.file_reads = []
        self.earlier_data_reads = 0
        self.last_invalid = None
        self.visits = set()
        self.pixel_write_count = 0
        self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.on_code)
        self.cpu.hook_add(unicorn.UC_HOOK_MEM_WRITE, self.on_write)
        self.cpu.hook_add(unicorn.UC_HOOK_MEM_READ, self.on_read)
        self.cpu.hook_add(unicorn.UC_HOOK_MEM_INVALID, self.on_invalid)

    def on_invalid(self, cpu, access, addr, size, value, data):
        self.last_invalid = (access, hex(addr), size, hex(self.reg("EIP")-self.delta))
        return False

    def put(self, addr, value):
        self.cpu.mem_write(addr, struct.pack("<I", value))

    def word(self, addr):
        return struct.unpack("<I", self.cpu.mem_read(addr, 4))[0]

    def reg(self, name):
        return self.cpu.reg_read(self.regs[name])

    def set_regs(self, **values):
        for name, value in values.items():
            self.cpu.reg_write(self.regs[name], value)

    def modeled_return(self):
        sp = self.reg("ESP")
        self.set_regs(EIP=self.word(sp), ESP=sp + 4)

    def allocate(self, va, size):
        if self.phase == "load" and va == 0x473ff0 and size == len(self.member)-4096:
            address = MEMBER
        elif self.phase == "load" and va == 0x461c00 and size == 0x1010:
            address = TABLE
        elif self.phase == "load" and va == 0x461c00 and size == 22:
            address = self.next_descriptor
            self.next_descriptor += 32
            require(self.next_descriptor <= DESCRIPTOR+4096, "descriptor arena exhausted")
        else:
            require(self.phase == "draw" and va == 0x461c00 and size in (12, 24),
                    f"unexpected native allocation size {size}")
            address = self.allocator_end
            self.allocator_end += (size+15) & ~15
            require(self.allocator_end <= HEAP+4096, "temporary arena exhausted")
        require(address not in self.live, "duplicate allocation")
        self.live[address] = size
        self.set_regs(EAX=address)

    def load_file_call(self, pc):
        # Only the file interface and debug logger are modeled. Native code
        # computes both read lengths and destinations and unpacks all entries.
        if pc == 0x419120+self.delta:
            pass
        elif pc == 0x4427f0+self.delta:
            path = bytes(self.cpu.mem_read(self.reg("EAX"), 256)).split(b"\0")[0]
            require(path.lower().replace(b"/", b"\\").endswith(b"battle\\"+self.name.lower().encode()) and
                    not self.file_open, "unexpected file open")
            self.file_open = True
            self.set_regs(EAX=FILE)
        elif pc == 0x4427c0+self.delta:
            require(self.file_open and self.reg("EAX") == FILE, "length queried on a different file")
            self.set_regs(EAX=len(self.member))
        elif pc == FILE+0x200:
            require(self.file_open and self.reg("EAX") == FILE, "read used a different file")
            offset = sum(self.file_reads)
            size, dest = self.reg("EBX"), self.reg("EDX")
            require((offset, size, dest) in ((0, 4096, 0x51f290+self.delta),
                    (4096, len(self.member)-4096, MEMBER)), "unexpected resource read")
            if offset:
                require(self.live.get(MEMBER) == size, "member read lacks its allocation")
            self.cpu.mem_write(dest, self.member[offset:offset+size])
            self.file_reads.append(size)
        elif pc == 0x473ee0+self.delta:
            require(self.file_open and self.word(self.reg("EDX")) == FILE and
                    self.file_reads == [4096,len(self.member)-4096], "unexpected file closure")
            self.file_open = False
        else:
            return False
        self.modeled_return()
        return True

    def on_code(self, cpu, pc, size, data):
        va = pc - self.delta
        if self.phase == "load" and self.load_file_call(pc):
            return
        if va in (0x461c00, 0x461c70, 0x473ff0):
            arg = self.reg("EAX")
            if va != 0x461c70:
                self.allocate(va, arg)
            else:
                require(arg in self.live, "native free references an unowned allocation")
                del self.live[arg]
            self.modeled_return()
            return
        self.visits.add(va)
        require(any(lo <= va and va + size <= hi for lo, hi in self.blocks),
                f"unexpected code outside selected native path {va:#x}")
        if va == LOOKUP:
            require(self.reg("EAX") == TABLE and self.reg("EDX") == self.index, "wrong native table/index")
        if va == SPRITE:
            require(self.reg("EAX") == SURFACE and self.reg("EDX") == DESCRIPTOR+32*self.index,
                    "wrong sprite or destination")
            sp = self.reg("ESP")
            require(self.word(sp) == RETURN + self.delta, "sprite called from a different Tile site")
            require(tuple(self.word(sp + 4 + 4*i) for i in range(7)) ==
                    (self.x, self.y, self.x+63, self.y+63, 1, 0, 0), "wrong native cell clip/modes")

    def on_write(self, cpu, access, addr, size, value, data):
        if STACK <= addr and addr + size <= STACK + 0x4000:
            return
        if self.phase in ("load","retire") and addr == TABLE_GLOBAL+self.delta and size == 4:
            return
        if self.owned(addr, size) and (self.phase != "draw" or addr >= HEAP):
            return
        if self.phase == "draw" and PIXELS <= addr and addr + size <= PIXELS + self.width*self.height:
            for at in range(addr, addr + size):
                y, x = divmod(at - PIXELS, self.width)
                require(self.x <= x <= self.x+63 and self.y <= y <= self.y+63, "pixel escaped finite Tile clip")
            self.pixel_write_count += size
            return
        raise ValueError(f"unowned native write at {addr:#x} size={size} pc={self.reg('EIP')-self.delta:#x}")

    def owned(self, addr, size):
        if DESCRIPTOR <= addr < DESCRIPTOR+4096:
            start = DESCRIPTOR + ((addr-DESCRIPTOR)//32)*32
        elif HEAP <= addr < HEAP+4096:
            return any(a <= addr and addr+size <= a+n for a,n in self.live.items() if a >= HEAP)
        elif TABLE <= addr < TABLE+0x1010:
            start = TABLE
        elif MEMBER <= addr < MEMBER+len(self.member)-4096:
            start = MEMBER
        else:
            return False
        return start in self.live and addr+size <= start+self.live[start]

    def on_read(self, cpu, access, addr, size, value, data):
        if self.image_start <= addr and addr+size <= self.image_end:
            return
        if STACK <= addr and addr+size <= STACK+0x4000:
            return
        if self.phase == "draw" and SURFACE <= addr and addr+size <= SURFACE+188:
            return
        if self.phase == "load" and addr in (FILE, FILE+0x114) and size == 4:
            require(self.file_open, "read from a closed file interface")
            return
        if self.phase == "draw" and MEMBER <= addr < MEMBER+len(self.member)-4096:
            require(addr + size <= self.stream_end, "native read passed the selected S32 frame")
            if addr < self.stream_start:
                # S32 permits an earlier literal in the same live member.
                self.earlier_data_reads += 1
        require(self.owned(addr, size), f"unowned read at {addr:#x} size={size} pc={self.reg('EIP')-self.delta:#x}")

    def load(self, count):
        begin, end = (0x428fb2, 0x428fcf) if self.name == "EXPL1.S32" else (0x428fde, 0x428ffb)
        self.blocks = [(begin,end), (0x405a90,0x405c5d), (DESCRIPTOR_CTOR,0x406296)]
        sp = STACK+0x3000
        self.set_regs(ESP=sp, EFLAGS=2)
        self.cpu.emu_start(begin+self.delta, end+self.delta, count=100000)
        require(self.reg("EIP") == end+self.delta and self.reg("ESP") == sp and not self.file_open and
                self.word(TABLE_GLOBAL+self.delta) == TABLE and self.word(TABLE+0x1004) == count and
                self.word(TABLE+0x1000) == MEMBER and self.word(TABLE+0x1008) == len(self.member),
                "native effect resource was not published")
        require(len(self.live) == count+2 and bytes(self.cpu.mem_read(MEMBER,len(self.member)-4096)) ==
                self.member[4096:], "effect payload was not retained")
        self.phase = "draw"
        self.blocks = [(TILE, RETURN), (LOOKUP, LOOKUP+4), (SPRITE, 0x403d6a),
                       (0x403ef0, 0x403f70), (0x405720, 0x405753), (0x4057b0, 0x405900),
                       (0x473fd8, 0x473ff0), (0x487cf0, 0x487d93)]

    def retire(self):
        self.phase = "retire"
        self.blocks = [(0x429519,0x42952c),(0x405920,0x40594a),(0x405c60,0x405cf4),(0x406370,0x406390)]
        sp = STACK+0x3000
        self.set_regs(ESP=sp, EFLAGS=2)
        self.cpu.emu_start(0x429519+self.delta,0x42952c+self.delta,count=20000)
        require(self.reg("EIP") == 0x42952c+self.delta and self.reg("ESP") == sp and not self.live and
                self.word(TABLE_GLOBAL+self.delta) == 0, "native table release left owned state")

    def draw(self, index, cell, *, selected=True):
        tile_x, tile_y = cell
        self.index, self.x, self.y = index, 32+64*tile_x, 16+64*tile_y
        require(self.x + 64 <= self.width and self.y + 64 <= self.height, "Tile outside surface")
        offsets = struct.unpack_from("<1024I", self.member)
        sprite = decode_sprite(self.member, index)
        start = offsets[index]
        end = offsets[index + 1] or len(self.member)
        self.stream_start = MEMBER+start-4096
        self.stream_end = MEMBER+end-4096
        sp = STACK + 0x3000
        descriptor = self.word(TABLE+4*index)
        require(descriptor == DESCRIPTOR+32*index and self.live.get(descriptor) == 22 and
                bytes(self.cpu.mem_read(descriptor, 22)) ==
                self.member[start:start+10] + struct.pack("<III", MEMBER+start-4096+10, end-start, 0),
                "native descriptor construction differs")
        self.put(INDEX_GLOBAL+self.delta, index)
        self.put(0x514e54+self.delta, tile_x)
        self.put(0x514e58+self.delta, tile_y)
        frame = sp + 0x100
        self.put(frame-8, tile_x if selected else tile_x+1)
        self.put(frame-4, tile_y)
        self.put(frame-12, self.y)
        self.set_regs(EBP=frame, ESP=sp, ESI=self.x, EFLAGS=2)
        self.visits.clear()
        held = dict(self.live)
        self.allocator_end = HEAP
        self.pixel_write_count = 0
        before = bytes([0xab]) * (self.width*self.height)
        self.cpu.mem_write(PIXELS, before)
        try:
            self.cpu.emu_start(TILE+self.delta, RETURN+self.delta, count=1_000_000)
        except Exception as exc:
            raise RuntimeError(f"sprite {index} failed at {self.reg('EIP')-self.delta:#x}, access {self.last_invalid}") from exc
        require(self.reg("EIP") == RETURN+self.delta and self.reg("ESP") == sp and self.live == held,
                "native effect did not restore its stack/temporaries")
        require((LOOKUP in self.visits) == selected and (SPRITE in self.visits) == selected,
                "wrong selected/suppressed Tile route")
        expected = bytearray(before)
        if selected:
            for row in range(sprite.height):
                for col in range(sprite.width):
                    color = sprite.pixels[row*sprite.width+col]
                    if color is not None and col < 64 and row < 64:
                        expected[(self.y+row)*self.width+self.x+col] = color
        actual = self.cpu.mem_read(PIXELS, len(before))
        if actual != expected:
            mismatch = next(i for i, (a, b) in enumerate(zip(actual, expected)) if a != b)
            raise ValueError(f"native pixels differ at {divmod(mismatch,self.width)}; frame={index}")
        return self.pixel_write_count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original-backed", required=True, type=Path)
    parser.add_argument("--resource", required=True, type=Path)
    args = parser.parse_args()
    original, resource = args.original_backed.read_bytes(), args.resource.read_bytes()
    require(sha(original) == ORIGINAL_SHA and sha(resource) == RESOURCE_SHA256, "unsupported original/resource")
    results = []
    for name, digest in MEMBERS.items():
        member = resource_member(resource, ("GFX", "BATTLE", name))
        require(sha(member) == digest, "effect member changed")
        count = next(i for i, offset in enumerate(struct.unpack_from("<1024I", member)) if not offset)
        cases = writes = earlier_reads = 0
        for delta in (0, 0x30000):
            machine = Fixture(original, name, member, delta, 1920, 1080)
            machine.load(count)
            for index in range(count):
                for cell in TILE_CELLS:
                    writes += machine.draw(index, cell)
                    cases += 1
            machine.draw(0, TILE_CELLS[1], selected=False)
            cases += 1
            earlier_reads += machine.earlier_data_reads
            machine.retire()
            del machine
            gc.collect()
        results.append(dict(member=name, member_sha256=digest, frames=count, cases=cases,
                            pixel_write_bytes=writes, reads_before_selected_frame=earlier_reads))
    require(sha(args.original_backed.read_bytes()) == ORIGINAL_SHA and sha(args.resource.read_bytes()) == RESOURCE_SHA256,
            "input changed during verification")
    print(json.dumps(dict(schema="clash95_battle_tile_effect_cpu_v1", original_sha256=ORIGINAL_SHA,
                          resource_sha256=RESOURCE_SHA256, verifier_sha256=sha(Path(__file__).read_bytes()),
                          tile_site_va=0x430733, canvas=[1920,1080], tile_cells=TILE_CELLS,
                          load_base_deltas=[0,0x30000],
                          results=results, allocator_modeled=True, file_io_modeled=True,
                          tile_frame_modeled=True, native_table_build_publish_release=True,
                          provider_lifetime_verified=False, battle_installed=False), indent=2))


if __name__ == "__main__":
    main()
