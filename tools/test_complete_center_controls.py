"""Public guards and CPU fixtures for the 1080p input and castle adapters."""

from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import battle_hd_complete_controls as recipe
from src.patcher import complete_center_controls as controls


def groups():
    return dict(controls.control_edits())


def edits():
    return {va: replacement for rows in groups().values() for va, _, replacement, _ in rows}


def target(va, call):
    return va + 5 + struct.unpack("<i", call[1:5])[0]


class ControlsTests(unittest.TestCase):
    def test_only_1080_validation_and_exact_parent(self):
        self.assertEqual(recipe.RESOLUTIONS, ("1920x1080",))
        self.assertEqual(recipe.STAGE, recipe.parent.STAGE.removesuffix("-validation") + "-relative-return-validation")
        self.assertEqual(recipe.source_hashes().keys() - recipe.parent.source_hashes().keys(),
                         {"src/patcher/battle_hd_complete_controls.py", "src/patcher/complete_center_controls.py"})
        with patch.object(recipe.parent, "build_candidate") as build:
            with self.assertRaises(ValueError):
                recipe.build_candidate(b"unrecognized", "1920x1080")
            with patch.object(recipe.pe, "_identity"), self.assertRaisesRegex(ValueError, "1920x1080"):
                recipe.build_candidate(b"", "1280x720")
            build.assert_not_called()
        with self.assertRaises(ValueError):
            recipe._install(bytes(2093056))
        with patch.object(recipe.pe, "_identity"), self.assertRaisesRegex(ValueError, "authenticated entry"):
            recipe.issue(b"", b"", {}, "")

    def test_disjoint_changes_and_section_limits(self):
        self.assertEqual(len(edits()), 22)
        used = set()
        for name, changes in groups().items():
            for va, old, new, purpose in changes:
                with self.subTest(group=name, va=hex(va)):
                    self.assertTrue(old and purpose)
                    self.assertNotEqual(old, new)
                    self.assertEqual(len(old), len(new))
                    span = set(range(va, va + len(old)))
                    self.assertFalse(used & span)
                    used.update(span)
        for header, base, last, limit in (
                (0x400288, 0x562000, controls.KEY_CODE, 0x13A00),
                (0x400378, 0x64E000, controls.STATE + 16, 512)):
            length = int.from_bytes(edits()[header], "little")
            self.assertEqual(length, last + len(edits()[last]) - base)
            self.assertLessEqual(length, limit)
        self.assertEqual(edits()[0x47BFFC][-1], 0x79)
        self.assertEqual(target(0x47BFFC, edits()[0x47BFFC]), controls.KEY_CODE)
        self.assertEqual(target(0x40ADB2, edits()[0x40ADB2]), controls.MAP_CODE)
        self.assertEqual(edits()[0x62F50A], b"\xeb")
        self.assertEqual(edits()[0x4E99C6], b"\xeb")
        self.assertEqual(edits()[0x47C031], b"\x79")
        self.assertEqual(edits()[0x40ACEB], b"\xbb" + struct.pack("<I", 540))
        self.assertEqual(edits()[0x40ACFD], b"\xba" + struct.pack("<I", 960))

    def test_manifest_directory_and_language(self):
        resources = edits()
        root = controls.RESOURCES
        moved = resources[root + 0x960]
        self.assertEqual(len(moved), 88)
        self.assertEqual(resources[root + 14], b"\x03\0")
        self.assertEqual(resources[root + 20], struct.pack("<I", 0x80000960))
        self.assertEqual(resources[root + 32], struct.pack("<II", 24, 0x80000978))
        for index, expected in enumerate(((1, 0x80000050), (1, 0x80000990), (0, 0x9A8))):
            self.assertEqual(struct.unpack_from("<HHII", moved, 24 * index + 12), (0, 1, *expected))
        rva, size, codepage, reserved = struct.unpack_from("<IIII", moved, 72)
        self.assertEqual((rva, size, codepage, reserved), (0x24E010, 366, 0, 0))
        xml = ElementTree.fromstring(resources[controls.BASE + rva])
        node = xml.find(".//{http://schemas.microsoft.com/SMI/2005/WindowsSettings}dpiAware")
        self.assertEqual(node.text, "true/pm")

    def test_call_order(self):
        code = edits()[controls.MAP_CODE]
        self.assertEqual(code[:6], b"\xb8\x01\0\0\0\xe8")
        self.assertEqual(target(controls.MAP_CODE + 5, code[5:]), 0x418700)
        self.assertEqual(code[10], 0xE9)
        self.assertEqual(target(controls.MAP_CODE + 10, code[10:]), 0x406980)


