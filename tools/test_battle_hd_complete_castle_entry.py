"""Verify the tactical castle admission and inherited 1080p pixels and hit transform."""
import argparse
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from src.patcher import battle_hd_complete_castle_entry as entry
from src.patcher import framed_modal_canvas as canvas
from test_ordinary_castle_entry import Machine, put32

ORIGINAL = None
BUNDLE = None


class PublicTests(unittest.TestCase):
    def test_bad_original_and_other_resolutions_cannot_request_parent(self):
        with patch.object(entry.previous, "build_candidate") as build:
            with self.assertRaises(ValueError):
                entry.build_candidate(b"unknown", entry.RESOLUTION)
            with patch.object(entry.pe, "_identity"), self.assertRaises(ValueError):
                entry.build_candidate(b"", "1280x720")
            build.assert_not_called()

    def test_guard_does_not_overlap_list_adapters(self):
        self.assertGreater(entry.GATE, 0x643797)
        self.assertEqual(entry.GATE + entry.native.GATE_BYTES, 0x643800)


class OriginalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if ORIGINAL is None:
            raise unittest.SkipTest("--source-exe supplies the private retail input")
        original = Path(ORIGINAL).read_bytes()
        if BUNDLE is None:
            cls.parent, metadata, probe = entry.previous.build_candidate(original, entry.RESOLUTION)
        else:
            cls.parent = (BUNDLE / "candidate.exe").read_bytes()
            metadata = json.loads((BUNDLE / "candidate.json").read_bytes())
            probe = (BUNDLE / "probe.cdb").read_bytes().decode("ascii")
        cls.admission = entry._admission(original, cls.parent, metadata)
        cls.image, cls.meta, cls.probe = entry.issue(original, cls.parent, metadata, probe)

    def machine(self, image=None, **options):
        return Machine(self.image if image is None else image, admission=self.admission,
                       width=1920, height=1080, **options)

    def test_exact_issue_and_relocation_neutral_dispatch(self):
        self.assertEqual(entry.pe._sha(self.probe.encode("ascii")), entry.PROBE_SHA256)
        self.assertEqual(entry.pe._sha(self.image), entry.CANDIDATE_SHA256)
        self.assertEqual(self.meta["predecessor_candidate_sha256"], entry.previous.CANDIDATE_SHA256)
        self.assertEqual(entry.pe.inspect_pe(self.image), entry.pe.inspect_pe(self.parent))
        reconstructed = bytearray(self.image)
        for edit in self.meta["stage_edits"]:
            at, old, new = edit["offset"], bytes.fromhex(edit["old_hex"]), bytes.fromhex(edit["new_hex"])
            self.assertEqual(self.image[at:at+len(new)], new)
            reconstructed[at:at+len(new)] = old
        self.assertEqual(bytes(reconstructed), self.parent)

    def test_actual_native_caller_and_foreign_guards(self):
        self.assertEqual(self.machine(self.parent).run()["allocations"], [])
        for options in ({}, {"delta": 0x100000}, {"owner": 0x40AD40}):
            with self.subTest(options=options):
                result = self.machine(**options).run()
                self.assertEqual((result["result"], result["phase"], result["allocations"]),
                                 (1, 1, [188, 640*480]))
                self.assertTrue(result["preserved"])
        for options in ({"root_return": 0x41ED70}, {"saved_ebx": 1}, {"saved_esi": 1},
                        {"owner": 0x422180}, {"post": 1}, {"lower": 1}, {"depth": 16}):
            with self.subTest(options=options):
                result = self.machine(**options).run()
                self.assertEqual((result["result"], result["phase"], result["allocations"]), (0, 0, []))

    def test_building_getinto_performs_its_own_owner_swap_then_calls_castle(self):
        from unicorn import UC_HOOK_CODE
        for image, expected in ((self.parent, 0), (self.image, 1)):
            m = self.machine(image)
            put32(m.u, canvas.HOOK_OWNER, 0x40AD40)
            m.u.reg_write(m.r.UC_X86_REG_EBX, 0)
            m.u.reg_write(m.r.UC_X86_REG_ESI, 0)
            # The retail caller saves EDI/ESI, then CALL itself pushes the root return.
            m.u.reg_write(m.r.UC_X86_REG_ESP, m.ROOT_STACK + 12)
            put32(m.u, m.ROOT_STACK, 0)
            m.u.hook_add(UC_HOOK_CODE, lambda *args: m.ret(), begin=0x419120, end=0x419120)
            run = m.u.emu_start
            with patch.object(m.u, "emu_start", side_effect=lambda start, end, **kwargs:
                              run(0x41ED42, end, **kwargs)):
                result = m.run()
            self.assertEqual((result["owner"], result["phase"], result["result"]), (0x4617A0, expected, expected))
            self.assertEqual(m.word(m.ROOT_STACK), entry.native.NATIVE_RETURN)
            self.assertEqual(m.u.reg_read(m.r.UC_X86_REG_EBX), 0x40AD40)
            self.assertEqual(m.u.reg_read(m.r.UC_X86_REG_ESI), 0x4617A0)

    def test_actual_mirror_copies_all_native_rows_and_clears_outside(self):
        from unicorn import UC_HOOK_CODE
        m = self.machine()
        handles = []
        add_hook = m.u.hook_add

        def remember_hook(*args, **kwargs):
            handle = add_hook(*args, **kwargs)
            handles.append(handle)
            return handle

        with patch.object(m.u, "hook_add", side_effect=remember_hook):
            self.assertEqual(m.run()["phase"], 1)
        for handle in handles:
            m.u.hook_del(handle)
        texture = bytes((x + 3*y + y//13) % 251 + 1 for y in range(480) for x in range(640))
        m.u.mem_write(m.PIXELS, texture)
        m.u.mem_write(m.PHYSICAL_PIXELS, b"\xe7" * (1920*1080))
        m.u.hook_add(UC_HOOK_CODE, lambda *args: m.ret(123), begin=m.API, end=m.API)
        stop = m.API + 0x120
        put32(m.u, m.ROOT_STACK, stop)
        m.u.reg_write(m.r.UC_X86_REG_ESP, m.ROOT_STACK)
        m.u.emu_start(0x57623B, stop, count=2_000_000)
        self.assertEqual(m.u.reg_read(m.r.UC_X86_REG_EIP), stop)
        self.assertEqual((m.state("mirror_status"), m.state("fault"), m.state("mirrors")), (1, 0, 1))
        expected = bytearray(1920*1080)
        for y in range(480):
            at = (300+y)*1920 + 640
            expected[at:at+640] = texture[y*640:(y+1)*640]
        self.assertEqual(bytes(m.u.mem_read(m.PHYSICAL_PIXELS, len(expected))), bytes(expected))

    def test_actual_descriptor_coordinates_including_border_and_back(self):
        # Stop just before the original descriptor method receives X and Y.
        m = self.machine()
        for x, y, shift in ((640, 300, 0), (672, 736, 1), (1279, 779, 2), (639, 299, 0)):
            with self.subTest(x=x, y=y, shift=shift):
                put32(m.u, 0x544CFC, x << shift)
                put32(m.u, 0x544D00, y << shift)
                m.u.mem_write(0x54512C, bytes([shift]))
                m.u.reg_write(m.r.UC_X86_REG_EAX, m.NATIVE)
                m.u.emu_start(0x422520, 0x51B7CD, count=30)
                self.assertEqual(m.u.reg_read(m.r.UC_X86_REG_EIP), 0x51B7CD)
                self.assertEqual(m.u.reg_read(m.r.UC_X86_REG_EDX), (x-640) & 0xFFFFFFFF)
                self.assertEqual(m.u.reg_read(m.r.UC_X86_REG_EBX), (y-300) & 0xFFFFFFFF)
                self.assertEqual(m.word(canvas.RENDER), m.NATIVE)
                self.assertEqual(m.word(0x544CFC), x << shift)
                self.assertEqual(m.word(0x544D00), y << shift)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-exe", type=Path)
    parser.add_argument("--parent-bundle", type=Path)
    args, rest = parser.parse_known_args()
    ORIGINAL, BUNDLE = args.source_exe, args.parent_bundle
    unittest.main(argv=[sys.argv[0], *rest])
