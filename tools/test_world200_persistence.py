"""Synthetic HD container tests; fixtures are not game-playable save evidence."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.world200.model import NATIVE_STATE_BYTES, WorldBuffers, WorldLayout
from src.world200 import persistence as saves


def synthetic_snapshot():
    """Populate only recovered fields needed by structural validation."""
    native = bytearray(NATIVE_STATE_BYTES)
    struct.pack_into("<iiii", native, 140000, 200, 200, 0, 0)
    struct.pack_into("<i", native, 140017, -1)
    for player in range(2):
        at = saves.PLAYER_BASE + player * saves.PLAYER_STRIDE
        struct.pack_into("<i", native, at, 1)
        struct.pack_into("<i", native, at + 27, 1 - player)
        struct.pack_into("<i", native, at + 31, 1)
    for army in range(500):
        at = saves.ARMY_BASE + army * saves.ARMY_STRIDE
        for unit in range(10):
            struct.pack_into("<h", native, at + 6 + 31 * unit, -1)
    for building in range(100):
        at = saves.BUILDING_BASE + building * saves.BUILDING_STRIDE
        native[at + 4] = 255
        struct.pack_into("<h", native, at + 16, -1)
    occupancy = bytearray(b"\xff\xff" * 40000)
    for army, (x, y) in enumerate(((199, 199), (128, 127))):
        at = saves.ARMY_BASE + army * saves.ARMY_STRIDE
        struct.pack_into("<hhB", native, at, x, y, army)
        struct.pack_into("<hB", native, at + 6, 0, army)
        native[at + 15] = 100
        struct.pack_into("<H", occupancy, 2 * (y * 200 + x), army)
    layout = WorldLayout()
    world = WorldBuffers(layout, bytes(layout.terrain_size), bytes(occupancy),
                         bytes(layout.traps_size), bytes(layout.visibility_size))
    fac = (b"(initial-fact)\n(misja -1)\n"
           b"(gameinfo gracz 0 komputer 0 inteligencja 1 chrzesc 0)\n"
           b"(gameinfo gracz 1 komputer 1 inteligencja 1 chrzesc 0)\n")
    route = dict(army_id=0, army_generation=7, owner=0, x=127, y=128, purpose="move")
    return saves.SaveSnapshot(b"synthetic-only!!", bytes(native), world, fac, 0xFFFFFFFF, routes=(route,))


def revise_header(data, operation):
    magic, version, length = saves.PREFIX.unpack_from(data)
    header = json.loads(data[saves.PREFIX.size:saves.PREFIX.size + length])
    operation(header)
    raw = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("ascii")
    payload = saves.PREFIX.pack(magic, version, len(raw)) + raw + data[saves.PREFIX.size + length:-32]
    return payload + hashlib.sha256(payload).digest()


class ContainerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = synthetic_snapshot()
        cls.encoded = saves.encode_save(cls.snapshot)

    def test_roundtrip_preserves_every_section_and_continuation(self):
        self.assertEqual(saves.decode_save(self.encoded), self.snapshot)
        self.assertEqual(saves.encode_save(saves.decode_save(self.encoded)), self.encoded)
        self.assertLess(len(self.encoded), saves.MAX_FILE_BYTES)

    def test_snapshot_copies_routes_and_exposes_only_immutable_records(self):
        supplied = dict(self.snapshot.routes[0])
        snapshot = replace(self.snapshot, routes=(supplied,))
        supplied["x"] = 200
        supplied["purpose"] = "invalid"
        self.assertEqual(snapshot.routes[0]["x"], 127)
        self.assertEqual(snapshot.routes[0]["purpose"], "move")
        with self.assertRaises(TypeError):
            snapshot.routes[0]["x"] = 200
        self.assertEqual(saves.decode_save(saves.encode_save(snapshot)), self.snapshot)
        with self.assertRaises(ValueError):
            replace(self.snapshot, routes=(dict(self.snapshot.routes[0], x=[127]),))

    def test_mutation_after_validation_cannot_change_published_routes(self):
        supplied = dict(self.snapshot.routes[0])
        snapshot = replace(self.snapshot, seed=2, routes=(supplied,))
        real_validate = saves.validate_snapshot

        def mutate_caller_after_validation(value):
            real_validate(value)
            supplied["x"] = 200
            supplied["purpose"] = "invalid"

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "slot.chdsav"
            saves.save_atomic(target, self.snapshot)
            with patch.object(saves, "validate_snapshot", side_effect=mutate_caller_after_validation):
                with patch.object(saves.os, "replace", side_effect=OSError("synthetic interruption")):
                    with self.assertRaises(OSError):
                        saves.save_atomic(target, snapshot)
            self.assertEqual(target.read_bytes(), self.encoded)
            with patch.object(saves, "validate_snapshot", side_effect=mutate_caller_after_validation):
                saves.save_atomic(target, snapshot)
            self.assertEqual(saves.load_save(target), snapshot)
            self.assertEqual(saves.load_save(target).routes[0]["x"], 127)

    def test_corruption_and_truncation_are_rejected(self):
        for index in (0, saves.PREFIX.size + 10, len(self.encoded) // 2, len(self.encoded) - 1):
            corrupt = bytearray(self.encoded)
            corrupt[index] ^= 1
            with self.subTest(index=index), self.assertRaises(ValueError):
                saves.decode_save(bytes(corrupt))
        for size in (0, 8, 16, 1000, len(self.encoded) - 1):
            with self.subTest(size=size), self.assertRaises(ValueError):
                saves.decode_save(self.encoded[:size])

    def test_version_header_and_section_table_rejected_even_when_resealed(self):
        changes = (
            lambda h: h.update(generator_revision="future"),
            lambda h: h.update(width=100),
            lambda h: h.update(height=True),
            lambda h: h.update(extra=1),
            lambda h: h["sections"][2].update(offset=0),
            lambda h: h["sections"][2].update(size=-1),
            lambda h: h["sections"][2].update(size=559999),
            lambda h: h["sections"].append(dict(name="extra", offset=0, size=1)),
        )
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                saves.decode_save(revise_header(self.encoded, change))
        payload = bytearray(self.encoded[:-32])
        struct.pack_into("<I", payload, 8, saves.VERSION + 1)
        with self.assertRaises(ValueError):
            saves.decode_save(bytes(payload) + hashlib.sha256(payload).digest())

    def test_native_dimensions_references_and_skeleton_rejected(self):
        cases = ((140000, "<i", 100), (saves.ARMY_BASE, "<h", 200),
                 (saves.ARMY_BASE + 4, "<B", 4), (saves.ARMY_BASE + 316, "<i", 101),
                 (147139, "<i", 4))
        for offset, fmt, value in cases:
            native = bytearray(self.snapshot.native_state)
            struct.pack_into(fmt, native, offset, value)
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                saves.encode_save(replace(self.snapshot, native_state=bytes(native)))
        with self.assertRaises(ValueError):
            saves.encode_save(replace(self.snapshot, native_state=bytes(NATIVE_STATE_BYTES)))
        with self.assertRaises(ValueError):
            saves.encode_save(replace(self.snapshot, native_state=self.snapshot.native_state[:-1]))

    def test_occupancy_and_route_references_rejected(self):
        occupancy = bytearray(self.snapshot.world.occupancy)
        struct.pack_into("<H", occupancy, 0, 499)
        bad_world = replace(self.snapshot.world, occupancy=bytes(occupancy))
        with self.assertRaises(ValueError):
            saves.encode_save(replace(self.snapshot, world=bad_world))
        for field, value in (("army_id", 499), ("army_generation", -1), ("owner", 1),
                             ("x", 200), ("y", True), ("purpose", "attack"), ("extra", 0)):
            route = dict(self.snapshot.routes[0], **{field: value})
            with self.subTest(field=field), self.assertRaises(ValueError):
                saves.encode_save(replace(self.snapshot, routes=(route,)))
        with self.assertRaises(ValueError):
            saves.encode_save(replace(self.snapshot, routes=self.snapshot.routes * 2))

    def test_controller_roles_reject_matching_fac_and_resealed_containers(self):
        header_length = saves.PREFIX.unpack_from(self.encoded)[2]
        payload_start = saves.PREFIX.size + header_length
        header = json.loads(self.encoded[saves.PREFIX.size:payload_start])
        sections = {row["name"]: row for row in header["sections"]}
        for human_mode, ai_mode in ((0, 0), (1, 1), (0, 1)):
            with self.subTest(modes=(human_mode, ai_mode)):
                native = bytearray(self.snapshot.native_state)
                struct.pack_into("<i", native, saves.PLAYER_BASE + 27, human_mode)
                struct.pack_into("<i", native, saves.PLAYER_BASE + saves.PLAYER_STRIDE + 27, ai_mode)
                fac = self.snapshot.fac.replace(b"gracz 0 komputer 0", f"gracz 0 komputer {1 - human_mode}".encode("ascii"))
                fac = fac.replace(b"gracz 1 komputer 1", f"gracz 1 komputer {1 - ai_mode}".encode("ascii"))
                changed = replace(self.snapshot, native_state=bytes(native), fac=fac)
                with self.assertRaisesRegex(ValueError, "player zero human and player one AI"):
                    saves.encode_save(changed)
                # Matching FAC and a recalculated checksum cannot make an
                # unsupported controller assignment loadable either.
                payload = bytearray(self.encoded[:-32])
                for name, value in (("native_state", native), ("fac", fac)):
                    section = sections[name]
                    self.assertEqual(len(value), section["size"])
                    start = payload_start + section["offset"]
                    payload[start:start + section["size"]] = value
                sealed = bytes(payload) + hashlib.sha256(payload).digest()
                with self.assertRaisesRegex(ValueError, "player zero human and player one AI"):
                    saves.decode_save(sealed)

    def test_either_defeated_participant_retains_its_controller_role(self):
        for defeated in (0, 1):
            with self.subTest(defeated=defeated):
                native = bytearray(self.snapshot.native_state)
                player = saves.PLAYER_BASE + defeated * saves.PLAYER_STRIDE
                struct.pack_into("<i", native, player, 0)
                army = saves.ARMY_BASE + defeated * saves.ARMY_STRIDE
                column, row = struct.unpack_from("<hh", native, army)
                struct.pack_into("<h", native, army + 6, -1)
                struct.pack_into("<ii", native, 147139, 1 - defeated, 1 - defeated)
                occupancy = bytearray(self.snapshot.world.occupancy)
                struct.pack_into("<H", occupancy, 2 * (row * 200 + column), 0xFFFF)
                value = replace(self.snapshot, native_state=bytes(native),
                                world=replace(self.snapshot.world, occupancy=bytes(occupancy)),
                                routes=tuple(route for route in self.snapshot.routes if route["army_id"] != defeated))
                self.assertEqual(saves.decode_save(saves.encode_save(value)), value)
                # Historical FAC and an inactive player record must still
                # describe the same original human or AI participant.
                struct.pack_into("<i", native, player + 27, defeated)
                old = f"gracz {defeated} komputer {defeated}".encode("ascii")
                new = f"gracz {defeated} komputer {1 - defeated}".encode("ascii")
                with self.assertRaisesRegex(ValueError, "player zero human and player one AI"):
                    saves.encode_save(replace(value, native_state=bytes(native), fac=value.fac.replace(old, new)))

    def test_fac_framing_and_known_references(self):
        for extra in (b"\0", b"(", b")", b'("unterminated)', b"outside",
                      b"(zamek_place 200 0)", b"(zbudowano zamek 100)", b"(misja 0)",
                      b"(zamek w budowie -1)", b"(schemat 2 0 1)", b"(schemat 0 100 1)",
                      b"(schemat 0 0 4)"):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                saves.encode_save(replace(self.snapshot, fac=self.snapshot.fac + extra))
        unknown = self.snapshot.fac + b'; preserved comment\n(custom "(quoted)" (nested rule))\n'
        value = replace(self.snapshot, fac=unknown)
        self.assertEqual(saves.decode_save(saves.encode_save(value)).fac, unknown)

    def test_duplicate_known_site_facts_are_preserved(self):
        for name in ("zamek_place", "swiatynia", "skarb", "pulapka"):
            fact = f"({name} 199 199)\n".encode("ascii")
            value = replace(self.snapshot, fac=self.snapshot.fac + fact + fact)
            with self.subTest(name=name):
                self.assertEqual(saves.decode_save(saves.encode_save(value)).fac, value.fac)

    def test_retained_native_construction_and_completion_events_roundtrip(self):
        native = bytearray(self.snapshot.native_state)
        at = saves.BUILDING_BASE
        native[at:at + 5] = bytes((0, 0, 0, 0, 2))
        struct.pack_into("<h", native, at + 16, 0)
        for unit in range(12):
            struct.pack_into("<h", native, at + 18 + 31 * unit, -1)
        occupancy = bytearray(self.snapshot.world.occupancy)
        for row, col in ((0, 0), (0, 1), (1, 0), (1, 1)):
            struct.pack_into("<H", occupancy, 2 * (row * 200 + col), 0x8000)
        history = (b"(zamek w budowie 0)\n(zbudowano zamek 0)\n(schemat 0 0 1)\n")
        value = replace(self.snapshot, native_state=bytes(native),
                        world=replace(self.snapshot.world, occupancy=bytes(occupancy)),
                        fac=self.snapshot.fac + history)
        self.assertEqual(saves.decode_save(saves.encode_save(value)), value)

    def test_deferred_site_retraction_is_not_rewritten_as_current_terrain(self):
        history = b"(skarb 199 198)\n(kasuj skarb 199 198)\n"
        value = replace(self.snapshot, fac=self.snapshot.fac + history)
        self.assertEqual(saves.decode_save(saves.encode_save(value)).fac, value.fac)

    def test_destroyed_building_events_keep_bounded_historical_references(self):
        history = (b"(zamek w budowie 99)\n(zbudowano zamek 99)\n"
                   b"(schemat 1 99 3)\n(zginal-zamek 1 99)\n")
        value = replace(self.snapshot, fac=self.snapshot.fac + history)
        self.assertEqual(saves.decode_save(saves.encode_save(value)), value)

    def test_defeated_player_history_traps_and_empty_building_are_preserved(self):
        native = bytearray(self.snapshot.native_state)
        struct.pack_into("<i", native, saves.PLAYER_BASE + saves.PLAYER_STRIDE, 0)
        army = saves.ARMY_BASE + saves.ARMY_STRIDE
        struct.pack_into("<h", native, army + 6, -1)
        at = saves.BUILDING_BASE
        native[at:at + 5] = bytes((0, 0, 1, 0, 0))
        struct.pack_into("<h", native, at + 16, 0)
        for unit in range(12):
            struct.pack_into("<h", native, at + 18 + 31 * unit, -1)
        occupancy = bytearray(self.snapshot.world.occupancy)
        struct.pack_into("<H", occupancy, 2 * (127 * 200 + 128), 0xFFFF)
        struct.pack_into("<H", occupancy, 0, 0x8000)
        traps = bytearray(self.snapshot.world.traps)
        traps[0] = 2
        value = replace(self.snapshot, native_state=bytes(native),
                        world=replace(self.snapshot.world, occupancy=bytes(occupancy), traps=bytes(traps)))
        self.assertEqual(saves.decode_save(saves.encode_save(value)), value)
        # A retained inactive player's FAC still must match their native setup.
        with self.assertRaisesRegex(ValueError, "FAC players differ"):
            saves.encode_save(replace(value, fac=value.fac.replace(b"gracz 1 komputer 1", b"gracz 1 komputer 0")))
        with self.assertRaisesRegex(ValueError, "FAC omits an active player"):
            saves.encode_save(replace(value, fac=b"(initial-fact)\n(misja -1)\n"))
        traps[0] = 4
        with self.assertRaisesRegex(ValueError, "unsupported participant"):
            saves.encode_save(replace(value, world=replace(value.world, traps=bytes(traps))))

    def test_native_type_three_building_has_single_tile_footprint(self):
        native = bytearray(self.snapshot.native_state)
        at = saves.BUILDING_BASE
        native[at:at + 5] = bytes((199, 0, 0, 0, 3))
        struct.pack_into("<h", native, at + 16, 0)
        for unit in range(12):
            struct.pack_into("<h", native, at + 18 + 31 * unit, -1)
        occupancy = bytearray(self.snapshot.world.occupancy)
        struct.pack_into("<H", occupancy, 2 * 199, 0x8000)
        value = replace(self.snapshot, native_state=bytes(native),
                        world=replace(self.snapshot.world, occupancy=bytes(occupancy)))
        self.assertEqual(saves.decode_save(saves.encode_save(value)), value)
        struct.pack_into("<H", occupancy, 2 * 399, 0x8000)
        with self.assertRaisesRegex(ValueError, "footprints"):
            saves.encode_save(replace(value, world=replace(value.world, occupancy=bytes(occupancy))))

    def test_hidden_army_still_occupies_its_tile(self):
        native = bytearray(self.snapshot.native_state)
        native[saves.ARMY_BASE + 720] = 1
        hidden = replace(self.snapshot, native_state=bytes(native))
        self.assertEqual(saves.decode_save(saves.encode_save(hidden)), hidden)
        occupancy = bytearray(hidden.world.occupancy)
        struct.pack_into("<H", occupancy, 2 * (199 * 200 + 199), 0xFFFF)
        missing = replace(hidden.world, occupancy=bytes(occupancy))
        with self.assertRaises(ValueError):
            saves.encode_save(replace(hidden, world=missing))

    def test_native_xy_records_require_matching_row_major_occupancy(self):
        # The second army is screen X=128,Y=127. Reversing its two native
        # WORDs must fail even though each coordinate is individually valid.
        at = saves.ARMY_BASE + saves.ARMY_STRIDE
        self.assertEqual(struct.unpack_from("<hh", self.snapshot.native_state, at), (128, 127))
        native = bytearray(self.snapshot.native_state)
        struct.pack_into("<hh", native, at, 127, 128)
        with self.assertRaisesRegex(ValueError, "occupancy"):
            saves.encode_save(replace(self.snapshot, native_state=bytes(native)))
        native = bytearray(self.snapshot.native_state)
        at = saves.BUILDING_BASE
        native[at:at + 5] = bytes((3, 11, 0, 0, 3))
        struct.pack_into("<h", native, at + 16, 0)
        for unit in range(12):
            struct.pack_into("<h", native, at + 18 + 31 * unit, -1)
        occupancy = bytearray(self.snapshot.world.occupancy)
        struct.pack_into("<H", occupancy, 2 * (11 * 200 + 3), 0x8000)
        value = replace(self.snapshot, native_state=bytes(native),
                        world=replace(self.snapshot.world, occupancy=bytes(occupancy)))
        self.assertEqual(saves.decode_save(saves.encode_save(value)), value)
        native[at], native[at + 1] = native[at + 1], native[at]
        with self.assertRaisesRegex(ValueError, "occupancy"):
            saves.encode_save(replace(value, native_state=bytes(native)))

    def test_old_transposed_container_version_is_not_silently_loaded(self):
        payload = bytearray(self.encoded[:-32])
        struct.pack_into("<I", payload, 8, 1)
        with self.assertRaises(ValueError):
            saves.decode_save(bytes(payload) + hashlib.sha256(payload).digest())

    def test_wrong_extension_never_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "0.dat"
            target.write_bytes(b"original")
            with self.assertRaises(ValueError):
                saves.save_atomic(target, self.snapshot)
            self.assertEqual(target.read_bytes(), b"original")

    def test_atomic_save_and_failed_replacement_preserve_previous(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "slot.chdsav"
            saves.save_atomic(target, self.snapshot)
            self.assertEqual(saves.load_save(target), self.snapshot)
            newer = replace(self.snapshot, seed=2)
            for operation in ("replace", "fsync"):
                with patch.object(saves.os, operation, side_effect=OSError("synthetic interruption")):
                    with self.assertRaises(OSError):
                        saves.save_atomic(target, newer)
                self.assertEqual(target.read_bytes(), self.encoded)
                self.assertEqual([p.name for p in Path(directory).iterdir()], [target.name])
            saves.save_atomic(target, newer)
            self.assertEqual(saves.load_save(target), newer)

    def test_oversized_file_rejected_before_open(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "huge.chdsav"
            with target.open("wb") as handle:
                handle.truncate(saves.MAX_FILE_BYTES + 1)
            with patch.object(saves.os, "open", side_effect=AssertionError("must not open")):
                with self.assertRaises(ValueError):
                    saves.load_save(target)

    def test_symlink_rejected_when_supported(self):
        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / "real.chdsav"
            saves.save_atomic(original, self.snapshot)
            link = Path(directory) / "linked.chdsav"
            try:
                link.symlink_to(original)
            except OSError:
                self.skipTest("host does not permit unprivileged symlinks")
            for operation in (lambda: saves.load_save(link), lambda: saves.save_atomic(link, self.snapshot)):
                with self.assertRaises(ValueError):
                    operation()
            self.assertEqual(original.read_bytes(), self.encoded)


if __name__ == "__main__":
    unittest.main()
