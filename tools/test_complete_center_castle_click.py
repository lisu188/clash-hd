"""Open a castle the way the adventure map does and leave it again.

The call chain, the snapshot wrapper and the caller check are the emitted code.
The canvas allocation behind the check is a stub. All surfaces are synthetic.
"""

from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import test_complete_center_backdrop as fixtures
from src.patcher import battle_hd_complete_castle_click as recipe
from src.patcher import complete_center_castle_click as click
from src.patcher import complete_center_trim as trim
from src.patcher import ordinary_castle_entry_matrix as native

bg, controls, entry = click.bg, click.controls, click.entry
uc, x86, dword, branch = fixtures.uc, fixtures.x86, fixtures.dword, controls._branch

OVERVIEW, CONTINUATION = 0x422180, 0x422185
WINDOW_ROOT, COMPARE = 0x57679E, 0x57606B
ACCEPT, REJECT = 0x57607B, 0x576230
DEFAULT_RENDERER, CASTLE_RENDERER = 0x4617A0, 0x422020
ADMISSION = native.Admission(bg.ENTER_NATIVE, WINDOW_ROOT, WINDOW_ROOT + 11, COMPARE,
                             COMPARE + 10, ACCEPT, REJECT, bg.PHASE)
GENERAL = ("EAX", "EBX", "ECX", "EDX", "ESI", "EDI", "EBP")


def edits(name):
    return dict(click.click_edits())[name]


def caller_check():
    return native.emit_gate(entry.GATE, ADMISSION)[0]


class Layout(unittest.TestCase):
    def test_stage_and_edits(self):
        self.assertTrue(recipe.STAGE.endswith("-haze-trim-tap-validation"))
        self.assertLess(len(recipe.STAGE), 512)
        self.assertEqual(recipe.parent.STAGE, recipe.STAGE.replace("-tap-validation", "-validation"))
        self.assertNotEqual(recipe.parent.CANDIDATE_SHA256, recipe.CANDIDATE_SHA256)
        touched = set()
        for _, rows in click.click_edits():
            for va, old, new, purpose in rows:
                self.assertTrue(old and purpose)
                self.assertNotEqual(old, new)
                self.assertEqual(len(old), len(new))
                span = set(range(va, va + len(old)))
                self.assertFalse(touched & span)
                touched |= span
        self.assertGreaterEqual(click.CODE, trim.CODE + len(trim.emit()))
        self.assertLessEqual(click.CODE + len(click.map_return()), click.LIMIT)

    def test_only_the_two_stack_distances_of_the_check_move(self):
        before = caller_check()
        self.assertEqual(recipe.pe._sha(before), entry.GATE_SHA256)
        after = bytearray(before)
        for va, old, new, _ in edits("castle-click"):
            start = va - entry.GATE
            self.assertEqual(before[start:start + 4], old)
            after[start:start + 4] = new
        changed = [(before[i], after[i]) for i in range(len(before)) if before[i] != after[i]]
        self.assertEqual(changed, [(0x48, 0x4C), (0x70, 0x74)])

    def test_unrecognized_inputs_rejected(self):
        with self.assertRaises(ValueError):
            recipe._install(b"unknown")
        for resolution in ("1920x1080", "1280x720"):
            with self.assertRaises(ValueError):
                recipe.build_candidate(b"unknown", resolution)


