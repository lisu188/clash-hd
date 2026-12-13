"""Synthetic x86 checks for preserving map focus through load, save and player changes."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_camera as camera


LOAD, RESUME = 0x40B764, 0x40ABEB
LEAVE, SAVE = 0x40AAB0, 0x444428
STORES = {
    LOAD: bytes.fromhex("8990ec220200"),
    RESUME: bytes.fromhex("8990ec220200"),
    LEAVE: bytes.fromhex("89820b230200"),
    SAVE: bytes.fromhex("8994060b230200"),
}
GAME, SP = 0x900000, 0x801000
LIVE, RECORD, STRIDE = GAME + 0x222E8, GAME + 0x22307, 0x58F
BASES = (0, 0x12000000)


class CameraEditTests(unittest.TestCase):
    def test_only_final_y_stores_and_reserved_space(self):
        self.assertEqual((camera.CODE, camera.LIMIT), (0x631E00, 0x632000))
        edits = {}
        for site, old, new, purpose in camera.coordinate_edits():
            self.assertTrue(purpose)
            self.assertNotIn(site, edits)
            self.assertEqual(len(old), len(new))
            edits[site] = old, new
        padding, body = edits.pop(camera.CODE)
        self.assertEqual(padding, bytes(len(body)))
        self.assertGreater(len(body), 0)
        self.assertLessEqual(camera.CODE + len(body), camera.LIMIT)
        self.assertEqual({site: old for site, (old, _) in edits.items()}, STORES)
        for site, (_, new) in edits.items():
            opcode, displacement = struct.unpack_from("<Bi", new)
            self.assertIn(opcode, (0xE8, 0xE9))
            self.assertIn(site + 5 + displacement, range(camera.CODE, camera.CODE + len(body)))
            self.assertEqual(new[5:], b"\x90" * (len(new) - 5))

    def test_ai_banner_draw_animation_and_final_copy_stay_in_dock(self):
        expected = {
            # Sprite, portrait, name and optional day number.
            0x40A638: (400, 1000), 0x40A645: (416, 1696), 0x40A687: (568, 1848),
            0x40A694: (404, 1004), 0x40A6CE: (436, 1036), 0x40A6D3: (608, 1888),
            0x40A6D8: (416, 1696), 0x40A71A: (405, 1005), 0x40A71F: (421, 1701),
            # Animated copy, then the unconditional final copy.
            0x40A765: (400, 999), 0x40A773: (400, 1000), 0x40A77A: (416, 1696),
            0x40A78F: (416, 1695), 0x40A794: (400, 1000), 0x40A79E: (416, 1696),
            0x40A7B4: (400, 1000), 0x40A7B9: (416, 1696), 0x40A7CA: (399, 999),
            0x40A7E1: (416, 1695), 0x40A7E6: (400, 1000), 0x40A7F0: (416, 1696),
        }
        coord = {}
        for site, old, new, purpose in camera.banner_edits():
            self.assertTrue(purpose)
            self.assertNotIn(site, coord)
            self.assertEqual((old, new), tuple(struct.pack("<I", n) for n in expected[site]))
            coord[site] = struct.unpack("<I", new)[0]
        self.assertEqual(set(coord), set(expected))

        # 0x4024E0 takes inclusive source bounds and a destination origin.
        # Tick zero copies one row. The last tick fills the dock.
        width, height = 192, 64

        def check_copy(left, top, right, bottom, x, y, elapsed):
            self.assertEqual((left, top, right, bottom), (1696, 1000, 1887, 1000 + elapsed))
            self.assertEqual((x, y), (1696, 1063 - elapsed))
            self.assertEqual((x + right - left, y + bottom - top), (1887, 1063))

        for tick in range(height):
            with self.subTest(tick=tick):
                check_copy(coord[0x40A79E], coord[0x40A794], coord[0x40A78F] + width,
                           coord[0x40A773] + tick, coord[0x40A77A], coord[0x40A765] + height - tick, tick)
        check_copy(coord[0x40A7F0], coord[0x40A7E6], coord[0x40A7E1] + width,
                   coord[0x40A7CA] + height, coord[0x40A7B9], coord[0x40A7B4], height - 1)


@unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
class CameraTests(unittest.TestCase):
    def test_retail_focus_and_repeated_round_trips(self):
        # The first two origins model slot 0 and slot 8. Use a second human
        # and a clamped corner too. The HD origin must never drift on reload.
        for size, retail, hd, player in (
            ((100, 100), (10, 17), (0, 12), 0),
            ((100, 100), (61, 28), (51, 23), 0),
            ((80, 60), (45, 37), (35, 32), 3),
            ((50, 50), (39, 42), (21, 34), 2),
            ((19, 13), (10, 6), (0, 0), 1),
        ):
            for delta in BASES:
                with self.subTest(delta=hex(delta), size=size, retail=retail, player=player):
                    live = self.exercise(delta, LOAD, player, size, retail)
                    self.assertEqual(live, hd)
                    for store, restore in ((LEAVE, RESUME), (SAVE, LOAD)) * 2:
                        encoded = self.exercise(delta, store, player, size, live)
                        self.assertEqual(encoded, (min(hd[0] + 10, size[0] - 9),
                                                   min(hd[1] + 5, size[1] - 7)))
                        live = self.exercise(delta, restore, player, size, encoded)
                        self.assertEqual(live, hd)

    def test_clipping_and_signed_extremes(self):
        low, high = -(1 << 31), (1 << 31) - 1
        for size, origin, restored, stored in (
            ((100, 100), (0, 0), (0, 0), (10, 5)),
            ((100, 100), (9, 6), (0, 1), (19, 11)),
            ((100, 100), (91, 93), (71, 84), (91, 93)),
            ((31, 25), (22, 18), (2, 9), (22, 18)),
            ((29, 16), (0, 0), (0, 0), (10, 5)),
            ((13, 52), (4, 17), (0, 12), (4, 22)),
            ((71, 9), (14, 2), (4, 0), (24, 2)),
            ((1, 1), (19, 11), (0, 0), (0, 0)),
            ((90, 83), (-3, -1), (0, 0), (7, 4)),
            ((90, 83), (low, high), (0, 67), (0, 76)),
            ((99, 97), (high, low), (70, 0), (90, 0)),
        ):
            self.check_all_hooks(size, origin, restored, stored)

    def test_invalid_dimension_preserves_both_native_stores(self):
        for invalid in (-1, 0, 101, 0x7FFFFFFF, -0x80000000):
            for size in ((invalid, 100), (100, invalid)):
                origin = (47, 28)
                self.check_all_hooks(size, origin, origin, origin)

    def check_all_hooks(self, size, origin, restored, stored):
        for delta in BASES:
            for site in STORES:
                with self.subTest(delta=hex(delta), site=hex(site), size=size, origin=origin):
                    expected = restored if site in (LOAD, RESUME) else stored
                    self.assertEqual(self.exercise(delta, site, 2, size, origin), expected)

    def exercise(self, delta, site, player, size, origin):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x240000)
        cpu.mem_map(SP - 0x1000, 0x1000)
        cpu.mem_map(GAME, 0x90000)
        for address, _, code, _ in camera.coordinate_edits():
            cpu.mem_write(address + delta, code)

        # nextPlayer stores the outgoing active player. Save and both
        # restores use the last human, which can differ from the active AI.
        other = (player + 1) % 4
        active, human = (player, other) if site == LEAVE else (other, player)
        cpu.mem_write(0x5202E4 + delta, struct.pack("<I", GAME))
        cpu.mem_write(0x5202EC + delta, struct.pack("<I", active))
        cpu.mem_write(GAME + 0x23EC7, struct.pack("<I", human))
        cpu.mem_write(GAME + 0x222E0, struct.pack("<ii", *size))
        offset = player * STRIDE
        source, dest = RECORD + offset, LIVE
        eax, edx, esi = GAME, origin[1], 0x55555555
        if site == LEAVE:
            source, dest = LIVE, RECORD + offset
            eax, edx = origin[1], GAME + offset
        elif site == SAVE:
            source, dest = LIVE, RECORD + offset
            eax, esi = offset, GAME
        cpu.mem_write(source, struct.pack("<ii", *origin))
        # Unmodified native X copy runs before each Y hook.
        cpu.mem_write(dest, struct.pack("<ii", origin[0], 0x12345678))

        regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP, x.UC_X86_REG_ESP,
                x.UC_X86_REG_EFLAGS)
        values = (eax & 0xFFFFFFFF, 0x2222, 0x3333, edx & 0xFFFFFFFF, esi, 0x6666, 0x7777,
                  SP, 0x647 if delta else 0x202)
        for reg, value in zip(regs, values):
            cpu.reg_write(reg, value)

        unexpected = []

        def observe_write(cpu, access, address, length, value, context):
            if SP - 0x1000 <= address and address + length <= SP:
                return
            if not (dest <= address and address + length <= dest + 8):
                unexpected.append((hex(address), length))

        cpu.hook_add(uc.UC_HOOK_MEM_WRITE, observe_write)
        end = site + delta + len(STORES[site])
        cpu.emu_start(site + delta, end, count=256)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), end)
        self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), values)
        self.assertEqual(unexpected, [])
        self.assertEqual(struct.unpack("<ii", cpu.mem_read(source, 8)), origin)
        return struct.unpack("<ii", cpu.mem_read(dest, 8))


if __name__ == "__main__":
    unittest.main()