@unittest.skipUnless(find_spec("unicorn"), "Unicorn required for adapter execution")
class AdapterTests(unittest.TestCase):
    def setUp(self):
        import unicorn
        from unicorn import x86_const
        self.x = x86_const
        self.cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        self.cpu.mem_map(0x400000, 0x250000)
        self.cpu.mem_map(0x2000000, 0x3000)
        self.data, self.stack, self.stop = 0x2000100, 0x2002F00, 0x2002000
        for address, code in edits().items():
            self.cpu.mem_write(address, code)

    def call(self, address, **regs):
        cpu, x = self.cpu, self.x
        cpu.mem_write(self.stack, struct.pack("<I", self.stop))
        for name, value in dict(regs, ESP=self.stack).items():
            cpu.reg_write(getattr(x, "UC_X86_REG_" + name), value & 0xFFFFFFFF)
        cpu.emu_start(address, self.stop, count=256)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), self.stop)
        self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), self.stack + 4)
        return cpu.reg_read(x.UC_X86_REG_EAX)

    def test_keyboard_failure_releases_only_the_256_keys(self):
        for hr in (0, 1, 0x7FFFFFFF, 0x80000000, 0x8007001E, 0x8007000C, 0x80070005):
            for direction in (0, 0x400):
                with self.subTest(status=hr, direction=direction):
                    cpu, x = self.cpu, self.x
                    payload = b"\x80" * 256
                    cpu.mem_write(self.data + 0x33, b"A" + payload + b"B")
                    result = self.call(controls.KEY_CODE, EAX=hr, EBX=self.data, EDI=123, ECX=456,
                                       EFLAGS=2 | direction)
                    self.assertEqual(result, hr)
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_EDI), 123)
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_ECX), 456)
                    flags = cpu.reg_read(x.UC_X86_REG_EFLAGS)
                    self.assertEqual(flags & 0x400, direction)
                    self.assertEqual(bool(flags & 0x80), hr >= 0x80000000)
                    self.assertEqual(cpu.mem_read(self.data + 0x33, 258),
                                     b"A" + (bytes(256) if hr >= 0x80000000 else payload) + b"B")

    def test_outside_building_mask_never_touches_pixels(self):
        for width, height in ((640, 480), (1, 1), (0, 20), (20, 0)):
            # An inaccessible data pointer catches even a discarded out-of-bounds read.
            self.cpu.mem_write(self.data, struct.pack("<HHI", width, height, 0x71000000))
            for col, row in ((-1, 1), (0, -1), (width, 0), (0, height), (-640, -300), (960, 500),
                             (2147483647, 0), (0, -2147483648)):
                with self.subTest(col=col, row=row, size=(width, height)):
                    self.assertEqual(self.call(0x403F50, EAX=self.data, EDX=col, EBX=row, ECX=999), 0)
                    self.assertEqual(self.cpu.reg_read(self.x.UC_X86_REG_ECX), 999)

    def test_interior_and_picture_stride(self):
        self.cpu.mem_write(self.data, struct.pack("<HHI", 17, 7, self.data + 8) + bytes(range(137, 256)))
        for row in range(7):
            for col in range(17):
                self.assertEqual(self.call(0x403F50, EAX=self.data, EDX=col, EBX=row, ECX=707),
                                 137 + row * 17 + col)
                self.assertEqual(self.cpu.reg_read(self.x.UC_X86_REG_ECX), 707)

    def test_map_calls_full_paint_then_continues_once(self):
        # Record EAX then increment one byte per operation.
        self.cpu.mem_write(controls.REPAINT, bytes.fromhex("8907 fe4704 c3"))
        self.cpu.mem_write(controls.CONTINUE, bytes.fromhex("fe4705 c3"))
        self.call(controls.MAP_CODE, EAX=0, EDI=self.data)
        self.assertEqual(self.cpu.mem_read(self.data, 6), bytes.fromhex("01000000 0101"))

    def test_speed_slider(self):
        # Intervening load only selects the pointer object.
        self.cpu.mem_write(0x44AA08, b"\x90" * 5)
        self.cpu.mem_write(0x44AA10, b"\xc3")
        for value in range(17):
            self.call(0x44AA01, EDX=value)
            self.assertEqual(self.cpu.reg_read(self.x.UC_X86_REG_EDX), (value * 8 + 20) * 3)


if __name__ == "__main__":
    unittest.main()
