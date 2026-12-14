"""Check both slot-return repaints and the software cursor on a synthetic primary."""

import struct
import sys
import unittest
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import complete_center_save_cursor as slots


class SlotCursorTests(unittest.TestCase):
    def test_only_save_and_cancel_load_tails(self):
        save, cancel_load, padding = slots.coordinate_edits()
        self.assertEqual((save[0], save[1].hex()), (0x409CEA, "e8a19e0100b801000000e907ea0000"))
        self.assertEqual((cancel_load[0], cancel_load[1].hex()), (0x409D1C, "b801000000e8dae90000e9659e0100"))
        base, old, body, _ = padding
        self.assertEqual(base, 0x631D00)
        self.assertEqual(old, bytes(len(body)))
        self.assertLessEqual(base + len(body), 0x632000)
        for site, old, code, _ in (save, cancel_load):
            self.assertEqual(len(code), len(old))
            self.assertEqual(code[0], 0xE9)
            self.assertIn(site + 5 + struct.unpack("<i", code[1:5])[0], range(base, base + len(body)))
            self.assertEqual(code[5:], b"\x90" * 10)

    @unittest.skipUnless(find_spec("unicorn"), "optional Unicorn x86 CPU required")
    def test_repaint_order_and_pointer_backing(self):
        for delta in (0, 0x12000000):
            for visible in (0, 1):
                for route in ("saved", "cancel_save", "cancel_load", "loaded"):
                    with self.subTest(delta=hex(delta), visible=visible, route=route):
                        self.exercise(delta, visible, route)

    def exercise(self, delta, visible, route):
        import unicorn as uc
        from unicorn import x86_const as x

        cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(0x400000 + delta, 0x240000)
        cpu.mem_map(0x800000, 0x2000)
        for site, _, code, _ in slots.coordinate_edits():
            cpu.mem_write(site + delta, code)

        cursor, flag = 0x544CD8 + delta, 0x544D10 + delta
        refresh, draw, hide, show = (va + delta for va in (0x423B90, 0x418700, 0x460F90, 0x460EA0))
        for target in (draw, hide, show):
            cpu.mem_write(target, b"\xc3")
        # Selection refresh ends with its own map repaint, EAX=1.
        cpu.mem_write(refresh, b"\xb8\x01\0\0\0\xe9" + struct.pack("<i", draw - refresh - 10))
        # Simulate the pending-slot test just above the canceled Load tail.
        # A successful Load returns before touching either repaint.
        load = 0x409D1C + delta - 6
        cpu.mem_write(load, b"\x83\xf8\xff\x74\x01\xc3")
        start = load if route in ("loaded", "cancel_load") else 0x409CEA + delta
        sp, end = 0x801000, 0x40EC3E + delta
        cpu.mem_write(sp, struct.pack("<I", end) + b"sentinel")
        cpu.mem_write(flag, struct.pack("<I", visible))
        cpu.reg_write(x.UC_X86_REG_ESP, sp)
        regs = (x.UC_X86_REG_EAX, x.UC_X86_REG_EBX, x.UC_X86_REG_ECX, x.UC_X86_REG_EDX,
                x.UC_X86_REG_ESI, x.UC_X86_REG_EDI, x.UC_X86_REG_EBP)
        slot = 0xFFFFFFFF if route.startswith("cancel") else 6
        before = (slot, 2, 3, 4, 5, 6, 7)
        between = (8, 9, 10, 11, 12, 13, 14)
        after = (15, 16, 17, 18, 19, 20, 21)
        calls = []
        # The pointer sits below the native cursor band. Its old backing
        # contains panel pixels until the last lower strip is replaced.
        pixels = dict(primary="cursor" if visible else "panel", backing="panel")

        def assign(values, flags):
            for reg, value in zip(regs, values):
                cpu.reg_write(reg, value)
            cpu.reg_write(x.UC_X86_REG_EFLAGS, flags)

        def observe(cpu, pc, size, context):
            if pc not in (refresh, draw, hide, show):
                return
            shown = int.from_bytes(cpu.mem_read(flag, 4), "little")
            actual = tuple(cpu.reg_read(reg) for reg in regs)
            if pc in (hide, show):
                self.assertEqual(actual[0], cursor)
                self.assertEqual(shown, int(pc == hide))
                if pc == hide:
                    pixels["primary"] = pixels["backing"]
                else:
                    pixels["backing"] = pixels["primary"]
                    pixels["primary"] = "cursor"
                cpu.mem_write(flag, struct.pack("<I", 1 - shown))
                assign((0xDEAD,) * 7, 0x202)
            else:
                index = calls.count(draw)
                self.assertEqual(shown, 0)
                expected = before if index == 0 else between
                self.assertEqual(actual, (1, *expected[1:]) if pc == draw else expected)
                if pc == draw:
                    pixels["primary"] = ("first", "complete")[index]
                    assign(between if index == 0 else after, 0x203)
            calls.append(pc)

        cpu.hook_add(uc.UC_HOOK_CODE, observe)
        assign(before, 0x246)
        cpu.emu_start(start, end, count=100)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), end)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), sp + 4)
        self.assertEqual(cpu.mem_read(sp + 4, 8), b"sentinel")
        self.assertEqual(cpu.mem_read(flag, 4), struct.pack("<I", visible))
        if route == "loaded":
            self.assertEqual(calls, [])
            self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), before)
            return
        pair = [draw, refresh, draw] if route == "cancel_load" else [refresh, draw, draw]
        self.assertEqual(calls, [hide, *pair, show] if visible else pair)
        self.assertEqual(pixels["backing" if visible else "primary"], "complete")
        self.assertEqual(tuple(cpu.reg_read(reg) for reg in regs), after)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EFLAGS), 0x203)


if __name__ == "__main__":
    unittest.main()
