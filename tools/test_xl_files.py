"""Execute the XL private file routines against modeled Windows handles.

Only authored instructions and synthetic byte streams are needed. This is
not an operating-system durability test. The same Win32 fixture is used
for the integrated save/load tests on a locally supplied parent.
"""
from __future__ import annotations

from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import unittest
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.world200 import xl_files as native
from tools.test_world200_native_start import RecordingPlan, word, STACK, STOP, LABEL, GAME

DELTAS = (0, 0x2000000)
IAT = {
    native.CLOSE_HANDLE: ("close", 1), native.CREATE_FILE: ("open", 7),
    native.DELETE_FILE: ("remove", 1), native.FLUSH_FILE: ("flush", 1),
    native.ATTRIBUTES: ("attributes", 1), native.LAST_ERROR: ("error", 0),
    native.MODULE_PATH: ("module", 3), native.MOVE_FILE: ("move", 2),
    native.READ_FILE: ("read", 5), native.SEEK: ("seek", 4), native.WRITE_FILE: ("write", 5),
}
ROOT = b"C:\\Some folder\\Session 47\\"
SLOTS = ROOT + b"slots\\"
INVALID = 0xFFFFFFFF
FAILED = 0xFFFFFFFE


class Cpu:
    """Bounded x86 fixture with stdcall clobbering and fallible file calls."""

    def __init__(self, plan, delta, image=None):
        import unicorn
        from unicorn import x86_const
        self.delta = delta
        self.sym = {k: v + delta for k, v in plan.symbols.items()}
        self.cpu = cpu = unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_32)
        self.ids = {r: getattr(x86_const, "UC_X86_REG_E" + r.upper())
                    for r in ("ax", "bx", "cx", "dx", "si", "di", "bp", "sp", "ip")}
        self.write = cpu.mem_write
        if image is None:
            cpu.mem_map(0x400000 + delta, 0x1100000)
            for address, (chunk, fields) in plan.chunks.items():
                data = bytearray(chunk)
                for pos in fields:
                    old, = struct.unpack_from("<I", data, pos)
                    struct.pack_into("<I", data, pos, old + delta)
                self.write(address + delta, bytes(data))
        else:
            from src.patcher.pe_extension import _old_relocations, inspect_pe
            from tools.world200_native_init_cpu import _load_image
            view = inspect_pe(image)
            base = view.image_base + delta
            mapped = _load_image(image, view, _old_relocations(image, view)[1], base)
            cpu.mem_map(base, view.image_size)
            self.write(base, bytes(mapped))
        cpu.mem_map(GAME, 0x550000)
        cpu.mem_map(STACK - 0x8000, 0x10000)
        self.write(0x5202E4 + delta, word(GAME))
        cpu.mem_map(0x30000000, 0x1000)
        for i, (iat, info) in enumerate(IAT.items()):
            target = 0x30000000 + i * 16
            self.write(iat + delta, word(target))
            self.write(target, b"\xc3")
            cpu.hook_add(unicorn.UC_HOOK_CODE, self._win32, info, begin=target, end=target)
        self.module = ROOT + b"clash95_hd_session.exe"
        self.attributes = 0x10
        self.handles, self.files = {}, {}
        self.events = []
        self.failure = None
        self.error = 0
        self.next_handle = 21

    def read(self, address, count):
        return bytes(self.cpu.mem_read(address, count))

    def string(self, address):
        return self.read(address, 260).split(b"\0", 1)[0]

    def dword(self, address):
        return struct.unpack("<I", self.read(address, 4))[0]

    def reg(self, register):
        return self.cpu.reg_read(self.ids[register])

    def set(self, register, value):
        self.cpu.reg_write(self.ids[register], value)

    def call(self, name, ax=0, dx=0, bx=0, cx=0, *, preserve=True):
        registers = dict(dx=dx, bx=bx, cx=cx, si=0x1234, di=0xABCDEF, bp=0x3210)
        for key, value in registers.items():
            self.set(key, value)
        self.set("ax", ax)
        self.set("sp", STACK)
        self.write(STACK, word(STOP))
        entry = self.sym["xl_" + name] if isinstance(name, str) else name + self.delta
        self.cpu.emu_start(entry, STOP, timeout=15_000_000)
        if self.reg("ip") != STOP or self.reg("sp") != STACK + 4:
            raise AssertionError((name, hex(self.reg("ip")), hex(self.reg("sp"))))
        if preserve:
            for reg, value in registers.items():
                if self.reg(reg) != value & 0xFFFFFFFF:
                    raise AssertionError((name, reg, self.reg(reg), value))
        return self.reg("ax")

    def fail(self, event, path):
        self.events.append((event, path))
        if callable(self.failure):
            return self.failure(event, path)
        return self.failure == (event, path)

    def returned(self, result, pop=0):
        sp = self.reg("sp")
        self.set("sp", sp + 4 + pop)
        self.set("ip", self.dword(sp))
        self.set("ax", result)

    def _win32(self, cpu, address, length, info):
        name, count = info
        args = struct.unpack("<" + "I" * count, self.read(self.reg("sp") + 4, 4 * count)) if count else ()
        result = self._api(name, args)
        self.set("cx", 0xCCCCCCCC)
        self.set("dx", 0xDDDDDDDD)
        self.returned(result, 4 * count)

    def _api(self, name, args):
        if name == "module":
            module, addr, size = args
            assert module == 0 and size == 260
            self.write(addr, (self.module + b"\0")[:size])
            return min(size, len(self.module))
        if name == "error":
            return self.error
        if name in ("attributes", "open", "remove", "move"):
            path = self.string(args[0])
            if name == "attributes":
                return self.attributes if path == self.module.rpartition(b"\\")[0] + b"\\slots" else INVALID
            assert path.startswith(SLOTS)
            self.error = 5
            if self.fail(name, path):
                return INVALID if name == "open" else 0
            if name == "move":
                other = self.string(args[1])
                assert path.endswith(b".tmp") and other == path[:-3] + b"ok"
                if path not in self.files or other in self.files:
                    return 0
                self.files[other] = self.files.pop(path)
                return 1
            if name == "remove":
                if path in self.files:
                    del self.files[path]
                    return 1
                self.error = 2
                return 0
            _, access, share, security, disposition, flags, template = args
            assert (flags, security, template) == (0x00200080, 0, 0)
            assert share == int(access == 0x80000000)
            if disposition == 1:
                assert access == 0x40000000
                if path in self.files:
                    return INVALID
                self.files[path] = b""
            else:
                assert disposition == 3 and access in (0x80000000, 0xC0000000)
                if path not in self.files:
                    self.error = 2
                    return INVALID
            self.next_handle += 1
            self.handles[self.next_handle] = path, access
            return self.next_handle
        handle = args[0]
        path, access = self.handles[handle]
        fail = self.fail(name, path)
        if name == "close":
            del self.handles[handle]
            return int(not fail)
        if name == "flush":
            assert access & 0x40000000
            return int(not fail)
        if name == "seek":
            _, offset, high, origin = args
            assert offset == 0 and origin in (0, 2)
            if high:
                self.write(high, word(int(self.fail("high", path))))
            return INVALID if fail else len(self.files[path]) if origin == 2 else 0
        _, data, size, transferred, pending = args
        assert pending == 0
        if self.fail("short", path):
            size -= 1
        if name == "write":
            assert access & 0x40000000
            self.files[path] = self.read(data, size)
        else:
            assert name == "read" and access & 0x80000000
            self.write(data, self.files[path][:size])
        self.write(transferred, word(size))
        return int(not fail)


