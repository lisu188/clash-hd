"""Synthetic save contracts; no game, native elimination, or gameplay proof."""

from __future__ import annotations

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.world200 import generator, persistence as saves
from tools.test_world200_persistence import revise_header, synthetic_snapshot

XL_REVISION = "world200_xl_generator_v1"
XL_MASK = (1 << 0) | (1 << 3) | (1 << 4)


def eliminate(item, player):
    """Apply the structural end state, without pretending to execute the game."""
    native = bytearray(item.native_state)
    struct.pack_into("<i", native, saves.PLAYER_BASE + player * saves.PLAYER_STRIDE, 0)
    occupancy = bytearray(item.world.occupancy)
    book = bytearray(item.native_routes or bytes(8192))
    for slot in range(500):
        at = saves.ARMY_BASE + slot * saves.ARMY_STRIDE
        if native[at + 4] != player:
            continue
        if struct.unpack_from("<h", native, at + 6)[0] == -1:
            continue
        x, y = struct.unpack_from("<hh", native, at)
        struct.pack_into("<H", occupancy, 2 * (y * 200 + x), 65535)
        for unit in range(10):
            struct.pack_into("<h", native, at + 6 + unit * 31, -1)
        book[slot * 16:(slot + 1) * 16] = bytes(16)
    survivors = [p for p in range(5) if struct.unpack_from(
        "<i", native, saves.PLAYER_BASE + p * saves.PLAYER_STRIDE)[0]]
    struct.pack_into("<ii", native, 147139, survivors[0], survivors[0])
    return replace(item, native_state=bytes(native),
                   world=replace(item.world, occupancy=bytes(occupancy)),
                   routes=tuple(r for r in item.routes if r["owner"] != player),
                   native_routes=None if item.native_routes is None else bytes(book))


def xl_snapshot():
    """Two humans, one AI, two closed seats, and independent entity numbers."""
    base = synthetic_snapshot()
    native = bytearray(base.native_state)
    for slot in range(5):
        at = saves.PLAYER_BASE + slot * saves.PLAYER_STRIDE
        native[at:at + saves.PLAYER_STRIDE] = bytes(saves.PLAYER_STRIDE)
        native[at + 4:at + 15] = bytes((0x86 + slot,)) + b"Ruler" + bytes(5)
        struct.pack_into("<i", native, at + 27, 1)
        struct.pack_into("<i", native, at + 39, 1)
        if XL_MASK & 1 << slot:
            struct.pack_into("<i", native, at, 1)
            struct.pack_into("<ii", native, at + 15, 13 * slot, 7 * slot)
            struct.pack_into("<iii", native, at + 23, 1, int(slot != 4), slot % 3)
            struct.pack_into("<i", native, at + 39, int(slot != 3))
    for slot in range(500):
        at = saves.ARMY_BASE + slot * saves.ARMY_STRIDE
        native[at:at + saves.ARMY_STRIDE] = bytes(saves.ARMY_STRIDE)
        for unit in range(10):
            struct.pack_into("<h", native, at + 6 + unit * 31, -1)
    occupancy = bytearray(b"\xff\xff" * 40000)
    for slot, owner, x, y in ((2, 0, 17, 26), (6, 3, 125, 128), (7, 4, 199, 198)):
        at = saves.ARMY_BASE + slot * saves.ARMY_STRIDE
        struct.pack_into("<hhB", native, at, x, y, owner)
        struct.pack_into("<hB", native, at + 6, 16, owner)
        struct.pack_into("<H", occupancy, 2 * (y * 200 + x), slot)
    # A hidden stack still occupies its cell. Its order belongs to seat five,
    # while its allocated army number is seven.
    army = saves.ARMY_BASE + 7 * saves.ARMY_STRIDE
    native[army + 720] = 1
    struct.pack_into("<i", native, army + 316, 1)
    struct.pack_into("<BBH", native, army + 320, 198, 198, 100)
    book = bytearray(8192)
    saves.ROUTE_ENTRY.pack_into(book, 7 * 16, 1, 4, 171, 184, 198, 198, 0, 0, 9, 0)
    struct.pack_into("<I", book, 8000, 9)
    route = dict(army_id=7, army_generation=9, owner=4, x=171, y=184, purpose="move")
    struct.pack_into("<ii", native, 147139, 4, 3)
    visibility = b"".join(bytes((slot + 1,)) * 5000 for slot in range(5))
    facts = b"(initial-fact)\n(misja -1)\n" + b"".join(
        f"(gameinfo gracz {slot} komputer {int(slot == 4)} inteligencja {slot % 3} chrzesc {int(slot != 3)})\n".encode("ascii")
        for slot in (0, 3, 4))
    return saves.SaveSnapshot(base.label, bytes(native),
                              replace(base.world, occupancy=bytes(occupancy), visibility=visibility),
                              facts, 13, XL_REVISION, (route,), bytes(book), participants=XL_MASK)


