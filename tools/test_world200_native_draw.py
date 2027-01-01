"""Public patch contracts and opt-in CPU checks for World200 drawing.

Use --parent PATH with the pinned Complete HD 1920x1080 predecessor to run
the additional Unicorn checks. All game objects, pixel buffers and
caller frames in those tests are fixtures. No game process or file is created.
"""

from __future__ import annotations

import argparse
from importlib.util import find_spec
from itertools import product
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.patcher.pe_extension import _old_relocations, inspect_pe
from src.world200 import native_draw as draw
from src.world200.generator import generate_world
from src.world200.patch_plan import FOG, GAME_BYTES, OCCUPANCY, TERRAIN, TRAPS, PatchPlan
from tools.test_world200_native_start import RecordingPlan


PARENT = None
GD = 0x20000000
FRAME = 0x30000000
BACKING = FRAME + 0x100
PIXELS = FRAME + 0x1000
MINI_PIXELS = FRAME + 0x200000
SP = 0x60008000
STOP = 0x70000000
POINTS = ((0, 0), (0, 199), (99, 100), (100, 99), (127, 128),
          (128, 127), (137, 42), (198, 198), (199, 0), (199, 199))


class DrawContracts(unittest.TestCase):
    def setUp(self):
        self.edits = {}
        self.fields = set()
        self.hooks = {}
        draw.install(self)

    def hook(self, va, before, body, reason, *, fixups=(), resume=True):
        self.assertTrue(reason and resume and len(before) >= 5)
        self.assertNotIn(va, self.hooks)
        blob = body(0x700000)
        self.hooks[va] = tuple(struct.unpack_from("<I", blob, off)[0] for off in fixups)

    def edit(self, va, before, after, reason, *, fixups=None):
        self.assertEqual(len(before), len(after))
        self.assertNotEqual(before, after)
        self.assertTrue(reason)
        for other, (old, _) in self.edits.items():
            self.assertTrue(other + len(old) <= va or va + len(before) <= other)
        self.edits[va] = before, after
        for offset in fixups or ():
            self.assertTrue(0 <= offset <= len(after) - 4)
            self.fields.add((va + offset, struct.unpack_from("<I", after, offset)[0]))

    def test_expanded_planes_and_relocated_fields(self):
        self.assertLessEqual(TERRAIN + 560000, OCCUPANCY)
        self.assertLessEqual(OCCUPANCY + 80000, TRAPS)
        self.assertLessEqual(TRAPS + 40000, FOG)
        self.assertLessEqual(FOG + 25000, GAME_BYTES)
        self.assertEqual(self.fields, {(0x416AF3, 0x5202EC), (0x40DC62, 0x523F54)})
        self.assertEqual(self.hooks, {
            0x5626EE: (0x522B38, 0x5202C0, 0x5202C4),
            0x40B7AE: (0x526EF4, 0x526EF8, 0x526EFC, 0x526F00, 0x526F04),
        })
        self.assertEqual(len(draw._OCCUPANTS), 22)
        for _, va, _, delta in draw._OCCUPANTS:
            before, after = self.edits[va]
            self.assertEqual(struct.unpack("<I", before[-4:])[0], 556374 + delta)
            self.assertEqual(struct.unpack("<I", after[-4:])[0], OCCUPANCY + delta)

    def test_installed_hd_gate_owners_and_denials(self):
        self.assertEqual(len(draw._DIMENSIONS), 7)
        for _, width, height, deny in draw._DIMENSIONS:
            for site in (width, height):
                old, new = self.edits[site]
                self.assertEqual(site + 9 + struct.unpack_from("<i", old, 5)[0], deny)
                self.assertEqual(site + 18 + struct.unpack_from("<i", old, 14)[0], deny)
                self.assertEqual(site + 12 + struct.unpack_from("<i", new, 8)[0], deny)
                self.assertEqual(new[:2], bytes((0x81, old[1])))
                self.assertEqual(new[2:8], struct.pack("<I", 200) + b"\x0f\x85")

    def test_minimap_focus_keeps_the_parent_ignore_path(self):
        ignore = 0x63189D
        for va, dimension, compare, last in ((0x631802, 0x222E0, b"\x81\xfb", 171),
                                             (0x63183A, 0x222E4, b"\x3d", 184)):
            old, new = self.edits[va]
            tile = 16 + len(compare) + 4
            self.assertEqual(va + 16 + struct.unpack_from("<i", old, 12)[0], ignore)
            self.assertEqual(new[:10], b"\x81\xbe" + struct.pack("<II", dimension, 200))
            self.assertEqual(new[16:tile], compare + struct.pack("<I", 200))
            for at, condition in ((10, 0x85), (tile, 0x83)):
                self.assertEqual(new[at:at + 2], bytes((0x0F, condition)))
                self.assertEqual(va + at + 6 + struct.unpack_from("<i", new, at + 2)[0], ignore)
            self.assertEqual(new[tile + 6:].rstrip(b"\x90"), b"\xba" + struct.pack("<I", last))


def south_pictures(west, own, east):
    """What the strip shows below a cell of the last row, by the ground that was seen there."""
    if own or west and east:
        return ["ground"]
    return ["ground", 4 if west else 5] if west or east else []