@unittest.skipUnless(uc, "Unicorn is required for 32-bit instruction execution")
class CastleClick(unittest.TestCase):
    def make(self, delta, repaired=True):
        self.env = env = fixtures.Backdrop()
        env.initialize(delta)
        self.vm, self.delta = env.vm, delta
        head = b"\x9c\x60".ljust(COMPARE - bg.ENTER_NATIVE, b"\x90")
        head += b"\x81\x3d" + dword(bg.RENDERER + delta) + dword(bg.MAP_OWNER + delta)
        head += branch(COMPARE + 10, entry.GATE, 0xE9)
        self.put(bg.ENTER_NATIVE, head)
        for va, result in ((ACCEPT, 1), (REJECT, 0)):
            self.put(va, bytes.fromhex("c744241c") + dword(result) + bytes.fromhex("619dc3"))
        self.put(entry.GATE, caller_check())
        if repaired:
            for va, old, new, _ in edits("castle-click"):
                self.assertEqual(bytes(self.vm.mem_read(va + delta, len(old))), old)
                self.put(va, new)
        self.put(native.NATIVE_CALLER, branch(native.NATIVE_CALLER, OVERVIEW))
        self.put(OVERVIEW, branch(OVERVIEW, WINDOW_ROOT, 0xE9))
        self.root(WINDOW_ROOT)

    def put(self, va, data):
        self.vm.mem_write(va + self.delta, bytes(data))

    def root(self, va):
        code = bytes.fromhex("9c608d442424") + branch(va + 6, bg.CODE)
        code += bytes.fromhex("619d5351525657") + branch(va + 18, CONTINUATION, 0xE9)
        self.put(va, code)

    def open(self, *, renderer=DEFAULT_RENDERER, site=native.NATIVE_CALLER, root=WINDOW_ROOT,
             flags=0x202, **changes):
        """Return the canvas result. The caller's registers, flags and stack must survive."""
        vm, delta, answers = self.vm, self.delta, []
        self.assertEqual(vm.mem_read(bg.ACTIVE + delta, 4), dword(0))
        vm.mem_write(bg.RENDERER + delta, dword(renderer + delta))
        registers = dict(EAX=0x1234, EBX=bg.MAP_OWNER + delta, ECX=0x33, EDX=0x44,
                         ESI=DEFAULT_RENDERER + delta, EDI=0x66, EBP=0x77)
        registers.update(changes)
        for name, value in registers.items():
            vm.reg_write(getattr(x86, "UC_X86_REG_" + name), value)
        vm.reg_write(x86.UC_X86_REG_ESP, fixtures.Backdrop.SP)
        vm.reg_write(x86.UC_X86_REG_EFLAGS, flags)
        hook = vm.hook_add(uc.UC_HOOK_CODE, lambda vm, *_: answers.append(vm.reg_read(x86.UC_X86_REG_EAX)),
                           begin=root + 11 + delta, end=root + 11 + delta)
        vm.emu_start(site + delta, CONTINUATION + delta, timeout=10_000_000)
        vm.hook_del(hook)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), CONTINUATION + delta)
        self.assertEqual({name: vm.reg_read(getattr(x86, "UC_X86_REG_" + name)) for name in GENERAL}, registers)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EFLAGS) & 0xED5, flags & 0xED5)
        esp = vm.reg_read(x86.UC_X86_REG_ESP)
        self.assertEqual(esp, fixtures.Backdrop.SP - 24)
        saved = [registers[name] for name in ("EDI", "ESI", "EDX", "ECX", "EBX")]
        self.assertEqual(struct.unpack("<6I", vm.mem_read(esp, 24)), (*saved, site + 5 + delta))
        self.assertEqual(vm.mem_read(bg.RENDERER + delta, 4), dword(renderer + delta))
        result, = answers
        self.assertEqual(vm.mem_read(bg.ACTIVE + delta, 4), dword(result))
        if result:
            self.assertTrue(bytes(vm.mem_read(bg.SNAPSHOT + delta, bg.PIXELS)) == self.env.original)
            vm.mem_write(bg.ACTIVE + delta, dword(0))
        return result

    def test_the_former_check_refuses_every_click(self):
        for delta in (0, 0x600000):
            self.make(delta, repaired=False)
            self.assertEqual(self.open(), 0)
            # A forced overview under the map renderer hid that refusal.
            self.assertEqual(self.open(renderer=bg.MAP_OWNER), 1)

    def test_a_click_gets_the_canvas_and_a_snapshot(self):
        for delta in (0, 0x600000):
            self.make(delta)
            for flags in (0x202, 0xED7):
                with self.subTest(delta=hex(delta), flags=hex(flags)):
                    self.assertEqual(self.open(flags=flags), 1)

    def test_the_map_renderer_is_still_accepted_from_any_caller(self):
        self.make(0x600000)
        elsewhere = 0x41F000
        self.put(elsewhere, branch(elsewhere, OVERVIEW))
        self.assertEqual(self.open(renderer=bg.MAP_OWNER, site=elsewhere, EBX=1, ESI=2), 1)

    def test_every_other_caller_is_still_refused(self):
        self.make(0x600000)
        elsewhere, other_root = 0x41F000, 0x577000
        self.put(elsewhere, branch(elsewhere, OVERVIEW))
        self.root(other_root)
        for name, state in (("renderer", dict(renderer=CASTLE_RENDERER)), ("saved renderer", dict(EBX=1)),
                            ("saved register", dict(ESI=2)), ("castle caller", dict(site=elsewhere))):
            with self.subTest(name):
                self.assertEqual(self.open(**state), 0)
        self.put(OVERVIEW, branch(OVERVIEW, other_root, 0xE9))
        self.assertEqual(self.open(root=other_root), 0)