class LegacyRosterTests(unittest.TestCase):
    def test_legacy_serialization_is_byte_identical(self):
        item = synthetic_snapshot()
        for candidate, version, digest in (
                (item, 2, "b843911868e84819b46bc93b5e2d8e8ffe339010076faf6f375fcf051a8b9d8a"),
                (replace(item, routes=(), native_routes=bytes(8192)), 3,
                 "58b6ec91aed44a6d4e939512a313ac286c71f86636f17544830909c304df873a")):
            with self.subTest(version=version):
                encoded = saves.encode_save(candidate)
                self.assertEqual(struct.unpack_from("<I", encoded, 8)[0], version)
                self.assertEqual(hashlib.sha256(encoded).hexdigest(), digest)
                self.assertEqual(saves.decode_save(encoded), candidate)

    def test_legacy_eliminated_participant_may_omit_setup_fact(self):
        for live in (False, True):
            with self.subTest(live=live):
                item = synthetic_snapshot()
                item = replace(item, routes=(), native_routes=bytes(8192) if live else None)
                item = eliminate(item, 1)
                facts = b"".join(row for row in item.fac.splitlines(keepends=True)
                                 if b"gracz 1 " not in row)
                item = replace(item, fac=facts)
                self.assertEqual(saves.decode_save(saves.encode_save(item)), item)

    def test_controller_name_and_minimap_are_not_membership(self):
        # Model only documented field writes: defaults, a religious human,
        # Hide Minimap, and elimination. This is not a native execution.
        closed = bytearray(57)
        closed[4:15] = b"Same ruler\0"
        for offset, value in ((27, 1), (31, 0), (35, 1), (39, 1), (43, -1)):
            struct.pack_into("<i", closed, offset, value)
        closed[47:49] = b"\x01\x01"
        eliminated = bytearray(closed)
        struct.pack_into("<i", eliminated, 0, 1)   # Religious human selected.
        struct.pack_into("<i", eliminated, 23, 1)
        struct.pack_into("<i", eliminated, 23, 0)  # Native Hide Minimap.
        struct.pack_into("<i", eliminated, 0, 0)   # Native elimination.
        self.assertEqual(bytes(eliminated), bytes(closed))
        # With the setup fact absent, these preserved settings do not tell us
        # which history occurred. Fog and camera are mutable state, not a
        # declared starting-roster field in the old container.


