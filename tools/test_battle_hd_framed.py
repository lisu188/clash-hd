"""Verify exact Framed map donor geometry and independent native battle bytes."""

from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.patcher import battle_hd_framed as recipe
from src.patcher import framed_viewport

SYNTHETIC = {
    name: 0x601000 + i * 0x100
    for i, name in enumerate(("composition_guard", "draw_frame", "compose_panel", "present_map_rect"))
}
RECTANGLES = [
    (0, 0, 1279, 15),
    (0, 704, 1279, 719),
    (0, 16, 31, 703),
    (1248, 16, 1279, 703),
    (1056, 640, 1247, 703),
]


class FramedBattle(unittest.TestCase):
    @unittest.skipUnless(Path("C:/Clash/clash95.exe").is_file(), "local supported game required")
    def test_map_payload_matches_frozen_framed_source_after_relocation(self):
        original = Path("C:/Clash/clash95.exe").read_bytes()
        donor = recipe.framed_recipe.canonical_candidate(original, 1280, 720)
        canonical, _, _ = recipe._map_code(original, donor, 0x562000)
        relocated, _, _ = recipe._map_code(original, donor, 0x583000)
        # Independent tools/build_framed_candidate.py construction with minimap enabled.
        self.assertEqual(
            recipe.pe._sha(canonical.code), "0e568eaf710aa52c434874e48dd2e3c9ed3a53db45b9a72ae9b623500398f603"
        )
        self.assertEqual((len(canonical.code), len(canonical.relocations)), (11535, 345))
        self.assertEqual(len(relocated.relocations), len(canonical.relocations))
        old, new = bytearray(canonical.code), bytearray(relocated.code)
        for before, after in zip(canonical.relocations, relocated.relocations):
            self.assertEqual(
                (before.offset, before.kind, before.purpose), (after.offset, after.kind, after.purpose)
            )
            internal = canonical.base_va <= before.target < canonical.base_va + len(canonical.code)
            self.assertEqual(
                after.target, before.target + (relocated.base_va - canonical.base_va if internal else 0)
            )
            for bundle, field in ((canonical, before), (relocated, after)):
                (encoded,) = struct.unpack_from("<I", bundle.code, field.offset)
                expected = (
                    field.target
                    if field.kind == "abs32"
                    else field.target - (bundle.base_va + field.offset + 4)
                )
                self.assertEqual(encoded, expected & 0xFFFFFFFF)
            old[before.offset : before.offset + 4] = new[after.offset : after.offset + 4] = bytes(4)
        self.assertEqual(old, new)

    def test_return_binding_without_game(self):
        helper = recipe.emit_return_bundle(0x700000, SYNTHETIC)
        self.assertEqual(
            recipe.pe._sha(helper.code), "9ede35d1b439c9d1f71b3ade9a9dcc4a72636ad2ffec0527077e9eca8c75d3cd"
        )
        for field in helper.relocations:
            (encoded,) = struct.unpack_from("<I", helper.code, field.offset)
            if field.kind == "rel32":
                self.assertEqual((encoded + helper.base_va + field.offset + 4) & 0xFFFFFFFF, field.target)
            else:
                self.assertEqual((field.kind, encoded), ("abs32", 0x532048))
        self.assertEqual(
            [r.target for r in helper.relocations if r.target in SYNTHETIC.values()],
            [SYNTHETIC["composition_guard"], SYNTHETIC["draw_frame"], SYNTHETIC["compose_panel"]]
            + [SYNTHETIC["present_map_rect"]] * 5,
        )

    def test_return_cpu_without_game(self):
        try:
            import unicorn as uc
            from unicorn import x86_const as x
        except ImportError:
            self.skipTest("optional Unicorn required for executable source-only fixture")
        regs = [
            x.UC_X86_REG_EAX,
            x.UC_X86_REG_EBX,
            x.UC_X86_REG_ECX,
            x.UC_X86_REG_EDX,
            x.UC_X86_REG_ESI,
            x.UC_X86_REG_EDI,
            x.UC_X86_REG_EBP,
        ]
        helper = recipe.emit_return_bundle(0x700000, SYNTHETIC)
        for scope, va, frame_size, shown_offset in recipe.RETURN_SITES:
            for shown, battle, blocked, expected_calls in (
                (0, 0, None, 0),
                (1, 1, None, 0),
                (1, 0, "composition_guard", 1),
                (1, 0, "draw_frame", 2),
                (1, 0, "compose_panel", 3),
                (1, 0, "present_map_rect", 4),
                (1, 0, None, 8),
            ):
                with self.subTest(scope=scope, shown=shown, battle=battle, blocked=blocked):
                    cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
                    for base, size in (
                        (0x410000, 0x10000),
                        (0x532000, 0x1000),
                        (0x601000, 0x1000),
                        (0x700000, 0x1000),
                        (0x800000, 0x2000),
                    ):
                        cpu.mem_map(base, size)
                    cpu.mem_write(helper.base_va, helper.code)
                    stack = 0x800800
                    cpu.mem_write(stack + shown_offset, struct.pack("<I", shown))
                    cpu.mem_write(0x532048, struct.pack("<I", battle))
                    initial = list(range(11, 11 + len(regs)))
                    for reg, value in zip(regs, initial):
                        cpu.reg_write(reg, value)
                    cpu.reg_write(x.UC_X86_REG_ESP, stack)
                    calls = []

                    def observe(machine, pc, size, user_data):
                        if pc in SYNTHETIC.values():
                            calls.append((pc, tuple(machine.reg_read(reg) for reg in regs[:4])))

                    for name, target in SYNTHETIC.items():
                        cpu.mem_write(target, b"\xb8" + struct.pack("<I", int(name != blocked)) + b"\xc3")
                    cpu.hook_add(uc.UC_HOOK_CODE, observe)
                    cpu.emu_start(helper.entries[scope], va + 6, count=256)
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_EIP), va + 6)
                    self.assertEqual(cpu.reg_read(x.UC_X86_REG_ESP), stack + frame_size)
                    self.assertEqual([cpu.reg_read(reg) for reg in regs], initial)
                    self.assertEqual(len(calls), expected_calls)
                    self.assertEqual(
                        [r for pc, r in calls if pc == SYNTHETIC["present_map_rect"]],
                        RECTANGLES[: max(0, expected_calls - 3)],
                    )

    def test_unknown_original_rejected(self):
        with self.assertRaises(ValueError):
            recipe.build_candidate(b"unknown", "1280x720")

    @unittest.skipUnless(Path("C:/Clash/clash95.exe").is_file(), "local supported game required")
    def test_generated_candidate(self):
        original = Path("C:/Clash/clash95.exe").read_bytes()
        with self.assertRaises(ValueError):
            recipe.build_candidate(original, "1920x1080")
        image, metadata, probe = recipe.build_candidate(original, "1280x720")
        self.assertEqual(recipe.pe._sha(image), recipe.CANDIDATE_SHA256)
        self.assertIn("stage=" + recipe.STAGE + " ", probe)
        self.assertEqual(len(metadata["framed_hooks"]), 13)
        self.assertGreater(metadata["authenticated_native_map_ranges"], 30)
        view = recipe.pe.inspect_pe(image)
        layout = framed_viewport.FramedViewport(1280, 720)
        command = recipe.clip.COMMAND_DESCRIPTORS
        for i in range(6):
            offset = view.file_offset(command + 53 * i - view.image_base, 8)
            self.assertEqual(
                struct.unpack_from("<ii", image, offset),
                (layout.action_bar.left + 64 * (i % 3), layout.action_bar.top + 32 * (i // 3)),
            )
        self.assertEqual(metadata["battle_capacity"], [17, 7])
        self.assertTrue(metadata["bounded_world"]["camera_clamp"])
        self.assertFalse(metadata["manual_input_proof"])
        self.assertFalse(metadata["promotion_ready"])


if __name__ == "__main__":
    unittest.main()