class TestNames(unittest.TestCase):
    def test_fixed_table_has_all_slot_names_and_never_uses_slot_10(self):
        names = native._paths()
        self.assertEqual(len(names), 40 * 64)
        self.assertEqual(len(set(names[i:i+16] for i in range(0, len(names), 16))), 160)
        self.assertTrue(all(names[i + 15] == 0 for i in range(0, len(names), 16)))


@unittest.skipUnless(find_spec("unicorn"), "requires unicorn==2.1.4")
class TestFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = RecordingPlan(None)
        native.install(cls.plan)

    def test_all_paths_and_crc_at_both_image_bases(self):
        for delta in DELTAS:
            m = Cpu(self.plan, delta)
            for mode in (0, 1):
                for slot in range(10):
                    for bank in (0, 1):
                        self.assertEqual(m.call("paths", slot, mode, cx=bank), 1)
                        for key, ext in zip(native.PATHS, ("bin" if mode else "dat", "fac", "ok", "tmp")):
                            name = f"{'sx'[mode]}{slot}{bank}.{ext}".encode()
                            self.assertEqual(m.string(m.sym["xl_path_" + key]), SLOTS + name)
            for data in (b"", b"123456789", bytes(range(256)) * 4):
                m.write(LABEL, data)
                self.assertEqual(m.call("crc32", LABEL, cx=len(data)), zlib.crc32(data))

    def test_bad_arguments_missing_path_and_redirected_directory(self):
        m = Cpu(self.plan, 0)
        for row, mode, bank in ((10, 0, 1), (-1, 0, 0), (1, 2, 0), (3, 0, 2)):
            self.assertEqual(m.call("paths", row, mode, cx=bank), 0)
        for value in (0, 0x410, INVALID):
            m.attributes = value
            self.assertEqual(m.call("paths"), 0)
        m.attributes = 0x10
        for path in (b"", b"local.exe", b"C:\\" + b"a" * 238, b"C:\\" + b"b" * 266):
            m.module = path
            self.assertEqual(m.call("paths"), 0)
        m.module = b"C:\\" + b"z" * 235 + b"\\x"
        self.assertEqual(m.call("paths"), 1)
        self.assertEqual(m.string(m.sym["xl_path_binary"]), m.module[:-1] + b"slots\\s00.dat")

    def test_write_close_verify_and_hold_the_facts(self):
        for delta in DELTAS:
            m = Cpu(self.plan, delta)
            self.assertEqual(m.call("paths", 3, 1, cx=1), 1)
            path = m.sym["xl_path_facts"]
            stream = b"(initial-fact)\n"
            m.write(LABEL, stream)
            self.assertEqual(m.call("read", path, LABEL, 80), INVALID)
            self.assertEqual(m.call("write", path, LABEL, len(stream)), len(stream))
            self.assertEqual(m.call("write", path, LABEL, len(stream)), FAILED)
            self.assertEqual(m.call("read", path, LABEL, 2), FAILED)
            self.assertEqual(m.call("sync", path, LABEL, 80), len(stream))
            self.assertEqual(m.read(LABEL, len(stream)), stream)
            self.assertEqual(m.call("pin", path, LABEL, 80), len(stream))
            self.assertEqual(len(m.handles), 1)
            self.assertEqual(m.call("pin", path, LABEL, 80), FAILED)
            self.assertEqual(m.call("release"), 1)
            self.assertEqual(m.call("release"), 0)
            self.assertEqual(m.call("remove", path), 1)
            self.assertEqual(m.call("remove", path), 1)
            self.assertFalse(m.handles or m.files)

    def test_uncertain_transfers_and_closes_fail(self):
        m = Cpu(self.plan, 0)
        self.assertEqual(m.call("paths", 9, 0), 1)
        path = m.sym["xl_path_marker"]
        for op, failures in (("read", ("open", "seek", "high", "read", "short", "close")),
                             ("sync", ("flush", "close")), ("pin", ("read", "short")),
                             ("write", ("open", "write", "short", "flush", "close"))):
            for failure in failures:
                name = SLOTS + b"s90.ok"
                m.files = {} if op == "write" else {name: b"abcd"}
                m.failure = failure, name
                self.assertEqual(m.call(op, path, LABEL, 4), FAILED, (op, failure))
                self.assertFalse(m.handles)
        m.failure = "remove", name
        self.assertEqual(m.call("remove", path), 0)


if __name__ == "__main__":
    unittest.main()
