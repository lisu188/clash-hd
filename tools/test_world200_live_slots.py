"""Synthetic tests for the World200 launcher and native slot contract."""

from __future__ import annotations

from dataclasses import replace
from importlib.util import find_spec
import os
from pathlib import Path
import stat
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.world200 import landscape, landscape_v4, live_slots as slots
from src.world200 import persistence as saves
from src.world200.native_routes import LEGACY_QUEUE, ROUTE_BYTES
from src.world200.native_start import SLOT_BYTES
from tools.test_world200_persistence import synthetic_snapshot
from tools.test_world200_xl_roster import XL_MASK, eliminate, xl_snapshot


class LiveSlotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.legacy = synthetic_snapshot()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "session" / "world200"
        self.saves = Path(temporary.name) / "saves"

    def stage(self, snapshot=None, slot=3):
        slots.stage_slot(self.directory, slot, snapshot or self.legacy)
        return tuple(self.directory / f"{slot}.{ext}" for ext in ("bin", "fac", "ok"))

    def test_revision_transport_uses_private_padding_only(self):
        former = replace(self.legacy, generator_revision=landscape.REVISION)
        current = replace(self.legacy, generator_revision=landscape_v4.REVISION)
        before = slots._pack(self.legacy)
        after = slots._pack(current)
        self.assertEqual(slots._pack(former), before[:-4] + b"W2G3")
        self.assertEqual(after, before[:-4] + b"W2G4")
        for data, item in ((after, current), (slots._pack(former), former), (before, self.legacy)):
            restored = slots._unpack(data, item.fac)
            self.assertEqual(restored, slots._for_game(item))
            self.assertEqual(restored.native_routes[-4:], bytes(4))
            self.assertEqual(saves.decode_save(saves.encode_save(restored)), restored)
        with self.assertRaisesRegex(ValueError, "padding"):
            slots._unpack(after[:-4] + b"W2G5", current.fac)
        with self.assertRaisesRegex(ValueError, "padding"):
            saves.encode_save(replace(restored, native_routes=after[-ROUTE_BYTES:]))

    def test_xl_transport_preserves_eliminated_seats_and_seat_five_routes(self):
        first = xl_snapshot()
        for item in (first, eliminate(first, 0), eliminate(first, 4)):
            data = slots._pack(item)
            self.assertEqual(len(data), 1299610)
            self.assertEqual(struct.unpack_from("<I4s", data, 1299602), (XL_MASK, b"W2X1"))
            self.assertEqual(data[-8192:-8], item.native_routes[:-8])
            restored = slots._unpack(data, item.fac)
            self.assertEqual(restored, item)
            self.assertEqual(restored.native_routes[-8:], bytes(8))
            self.assertEqual(saves.decode_save(saves.encode_save(restored)), item)

    def test_xl_transport_rejects_bad_membership_or_disguised_layout(self):
        item = xl_snapshot()
        data = slots._pack(item)
        for mask, tag in ((0, b"W2X1"), (1, b"W2X1"), (33, b"W2X1"), (9, b"W2X1"),
                          (XL_MASK, b"W2X2"), (XL_MASK, b"W2G4"), (XL_MASK, bytes(4))):
            with self.subTest(mask=mask, tag=tag), self.assertRaises(ValueError):
                slots._unpack(data[:-8] + struct.pack("<I4s", mask, tag), item.fac)

    def test_legacy_skirmish_cannot_stage_a_five_seat_save(self):
        self.saves.mkdir()
        target = self.saves / "3.chdsav"
        item = xl_snapshot()
        saves.save_atomic(target, item)
        saves.save_atomic(self.saves / "2.chdsav", self.legacy)
        skipped = []
        self.assertEqual(slots.prepare_slots(self.directory, self.saves, skipped=skipped), (2,))
        self.assertEqual(skipped[0][0], target)
        self.assertIn("XL", skipped[0][1])
        self.game_save(self.legacy, 3)
        result = slots.collect(self.directory, self.saves, require_baseline=True)
        self.assertEqual(len(result.recovered), 1)
        self.assertEqual(saves.load_save(target), item)
        with self.assertRaisesRegex(ValueError, "XL"):
            slots.prepare_slots(self.directory.with_name("another"), self.saves, external=item)

    def test_sparse_garrison_preserves_slots_and_validates_every_survivor(self):
        state = bytearray(self.legacy.native_state)
        at = saves.BUILDING_BASE
        struct.pack_into("<BBBBB", state, at, 156, 162, 1, 0, 2)
        struct.pack_into("<h", state, at + 16, 0)
        for n in range(12):
            struct.pack_into("<h", state, at + 18 + n * 31, -1)
        for n in (0, 7, 11):
            struct.pack_into("<hB", state, at + 18 + n * 31, 16, 1)
        cells = bytearray(self.legacy.world.occupancy)
        for row in (162, 163):
            struct.pack_into("<HH", cells, 2 * (row * 200 + 156), 0x8000, 0x8000)
        item = replace(self.legacy, native_state=bytes(state),
                       world=replace(self.legacy.world, occupancy=bytes(cells)))
        self.stage(item)
        native = slots.read_slot(self.directory, 3)
        reopened = saves.decode_save(saves.encode_save(native))
        self.assertEqual(reopened.native_state[at:at+467], state[at:at+467])
        for kind, owner in ((41, 1), (-2, 1), (16, 0)):
            struct.pack_into("<hB", state, at + 18 + 11 * 31, kind, owner)
            with self.assertRaises(ValueError):
                saves.validate_snapshot(replace(item, native_state=bytes(state)))
        state = bytearray(item.native_state)
        struct.pack_into("<hB", state, saves.ARMY_BASE + 6 + 2 * 31, 16, 0)
        with self.assertRaisesRegex(ValueError, "unpacked army"):
            saves.validate_snapshot(replace(item, native_state=bytes(state)))

    def game_save(self, item, slot):
        # Model a completed native write, including the final commit marker.
        (self.directory / f"{slot}.bin").write_bytes(slots._pack(item))
        (self.directory / f"{slot}.fac").write_bytes(item.fac)
        (self.directory / f"{slot}.ok").write_bytes(item.label + b"W2OK")

    def collect(self):
        return slots.collect_slots(self.directory, self.saves, require_baseline=True)

    def test_import_never_replaces_slot_ten_and_saves_to_a_chosen_row(self):
        self.saves.mkdir()
        original = self.saves / "10.chdsav"
        other = self.saves / "0.chdsav"
        saves.save_atomic(original, self.legacy)
        saves.save_atomic(other, replace(self.legacy, seed=2))
        external = replace(self.legacy, seed=3)
        self.assertEqual(slots.prepare_slots(self.directory, self.saves, external=external), (0, 10))
        self.assertEqual(slots.read_slot(self.directory, 10).seed, 3)
        self.assertEqual(slots.read_slot(self.directory, 0).seed, 2)
        self.assertEqual(self.collect(), ())
        self.assertEqual(saves.load_save(original), self.legacy)
        self.game_save(replace(self.legacy, seed=4), 10)
        self.game_save(replace(self.legacy, seed=5), 2)
        result = slots.collect(self.directory, self.saves, require_baseline=True)
        self.assertEqual(result.written, (self.saves / "2.chdsav",))
        self.assertEqual(saves.load_save(result.written[0]).seed, 5)
        self.assertEqual(saves.load_save(original), self.legacy)
        (number, copy), = result.recovered
        self.assertEqual(number, original)
        self.assertEqual(saves.load_save(copy).seed, 4)
        self.assertEqual(self.collect(), ())
        with self.assertRaisesRegex(ValueError, "fresh private"):
            slots.prepare_slots(self.directory, self.saves)

    def test_empty_managed_slot_stays_empty_when_external_resume_is_unchanged(self):
        self.assertEqual(slots.prepare_slots(self.directory, self.saves, external=self.legacy), (10,))
        self.assertEqual(self.collect(), ())
        self.assertEqual(list(self.saves.iterdir()), [])
        self.game_save(replace(self.legacy, seed=5), 1)
        self.assertEqual(self.collect(), (self.saves / "1.chdsav",))
        self.assertEqual(saves.load_save(self.saves / "1.chdsav").seed, 5)

    def test_an_unreadable_save_is_left_out_and_never_overwritten(self):
        self.saves.mkdir()
        saves.save_atomic(self.saves / "1.chdsav", self.legacy)
        broken = self.saves / "3.chdsav"
        broken.write_bytes(b"not an HD save")
        with self.assertRaisesRegex(ValueError, r"3\.chdsav cannot be read"):
            slots.prepare_slots(self.directory.with_name("strict"), self.saves)
        skipped = []
        self.assertEqual(slots.prepare_slots(self.directory, self.saves, skipped=skipped), (1,))
        self.assertEqual([path for path, _ in skipped], [broken])
        self.assertEqual(self.collect(), ())
        self.game_save(replace(self.legacy, seed=8), 3)
        with self.assertRaisesRegex(ValueError, "saved separately"):
            self.collect()
        self.assertEqual(broken.read_bytes(), b"not an HD save")
        recovery, = self.saves.glob("recovered-slot-3-*.chdsav")
        self.assertEqual(saves.load_save(recovery).seed, 8)
        self.assertTrue(slots.settled(self.directory, self.saves))

    def test_conflicts_keep_existing_new_and_deleted_destinations_and_recover_all_turns(self):
        self.saves.mkdir()
        for n in (1, 2, 4):
            saves.save_atomic(self.saves / f"{n}.chdsav", self.legacy)
        self.assertEqual(slots.prepare_slots(self.directory, self.saves), (1, 2, 4))
        # Slot 1 was modified, 2 deleted, and 3 created outside this session.
        # Slot 4 changed outside but the game never wrote to it.
        (self.saves / "2.chdsav").unlink()
        for n in (1, 3, 4):
            saves.save_atomic(self.saves / f"{n}.chdsav", replace(self.legacy, seed=n + 100))
        for n in (1, 2, 3, 5):
            self.game_save(replace(self.legacy, seed=n), n)
        with self.assertRaisesRegex(ValueError, "changed outside the game") as error:
            self.collect()
        for n in (1, 3, 4):
            self.assertEqual(saves.load_save(self.saves / f"{n}.chdsav").seed, n + 100)
        self.assertFalse((self.saves / "2.chdsav").exists())
        self.assertEqual(saves.load_save(self.saves / "5.chdsav").seed, 5)
        for n in (1, 2, 3):
            recovery, = self.saves.glob(f"recovered-slot-{n}-*.chdsav")
            self.assertIn(str(recovery), str(error.exception))
            self.assertEqual(saves.load_save(recovery), slots.read_slot(self.directory, n))

    def test_destination_created_after_comparison_is_preserved(self):
        slots.prepare_slots(self.directory, self.saves)
        self.game_save(self.legacy, 3)
        previous = replace(self.legacy, seed=1)

        def intervene(path, snapshot, **kwargs):
            if path.name == "3.chdsav":
                saves.save_atomic(path, previous)
            saves.save_atomic(path, snapshot, **kwargs)

        with patch.object(slots, "save_atomic", side_effect=intervene):
            with self.assertRaisesRegex(ValueError, "recovered-slot-3-"):
                self.collect()
        self.assertEqual(saves.load_save(self.saves / "3.chdsav"), previous)
        recovery, = self.saves.glob("recovered-slot-3-*.chdsav")
        self.assertEqual(saves.load_save(recovery), slots.read_slot(self.directory, 3))

    def test_competing_process_cannot_pass_final_compare_and_replace(self):
        other = self.directory.with_name("other")
        for root, seed in ((self.directory, 13), (other, 42)):
            slots.prepare_slots(root, self.saves)
            slots.stage_slot(root, 3, replace(self.legacy, seed=seed))
        numbered = self.saves / "3.chdsav"
        script = """
import sys
from pathlib import Path
from src.world200 import live_slots
live_slots._LOCK_TIMEOUT = 0
try:
    result = live_slots.collect(Path(sys.argv[1]), Path(sys.argv[2]), require_baseline=True)
except TimeoutError:
    print("busy")
else:
    print(result)
"""
        replace_file = os.replace
        competing = []

        def intervene(source, destination):
            if Path(destination) == numbered and not competing:
                child = subprocess.run([sys.executable, "-B", "-c", script, str(other), str(self.saves)],
                                       cwd=ROOT, capture_output=True, text=True, timeout=30, check=True,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                competing.append(child.stdout.strip())
            replace_file(source, destination)

        with patch.object(slots.os, "replace", side_effect=intervene):
            self.assertEqual(self.collect(), (numbered,))
        self.assertEqual(competing, ["busy"])
        self.assertFalse(slots.settled(other, self.saves))
        retry = slots.collect(other, self.saves, require_baseline=True)
        self.assertEqual((retry.problems, len(retry.recovered)), ((), 1))
        self.assertEqual(saves.load_save(numbered).seed, 13)
        self.assertEqual(saves.load_save(retry.recovered[0][1]).seed, 42)
        self.assertTrue(all(slots.settled(root, self.saves) for root in (self.directory, other)))

    def test_recovery_is_atomic_and_retries_reuse_the_verified_copy(self):
        slots.prepare_slots(self.directory, self.saves)
        self.game_save(self.legacy, 3)
        number = self.saves / "3.chdsav"
        number.write_bytes(b"keep")
        replace_file = os.replace
        visible = []

        def interrupt(source, destination):
            if Path(destination).name == slots._BASELINE:
                raise OSError("interrupted receipt")
            replace_file(source, destination)

        def during_fsync(fd):
            visible.append([p.name for p in self.saves.glob("recovered-*.chdsav")])

        with patch.object(slots.os, "replace", side_effect=interrupt), \
                patch.object(slots.os, "fsync", side_effect=during_fsync):
            result = slots.collect(self.directory, self.saves, require_baseline=True)
        self.assertEqual(visible[0], [])
        self.assertIn("interrupted receipt", result.problems[0])
        self.assertFalse(slots.settled(self.directory, self.saves))
        (_, copy), = result.recovered
        self.assertEqual(saves.load_save(copy), slots.read_slot(self.directory, 3))
        retry = slots.collect(self.directory, self.saves, require_baseline=True)
        self.assertEqual(retry.recovered, result.recovered)
        self.assertEqual(list(self.saves.glob("recovered-*.chdsav")), [copy])
        self.assertEqual(number.read_bytes(), b"keep")
        self.assertTrue(slots.settled(self.directory, self.saves))
        copy.write_bytes(b"someone else's file")
        self.assertFalse(slots.settled(self.directory, self.saves))
        self.assertTrue(slots.collect(self.directory, self.saves, require_baseline=True).problems)
        self.assertEqual(copy.read_bytes(), b"someone else's file")
        self.assertFalse(slots.settled(self.directory, self.saves))

    def test_receipt_pins_verified_data_if_number_changes_before_cleanup(self):
        slots.prepare_slots(self.directory, self.saves)
        self.game_save(replace(self.legacy, seed=13), 1)
        number = self.saves / "1.chdsav"
        with patch.object(slots, "_date", side_effect=lambda path, when: path.write_bytes(b"changed")):
            self.assertEqual(self.collect(), (number,))
        self.assertFalse(slots.settled(self.directory, self.saves))
        recovered = slots.collect(self.directory, self.saves, require_baseline=True)
        self.assertEqual(saves.load_save(recovered.recovered[0][1]).seed, 13)
        self.assertEqual(number.read_bytes(), b"changed")
        self.assertTrue(slots.settled(self.directory, self.saves))

    def test_abrupt_exit_releases_the_collection_lock(self):
        self.saves.mkdir()
        script = """
import os, sys
from pathlib import Path
from src.world200 import live_slots
with live_slots.collection_lock(Path(sys.argv[1])):
    os._exit(17)
"""
        child = subprocess.run([sys.executable, "-B", "-c", script, str(self.saves)], cwd=ROOT, timeout=30,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertEqual(child.returncode, 17)
        with patch.object(slots, "_LOCK_TIMEOUT", 0):
            self.assertEqual(slots.prepare_slots(self.directory, self.saves), ())

    def test_interrupted_recovery_preserves_conflict_and_private_slot_for_retry(self):
        slots.prepare_slots(self.directory, self.saves)
        self.game_save(self.legacy, 3)
        # A concurrent writer has created the name but has not written yet.
        conflict = self.saves / "3.chdsav"
        conflict.touch()
        with patch.object(slots.os, "fsync", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(ValueError, "interrupted"):
                self.collect()
        self.assertEqual(list(self.saves.iterdir()), [conflict])
        self.assertEqual(conflict.read_bytes(), b"")
        with self.assertRaisesRegex(ValueError, "recovered-slot-3-"):
            self.collect()
        recovered, = self.saves.glob("recovered-slot-3-*.chdsav")
        self.assertEqual(saves.load_save(recovered), slots.read_slot(self.directory, 3))
        self.assertEqual(conflict.read_bytes(), b"")

    def test_missing_corrupt_or_misaddressed_session_fingerprints_stop_publication(self):
        slots.prepare_slots(self.directory, self.saves)
        self.game_save(self.legacy, 3)
        wrong = self.saves.parent / "other"
        with self.assertRaisesRegex(ValueError, "different save directory"):
            slots.collect_slots(self.directory, wrong, require_baseline=True)
        self.assertFalse(wrong.exists())
        session = self.directory / ".world200.session"
        data = bytearray(session.read_bytes())
        data[77] ^= 1
        session.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "invalid World200 session"):
            self.collect()
        session.unlink()
        with self.assertRaisesRegex(ValueError, "missing World200 session"):
            self.collect()
        self.assertEqual(list(self.saves.iterdir()), [])

    def test_marker_raw_offsets_and_all_five_x_major_visibility_planes(self):
        item = self.legacy
        terrain = bytearray(item.world.terrain)
        traps = bytearray(item.world.traps)
        visibility = bytearray(item.world.visibility)
        record = struct.pack("<HHHII", 711, 0xffff, 0xffff, 0x12345678, 0x89abcdef)
        index = 128 * 200 + 199
        terrain[14 * index:14 * (index + 1)] = record
        traps[index] = 3
        expected = bytearray(25000)
        for player in range(5):
            for x in (0, 7, 8, 99, 100, 127, 128, 199):
                y = (2 * x + 7 * player) % 200
                visibility[player * 5000 + 25 * y + x // 8] |= 1 << (x % 8)
                expected[player * 5000 + 25 * x + y // 8] |= 1 << (y % 8)
        world = replace(item.world, terrain=bytes(terrain), traps=bytes(traps),
                        visibility=bytes(visibility))
        binary, fac, marker = self.stage(replace(item, world=world, routes=()), 10)
        data = binary.read_bytes()
        self.assertEqual(len(data), 1299610)
        self.assertEqual(SLOT_BYTES, len(data))
        self.assertEqual(data[:16], item.label)
        self.assertEqual(data[16:16 + 586398], item.native_state)
        self.assertEqual(fac.read_bytes(), item.fac)
        self.assertEqual(marker.read_bytes(), item.label + b"W2OK")
        terrain_base = 16 + 586398
        occupancy_base = terrain_base + 560000
        trap_base = occupancy_base + 80000
        fog_base = trap_base + 40000
        n = 199 * 200 + 128
        self.assertEqual(data[terrain_base + 14 * n:terrain_base + 14 * (n + 1)], record)
        self.assertEqual(struct.unpack_from("<H", data, occupancy_base + 2 * (128 * 200 + 127)), (1,))
        self.assertEqual(data[trap_base + n], 3)
        self.assertEqual(data[fog_base:fog_base + 25000], bytes(expected))
        self.assertEqual(data[-8196:], b"\xff" * 4 + bytes(8192))
        restored = slots.read_slot(self.directory, 10)
        self.assertEqual(restored, replace(item, world=world, routes=(), native_routes=bytes(8192)))

    def test_v2_empty_and_nonempty_orders_migrate_and_preserve_the_native_handoff(self):
        item = self.legacy
        native = bytearray(item.native_state)
        other = saves.ARMY_BASE + saves.ARMY_STRIDE
        struct.pack_into("<iBBHBBH", native, other + 316, 2, 130, 129, 10, 129, 128, 5)
        route = dict(item.routes[0], army_id=1, owner=1, x=194, y=195)
        legacy = replace(item, native_state=bytes(native), routes=(route, item.routes[0]))
        self.stage(legacy)
        restored = slots.read_slot(self.directory, 3)
        self.assertEqual(restored.native_state[other:], legacy.native_state[other:])
        self.assertEqual(restored.native_state[saves.ARMY_BASE + 320:saves.ARMY_BASE + 322], b"\xc7\xc7")
        self.assertEqual(struct.unpack_from("<I", restored.native_state, saves.ARMY_BASE + 716),
                         (LEGACY_QUEUE,))
        book = restored.native_routes
        self.assertEqual(len(book), ROUTE_BYTES)
        self.assertEqual(saves.ROUTE_ENTRY.unpack_from(book), (1, 0, 127, 128, 199, 199, 0, 0, 7, 0))
        self.assertEqual(saves.ROUTE_ENTRY.unpack_from(book, 16), (1, 1, 194, 195, 130, 129, 0, 0, 1, 0))
        self.assertEqual(struct.unpack_from("<I", book, 8000), (7,))
        self.assertEqual(saves.PREFIX.unpack_from(saves.encode_save(legacy))[1], 2)
        encoded = saves.encode_save(restored)
        self.assertEqual(saves.PREFIX.unpack_from(encoded)[1], 3)
        self.assertEqual(saves.decode_save(encoded), restored)
        self.assertEqual(slots._for_game(restored), restored)
        duplicate = bytearray(book)
        struct.pack_into("<I", duplicate, 16 + 8, 7)
        with self.assertRaisesRegex(ValueError, "generation"):
            saves.native_route_summary(bytes(duplicate), restored.native_state)

    def test_legacy_generation_endpoints_get_fresh_global_ids(self):
        routes = (dict(self.legacy.routes[0], army_generation=0),
                  dict(self.legacy.routes[0], army_id=1, owner=1, army_generation=0xffffffff))
        item = slots._for_game(replace(self.legacy, routes=routes))
        self.assertEqual([r["army_generation"] for r in item.routes], [1, 2])
        self.assertEqual(struct.unpack_from("<I", item.native_routes, 8000), (2,))

    @unittest.skipUnless(find_spec("unicorn"), "requires unicorn==2.1.4")
    def test_host_files_cross_the_emitted_load_and_save_hooks(self):
        from src.world200 import native_start as start
        from src.world200.generator import generate_world
        from tools import test_world200_native_start as fixture

        fog = bytearray(self.legacy.world.visibility)
        fog[127 * 25 + 16] = 1  # (128, 127) in the row-major source
        traps = bytearray(self.legacy.world.traps)
        traps[199 * 200 + 2] = 3
        world = replace(self.legacy.world, visibility=bytes(fog), traps=bytes(traps))
        paths = self.stage(replace(self.legacy, world=world), 10)
        files = {"world200\\" + path.name: path.read_bytes() for path in paths}
        expected = slots.read_slot(self.directory, 10)
        plan = fixture.RecordingPlan(generate_world(13), slot=10)
        start.install(plan)
        cpu = fixture.StartCpuTests()
        for delta in (0, 0x500000):
            with self.subTest(delta=delta):
                cpu.prepare(delta, plan)
                cpu.files = dict(files)
                cpu.execute(0x44449A, ax=10, di=10)
                self.assertEqual(cpu.reg("ip"), 0x4444E9 + delta)
                self.assertEqual(cpu.read(fixture.GAME + start.FOG + 128 * 25 + 15, 1), b"\x80")
                self.assertEqual(cpu.read(fixture.GAME + start.TRAPS + 2 * 200 + 199, 1), b"\x03")
                self.assertEqual(cpu.read(fixture.GAME + start.ROUTES, ROUTE_BYTES), expected.native_routes)
                cpu.cpu.mem_write(fixture.STACK, b"world200\\10.bin\0")
                self.assertEqual(cpu.execute(0x44442F, di=10, bp=fixture.LABEL), 1)
                self.assertEqual(cpu.reg("ip"), 0x444484 + delta)
                self.assertEqual(cpu.files["world200\\10.ok"], fixture.TEST_LABEL + start.MARKER)
                # The CPU fixture models file calls, leaving rule generation
                # external. Supply the known matching synthetic rule facts.
                restored = slots._unpack(cpu.files["world200\\10.bin"], expected.fac)
                self.assertEqual(restored, replace(expected, label=fixture.TEST_LABEL))

    def test_all_live_order_modes_and_generation_counter_are_lossless(self):
        native = bytearray(self.legacy.native_state)
        struct.pack_into("<iBBH", native, saves.ARMY_BASE + 316, 1, 198, 197, 15)
        native = bytes(native)
        for mode in range(1, 7):
            with self.subTest(mode=mode):
                # A building may have disappeared while its attack was pending.
                target = 99 if mode in (3, 4) else 0
                book = bytearray(8192)
                saves.ROUTE_ENTRY.pack_into(book, 0, mode, 0, 127, 128, 198, 197, 1, 0, 7, target)
                struct.pack_into("<I", book, 8000, 0xffffffff)
                item = replace(self.legacy, native_state=native, native_routes=bytes(book))
                self.stage(item, mode)
                self.assertEqual(slots.read_slot(self.directory, mode), item)
                self.assertEqual(saves.decode_save(saves.encode_save(item)), item)

    def test_capacity_includes_last_army_building_and_generation(self):
        native = bytearray(self.legacy.native_state)
        occupied = bytearray(b"\xff\xff" * 40000)
        book = bytearray(8192)
        for slot in range(500):
            x, y = slot % 200, 199 - slot // 200
            owner, mode = slot % 2, 1 + slot % 6
            army = saves.ARMY_BASE + saves.ARMY_STRIDE * slot
            struct.pack_into("<hhB", native, army, x, y, owner)
            struct.pack_into("<hB", native, army + 6, 0, owner)
            struct.pack_into("<iBBH", native, army + 316, 1, x, y - 1, 8)
            struct.pack_into("<H", occupied, 2 * (y * 200 + x), slot)
            target = 99 if mode in (3, 4) else 0
            saves.ROUTE_ENTRY.pack_into(book, 16 * slot, mode, owner, 198, 0, x, y - 1, 1, 0,
                                        0xffffffff - 499 + slot, target)
        struct.pack_into("<I", book, 8000, 0xffffffff)
        for slot in range(100):
            building = saves.BUILDING_BASE + saves.BUILDING_STRIDE * slot
            struct.pack_into("<BBBBB", native, building, slot * 2, 0, slot % 2, 0, 2)
            struct.pack_into("<h", native, building + 16, 0)
            for unit in range(12):
                struct.pack_into("<h", native, building + 18 + 31 * unit, -1)
            for y in range(2):
                struct.pack_into("<HH", occupied, 2 * (y * 200 + slot * 2), 0x8000 | slot, 0x8000 | slot)
        world = replace(self.legacy.world, occupancy=bytes(occupied), visibility=b"\xff" * 25000)
        item = replace(self.legacy, native_state=bytes(native), world=world, native_routes=bytes(book),
                       routes=saves.native_route_summary(bytes(book), bytes(native)))
        self.assertEqual(len(item.routes), 500)
        self.assertEqual(item.routes[-1]["army_generation"], 0xffffffff)
        self.assertEqual(slots._unpack(slots._pack(item), item.fac), item)
        self.assertEqual(saves.decode_save(saves.encode_save(item)), item)

    def test_rejects_bad_books_and_inconsistent_metadata(self):
        item = slots._for_game(self.legacy)
        for offset, value in ((0, 0), (0, 7), (1, 1), (2, 200), (3, 255), (4, 198),
                              (6, 2), (7, 1), (8, 0), (8, 8), (12, 1), (16, 1),
                              (8000, 0), (8004, 1), (8191, 1)):
            with self.subTest(offset=offset, value=value), self.assertRaises(ValueError):
                book = bytearray(item.native_routes)
                book[offset] = value
                saves.native_route_summary(bytes(book), item.native_state)
        book = bytearray(item.native_routes)
        book[0], book[12] = 4, 100
        with self.assertRaisesRegex(ValueError, "target"):
            saves.native_route_summary(bytes(book), item.native_state)
        with self.assertRaises(ValueError):
            saves.encode_save(replace(item, routes=()))
        with self.assertRaises(ValueError):
            saves.native_route_summary(item.native_routes, self.legacy.native_state)
        with self.assertRaises(ValueError):
            saves.native_route_summary(item.native_routes[:-1], item.native_state)
        with self.assertRaises(ValueError):
            replace(item, native_routes=bytearray(item.native_routes))

    def test_collect_changed_slots_only_and_leave_existing_v2_saves_byte_exact(self):
        self.saves.mkdir()
        target = self.saves / "3.chdsav"
        saves.save_atomic(target, self.legacy)
        original = target.read_bytes()
        binary, _, _ = self.stage()
        self.assertEqual(slots.collect_slots(self.directory, self.saves), ())
        self.assertEqual(target.read_bytes(), original)
        data = bytearray(binary.read_bytes())
        struct.pack_into("<I", data, len(data) - 8196, 0)
        binary.write_bytes(data)
        self.assertEqual(slots.collect_slots(self.directory, self.saves), (target,))
        self.assertEqual(saves.load_save(target), slots.read_slot(self.directory, 3))
        self.assertEqual(saves.load_save(target).seed, 0)
        self.assertEqual(slots.collect_slots(self.directory, self.saves), ())

    def test_incomplete_pairs_and_conflicting_labels_cannot_be_published(self):
        binary, fac, marker = self.stage()
        label = marker.read_bytes()
        marker.unlink()
        self.assertEqual(slots.collect_slots(self.directory, self.saves), ())
        marker.write_bytes(label[:-1])
        self.assertEqual(slots.collect_slots(self.directory, self.saves), ())
        marker.write_bytes(b"X" + label[1:])
        with self.assertRaisesRegex(ValueError, "label"):
            slots.collect_slots(self.directory, self.saves)
        marker.write_bytes(label)
        payload = binary.read_bytes()
        for changed in (payload[:-1], payload + b"\x00"):
            binary.write_bytes(changed)
            with self.assertRaises(ValueError):
                slots.read_slot(self.directory, 3)
        binary.write_bytes(payload)
        fac.write_bytes(self.legacy.fac.replace(b"komputer 1", b"komputer 0"))
        with self.assertRaisesRegex(ValueError, "FAC"):
            slots.collect_slots(self.directory, self.saves)
        self.assertFalse(self.saves.exists())

    def test_rejects_out_of_range_or_unbacked_occupants_and_actor_mismatches(self):
        binary, _, _ = self.stage()
        data = bytearray(binary.read_bytes())
        start = 16 + 586398 + 560000
        for stale in (0, 1, 499, 500, 0x7ffe, 0x8000, 0x8063, 0x8064, 0xfffe):
            struct.pack_into("<H", data, start, stale)
            binary.write_bytes(data)
            with self.subTest(stale=stale), self.assertRaisesRegex(ValueError, "occupancy"):
                slots.read_slot(self.directory, 3)
        struct.pack_into("<H", data, start, 0xffff)
        data[16 + saves.ARMY_BASE + 8] = 1
        binary.write_bytes(data)
        with self.assertRaisesRegex(ValueError, "unit owner"):
            slots.read_slot(self.directory, 3)

    def test_rejected_slot_preserves_previous_save_while_another_slot_publishes(self):
        self.saves.mkdir()
        target = self.saves / "0.chdsav"
        saves.save_atomic(target, self.legacy)
        original = target.read_bytes()
        _, fac, _ = self.stage(slot=0)
        self.stage(slot=10)
        fac.write_bytes(b"(invalid-fact)\n")
        with self.assertRaisesRegex(ValueError, "slot 0"):
            slots.collect_slots(self.directory, self.saves)
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(saves.load_save(self.saves / "10.chdsav"), slots.read_slot(self.directory, 10))

    def test_native_staging_exclusive_create_and_interrupted_writes(self):
        for slot in (-1, 11, True, "1"):
            with self.subTest(slot=slot), self.assertRaises(ValueError):
                self.stage(slot=slot)
        with patch.object(slots.os, "fsync", side_effect=[None, None, OSError("interrupted")]):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.stage()
        self.assertEqual(list(self.directory.iterdir()), [])
        binary, fac, marker = self.stage()
        saved = tuple(item.read_bytes() for item in (binary, fac, marker))
        with self.assertRaises(FileExistsError):
            self.stage(replace(self.legacy, seed=2))
        self.assertEqual(tuple(item.read_bytes() for item in (binary, fac, marker)), saved)

    def test_disk_reserve_and_interrupted_publication_protect_existing_saves(self):
        usage = SimpleNamespace(total=10**12, free=slots.MARGIN + 1000)
        with patch.object(slots.shutil, "disk_usage", return_value=usage):
            with self.assertRaisesRegex(ValueError, "free disk space"):
                self.stage()
        self.assertEqual(list(self.directory.iterdir()), [])
        self.stage(replace(self.legacy, seed=4))
        self.saves.mkdir()
        target = self.saves / "3.chdsav"
        saves.save_atomic(target, self.legacy)
        original = target.read_bytes()
        with patch.object(slots.shutil, "disk_usage", return_value=usage):
            with self.assertRaisesRegex(ValueError, "free disk space"):
                slots.collect_slots(self.directory, self.saves)
        with patch.object(saves.os, "replace", side_effect=OSError("interrupted")):
            with self.assertRaisesRegex(ValueError, "interrupted"):
                slots.collect_slots(self.directory, self.saves)
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(list(self.saves.iterdir()), [target])

    def test_hardlinked_native_and_output_files_are_rejected(self):
        _, fac, _ = self.stage()
        self.saves.mkdir()
        backup = self.saves / "retained.fac"
        try:
            os.link(fac, backup)
        except OSError as exc:
            self.skipTest(f"hard links unavailable ({exc})")
        with self.assertRaisesRegex(ValueError, "single-link"):
            slots.read_slot(self.directory, 3)
        backup.unlink()
        target = self.saves / "3.chdsav"
        backup.write_bytes(b"unrelated user save")
        os.link(backup, target)
        with self.assertRaisesRegex(ValueError, "single-link"):
            slots.collect_slots(self.directory, self.saves)
        self.assertEqual(target.read_bytes(), backup.read_bytes())

    def test_reparse_metadata_and_retail_aliases_are_rejected_on_every_platform(self):
        for attributes, links in ((0x400, 1), (0, 2), (0, 0)):
            info = SimpleNamespace(st_mode=stat.S_IFREG, st_file_attributes=attributes, st_nlink=links)
            with self.subTest(attributes=attributes, links=links), self.assertRaises(ValueError):
                slots._identity(info)
        # Emulate a path that resolves via short name or volume alias. This
        # covers platforms where creating real links requires special rights.
        original = Path.resolve
        alias = self.saves.parent / "alias"

        def resolve(path, *args, **kwargs):
            return self.saves if path == alias else original(path, *args, **kwargs)

        with patch.object(slots, "_RETAIL_SAVE", self.saves), patch.object(Path, "resolve", resolve):
            for directory in (self.saves, alias):
                with self.subTest(directory=directory), self.assertRaisesRegex(ValueError, "retail save"):
                    slots.stage_slot(directory / "world200", 1, self.legacy)
                self.assertFalse(directory.exists())

    def test_staged_file_replacement_mid_read_is_detected(self):
        _, fac, marker = self.stage()
        original = slots._read

        def change_marker(path, identity, limit):
            data = original(path, identity, limit)
            if path == fac:
                marker.write_bytes(b"")
            return data

        with patch.object(slots, "_read", side_effect=change_marker):
            with self.assertRaisesRegex(ValueError, "changed between reads"):
                slots.read_slot(self.directory, 3)

    def test_reads_a_save_although_windows_reports_two_kinds_of_ctime(self):
        # From Python 3.12 on, lstat reports the time of creation as st_ctime on
        # Windows and fstat the time of the last change. Emulate both everywhere.
        self.stage()
        lstat, fstat = Path.lstat, os.fstat

        def view(info, later):
            fields = {name: getattr(info, name) for name in dir(info) if name.startswith("st_")}
            return SimpleNamespace(**{**fields, "st_ctime_ns": 5 + later, "st_birthtime_ns": 5})

        with patch.object(Path, "lstat", lambda path: view(lstat(path), 0)), \
                patch.object(slots.os, "fstat", lambda handle: view(fstat(handle), 9)):
            self.assertEqual(slots.read_slot(self.directory, 3).label, self.legacy.label)

    def test_linked_directory_is_rejected_before_staging_or_publishing(self):
        self.saves.mkdir()
        alias = self.saves.parent / "alias"
        try:
            alias.symlink_to(self.saves, target_is_directory=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:
                self.skipTest(f"directory links unavailable ({exc})")
            # A Windows junction needs no privilege to create symbolic links.
            import _winapi
            _winapi.CreateJunction(str(self.saves), str(alias))
        with self.assertRaisesRegex(ValueError, "links or reparse"):
            slots.stage_slot(alias / "world200", 1, self.legacy)
        self.stage()
        with self.assertRaisesRegex(ValueError, "links or reparse"):
            slots.collect_slots(self.directory, alias)
        self.assertEqual(list(self.saves.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
