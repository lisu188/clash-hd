"""Replay castle ambient and widget paths on the authenticated x86 image without a game process."""
import argparse
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
from src.patcher import battle_hd_complete_castle_overlays as overlays
from src.patcher import framed_modal_canvas as canvas
from test_ordinary_castle_entry import Machine, put32

ORIGINAL = BUNDLE = None


class PublicTests(unittest.TestCase):
    def test_padding_and_independent_entries(self):
        code, entries = overlays.emit()
        self.assertEqual(len(set(entries.values())), len(entries))
        self.assertLessEqual(overlays.CODE + len(code), overlays.RX_END)
        self.assertEqual(entries["sprite"], overlays.CODE)
        self.assertTrue(overlays.STAGE.endswith("-castleoverlays-validation"))

    def test_unrecognized_input_rejects_before_rebuild(self):
        with patch.object(overlays.previous, "build_candidate") as inherited:
            with self.assertRaises(ValueError):
                overlays.build_candidate(b"unknown", overlays.RESOLUTION)
            inherited.assert_not_called()


class ActualTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if ORIGINAL is None:
            raise unittest.SkipTest("--source-exe supplies the private retail input")
        original = ORIGINAL.read_bytes()
        if BUNDLE:
            cls.parent = (BUNDLE / "candidate.exe").read_bytes()
            meta = json.loads((BUNDLE / "candidate.json").read_bytes())
            text = (BUNDLE / "probe.cdb").read_bytes().decode("ascii")
        else:
            cls.parent, meta, text = overlays.previous.build_candidate(original, overlays.RESOLUTION)
        cls.admission = overlays.native.Admission(**meta["castle_entry"]["admission"])
        cls.image, cls.meta, cls.probe = overlays.issue(original, cls.parent, meta, text)

    def machine(self, parent=False, active=True, primary=True, delta=0, fault=0):
        m = Machine(self.parent if parent else self.image, admission=self.admission,
                    width=1920, height=1080, delta=delta)
        if active:
            handles = []
            add = m.u.hook_add

            def tracked(*args, **kwargs):
                handle = add(*args, **kwargs)
                handles.append(handle)
                return handle

            with patch.object(m.u, "hook_add", side_effect=tracked):
                self.assertEqual(m.run()["phase"], 1)
            for handle in handles:
                m.u.hook_del(handle)
        put32(m.u, m.address(canvas.RENDER), m.address(canvas.PRIMARY) if primary else m.NATIVE)
        put32(m.u, m.address(overlays.STATE + canvas.STATE["fault"]), fault)
        return m

    def test_source_bundle_and_only_declared_spans(self):
        self.assertEqual(overlays.pe._sha(self.probe.encode("ascii")), overlays.PROBE_SHA256)
        self.assertEqual(self.meta["candidate_sha256"], overlays.CANDIDATE_SHA256)
        old_image = bytearray(self.image)
        for edit in self.meta["stage_edits"]:
            at, old, new = edit["offset"], bytes.fromhex(edit["old_hex"]), bytes.fromhex(edit["new_hex"])
            self.assertEqual(old_image[at:at+len(new)], new)
            old_image[at:at+len(old)] = old
        self.assertEqual(bytes(old_image), self.parent)

    def dispatch(self, m, start, callbacks, *, args=()):
        from unicorn import UC_HOOK_CODE
        stop = m.API+0x100
        stack = m.ROOT_STACK-0x200
        put32(m.u, stack, stop)
        for i, value in enumerate(args, 1):
            put32(m.u, stack+4*i, value)
        m.u.reg_write(m.r.UC_X86_REG_ESP, stack)
        m.u.hook_add(UC_HOOK_CODE, lambda *args: m.ret(123), begin=m.API, end=m.API)
        for va, callback in callbacks.items():
            m.u.hook_add(UC_HOOK_CODE, lambda *args, callback=callback: callback(),
                         begin=m.address(va), end=m.address(va))
        m.u.emu_start(m.address(start), stop, count=12000)
        self.assertEqual(m.u.reg_read(m.r.UC_X86_REG_EIP), stop)
        self.assertEqual(m.u.reg_read(m.r.UC_X86_REG_ESP), stack+4+4*len(args))

    def test_native_sprite_and_cursor_intersection_share_physical_coordinates(self):
        for options, shift in (({}, True), ({"delta": 0x100000}, True), ({"parent": True}, False),
                               ({"active": False}, False), ({"primary": False}, False), ({"fault": 5}, False)):
            with self.subTest(options=options):
                m = self.machine(**options)
                put32(m.u, m.address(0x544D10), 1)
                reg = m.u.reg_read
                r = m.r
                # The rightmost animated tile starts past x=479. Swapping the
                # input axes would reject it as outside the native canvas.
                m.u.reg_write(r.UC_X86_REG_EAX, 535)
                m.u.reg_write(r.UC_X86_REG_EDX, 399)
                m.u.reg_write(r.UC_X86_REG_ECX, 9)
                m.u.reg_write(r.UC_X86_REG_EBX, m.NATIVE)
                observed = {}

                def rect():
                    sp = reg(r.UC_X86_REG_ESP)
                    observed["rect"] = (reg(r.UC_X86_REG_EDX), reg(r.UC_X86_REG_EBX),
                                        reg(r.UC_X86_REG_ECX), m.word(sp+4))
                    m.ret()
                    m.u.reg_write(r.UC_X86_REG_ESP, sp+8)

                def draw():
                    observed["draw"] = (reg(r.UC_X86_REG_EBX), reg(r.UC_X86_REG_ECX))
                    sp = reg(r.UC_X86_REG_ESP)
                    observed["flags"] = m.word(sp+16)
                    m.u.reg_write(r.UC_X86_REG_ESP, sp+28)
                    m.u.reg_write(r.UC_X86_REG_EIP, m.address(0x4217D9))

                self.dispatch(m, overlays.SPRITE, {0x405EE0: lambda: m.ret(34), 0x405EF0: lambda: m.ret(68),
                    0x460BB0: rect, 0x405EC0: lambda: m.ret(m.NATIVE), 0x4217D6: draw,
                    0x460EA0: lambda: m.ret(1)}, args=(1,))
                x, y = (1175, 699) if shift else (535, 399)
                self.assertEqual(observed, {"rect": (x, y, x+68, y+34), "draw": (x, y), "flags": 1})

    def test_actual_back_hit_callback_and_raw_mouse(self):
        for options, point, should_exit in (({}, (705,755), True), ({}, (65,455), False),
                        ({"parent": True}, (705,755), False), ({"parent": True}, (65,455), True),
                        ({"active": False}, (65,455), True), ({"delta": 0x100000}, (705,755), True)):
            with self.subTest(options=options, point=point):
                m = self.machine(**options)
                r = m.r
                x, y = point
                for va, value in ((0x544CFC,x*2), (0x544D00,y*2)):
                    put32(m.u, m.address(va), value)
                m.u.mem_write(m.address(0x54512C), bytes([1]))
                m.u.reg_write(r.UC_X86_REG_EAX, m.address(overlays.BACK))
                observed = []

                def transition():
                    widget = m.u.reg_read(r.UC_X86_REG_EAX)
                    observed.append((widget, m.word(widget), m.word(widget+4)))
                    m.ret(1)

                def stop_after_poll():
                    m.ret()

                self.dispatch(m, overlays.BACK_POLL, {0x42251B: stop_after_poll,
                    0x405EF0: lambda: m.ret(72), 0x405EE0: lambda: m.ret(38),
                    0x460900: lambda: m.ret(0), 0x4608F0: lambda: m.ret(1), 0x419E60: transition,
                    0x419770: lambda: m.ret(), 0x460D80: lambda: m.ret()})
                self.assertEqual(m.word(m.address(0x526E80)), int(should_exit))
                self.assertEqual(bool(observed), should_exit)
                if observed:
                    expected = (31,432) if options.get("parent") or options.get("active") is False else (671,732)
                    self.assertEqual(observed[0], (m.address(overlays.BACK), *expected))
                back = m.address(overlays.BACK)
                self.assertEqual((m.word(back),m.word(back+4)), (31,432))
                self.assertEqual((m.word(m.address(0x544CFC)),m.word(m.address(0x544D00))), (x*2,y*2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-exe", type=Path)
    parser.add_argument("--parent-bundle", type=Path)
    args, rest = parser.parse_known_args()
    ORIGINAL, BUNDLE = args.source_exe, args.parent_bundle
    unittest.main(argv=[sys.argv[0], *rest])