@unittest.skipUnless(uc, "Unicorn is required for 32-bit instruction execution")
class MapReturn(unittest.TestCase):
    STACK = 0x2000000

    def leave(self, delta, renderer):
        vm = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        vm.mem_map(bg.BASE + delta, 0x300000)
        vm.mem_map(self.STACK, 0x2000)
        vm.mem_write(controls.RESTORE + delta, branch(controls.RESTORE, controls.MAP_CODE))
        for va, old, new, _ in edits("map-return-row"):
            self.assertEqual(bytes(vm.mem_read(va + delta, len(old))), old)
            vm.mem_write(va + delta, new)
        # The painter may use every caller-saved register.
        vm.mem_write(controls.REPAINT + delta, b"\xb8" + dword(5) + b"\xb9" + dword(6) + b"\xba" + dword(7) + b"\xc3")
        vm.mem_write(controls.CONTINUE + delta, b"\xc3")
        vm.mem_write(bg.RENDERER + delta, dword(renderer + delta))
        kept = dict(EBX=1, ESI=2, EDI=3, EBP=4)
        for name, value in kept.items():
            vm.reg_write(getattr(x86, "UC_X86_REG_" + name), value)
        sp = self.STACK + 0x1000
        vm.reg_write(x86.UC_X86_REG_ESP, sp)
        seen = []

        def observe(vm, address, _size, _):
            active, = struct.unpack("<I", vm.mem_read(bg.RENDERER + delta, 4))
            seen.append((address - delta, active - delta, vm.reg_read(x86.UC_X86_REG_EAX)))

        for va in (controls.REPAINT, controls.CONTINUE):
            vm.hook_add(uc.UC_HOOK_CODE, observe, begin=va + delta, end=va + delta)
        stop = controls.RESTORE + 5 + delta
        vm.emu_start(controls.RESTORE + delta, stop, timeout=5_000_000)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_EIP), stop)
        self.assertEqual(vm.reg_read(x86.UC_X86_REG_ESP), sp)
        self.assertEqual({name: vm.reg_read(getattr(x86, "UC_X86_REG_" + name)) for name in kept}, kept)
        self.assertEqual(vm.mem_read(bg.RENDERER + delta, 4), dword(renderer + delta))
        self.assertEqual([row[:2] for row in seen],
                         [(controls.REPAINT, bg.MAP_OWNER), (controls.CONTINUE, renderer)])
        self.assertEqual(seen[0][2], 1)

    def test_the_repaint_runs_as_the_map_and_the_renderer_returns(self):
        for delta in (0, 0x600000):
            for renderer in (DEFAULT_RENDERER, bg.MAP_OWNER):
                with self.subTest(delta=hex(delta), renderer=hex(renderer)):
                    self.leave(delta, renderer)


if __name__ == "__main__":
    unittest.main()