class XLRosterTests(unittest.TestCase):
    def setUp(self):
        self.item = xl_snapshot()

    def test_sparse_roster_roundtrip_preserves_every_plane_and_seat_five_order(self):
        encoded = saves.encode_save(self.item)
        self.assertEqual(struct.unpack_from("<I", encoded, 8)[0], 4)
        self.assertEqual(saves.decode_save(encoded), self.item)
        size = struct.unpack_from("<I", encoded, 12)[0]
        header = json.loads(encoded[16:16 + size])
        self.assertEqual(header["participants"], XL_MASK)
        self.assertEqual(tuple(row["name"] for row in header["sections"]), saves.LIVE_SECTION_NAMES)
        self.assertEqual(self.item.native_routes[8004:], bytes(188))
        self.assertEqual(saves.native_route_summary(self.item.native_routes, self.item.native_state,
                                                    participants=XL_MASK), self.item.routes)

    def test_elimination_and_second_save_keep_original_participants(self):
        first = saves.decode_save(saves.encode_save(self.item))
        second = eliminate(first, 0)
        reopened = saves.decode_save(saves.encode_save(second))
        self.assertEqual(reopened.participants, XL_MASK)
        self.assertEqual(reopened.native_state, second.native_state)
        self.assertEqual(reopened.world.visibility, first.world.visibility)
        self.assertEqual(reopened.routes, first.routes)
        native = bytearray(reopened.native_state)
        # A later turn changes the turn field, not the starting roster.
        struct.pack_into("<H", native, 140022, 2)
        third = replace(reopened, native_state=bytes(native))
        self.assertEqual(saves.decode_save(saves.encode_save(third)), third)

    def test_eliminated_setup_fact_is_mandatory_for_new_revision(self):
        item = eliminate(self.item, 0)
        facts = b"".join(row for row in item.fac.splitlines(keepends=True) if b"gracz 0 " not in row)
        with self.assertRaisesRegex(ValueError, "participant"):
            saves.encode_save(replace(item, fac=facts))

    def test_mask_is_explicit_bounded_and_at_least_two_original_players(self):
        for mask in (None, False, True, 0, 1, 4, 32, -1, 25.0, "25"):
            with self.subTest(mask=mask), self.assertRaises(ValueError):
                saves.encode_save(replace(self.item, participants=mask))
        native = bytearray(self.item.native_state)
        for slot in (0, 3, 4):
            struct.pack_into("<i", native, saves.PLAYER_BASE + slot * saves.PLAYER_STRIDE + 27, 0)
        with self.assertRaisesRegex(ValueError, "human"):
            saves.encode_save(replace(self.item, native_state=bytes(native)))

    def test_late_game_may_have_one_active_player(self):
        item = eliminate(eliminate(self.item, 0), 4)
        self.assertEqual(saves.decode_save(saves.encode_save(item)), item)

    def test_all_26_starting_seat_sets_and_all_human_rosters(self):
        masks = [mask for mask in range(32) if mask.bit_count() >= 2]
        self.assertEqual(len(masks), 26)
        for mask in masks:
            seats = [slot for slot in range(5) if mask & 1 << slot]
            for all_human in (False, True):
                with self.subTest(mask=mask, all_human=all_human):
                    native = bytearray(self.item.native_state)
                    occupancy = bytearray(b"\xff\xff" * 40000)
                    for slot in range(500):
                        at = saves.ARMY_BASE + slot * saves.ARMY_STRIDE
                        native[at:at + saves.ARMY_STRIDE] = bytes(saves.ARMY_STRIDE)
                        for unit in range(10):
                            struct.pack_into("<h", native, at + 6 + unit * 31, -1)
                    facts = bytearray(b"(initial-fact)\n(misja -1)\n")
                    ai_religion = 1
                    for slot in range(5):
                        at = saves.PLAYER_BASE + slot * saves.PLAYER_STRIDE
                        struct.pack_into("<i", native, at, int(slot in seats))
                        if slot not in seats:
                            continue
                        human = int(all_human or slot == seats[-1])
                        religion = slot % 2 if human else ai_religion
                        if not human:
                            ai_religion ^= 1
                        struct.pack_into("<ii", native, at + 23, human, human)
                        struct.pack_into("<i", native, at + 31, slot % 3)
                        struct.pack_into("<i", native, at + 39, religion)
                        army = 7 * slot + 2
                        x, y = 5 + 30 * slot, 3 + 18 * slot
                        unit = saves.ARMY_BASE + army * saves.ARMY_STRIDE
                        struct.pack_into("<hhB", native, unit, x, y, slot)
                        struct.pack_into("<hB", native, unit + 6, 16, slot)
                        struct.pack_into("<H", occupancy, 2 * (y * 200 + x), army)
                        facts.extend(f"(gameinfo gracz {slot} komputer {1-human} inteligencja {slot%3} chrzesc {religion})\n".encode("ascii"))
                    struct.pack_into("<ii", native, 147139, seats[0], seats[-1])
                    item = replace(self.item, native_state=bytes(native),
                                   world=replace(self.item.world, occupancy=bytes(occupancy)),
                                   fac=bytes(facts), routes=(), native_routes=bytes(8192), participants=mask)
                    self.assertEqual(saves.decode_save(saves.encode_save(item)), item)

    def test_closed_players_cannot_be_active_or_have_facts(self):
        native = bytearray(self.item.native_state)
        struct.pack_into("<i", native, saves.PLAYER_BASE + saves.PLAYER_STRIDE, 1)
        with self.assertRaisesRegex(ValueError, "participant|closed"):
            saves.encode_save(replace(self.item, native_state=bytes(native)))
        for fact in (b"(gameinfo gracz 1 komputer 0 inteligencja 0 chrzesc 1)\n",
                     b"(schemat 1 4 1)\n", b"(zginal-zamek 1 4)\n"):
            with self.subTest(fact=fact), self.assertRaises(ValueError):
                saves.encode_save(replace(self.item, fac=self.item.fac + fact))
        native = bytearray(self.item.native_state)
        army = saves.ARMY_BASE + 2 * saves.ARMY_STRIDE
        native[army + 4] = native[army + 8] = 1
        with self.assertRaisesRegex(ValueError, "army owner is inactive"):
            saves.encode_save(replace(self.item, native_state=bytes(native)))

    def test_duplicate_or_conflicting_player_facts_fail(self):
        row = self.item.fac.splitlines(keepends=True)[-1]
        for facts in (self.item.fac + row,
                      self.item.fac.replace(b"gracz 4 komputer 1", b"gracz 4 komputer 0"),
                      self.item.fac.replace(b"inteligencja 1", b"inteligencja 2"),
                      self.item.fac.replace(b"gracz 4", b"gracz 5")):
            with self.subTest(facts=facts), self.assertRaises(ValueError):
                saves.encode_save(replace(self.item, fac=facts))

    def test_dead_participant_keeps_traps_and_empty_buildings(self):
        item = eliminate(self.item, 0)
        native = bytearray(item.native_state)
        building = saves.BUILDING_BASE + 9 * saves.BUILDING_STRIDE
        native[building:building + 5] = bytes((110, 117, 0, 0, 0))
        struct.pack_into("<h", native, building + 16, 0)
        for slot in range(12):
            struct.pack_into("<h", native, building + 18 + slot * 31, -1)
        cells = bytearray(item.world.occupancy)
        struct.pack_into("<H", cells, 2 * (117 * 200 + 110), 0x8000 | 9)
        traps = bytearray(item.world.traps)
        traps[0] = 1
        item = replace(item, native_state=bytes(native),
                       world=replace(item.world, occupancy=bytes(cells), traps=bytes(traps)),
                       fac=item.fac + b"(schemat 0 9 2)\n(zginal-zamek 0 9)\n")
        self.assertEqual(saves.decode_save(saves.encode_save(item)), item)
        struct.pack_into("<hB", native, building + 18, 17, 0)
        with self.assertRaisesRegex(ValueError, "inactive"):
            saves.encode_save(replace(item, native_state=bytes(native)))
        traps[0] = 2
        with self.assertRaisesRegex(ValueError, "participant"):
            saves.encode_save(replace(item, world=replace(item.world, traps=bytes(traps))))

    def test_turn_view_camera_name_and_controller_validation(self):
        for offset, form, value in ((147139, "<i", 1), (147143, "<i", 2),
                                    (saves.PLAYER_BASE + 4 * saves.PLAYER_STRIDE + 15, "<i", 200),
                                    (saves.PLAYER_BASE + 3 * saves.PLAYER_STRIDE + 27, "<i", 2),
                                    (saves.PLAYER_BASE + 3 * saves.PLAYER_STRIDE + 31, "<i", 3)):
            native = bytearray(self.item.native_state)
            struct.pack_into(form, native, offset, value)
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                saves.encode_save(replace(self.item, native_state=bytes(native)))
        native = bytearray(self.item.native_state)
        native[saves.PLAYER_BASE + 4:saves.PLAYER_BASE + 15] = b"X" * 11
        with self.assertRaisesRegex(ValueError, "name"):
            saves.encode_save(replace(self.item, native_state=bytes(native)))

    def test_route_owner_and_public_padding_are_checked(self):
        for owner in (1, 2, 5, 255):
            book = bytearray(self.item.native_routes)
            book[7 * 16 + 1] = owner
            with self.subTest(owner=owner), self.assertRaises(ValueError):
                saves.native_route_summary(bytes(book), self.item.native_state, participants=XL_MASK)
        native = bytearray(self.item.native_state)
        struct.pack_into("<i", native, saves.PLAYER_BASE + 4 * saves.PLAYER_STRIDE, 0)
        with self.assertRaisesRegex(ValueError, "inactive"):
            saves.native_route_summary(self.item.native_routes, bytes(native), participants=XL_MASK)
        for offset, payload in ((8184, struct.pack("<I", XL_MASK)), (8188, b"W2X1")):
            book = bytearray(self.item.native_routes)
            book[offset:offset + 4] = payload
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "padding"):
                saves.encode_save(replace(self.item, native_routes=bytes(book)))

    def test_versions_and_revisions_cannot_be_silently_exchanged(self):
        encoded = saves.encode_save(self.item)
        for operation in (lambda h: h.pop("participants"),
                          lambda h: h.update(generator_revision=generator.GENERATOR_REVISION),
                          lambda h: h.update(generator_revision="world200_xl_generator_future"),
                          lambda h: h.update(participants=True)):
            with self.subTest(operation=operation), self.assertRaises(ValueError):
                saves.decode_save(revise_header(encoded, operation))
        payload = bytearray(revise_header(encoded, lambda h: h.pop("participants"))[:-32])
        struct.pack_into("<I", payload, 8, 3)
        with self.assertRaises(ValueError):
            saves.decode_save(bytes(payload) + hashlib.sha256(payload).digest())
        for changes in (dict(participants=None), dict(native_routes=None),
                        dict(generator_revision=generator.GENERATOR_REVISION)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                saves.encode_save(replace(self.item, **changes))

    def test_five_seat_revision_is_not_routed_to_two_seat_generator(self):
        self.assertEqual(generator.XL_GENERATOR_REVISION, XL_REVISION)
        with self.assertRaises(ValueError):
            generator.generate_world(13, revision=XL_REVISION)

    def test_private_metadata_is_reserved_without_changing_public_routes(self):
        self.assertEqual(saves.XL_PRIVATE_PARTICIPANTS_OFFSET, 8192 - 8)
        self.assertEqual(saves.XL_PRIVATE_TAG_OFFSET, 8192 - 4)
        self.assertEqual(saves.XL_PRIVATE_TAG, b"W2X1")
        self.assertEqual(saves.XL_VERSION, 4)


if __name__ == "__main__":
    unittest.main()
