"""Survive interruptions, swapped facts and reloads in the XL session.

The synthetic suite runs authored x86 against simulated Windows file calls
and rules callbacks. Supply the original and the authenticated HD parent
to exercise the real SaveGame and LoadGame bodies, including object scans,
the camera adapter and timer reset. No actual game or user save is opened
by the default suite.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from functools import lru_cache
import hashlib
from importlib.util import find_spec
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.launcher import xl_collection, xl_sessions
from src.world200 import (candidate, landscape, landscape_v4, live_slots, native_start as start,
                          persistence, xl_pairs, xl_slots)
from tools.test_world200_native_start import HANDLE, RecordingPlan, word, LABEL, GAME
from tools.test_world200_persistence import synthetic_snapshot
from tools.test_world200_xl_roster import xl_snapshot, eliminate
from tools.test_xl_files import Cpu, DELTAS, SLOTS

ORIGINAL = PARENT = None


@lru_cache(maxsize=2)
def payload(mode):
    if mode:
        item = xl_snapshot()
        return live_slots._pack(item), item.fac
    item = synthetic_snapshot()
    native = bytearray(item.native_state)
    struct.pack_into("<ii", native, 140000, 100, 100)
    native[556374:576374] = b"\xff" * 20000
    for i in range(2):
        struct.pack_into("<hh", native, start.ARMY_BASE + i * start.ARMY_STRIDE, 40 + i, 20)
        struct.pack_into("<H", native, 556374 + (100 * (40 + i) + 20) * 2, i)
    return item.label + native, item.fac


def path(mode, bank, suffix, row=3):
    return SLOTS + f"{'sx'[mode]}{row}{bank}.{suffix}".encode()


def published(mode, generation=0, row=3, pair=None):
    binary, fac = pair or payload(mode)
    marker = xl_slots.encode_marker(mode, row, generation, binary, fac)
    return {path(mode, generation & 1, ext, row): data for ext, data in
            ((xl_slots.extension(mode), binary), ("fac", fac), ("ok", marker))}


def source_plan():
    plan = RecordingPlan(None)
    plan.scratch = lambda name, count: plan.data(name, b"", reserve=count)
    plan.data("xl_mode", word(0))
    xl_pairs.install(plan)
    return plan


class Session(Cpu):
    def __init__(self, plan, delta, image=None):
        import unicorn
        super().__init__(plan, delta, image)
        self.fac = b""
        self.links = []
        self.loaded = []
        self.native_image = image is not None
        self.rules = None
        self.presented = 0
        hooks = [0x47B4C0, 0x47B890, start.FCLOSE, 0x47B59E, 0x47B8ED, 0x47B8F6,
                 0x4761CE, 0x451E20, 0x40F6E0, 0x4552D0, 0x40C5E0, 0x418FE0, 0x40D330]
        if not self.native_image:
            hooks.append(start.LOAD)
        for address in hooks:
            self.cpu.hook_add(unicorn.UC_HOOK_CODE, self.callback, begin=address + delta, end=address + delta)

    def callback(self, cpu, address, length, user):
        va = address - self.delta
        eax, sp = self.reg("ax"), self.reg("sp")
        result = 1
        if va == 0x4761CE:  # sprintf of the original, unused relative filename
            target, fmt, slot = struct.unpack("<III", self.read(sp + 4, 12))
            pattern = self.string(fmt)
            assert slot < 10 and b"%d" in pattern
            self.write(target, pattern % slot + b"\0")
        elif va == 0x47B4C0 or va == 0x47B890:
            name = self.string(eax)
            assert name == self.string(self.sym["xl_path_facts"])
            writing = va == 0x47B4C0
            kind = "serialize" if writing else "parse"
            if writing:
                assert self.reg("dx") == 2 and self.reg("bx") == 0
                self.files[name] = self.fac
            else:
                assert self.handles[self.dword(self.sym["xl_lock"])] == (name, 0x80000000)
                self.loaded.append((name, self.files[name]))
            if self.fail(kind, name):
                self.returned(0)
                return
            self.rules = kind, name
            self.write(HANDLE + 12, bytes([0x20 if self.fail(kind + "-stream", name) else 0]))
            self.set("ax", HANDLE)
            self.set("ip", self.delta + (0x47B599 if writing else 0x47B8E8))
            return
        elif va == start.FCLOSE:
            kind, name = self.rules
            assert eax == HANDLE
            result = int(self.fail(kind + "-close", name))
        elif va == 0x47B8F6:
            result = 0
        elif va == 0x40F6E0:
            self.links.append(("army", (eax - GAME - start.ARMY_BASE) // start.ARMY_STRIDE))
        elif va == 0x4552D0:
            self.links.append(("building", self.reg("dx")))
        elif va == 0x40D330:
            self.presented += 1
        elif va == start.LOAD:
            # The synthetic fixture stops at the checked native reconstruction boundary.
            name = self.string(self.sym["xl_path_facts"])
            assert self.handles[self.dword(self.sym["xl_lock"])] == (name, 0x80000000)
            self.loaded.append((name, self.files[name]))
            result = int(not self.fail("restore", name))
        self.returned(result)

    def install_data(self, mode, pair=None):
        data, self.fac = pair or payload(mode)
        self.write(self.sym["xl_mode"], word(mode))
        self.write(LABEL, data[:16])
        pos = 16
        for offset, size in start.PLANES if mode else start.PLANES[:1]:
            self.write(GAME + offset, data[pos:pos + size])
            pos += size
        if mode:
            self.write(self.sym["xl_seed"], data[pos:pos + 4])
            self.write(GAME + start.ROUTES, data[pos + 4:])
        self.write(GAME + 140008, struct.pack("<II", 20, 25))

    def advance(self):
        self.write(GAME + 140008, struct.pack("<II", 30, 35))
        self.fac += b"(tura 2)\n"

    def save(self, row=3):
        return self.call(0x4443E0 if self.native_image else "save_pair", row, LABEL)

    def load(self, mode, row=3):
        self.write(self.sym["xl_mode"], word(mode))
        return self.call("load_pair", row, mode)

    def verified(self, mode, row=3):
        assert self.call("freeze", row, mode) == 1
        marker = self.read(self.sym["xl_frozen"], 52)
        generation = struct.unpack_from("<I", marker, 28)[0]
        binary = self.read(self.sym["xl_binary"], xl_slots.SIZES[mode])
        fac = self.read(self.sym["xl_facts"], struct.unpack_from("<I", marker, 40)[0])
        assert xl_slots.check_marker(marker, mode, row, generation & 1, binary, fac) == generation
        return generation, binary, fac


class Source(unittest.TestCase):
    def test_requires_layout_and_preserves_every_original_preimage(self):
        with self.assertRaisesRegex(ValueError, "layout"):
            xl_pairs.install(RecordingPlan(None))
        plan = source_plan()
        self.assertEqual(sorted(addr for addr in plan.chunks if addr < 0x700000),
                         [0x44442F, 0x44449A, 0x44467E, 0x47B599, 0x47B8E8])
        self.assertEqual(len(plan.chunks[plan.symbols["xl_frozen"]][0]), 53)


@unittest.skipUnless(find_spec("unicorn"), "requires unicorn==2.1.4")
class Transactions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = source_plan()

    def test_first_native_save_in_an_empty_row_is_collected_and_restaged(self):
        for delta in DELTAS:
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder).resolve()
                run, game, saves = root / "first", root / "game", root / "profile" / "saves"
                for directory in (run, game / "save", saves):
                    directory.mkdir(parents=True)
                session = xl_sessions.Session(run, game, saves)
                self.assertEqual(session.stage().staged, ())
                m = Session(self.plan, delta)
                for mode in (0, 1):
                    m.install_data(mode)
                    m.write(LABEL, b"xl1".ljust(16, b"\0"))
                    self.assertEqual(m.save(2), 1)
                for name, data in m.files.items():
                    (session.directory / name.removeprefix(SLOTS).decode()).write_bytes(data)
                result = xl_collection.collect(session)
                self.assertFalse(result.problems, result)
                self.assertEqual(set(result.written), {game / "save/2.dat", saves / "2.chdsav"})
                fresh = xl_sessions.Session(root / "second", game, saves)
                fresh.run.mkdir()
                self.assertEqual(fresh.stage().staged, ((0, 2), (1, 2)))
                for mode in (0, 1):
                    turn = xl_sessions.read_slot(fresh.directory, mode, 2).current
                    self.assertEqual(turn.generation, 0)
                    self.assertEqual(turn.binary[:16], b"xl1".ljust(16, b"\0"))
                    self.assertEqual(turn.fac, payload(mode)[1])

    def test_alternate_generations_in_both_banks_and_modes(self):
        for delta in DELTAS:
            m = Session(self.plan, delta)
            for mode in (0, 1):
                m.install_data(mode)
                self.assertEqual(m.call("select", 3, mode), 2)
                for index in range(3):
                    self.assertEqual(m.save(), 1)
                    generation, binary, fac = m.verified(mode)
                    self.assertEqual(generation, index + 1)
                    self.assertEqual(fac, m.fac)
                    self.assertEqual(binary[140024:140032], m.read(GAME + 140008, 8))
                    self.assertEqual(m.load(mode), 1)
                    self.assertEqual(m.load(mode), 0)
                    self.assertFalse(m.handles)
                    m.advance()
            self.assertEqual(len(m.files), 12)
            self.assertEqual(len([v for v in m.events if v[0] == "move"]), 6)
            self.assertEqual(m.verified(0)[0], 3)

    def test_synthetic_previous_pair_survives_every_failed_overwrite(self):
        for delta in DELTAS:
            for mode in (0, 1):
                m = Session(self.plan, delta)
                m.install_data(mode)
                m.advance()
                binary = xl_slots.extension(mode)
                # Reuse an occupied inactive side. The selected generation is 1.
                good = published(mode, 1)
                before = published(mode, 0) | good
                failures = {
                    "ok": ("remove",),
                    binary: ("remove", "open", "write", "short", "flush", "close", "read"),
                    "fac": ("remove", "serialize", "serialize-stream", "serialize-close",
                            "open", "seek", "flush", "read", "short", "close"),
                    "tmp": ("remove", "open", "write", "short", "flush", "close", "read", "move"),
                }
                for ext, operations in failures.items():
                    for operation in operations:
                        with self.subTest(delta=delta, mode=mode, ext=ext, operation=operation):
                            m.files = before.copy()
                            m.failure = operation, path(mode, 0, ext)
                            self.assertEqual(m.save(), 0)
                            self.assertFalse(m.handles)
                            self.assertEqual({name: m.files[name] for name in good}, good)
                            m.failure = None
                            self.assertEqual(m.verified(mode), (1, *payload(mode)))
                            self.assertEqual(m.load(mode), 1)
                            self.assertFalse(m.handles)
                            restarted = Session(self.plan, delta)
                            restarted.files = m.files.copy()
                            self.assertEqual(restarted.verified(mode), (1, *payload(mode)))
                self.assertEqual(m.save(), 1)
                self.assertEqual(m.verified(mode)[0], 2)

    def test_reject_ambiguous_generation_and_unreadable_current_bank(self):
        m = Session(self.plan, 0)
        m.install_data(1)
        for generation in (0, 1, 0xFFFFFFFF):
            good = published(1, generation)
            for ext in ("bin", "fac", "ok"):
                m.files = good.copy()
                m.failure = "open", path(1, generation & 1, ext)
                self.assertEqual(m.save(), 0)
                self.assertEqual(m.files, good)
                self.assertFalse(m.handles)
            m.failure = None
        self.assertEqual(m.save(), 0)
        self.assertEqual(m.files, good)
        self.assertEqual(m.save(10), 0)

    def test_changed_pairs_are_rejected_on_either_side_of_cleanup(self):
        for mode in (0, 1):
            m = Session(self.plan, 0)
            m.install_data(1 - mode)
            old = hashlib.sha256(m.read(GAME, start.GAME_BYTES)).digest()
            intact = published(mode)
            for name, content in intact.items():
                changed = content[:-2] + bytes([content[-2] ^ 1]) + content[-1:]
                for replacement in (content[:1], changed, content + b"X"):
                    with self.subTest(mode=mode, path=name, length=len(replacement)):
                        m.files = intact.copy()
                        self.assertEqual(m.call("freeze", 3, mode), 1)
                        m.files[name] = replacement
                        self.assertEqual(m.load(mode), 0)
                        self.assertFalse(m.handles or m.loaded)
                        self.assertEqual(m.call("freeze", 3, mode), 0)
                        self.assertEqual(m.dword(m.sym["xl_frozen_valid"]), 0)
                        self.assertEqual(hashlib.sha256(m.read(GAME, start.GAME_BYTES)).digest(), old)
            m.files = intact.copy()
            self.assertEqual(m.call("freeze", 3, mode), 1)
            m.files.update(published(mode, 1))
            self.assertEqual(m.load(mode), 0)
            self.assertFalse(m.handles or m.loaded)
            self.assertEqual(m.call("freeze", 3, mode), 1)
            self.assertEqual(m.load(mode, 5), 0)
            self.assertEqual(m.load(mode), 0)

    def test_bad_roster_references_and_truncated_rules_never_commit(self):
        m = Session(self.plan, 0)
        original, fac = payload(1)
        for offset, value in ((147139, 5), (147143, 1), (140008, 200),
                              (140024, 2), (140024 + 31, 3), (start.SLOT_BYTES - 24, 1),
                              (start.SLOT_BYTES - 20, 123)):
            altered = bytearray(original)
            struct.pack_into("<I", altered, offset + 16, value)
            m.files = published(1, pair=(bytes(altered), fac))
            self.assertEqual(m.call("freeze", 3, 1), 0, offset)
        for content in (b"(", fac[:-3], fac[:7] + b"\0" + fac[8:]):
            m.files = {}
            m.install_data(1)
            m.fac = content
            self.assertEqual(m.save(), 0)
            self.assertFalse(any(name.endswith(b".ok") for name in m.files))



class NativeCalls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if PARENT is None:
            raise unittest.SkipTest("local --original and --parent required")
        cls.original, cls.parent = ORIGINAL.read_bytes(), PARENT.read_bytes()
        cls.plan = xl_pairs.prepare(cls.original, cls.parent)
        cls.image = cls.plan.build()

    def test_patch_replay_and_entry_preimages(self):
        plan = self.plan
        self.assertEqual(len(plan.edits), 740)
        self.assertLess(len(self.image), 4 * 1024 * 1024)
        records = plan.records(self.image)
        self.assertTrue(all(record["stage"] == xl_pairs.STAGE for record in records))
        candidate._replay(self.original, self.parent, self.image, records)
        self.assertEqual(plan.read(0x44499F, 5), bytes.fromhex("e83cfaffff"))
        self.assertEqual(plan.read(0x44467E, 5), bytes.fromhex("e80d720300"))
        self.assertEqual(plan.read(0x444428, 1), b"\xe8")
        with self.assertRaisesRegex(ValueError, "overlapping"):
            plan.edit(0x44442F, plan.read(0x44442F, 5), bytes(5), "competing save hook")

    def test_real_save_and_restore_cycle_keeps_the_correct_camera_and_players(self):
        for delta in DELTAS:
            m = Session(self.plan, delta, self.image)
            for mode in (0, 1, 0):
                m.install_data(mode)
                self.assertEqual(m.save(), 1)
                generation, binary, fac = m.verified(mode)
                viewer = struct.unpack_from("<I", binary, 16 + 147143)[0]
                view = 16 + start.PLAYER_BASE + viewer * start.PLAYER_STRIDE
                self.assertEqual(struct.unpack_from("<II", binary, view + 15),
                                 (20, 25) if mode else (30, 30))
                self.assertEqual(struct.unpack_from("<II", binary, 16 + 140008), (20, 25))
                m.write(GAME, b"\x7e" * start.GAME_BYTES)
                m.links.clear()
                self.assertEqual(m.load(mode), 1)
                self.assertFalse(m.handles)
                self.assertEqual(m.links, [("army", i) for i in ((2, 6, 7) if mode else (0, 1))])
                self.assertEqual(m.loaded[-1], (path(mode, generation & 1, "fac"), fac))
                self.assertEqual(m.dword(m.sym["xl_seed"]), 13 if mode else 0)
                self.assertEqual(m.read(GAME + 0x180000, 32), bytes(32))
                self.assertEqual(m.read(GAME + start.ROUTES, start.ROUTE_BYTES),
                                 binary[-start.ROUTE_BYTES:] if mode else bytes(start.ROUTE_BYTES))
                if mode:
                    self.assertEqual(m.save(), 1)
                    next_gen, saved, saved_fac = m.verified(mode)
                    self.assertEqual(next_gen, generation + 1)
                    old, new = live_slots._unpack(binary, fac), live_slots._unpack(saved, saved_fac)
                    self.assertEqual(new.participants, 25)
                    self.assertEqual(new.routes[0]["owner"], 4)
                    self.assertEqual((new.world, new.seed, new.native_routes),
                                     (old.world, old.seed, old.native_routes))
                    self.assertEqual(persistence.decode_save(persistence.encode_save(new)), new)
            self.assertEqual(m.presented, 3)

    def test_reconstruct_legacy_and_eliminated_rosters_without_losing_fog(self):
        base, xl = synthetic_snapshot(), xl_snapshot()
        for delta in DELTAS:
            m = Session(self.plan, delta, self.image)
            for item in (base, replace(base, generator_revision=landscape.REVISION),
                         replace(base, generator_revision=landscape_v4.REVISION), eliminate(xl, 0)):
                encoded = live_slots._pack(item)
                m.files = published(1, pair=(encoded, item.fac))
                self.assertEqual(m.call("freeze", 3, 1), 1)
                self.assertEqual(m.load(1), 1)
                self.assertEqual(m.read(GAME + start.ROUTES, 8192), encoded[-8192:])
                self.assertEqual(m.read(GAME + start.FOG, 25000), encoded[start.SEED_OFFSET-25000:start.SEED_OFFSET])
                m.fac = item.fac
                m.write(LABEL, item.label)
                self.assertEqual(m.save(), 1)
                generation, data, fac = m.verified(1)
                self.assertEqual(generation, 1)
                restored = live_slots._unpack(data, fac)
                self.assertEqual((restored.seed, restored.generator_revision, restored.participants),
                                 (item.seed, item.generator_revision, item.participants))
                self.assertEqual(restored.world.visibility, item.world.visibility)
                if item.participants:
                    self.assertEqual(restored.routes[0]["owner"], 4)
                    self.assertEqual(restored.native_state[140024:140028], bytes(4))

    def test_native_write_is_readable_by_launcher_after_restart(self):
        for delta in DELTAS:
            m = Session(self.plan, delta, self.image)
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder).resolve()
                for mode in (0, 1):
                    xl_sessions.stage_pair(root, mode, 3, *payload(mode))
                m.files = {SLOTS + f.name.encode(): f.read_bytes() for f in root.iterdir()}
                for mode in (1, 0):
                    self.assertEqual(m.call("freeze", 3, mode), 1)
                    self.assertEqual(m.load(mode), 1)
                    m.write(LABEL, payload(mode)[0][:16])
                    m.fac = payload(mode)[1]
                    m.advance()
                    self.assertEqual(m.save(), 1)
                for name, data in m.files.items():
                    path_on_disk = root / name.removeprefix(SLOTS).decode()
                    if path_on_disk.exists():
                        self.assertEqual(path_on_disk.read_bytes(), data)
                    else:
                        with path_on_disk.open("xb") as stream:
                            stream.write(data)
                for mode in (0, 1):
                    row = xl_sessions.read_slot(root, mode, 3)
                    self.assertFalse(row.problems)
                    self.assertEqual(row.current.generation, 1)
                    self.assertEqual(row.current.fac, payload(mode)[1] + b"(tura 2)\n")
                    self.assertEqual(struct.unpack_from("<II", row.current.binary, 140024), (30, 35))

    def test_actual_game_body_rejects_late_failure_before_redraw_and_can_retry(self):
        for delta in DELTAS:
            m = Session(self.plan, delta, self.image)
            for mode in (0, 1):
                m.files = published(mode)
                m.install_data(mode)
                for failure in ("parse", "parse-stream", "parse-close"):
                    before = m.presented
                    self.assertEqual(m.call("freeze", 3, mode), 1)
                    m.failure = failure, path(mode, 0, "fac")
                    self.assertEqual(m.load(mode), 0)
                    self.assertFalse(m.handles)
                    self.assertEqual(m.presented, before)
                    m.failure = None
                    self.assertEqual(m.call("freeze", 3, mode), 1)
                    self.assertEqual(m.load(mode), 1)
                    self.assertEqual(m.presented, before + 1)
                for ext, failure in ((xl_slots.extension(mode), "short"), ("fac", "serialize-close"),
                                     ("tmp", "close"), ("tmp", "move")):
                    m.failure = failure, path(mode, 1, ext)
                    self.assertEqual(m.save(), 0)
                    m.failure = None
                    self.assertEqual(m.verified(mode), (0, *payload(mode)))
                    self.assertFalse(m.handles)
                self.assertEqual(m.save(), 1)
                self.assertEqual(m.verified(mode)[0], 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--original", type=Path)
    parser.add_argument("--parent", type=Path)
    args, rest = parser.parse_known_args()
    if bool(args.parent) != bool(args.original):
        parser.error("--original and --parent are required together")
    ORIGINAL, PARENT = args.original, args.parent
    unittest.main(argv=[sys.argv[0], *rest])