@unittest.skipUnless(find_spec("unicorn"), "requires unicorn==2.1.4")
class SouthEdgeFog(unittest.TestCase):
    """The hook alone, with the game's fog query, picture lists and blit replaced by recorders."""

    SITE, RESUME, QUERY, LOOKUP, BLIT = 0x5626EE, 0x5626F4, 0x40F060, 0x405EC0, 0x450000
    FRAME_POINTER, SURFACE, METHODS = SP - 0x1000, FRAME + 0x100, FRAME + 0x200
    SHEETS = {0x5202C0: FRAME + 0x400, 0x5202C4: FRAME + 0x800}

    @classmethod
    def setUpClass(cls):
        cls.plan = RecordingPlan(generate_world(13))
        draw.install(cls.plan)

    def strip(self, x, seen, *, y=200, tile=4, missing=(), delta=0):
        import unicorn
        from unicorn import x86_const as x86
        cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        for at, size in ((0x400000 + delta, 0x500000), (GD, GAME_BYTES), (FRAME, 0x1000), (SP - 0x8000, 0x10000)):
            cpu.mem_map(at, size)
        chunk, fields = self.plan.chunks[self.plan.symbols[f"hook_{self.SITE:08x}"]]
        code = bytearray(chunk)
        for at in fields:
            struct.pack_into("<I", code, at, struct.unpack_from("<I", code, at)[0] + delta)
        hook = self.plan.symbols[f"hook_{self.SITE:08x}"] + delta
        cpu.mem_write(hook, bytes(code))
        cpu.mem_write(self.SITE + delta, self.plan.chunks[self.SITE][0])

        def put(at, *values):
            cpu.mem_write(at, struct.pack(f"<{len(values)}I", *values))

        put(self.FRAME_POINTER - 0x28, y, x, GD)
        put(self.FRAME_POINTER - 0x14, 1040, 416)
        put(self.FRAME_POINTER - 4, self.SURFACE)
        put(self.SURFACE + 0xB8, self.METHODS)
        put(self.METHODS + 0x34, self.BLIT + delta)
        put(GD + 0x23EC7, 3)
        if x < 200:
            cpu.mem_write(GD + TERRAIN + 2800 * x + 14 * 199, struct.pack("<H", tile))
        cpu.mem_write(0x522B38 + delta + 2 * tile, struct.pack("<H", 7))
        for pointer, sheet in self.SHEETS.items():
            put(pointer + delta, 0 if pointer in missing else sheet)
            put(sheet, *(sheet + 0x10000 * n for n in range(1, 9)))
        # The replaced callees destroy what the real ones may destroy, never more.
        cpu.mem_write(self.QUERY + delta, bytes.fromhex("c3"))
        cpu.mem_write(self.LOOKUP + delta, bytes.fromhex("8b0490c3"))
        cpu.mem_write(self.BLIT + delta, bytes.fromhex("31c0 31c9 31d2 31db 31f6 31ff c21c00"))
        ids = {n: getattr(x86, "UC_X86_REG_" + n) for n in
               ("EAX", "EBX", "ECX", "EDX", "ESI", "EDI", "EBP", "ESP", "EFLAGS")}
        before = dict(EAX=1, EBX=2, ECX=3, EDX=4, ESI=5, EDI=6, EBP=self.FRAME_POINTER, ESP=SP, EFLAGS=0x246)
        for name, value in before.items():
            cpu.reg_write(ids[name], value)
        queries, pictures = [], []

        def query(cpu, *_):
            column, row, owner = (cpu.reg_read(ids[n]) for n in ("EAX", "EDX", "EBX"))
            queries.append((column, row, owner))
            cpu.reg_write(ids["EAX"], int(column in seen and column < 200))
            cpu.reg_write(ids["EDX"], 0xDEAD)
            cpu.reg_write(ids["EBX"], 0xDEAD)

        def blit(cpu, *_):
            target, picture, left, top = (cpu.reg_read(ids[n]) for n in ("EAX", "EDX", "EBX", "ECX"))
            arguments = struct.unpack("<7i", cpu.mem_read(cpu.reg_read(ids["ESP"]) + 4, 28))
            self.assertEqual((target, left, top), (self.SURFACE, 416, 1040))
            ground = picture == self.SHEETS[0x5202C0] + 8 * 0x10000
            self.assertEqual(arguments, (-1, -1, -1, -1, 0 if ground else 1, 0, 0))
            pictures.append("ground" if ground else (picture - self.SHEETS[0x5202C4]) // 0x10000 - 1)

        cpu.hook_add(unicorn.UC_HOOK_CODE, query, begin=self.QUERY + delta, end=self.QUERY + delta)
        cpu.hook_add(unicorn.UC_HOOK_CODE, blit, begin=self.BLIT + delta, end=self.BLIT + delta)
        cpu.emu_start(self.SITE + delta, self.RESUME + delta, timeout=5_000_000, count=1000)
        self.assertEqual(cpu.reg_read(x86.UC_X86_REG_EIP), self.RESUME + delta)
        # The two replaced loads, everything else as before.
        self.assertEqual({n: cpu.reg_read(ids[n]) for n in ids}, before | dict(EAX=416, EDX=1040))
        for query_ in queries:
            self.assertEqual(query_[1:], (199, 3))
        return pictures

    def test_the_strip_repeats_the_fog_of_the_last_row(self):
        for delta in (0, 0x1000000):
            for x in (0, 1, 100, 198, 199):
                for west, own, east in product((False, True), repeat=3):
                    seen = {x + n for n, known in ((-1, west), (0, own), (1, east)) if known}
                    with self.subTest(x=x, seen=sorted(seen), delta=hex(delta)):
                        self.assertEqual(self.strip(x, seen, delta=delta),
                                         south_pictures(west and x > 0, own, east and x < 199))

    def test_other_rows_columns_and_ground_stay_untouched(self):
        everything = set(range(200))
        for y in (0, 199, 201, 0xFFFFFFFF):
            self.assertEqual(self.strip(100, everything, y=y), [])
        for x in (200, 0xFFFFFFFF):
            self.assertEqual(self.strip(x, everything), [])
        self.assertEqual(self.strip(100, everything, tile=0), ["ground"])
        for tile in (1, 3, 5, 187, 595, 0xFFFF):
            self.assertEqual(self.strip(100, everything, tile=tile), [])

    def test_a_missing_picture_list_draws_nothing_of_it(self):
        self.assertEqual(self.strip(100, {99}, missing=(0x5202C0,)), [])
        self.assertEqual(self.strip(100, {99}, missing=(0x5202C4,)), ["ground"])


class AuthenticatedDrawCpu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PARENT is None:
            raise unittest.SkipTest("local --parent is required for CPU checks")
        # Authenticate the parent and every edit before loading optional tools.
        plan = PatchPlan(PARENT.read_bytes())
        draw.install(plan)
        candidate = plan.build()
        view = inspect_pe(candidate)
        _, relocations = _old_relocations(candidate, view)
        from tools.world200_native_init_cpu import _load_image, _tools
        cls.capstone, cls.unicorn, cls.registers = _tools()
        cls.images = {
            base: bytes(_load_image(candidate, view, relocations, base))
            for base in (view.image_base, 0x10000000)
        }

    def machines(self):
        u = self.unicorn
        for base, image in self.images.items():
            self.delta = base - 0x400000
            cpu = self.cpu = u.Uc(u.UC_ARCH_X86, u.UC_MODE_32)
            cpu.mem_map(base, len(image))
            cpu.mem_write(base, image)
            cpu.mem_map(GD, GAME_BYTES)
            cpu.mem_map(FRAME, 0x210000)
            cpu.mem_map(SP - 0x8000, 0x10000)
            cpu.mem_map(STOP, 0x1000)
            self.put(0x5202E4 + self.delta, GD)
            self.put(GD + 0x222E0, 200, 200, 0, 0)
            self.put(GD + 0x2230F, 1)
            self.put(0x5202E0 + self.delta, FRAME)
            self.put(0x511230 + self.delta, FRAME)
            self.put(0x52334C + self.delta, BACKING)
            self.put(0x523344 + self.delta, 1674 | 16 << 16, 214 | 214 << 16)
            self.put(0x523F50 + self.delta, 0x523350 + self.delta)
            cpu.mem_write(0x523F54 + self.delta, b"\x01")
            cpu.mem_write(0x511FF0 + self.delta, b"\x01")
            self.put(FRAME, 1920 | 1080 << 16, PIXELS)
            self.put(BACKING, 214 | 214 << 16, MINI_PIXELS)
            for obj in (FRAME, BACKING):
                self.put(obj + 0xB8, 0x50EE24 + self.delta)
            yield cpu

    def put(self, address, *values):
        self.cpu.mem_write(address, struct.pack(f"<{len(values)}I", *(x & 0xFFFFFFFF for x in values)))

    def get(self, address, fmt="<I"):
        return struct.unpack(fmt, self.cpu.mem_read(address, struct.calcsize(fmt)))

    def reg(self, name):
        return self.cpu.reg_read(getattr(self.registers, "UC_X86_REG_" + name))

    def execute(self, start, end=None, *, limit=5000, **registers):
        stop = STOP if end is None else end + self.delta
        for name in ("EAX", "EBX", "ECX", "EDX", "ESI", "EDI", "EBP", "ESP", "EFLAGS"):
            default = {"ESP": SP, "EFLAGS": 0x202}.get(name, 0)
            value = registers.get(name, default) & 0xFFFFFFFF
            self.cpu.reg_write(getattr(self.registers, "UC_X86_REG_" + name), value)
        self.put(SP, STOP)
        self.cpu.emu_start(start + self.delta, stop, count=limit)
        self.assertEqual(self.reg("EIP"), stop, f"CPU budget exceeded from {start:x}")
        if end is None:
            self.assertEqual(self.reg("ESP"), SP + 4)

    def install_iterators(self):
        # Native memory-surface methods allocate 12-byte pixel iterators.
        # Bound the heap in the fixture, retaining their real vtable and blits.
        d = self.delta
        self.put(0x51D4B8 + d, 0x50EF24 + d)
        self.put(0x51D018 + d, 0)
        free = {FRAME + 0x800 + i * 16 for i in range(4)}

        def heap(cpu, address, size, data):
            arg = self.reg("EAX")
            if address == 0x461C00 + d:
                self.assertEqual(arg, 12)
                cpu.reg_write(self.registers.UC_X86_REG_EAX, free.pop())
            else:
                self.assertNotIn(arg, free)
                free.add(arg)

        for address in (0x461C00 + d, 0x461C70 + d):
            self.cpu.mem_write(address, b"\xc3")
            self.cpu.hook_add(self.unicorn.UC_HOOK_CODE, heap, begin=address, end=address)
        return free

    def test_south_ground_clip_preserves_hidden_tiles_and_border(self):
        for cpu in self.machines():
            free = self.install_iterators()
            d = self.delta
            self.put(GD + 0x222E8, 171, 184)
            self.put(0x52698C + d, 0, 0, 0)
            self.put(0x544D10 + d, 0)
            self.put(FRAME + 0x400, FRAME + 0x500, FRAME + 0x510)
            for index, (tile, color) in enumerate(((0, 0x55), (4, 0x66))):
                self.put(0x522B38 + d + 2 * tile, index)
                stream = MINI_PIXELS + index * 5000
                cpu.mem_write(FRAME + 0x500 + index * 16, struct.pack("<HHHII", 64, 64, 0, 0, stream))
                cpu.mem_write(stream, (b"\x40" + bytes([color]) * 64) * 64)
            # The game's fog borders 4 and 5 stand in as two more flat pictures.
            self.put(FRAME + 0x480, *(FRAME + 0x500 + 16 * n for n in (0, 0, 0, 0, 2, 3)))
            for index, color in ((2, 0x77), (3, 0x88)):
                stream = MINI_PIXELS + index * 5000
                cpu.mem_write(FRAME + 0x500 + index * 16, struct.pack("<HHHII", 64, 64, 0, 0, stream))
                cpu.mem_write(stream, (b"\x40" + bytes([color]) * 64) * 64)
            # Reveal only player zero's final Y bit. Repaint via both HD
            # entry points, including a different player with the same X,Y.
            sentinel = b"\xa0" * (1920 * 1080)
            for column, tile, owner, bits, resources, color, beside in (
                (0, 0, 0, 0x80, True, 0x55, ()), (28, 4, 0, 0x80, True, 0x66, ()),
                (28, 4, 0, 0x7F, True, 1, ()), (28, 4, 1, 0x80, True, 1, ()),
                (28, 0xFFFF, 0, 0x80, True, 1, ()), (28, 4, 0, 0x80, False, 1, ()),
                (9, 4, 0, 0, True, 0x77, (-1,)), (9, 4, 0, 0, True, 0x88, (1,)),
                (9, 4, 0, 0, True, 0x66, (-1, 1)), (9, 4, 0, 0x80, True, 0x66, (-1, 1)),
                (9, 4, 1, 0, True, 1, (-1,)), (9, 4, 0, 0x7F, True, 1, ()),
                (28, 4, 0, 0, True, 0x77, (-1,)), (9, 4, 0, 0, False, 1, (-1,)),
            ):
                x = 171 + column
                self.put(GD + 0x23EC7, owner)
                self.put(GD + TERRAIN + x * 2800 + 199 * 14, tile)
                cpu.mem_write(GD + FOG, bytes(5 * 5000))
                cpu.mem_write(GD + FOG + x * 25 + 24, bytes([bits]))
                for step in beside:
                    cpu.mem_write(GD + FOG + (x + step) * 25 + 24, b"\x80")
                self.put(0x5202C0 + d, FRAME + 0x400 if resources else 0)
                self.put(0x5202C4 + d, FRAME + 0x480)
                # The strip has to agree with the game's own classifier, asked
                # about a cell whose upper and lower neighbors know as much.
                if resources and tile == 4:
                    for y in (98, 99, 100):
                        for step in (-1, 0, 1):
                            known = step in beside or step == 0 and bits & 0x80
                            if known and x + step < 200:
                                at = GD + FOG + (x + step) * 25 + y // 8
                                cpu.mem_write(at, bytes([cpu.mem_read(at, 1)[0] | 1 << y % 8]))
                    self.execute(0x40F0C0, EAX=x, EDX=99, EBX=owner)
                    self.assertEqual({0xFFFFFFFF: 0x66, 0: 1, 4: 0x77, 5: 0x88}[self.reg("EAX")], color)
                expected = bytearray(sentinel)
                for y in range(1040, 1064):
                    start = 1920 * y + 32 + column * 64
                    expected[start:start + 64] = bytes([color]) * 64
                for entry in (0x562480, 0x562492):
                    cpu.mem_write(PIXELS, sentinel)
                    self.execute(entry, EAX=column, EBX=16, ESI=0, limit=370000)
                    self.assertEqual(self.reg("EAX"), 2)
                    self.assertEqual(self.get(FRAME + 0xB8), (0x50EE24 + d,))
                    self.assertEqual(len(free), 4)
                    self.assertEqual(cpu.mem_read(PIXELS, len(sentinel)), expected)

    def test_entry_footer_restores_only_the_saved_hd_caption(self):
        for cpu in self.machines():
            free = self.install_iterators()
            d = self.delta
            self.put(0x51D4C0 + d, 1920 | (1080 << 16), PIXELS)
            self.put(0x51D4C0 + 0xB8 + d, 0x50EE24 + d)
            # Skip only the cursor notifications and unrelated command UI.
            cpu.mem_write(0x460BB0 + d, b"\xc2\x04\x00")
            cpu.mem_write(0x460EA0 + d, b"\xc3")
            cpu.mem_write(0x40A400 + d, b"\xc3")
            sentinel = b"\xa0" * (1920 * 1080)
            caption = bytes(range(14)) * 314
            cpu.mem_write(MINI_PIXELS, caption)
            expected = bytearray(sentinel)
            for y in range(14):
                start = 1920 * (1066 + y) + 803
                expected[start:start + 314] = caption[y * 314:(y + 1) * 314]
            for backing, width, pixels, left in (
                (0, 314, MINI_PIXELS, 803), (BACKING, 313, MINI_PIXELS, 803),
                (BACKING, 314, 0, 803), (BACKING, 314, MINI_PIXELS, 802),
                (BACKING, 314, MINI_PIXELS, 803),
            ):
                self.put(0x526EF4 + d, backing, left, 1066, 1116, 1079)
                self.put(BACKING, width | (14 << 16), pixels)
                cpu.mem_write(PIXELS, sentinel)
                self.execute(0x40B7AE, 0x40B7B3, EAX=0x1234, EBX=41, ESI=42, limit=30000)
                self.assertEqual(tuple(self.reg(r) for r in ("EAX", "EBX", "ESI", "ESP")),
                                 (0x1234, 41, 42, SP))
                self.assertEqual(len(free), 4)
                valid = backing and width == 314 and pixels and left == 803
                self.assertEqual(cpu.mem_read(PIXELS, len(sentinel)), expected if valid else sentinel)
                self.assertEqual(cpu.mem_read(MINI_PIXELS, len(caption)), caption)

            # Place live tooltip pixels in the initialized primary. A later
            # ordinary-map presentation must update the surrounding margin
            # and leave those pixels alone until the native clear operation.
            self.put(0x5199D8 + d, 0x40AD40 + d)
            self.put(0x5202DC + d, 1)
            self.put(0x5202EC + d, 0)
            self.put(0x52698C + d, 0, 0, 0)
            self.put(0x544D10 + d, 0)
            cpu.mem_map(0x32000000, 0x200000)
            cpu.mem_write(0x32000000, b"\x81" * len(sentinel))
            self.put(FRAME + 4, 0x32000000)
            for y in range(1065, 1080):
                start = 1920 * y + 802
                expected[start:start + 316] = b"\x81" * 316
                if y >= 1066:
                    cpu.mem_write(PIXELS + start + 1, b"\x9c" * 314)
                    expected[start + 1:start + 315] = b"\x9c" * 314
            self.execute(0x5638D0, EAX=802, EBX=1065, ECX=1117, EDX=1079, limit=90000)
            self.assertEqual(self.reg("EAX"), 1)
            self.assertEqual(cpu.mem_read(PIXELS, len(sentinel)), expected)
            self.execute(0x422AC0, limit=30000)
            for y in range(14):
                start = 1920 * (1066 + y) + 803
                expected[start:start + 314] = caption[y * 314:(y + 1) * 314]
            self.assertEqual(cpu.mem_read(PIXELS, len(sentinel)), expected)
            self.assertEqual(len(free), 4)

    def test_native_branch_destinations(self):
        # In particular, the off-map overlay cases jump back into this
        # function after producing a sentinel. Preserve those join points.
        cs = self.capstone
        decoder = cs.Cs(cs.CS_ARCH_X86, cs.CS_MODE_32)
        decoder.detail = True
        image = self.images[0x400000]
        for start, end in ((0x40D330, 0x40DDDE), (0x40ED70, 0x40F0C0),
                           (0x411E20, 0x411E5C), (0x415F20, 0x4162E2), (0x416850, 0x418D90),
                           (0x5624C0, 0x562800), (0x564BF2, 0x565101), (0x59726E, 0x597321),
                           (0x597429, 0x5974C3), (0x5977A7, 0x5979AA), (0x5B7000, 0x5B70B5),
                           (0x631800, 0x6318A4)):
            body = image[start - 0x400000:end - 0x400000]
            instructions = list(decoder.disasm(body, start))
            self.assertEqual(sum(ins.size for ins in instructions), len(body))
            boundaries = {ins.address for ins in instructions}
            for ins in instructions:
                if ins.group(cs.CS_GRP_JUMP) and ins.operands[0].type == cs.x86_const.X86_OP_IMM:
                    target = ins.operands[0].imm
                    if start <= target < end:
                        self.assertIn(target, boundaries, hex(ins.address))

    def test_authorize_exact_dimensions_and_clamp_camera(self):
        for _ in self.machines():
            for owner, width, height, deny in draw._DIMENSIONS:
                for va in (width, height):
                    for dimension in (-1, 0, 99, 100, 199, 200, 201, 456):
                        with self.subTest(owner=owner, va=hex(va), dimension=dimension):
                            self.execute(va, va + 18 if dimension == 200 else deny,
                                         EAX=dimension, ECX=dimension)
            for w, h in ((200, 200), (200, 100), (100, 200), (201, 200)):
                self.put(GD + 0x222E0, w, h, 202, 241)
                self.execute(0x5B7000, EDX=GD)
                admitted = (w, h) == (200, 200)
                self.assertEqual(self.reg("EAX"), int(admitted))
                self.assertEqual(self.get(GD + 0x222E8, "<II"),
                                 (171, 184) if admitted else (202, 241))

    def test_map_input_and_selected_army_coordinates(self):
        for cpu in self.machines():
            # Start after the panel/minimap exclusions. The partial bottom
            # row may be clicked only while a world tile is still there.
            for entry, accept, deny in ((0x564BF2, 0x564C9A, 0x564CA5),
                                        (0x59726E, 0x597316, 0x597321)):
                for sx, sy, px, py, valid in (
                    (171, 184, 1887, 1039, True), (171, 184, 1887, 1040, False),
                    (171, 184, 32, 1040, False), (171, 184, 1695, 1063, False),
                    (171, 183, 1887, 1063, True), (172, 184, 32, 16, False),
                    (171, 185, 32, 16, False), (-1, 0, 100, 100, False),
                ):
                    self.put(GD + 0x222E8, sx, sy)
                    self.execute(entry, accept if valid else deny, ESI=GD, EBX=px, EDX=py)
            for entry, accept, deny in ((0x597429, 0x597481, 0x5974C3),
                                        (0x5977A7, 0x5977FF, 0x5979AA)):
                for x, y in (*POINTS, (-1, 0), (0, -1), (200, 1), (1, 200)):
                    unit = GD + 147174 + 499 * 725
                    cpu.mem_write(unit, struct.pack("<hh", x, y))
                    valid = 0 <= x < 200 and 0 <= y < 200
                    self.execute(entry, accept if valid else deny, ESI=GD, EBP=unit)

    def test_all_terrain_pointers_and_reverse_mapping(self):
        for _ in self.machines():
            for x, y in POINTS:
                sx, sy = min(x, 171), min(y, 184)
                self.put(GD + 0x222E8, sx, sy)
                tile = GD + TERRAIN + x * 2800 + y * 14
                screen = (32 + (x - sx) * 64, 16 + (y - sy) * 64)
                for start, stop, local in ((0x418737, 0x418766, 12), (0x4189C5, 0x4189F5, 20)):
                    self.put(SP + local, screen[1])
                    self.execute(start, stop, ESI=screen[0], ECX=x - sx, EDI=y - sy)
                    self.assertEqual((self.reg("EBX"), self.reg("EAX"), self.reg("EDX")),
                                     (tile, *screen))
                self.execute(0x418B03, 0x418B83, EAX=x, EDX=y)
                self.assertEqual((self.reg("EBX"), self.reg("EAX"), self.reg("EDX")), (tile, *screen))
                bp = SP + 0x200
                self.put(bp - 0x40, 200, 200)
                self.put(bp - 0x28, y, x, GD)
                self.put(bp - 0x14, screen[1], screen[0])
                self.execute(0x562693, 0x5626C4, EBP=bp)
                self.assertEqual((self.reg("EBX"), self.reg("EAX"), self.reg("EDX")), (tile, *screen))
                self.execute(0x416850, 0x41689A, EBX=tile, EAX=screen[0], EDX=screen[1])
                self.assertEqual((self.reg("EDI"), self.reg("ESI")), (x, y))
                self.assertEqual(self.get(self.reg("ESP")), (tile,))
            self.put(bp - 0x28, 200, 199, GD)
            self.execute(0x562693, 0x5626D6, EBP=bp)
            for offset in (-14, 1, 559999, 560000):
                self.execute(0x416850, EBX=GD + TERRAIN + offset, EDI=12, ESI=34)
                self.assertEqual((self.reg("EDI"), self.reg("ESI")), (12, 34))

    def test_neighbor_terrain_arguments_and_occupancy(self):
        # Each native sequence begins after its movement eligibility check.
        neighbors = (
            (0x416D7F, 0x416DBF, 0, -1), (0x416E46, 0x416E8F, -1, -1),
            (0x416F1A, 0x416F5E, 1, 1), (0x416FF3, 0x41702F, -1, 0),
            (0x4170CA, 0x41710E, 0, 1), (0x41719E, 0x4171E5, -1, 1),
            (0x417278, 0x4172C5, 1, -1), (0x41735D, 0x4173A2, 1, 0),
        )
        for cpu in self.machines():
            for x, y in ((100, 127), (198, 198)):
                for start, stop, dx, dy in neighbors:
                    self.execute(start, stop, ESI=y, EDI=x, ECX=x + dx, EBX=x + dx)
                    self.assertEqual(self.reg("EAX"), GD + TERRAIN + (x + dx) * 2800 + (y + dy) * 14)
                for scale, read, opcode, delta in draw._OCCUPANTS:
                    address = GD + OCCUPANCY + 400 * x + 2 * y + delta
                    cpu.mem_write(address, b"\x92\x01")
                    edx = scale in (0x416FA7, 0x41757F)
                    self.execute(scale, read + len(bytes.fromhex(opcode)) + 4,
                                 EAX=GD if edx else x * 25, EDX=x * 25 if edx else GD,
                                 ESI=y, EBX=GD, EBP=GD, ECX=y if read < 0x410000 else GD)
                    target = "EDX" if read in (0x40D973, 0x40D9DA) else "EAX"
                    self.assertEqual(self.reg(target) & 0xFFFF, 402, hex(read))
                    cpu.mem_write(address, bytes(2))
                cpu.mem_write(GD + TRAPS + x * 200 + y, b"\x12")
                self.put(0x5202EC + self.delta, 4)
                self.execute(0x416AE5, 0x416B06, EDI=x, ESI=y)
                self.assertEqual((self.reg("EDX"), self.reg("EAX")), (0x12, 0x10))

    def test_draw_uses_fixed_record_limits(self):
        for cpu in self.machines():
            for slot in (0, 1, 499, 500, 501, 32767, 32768, 65534, 65535, -1, -32768):
                valid = 0 <= slot < 500
                self.execute(0x415F3D, 0x415F48 if valid else 0x4162E2, EAX=slot)
                self.execute(0x416BBE, 0x416BD2 if valid else 0x418008, EBP=slot)
                self.execute(0x40D981, 0x40D995 if valid else 0x40DA10, EDX=slot)
                if valid:
                    self.execute(0x411E20, 0x411E43, EAX=slot)
                    self.assertEqual(self.reg("EAX"), 725 * slot)
                else:
                    self.execute(0x411E20, EAX=slot, ECX=41, EDX=42)
                    self.assertEqual((self.reg("EAX"), self.reg("ECX"), self.reg("EDX")), (0, 41, 42))
            for value in (0, 499, 500, 0x7FFF, 0x8000, 0x8063, 0x8064, 0xFFFE, 0xFFFF):
                valid = 0x8000 <= value <= 0x8063
                self.execute(0x40DA47, 0x40DA55 if valid else 0x40DA76, EAX=value)
                self.execute(0x41770E, 0x417724 if valid else 0x417843, EAX=value)
                self.execute(0x417E67, 0x417E7D if valid else 0x416AE5, EAX=value)
            # The original Y-2 guard precedes both paths to the upper building.
            for y in (0, 1, 2, 199):
                self.execute(0x417E2A, 0x416AE5 if y < 2 else 0x417E33, ESI=y)

    def occupant_reader(self, va):
        """The dedicated image reads the occupant in place."""
        return va

    def test_native_full_painter_at_world_edges(self):
        # Empty glyphs and no hover marker allow the native software painter
        # to run without installed game art. Stop at the HD composition tail.
        for cpu in self.machines():
            self.put(GD + 0x2230F, 0)
            self.put(0x526994 + self.delta, 0)
            self.put(0x5269A8 + self.delta, -1, -1)
            self.put(0x512360 + self.delta, 0)
            self.put(0x511B58 + self.delta, -1)
            cpu.mem_write(GD + OCCUPANCY, b"\xff" * 80000)
            cpu.mem_write(GD + TERRAIN, b"\xff" * 560000)
            calls, reads = [], []

            def paint(uc, address, size, data):
                calls.append((self.reg("EBX"), self.reg("EAX"), self.reg("EDX")))

            def occupant(uc, access, addr, size, value, data):
                reads.append((self.reg("EIP") - self.delta, calls[-1][0], addr, size))

            tile = 0x416850 + self.delta
            cpu.hook_add(self.unicorn.UC_HOOK_CODE, paint, begin=tile, end=tile)
            cpu.hook_add(self.unicorn.UC_HOOK_MEM_READ, occupant,
                         begin=GD + OCCUPANCY - 500, end=GD + OCCUPANCY + 80500)
            for sx, sy, revealed in ((171, 184, False), (0, 0, True), (171, 184, True)):
                self.put(GD + 0x222E8, sx, sy)
                cpu.mem_write(GD + FOG, (b"\xff" if revealed else b"\0") * 5000)
                calls.clear()
                reads.clear()
                self.execute(0x418709, 0x4187A0, limit=12_000_000)
                self.assertEqual(calls, [
                    (GD + TERRAIN + (sx + x) * 2800 + (sy + y) * 14, 32 + x * 64, 16 + y * 64)
                    for y in range(16) for x in range(29)
                ])
                if not revealed:
                    self.assertFalse(reads)
                    row = bytes(32) + b"\x01" * 1856 + bytes(32)
                    expected = bytes(16 * 1920) + row * 1024 + bytes(40 * 1920)
                    self.assertEqual(cpu.mem_read(PIXELS, len(expected)), expected)
                    continue
                self.assertEqual({pc for pc, *_ in reads},
                                 {self.occupant_reader(va) for _, va, _, _ in draw._OCCUPANTS if va >= 0x416850})
                for pc, pointer, addr, size in reads:
                    x, y = divmod((pointer - GD - TERRAIN) // 14, 200)
                    nx, ny = divmod((addr - GD - OCCUPANCY) // 2, 200)
                    self.assertTrue(size == 2 and 0 <= nx < 200 and abs(nx - x) <= 1
                                    and -2 <= ny - y <= 1, (hex(pc), x, y, nx, ny))

    def test_fog_get_reveal_and_minimap_pixels(self):
        for cpu in self.machines():
            self.execute(0x40D330, 0x40D3B6)
            self.assertEqual(self.get(0x523344 + self.delta, "<4H"), (1674, 16, 214, 214))
            self.assertEqual(self.get(0x523F54 + self.delta, "<B"), (1,))
            cpu.mem_write(0x523357 + self.delta, b"\x57")
            for player in range(5):
                self.put(GD + 0x23EC7, player)
                self.put(0x5202EC + self.delta, player)
                for x, y in POINTS:
                    cpu.mem_write(GD + FOG, bytes(25000))
                    cell = GD + TERRAIN + 2800 * x + 14 * y
                    cpu.mem_write(cell, struct.pack("<3H", 7, 0xFFFF, 0xFFFF))
                    pixel = MINI_PIXELS + (y + 7) * 214 + x + 7
                    self.execute(0x40D890, EAX=x, EDX=y)
                    self.assertEqual(self.get(pixel, "<B"), (1,))
                    self.execute(0x40EDE0, EAX=x, EDX=y, EBX=player)
                    self.assertEqual(self.reg("EAX"), 1)
                    expected = bytearray(25000)
                    expected[player * 5000 + x * 25 + y // 8] = 1 << (y % 8)
                    self.assertEqual(cpu.mem_read(GD + FOG, 25000), expected)
                    self.assertEqual(self.get(pixel, "<B"), (0x57,))
                    self.execute(0x40DB80, EAX=x, EDX=y)
                    self.assertEqual(self.reg("EAX"), 0x57)
                    for cx, cy in ((x, y), (y, x)):
                        self.execute(0x40F060, EAX=cx, EDX=cy, EBX=player, ECX=0xABC123)
                        self.assertEqual(self.reg("EAX"), int((cx, cy) == (x, y)))
                        self.assertEqual(self.reg("ECX"), 0xABC123)
            for x, y, owner in ((-1, 0, 0), (0, -1, 0), (200, 42, 0),
                                (42, 200, 4), (0, 0, 5), (0, 0, -1)):
                for entry in (0x40F060, 0x40EDE0):
                    self.execute(entry, EAX=x, EDX=y, EBX=owner)
                    self.assertEqual(self.reg("EAX"), 0)
                if 0 <= owner <= 4:
                    self.execute(0x40DB80, EAX=x, EDX=y)
                    self.assertEqual(self.reg("EAX"), 1)
            self.assertEqual(cpu.mem_read(GD + FOG, 25000), expected)

    def test_all_cells_and_native_minimap_backing(self):
        for cpu in self.machines():
            self.put(GD + 0x23EC7, 4)
            cpu.mem_write(MINI_PIXELS, b"\x88" * (214 * 214))
            cpu.mem_write(GD + FOG - 1, b"\x99" + bytes(25000) + b"\x99")
            self.execute(0x40ED70, EAX=5)
            self.assertEqual(cpu.mem_read(GD + FOG, 25000), bytes(25000))
            self.execute(0x40ED70, EAX=4, limit=8_000_000)
            self.assertEqual(cpu.mem_read(GD + FOG - 1, 25002),
                             b"\x99" + bytes(20000) + b"\xff" * 5000 + b"\x99")
            edge = b"\x88" * (214 * 7)
            row = b"\x88" * 7 + b"\xcf" * 200 + b"\x88" * 7
            self.assertEqual(cpu.mem_read(MINI_PIXELS, 214 * 214), edge + row * 200 + edge)

    def test_minimap_occupancy_uses_fixed_record_owners(self):
        for cpu in self.machines():
            x, y = 199, 128
            pixel = MINI_PIXELS + (y + 7) * 214 + x + 7
            cpu.mem_write(0x511FF0 + self.delta, b"\x07")
            cpu.mem_write(0x511FF8 + self.delta, b"\x20\x21\x22\x23")
            cpu.mem_write(GD + FOG + 25 * x + y // 8, b"\x01")
            cpu.mem_write(GD + 147174 + 499 * 725 + 4, b"\x02")
            cpu.mem_write(GD + 509674 + 99 * 467 + 2, b"\x03")
            for occupant, expected in ((0xFFFF, 0xCF), (499, 0x22), (0x8000 + 99, 0x23)):
                cpu.mem_write(GD + OCCUPANCY + 400 * x + 2 * y, struct.pack("<H", occupant))
                self.execute(0x40D890, EAX=x, EDX=y)
                self.assertEqual(self.get(pixel, "<B"), (expected,))

    def test_outline_and_dirty_rectangles(self):
        for cpu in self.machines():
            for sx, sy in ((0, 0), (100, 99), (171, 184)):
                self.put(GD + 0x222E8, sx, sy)
                cpu.mem_write(PIXELS, bytes(1920 * 1080))
                self.execute(0x564CB0, limit=20000)
                self.assertEqual(self.reg("EAX"), 1)
                left, top = 1680 + sx, 22 + sy
                right, bottom = left + 30, top + 1 + min(17, 200 - sy)
                expected = bytearray(1920 * 1080)
                for x in range(left, right + 1):
                    expected[1920 * top + x] = expected[1920 * bottom + x] = 0x4C
                for y in range(top, bottom + 1):
                    expected[1920 * y + left] = expected[1920 * y + right] = 0x4C
                self.assertEqual(cpu.mem_read(PIXELS, 1920 * 1080), expected)
            cpu.mem_write(0x523F54 + self.delta, b"\x02")
            self.execute(0x564CB0)
            self.assertEqual(self.reg("EAX"), 0)
            cpu.mem_write(0x523F54 + self.delta, b"\x01")
            for x, y, right, bottom in ((-2, -2, 0, 0), (198, 198, 201, 201)):
                self.execute(0x40D6D0, 0x40D7C9, EAX=x, EDX=y, EBX=right, ECX=bottom)
                self.assertEqual(tuple(self.reg(r) for r in ("EAX", "EDX", "EBX", "ECX")),
                                 (1681 + max(x, 0), 23 + max(y, 0),
                                  1681 + min(right, 199), 23 + min(bottom, 199)))
            for rect in ((200, 4, 202, 5), (0, 200, 0, 202), (-2, -1, -1, 0), (1, 3, 4, 2)):
                self.execute(0x40D6D0, EAX=rect[0], EDX=rect[1], EBX=rect[2], ECX=rect[3])

    def test_navigation_and_centering(self):
        for cpu in self.machines():
            for x, y in POINTS:
                for entry, stop in ((0x418C00, 0x418CB9), (0x418CE0, 0x418D87 if y < 8 else 0x418D59)):
                    self.execute(entry, stop, EAX=x, EDX=y, EBX=x, ECX=y)
                    self.assertEqual(self.get(GD + 0x222E8, "<II"),
                                     (min(171, max(0, x - 14)), min(184, max(0, y - 8))))
            for x, y in (*POINTS, (0, -1), (-1, 0), (200, 0), (0, 200)):
                valid = 0 <= x < 200 and 0 <= y < 200
                for shift in (0, 2):
                    self.put(GD + 0x222E8, 3, 5)
                    self.put(0x544CFC + self.delta, (1681 + x) << shift, (23 + y) << shift)
                    cpu.mem_write(0x54512C + self.delta, bytes((shift,)))
                    self.execute(0x40DC45, 0x40DCEC if valid else 0x40DCF1, ESI=GD)
                    self.assertEqual(self.get(GD + 0x222E8, "<II"),
                                     (min(171, max(0, x - 14)), min(184, max(0, y - 8))) if valid else (3, 5))

    def test_minimap_click_needs_exact_dimensions_and_a_new_view(self):
        # 456 and -56 share their low byte with 200.
        for cpu in self.machines():
            cpu.mem_write(0x54512C + self.delta, b"\0")
            self.put(0x544CFC + self.delta, 1681 + 42, 23 + 150)
            for size in ((200, 200), (100, 100), (100, 200), (200, 100), (199, 200), (200, 201),
                         (456, 200), (200, 456), (-56, 200), (200, -56), (0, 200), (200, 0)):
                with self.subTest(size=size):
                    self.put(GD + 0x222E0, *size, 3, 5)
                    admitted = size == (200, 200)
                    self.execute(0x40DC45, 0x40DCEC if admitted else 0x40DCF1, ESI=GD)
                    self.assertEqual(self.get(GD + 0x222E8, "<II"), (28, 142) if admitted else (3, 5))
            self.put(GD + 0x222E0, 200, 200, 28, 142)
            self.execute(0x40DC45, 0x40DCF1, ESI=GD)
            self.assertEqual(self.get(GD + 0x222E8, "<II"), (28, 142))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--parent", type=Path)
    args, rest = parser.parse_known_args()
    PARENT = args.parent
    unittest.main(argv=[sys.argv[0], *rest])
