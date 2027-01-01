"""HD-only World200 container and shared validation of Standard and XL saves.

Recovered fixed-record offsets follow the documented DAT gameData layout.
Expanded buffers are authoritative; embedded native map/fog/occupancy/trap bytes
are retained compatibility data. The dedicated loader reconstructs native fact
handles. Live v3 snapshots retain the engine's exact packed route descriptors
while v2 reference saves retain their original format. FAC framing and known
references are checked, not arbitrary CLIPS semantics or gameplay validity.
Version 4 records the original XL participants independently of activity and
FAC history. The preceding two-player revisions keep their original rules.
Native FACs retain events and deferred retraction facts, so their site/event
facts are not required to equal the current terrain or construction state.
"""
from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import tempfile
from types import MappingProxyType

from .model import NATIVE_STATE_BYTES, WorldBuffers, WorldLayout
from .generator import GENERATOR_REVISION, REVISIONS, XL_GENERATOR_REVISION

MAGIC = b"CLHD200\0"
VERSION = 2
LIVE_VERSION = 3
XL_VERSION = 4
# Transport only, in the final two reserved route DWORDs of the private slot.
# Public route padding stays zero; v4 carries membership in its JSON header.
XL_PRIVATE_TAG = b"W2X1"
XL_PRIVATE_PARTICIPANTS_OFFSET = 8184
XL_PRIVATE_TAG_OFFSET = 8188
MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_HEADER_BYTES = 128 * 1024
MAX_FAC_BYTES = 4 * 1024 * 1024
PREFIX = struct.Struct("<8sII")
SECTION_NAMES = ("label", "native_state", "terrain", "occupancy", "traps", "visibility", "fac")
LIVE_SECTION_NAMES = SECTION_NAMES + ("native_routes",)
ROUTE_KEYS = {"army_id", "army_generation", "owner", "x", "y", "purpose"}
PLAYER_BASE, PLAYER_STRIDE = 140024, 1423
ARMY_BASE, ARMY_STRIDE = 147174, 725
BUILDING_BASE, BUILDING_STRIDE = 509674, 467
ROUTE_ENTRY = struct.Struct("<8BII")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _uint(value: object, maximum: int, name: str) -> None:
    _require(type(value) is int and 0 <= value <= maximum, "invalid " + name)


def _json(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _participant_slots(mask: int) -> tuple[int, ...]:
    _require(type(mask) is int and 0 <= mask < 32 and mask.bit_count() >= 2,
             "participants must name two to five original seats")
    return tuple(slot for slot in range(5) if mask & 1 << slot)


def _native_records(native: bytes, world: WorldBuffers, *,
                    participant_mask: int | None = None, mission: int = -1) -> tuple[dict, dict, dict, dict]:
    """Check recovered references without claiming complete native validation."""
    _require(type(native) is bytes and len(native) == NATIVE_STATE_BYTES, "native state size differs")
    layout = world.layout
    i32 = lambda p: struct.unpack_from("<i", native, p)[0]
    i16 = lambda p: struct.unpack_from("<h", native, p)[0]
    _require((i32(140000), i32(140004)) == (layout.width, layout.height), "native dimensions differ")
    _require(i32(140017) == mission, "native mission differs from expected type")
    _require(0 <= i32(140008) < layout.width and 0 <= i32(140012) < layout.height,
             "native camera is outside map")
    original = (0, 1) if participant_mask is None else _participant_slots(participant_mask)
    players, participants = {}, {}
    for slot in range(5):
        p = PLAYER_BASE + PLAYER_STRIDE * slot
        active = i32(p)
        _require(active in (0, 1), "invalid active-player flag")
        if participant_mask is not None:
            _require(b"\0" in native[p + 4:p + 15], "unterminated native player name")
        if slot in original:
            mode, intelligence, religion = i32(p + 27), i32(p + 31), i32(p + 39)
            _require(mode in (0, 1) and intelligence in range(3) and religion in (0, 1), "invalid player fields")
            # Defeat changes activity, not the fixed human/AI participant roles.
            if participant_mask is None:
                _require(mode == 1 - slot, "world200 requires player zero human and player one AI")
            else:
                _require(i32(p + 23) in (0, 1), "invalid player minimap flag")
                _require(0 <= i32(p + 15) < layout.width and 0 <= i32(p + 19) < layout.height,
                         f"player {slot} camera is outside map")
            participants[slot] = (mode, intelligence, religion)
        if active:
            _require(slot in participants, "world200 supports player slots 0 and 1" if participant_mask is None
                     else "active player is outside original participants")
            _require(0 <= i32(p + 15) < layout.width and 0 <= i32(p + 19) < layout.height,
                     f"player {slot} camera is outside map")
            players[slot] = participants[slot]
    if participant_mask is None:
        _require(players and set(players) <= {0, 1}, "world200 supports player slots 0 and 1")
    else:
        _require(bool(players), "save has no active player")
        _require(any(fields[0] for fields in participants.values()), "original roster requires a human")
    _require(i32(147139) in players and i32(147143) in players, "turn/view owner is inactive")
    expected = [0xFFFF] * layout.cell_count

    def units(p: int, count: int, owner: int, *, packed: bool) -> bool:
        empty, found = False, False
        for n in range(count):
            at = p + 31 * n
            kind = i16(at)
            if kind == -1:
                empty = True
            else:
                _require(0 <= kind <= 40, "invalid native unit kind")
                _require(not (packed and empty), "unpacked army unit sequence")
                _require(native[at + 2] == owner, "unit owner differs from entity")
                found = True
        return found

    def footprint(x: int, y: int, size: int, value: int) -> None:
        _require(0 <= x <= layout.width - size and 0 <= y <= layout.height - size,
                 "entity footprint is outside map")
        for row in range(y, y + size):
            for col in range(x, x + size):
                index = row * layout.width + col
                _require(expected[index] == 0xFFFF, "entity footprints overlap")
                expected[index] = value

    armies = {}
    for slot in range(500):
        p = ARMY_BASE + ARMY_STRIDE * slot
        active = any(i16(p + 6 + 31 * n) != -1 for n in range(10))
        if not active:
            continue
        # Native entity coordinates are screen X then Y. The expanded bank
        # is row-major Y*width+X; native terrain/map files are X-major instead.
        x, y, owner = i16(p), i16(p + 2), native[p + 4]
        _require(owner in players, "army owner is inactive")
        units(p + 6, 10, owner, packed=True)
        _require(0 <= x < layout.width and 0 <= y < layout.height, "army is outside map")
        count = i32(p + 316)
        _require(0 <= count <= 100, "queued native path exceeds 100 waypoints")
        for n in range(count):
            col, row, _ = struct.unpack_from("<BBH", native, p + 320 + n * 4)
            _require(col < layout.width and row < layout.height, "native waypoint is outside world")
        _require(native[p + 720] in (0, 1), "invalid hidden-army flag")
        # Native Unit_Hide changes visibility, not spatial occupancy. Hidden
        # enemy stacks are still found through the occupancy map by movement.
        footprint(x, y, 1, slot)
        armies[slot] = owner
    buildings = {}
    for slot in range(100):
        p = BUILDING_BASE + BUILDING_STRIDE * slot
        kind = struct.unpack_from("<b", native, p + 4)[0]
        if kind == -1 or i16(p + 16) == -1:
            continue
        _require(kind in (0, 1, 2, 3), "unsupported building footprint class")
        owner = native[p + 2]
        # Defeat can leave an empty type-zero building owned by the eliminated
        # participant. Ownership must remain bounded without inventing cleanup.
        _require(owner in participants, "building owner is outside supported participants")
        # 0043EB50 counts all twelve independent garrison positions. Recruitment
        # and a siege can leave empty positions before surviving defenders.
        occupied = units(p + 18, 12, owner, packed=False)
        if participant_mask is not None:
            _require(owner in players or (kind == 0 and not occupied),
                     "inactive participant retains a castle or garrison")
        footprint(native[p], native[p + 1], 2 if kind in (1, 2) else 1, slot | 0x8000)
        buildings[slot] = owner
    actual = struct.unpack("<" + str(layout.cell_count) + "H", world.occupancy)
    _require(all(a == b for a, b in zip(expected, actual)), "occupancy differs from active entity footprints")
    # Native defeat clears the active flag without clearing historical traps.
    mask = sum(1 << p for p in participants)
    _require(all(not value & ~mask for value in world.traps), "trap references an unsupported participant")
    for terrain, overlay, road, _, _ in struct.iter_unpack("<HHHII", world.terrain):
        _require(terrain < 1024 and (overlay == 65535 or overlay < 1024)
                 and (road == 65535 or road < 1024), "terrain sprite reference exceeds recovered table")
    port_x, port_y = i32(586374), i32(586378)
    _require(port_x == -1 or (0 <= port_x < layout.width and 0 <= port_y < layout.height),
             "port reference is outside map")
    return players, participants, armies, buildings


def _fac_forms(data: bytes) -> list[list[str]]:
    _require(type(data) is bytes and 0 < len(data) <= MAX_FAC_BYTES and b"\0" not in data,
             "FAC is empty, oversized, or contains NUL")
    # Strings and comments are tokens, so parentheses inside them are inert.
    text = data.decode("latin1")
    pattern = re.compile(r';[^\r\n]*|"(?:\\[\s\S]|[^"\\])*"|[()]|[^\s();"]+|\s+')
    depth, position, forms, current = 0, 0, [], []
    for match in pattern.finditer(text):
        _require(match.start() == position, "malformed FAC string")
        position = match.end()
        token = match.group()
        if token.isspace() or token.startswith(";"):
            continue
        if token == "(":
            depth += 1
            _require(depth <= 64, "FAC nesting exceeds bound")
            if depth == 1:
                current = []
            else:
                current.append("(")
        elif token == ")":
            _require(depth > 0, "unmatched FAC close")
            depth -= 1
            if depth == 0:
                _require(bool(current), "empty FAC form")
                forms.append(current)
            else:
                current.append(")")
        else:
            _require(depth > 0, "FAC text outside a form")
            current.append(token)
    _require(position == len(text) and depth == 0, "truncated FAC form or string")
    return forms


def _validate_fac(forms: list[list[str]], layout: WorldLayout, players: dict, participants: dict, *,
                  original_roster: bool = False, standard_mission: int | None = None) -> None:
    mission = -1 if standard_mission is None else standard_mission
    mission_form = ["misja", str(mission)]
    _require(forms.count(["initial-fact"]) == 1, "FAC requires one initial fact")
    _require(forms.count(mission_form) == 1, f"FAC requires one matching mission fact ({mission})")
    expected_players = {slot: ["gameinfo", "gracz", str(slot), "komputer", str(1 - fields[0]),
                              "inteligencja", str(fields[1]), "chrzesc", str(fields[2])]
                        for slot, fields in participants.items()}
    def number(token: str, limit: int) -> int:
        _require(re.fullmatch(r"0|[1-9][0-9]*", token) is not None, "noncanonical FAC reference")
        value = int(token)
        _require(value < limit, "FAC reference outside bounds")
        return value
    seen_players = set()
    for form in forms:
        name = form[0]
        if name == "gameinfo":
            _require(len(form) == 9, "malformed FAC player reference")
            slot = number(form[2], 5 if original_roster else 2)
            _require(slot in expected_players, "FAC player is outside original participants")
            if original_roster:
                _require(slot not in seen_players, "duplicate FAC participant")
            _require(form == expected_players[slot], "FAC players differ from native state")
            seen_players.add(slot)
        elif name in ("zamek_place", "swiatynia", "skarb", "pulapka") or (
                standard_mission is not None and name == "port"):
            _require(len(form) == 3, "malformed FAC site reference")
            number(form[1], layout.width); number(form[2], layout.height)
        elif name == "zamek":
            _require(len(form) == 4 and form[1:3] == ["w", "budowie"], "malformed FAC construction reference")
            number(form[3], 100)
        elif name == "zbudowano":
            _require(len(form) == 3 and form[1] == "zamek", "malformed FAC building reference")
            number(form[2], 100)
        elif name == "schemat":
            _require(len(form) == 4, "malformed FAC scheme reference")
            owner = number(form[1], 5 if original_roster else 2)
            _require(owner in participants, "FAC scheme owner is outside original participants")
            number(form[2], 100)
            _require(form[3] in ("1", "2", "3"), "FAC scheme is outside native range")
        elif original_roster and name == "zginal-zamek":
            _require(len(form) == 3, "malformed FAC destroyed-building reference")
            _require(number(form[1], 5) in participants, "FAC event owner is outside original participants")
            number(form[2], 100)
        elif standard_mission is not None and name == "wyznaczony":
            _require(len(form) == 4 and form[1] in ("gracz", "zamek")
                     and mission >= 0 and form[3] == str(mission), "invalid FAC mission target")
            if form[1] == "gracz":
                _require(number(form[2], 5) in participants, "FAC mission target is not a participant")
            else:
                number(form[2], 100)
        elif standard_mission is not None and name == "usunieto":
            _require(len(form) == 3 and form[1] == "armie", "malformed FAC removed-army reference")
            number(form[2], 500)
        elif name in ("initial-fact", "misja"):
            _require(form == (["initial-fact"] if name == "initial-fact" else mission_form), "unsupported FAC mission")
    _require(set(participants if original_roster else players) <= seen_players,
             "FAC omits an original participant" if original_roster else "FAC omits an active player")
    # Rules_Log asserts events; native saves can contain both construction and
    # completion events for one completed castle. Site removal likewise asserts
    # a separate (kasuj ...) fact. Defeat does not retract initial gameinfo.
    # The native engine can enable duplicate facts, so repeated site events
    # are preserved too. Validating current-state equivalence or uniqueness
    # here would invent a rules-engine settlement guarantee. Fresh generated
    # scenarios have a separate exact FAC/content check in generator.validate_fac.


def validate_standard(native: bytes, fac: bytes) -> None:
    """Check a fixed-size Standard state (after its 16-byte label) and its facts."""
    _require(type(native) is bytes and len(native) == NATIVE_STATE_BYTES, "Standard state size differs")
    width, height = struct.unpack_from("<II", native, 140000)
    mission, = struct.unpack_from("<i", native, 140017)
    _require(1 <= width <= 100 and 1 <= height <= 100 and -1 <= mission <= 19,
             "invalid Standard dimensions or mission")
    forms = _fac_forms(fac)
    # Standard has no XL participant tag. Initial gameinfo facts can outlive
    # a player's defeat. Never infer these seats from the current active flags.
    mask = 0
    for form in forms:
        if form[0] == "gameinfo":
            _require(len(form) == 9 and form[2] in ("0", "1", "2", "3", "4"), "malformed FAC player reference")
            mask |= 1 << int(form[2])

    def plane(start: int, size: int) -> bytes:
        # Native DAT planes always use the full X-major stride, even for
        # a 50×50 mission. Only cells inside this map belong to its state.
        return b"".join(native[i:i + size] for y in range(height) for x in range(width)
                        for i in (start + (100 * x + y) * size,))

    layout = WorldLayout(width, height)
    # The record checker never reads visibility. Do not treat unused bits
    # of the fixed-size native fog buffer as public XL visibility padding.
    world = WorldBuffers(layout, plane(0, 14), plane(556374, 2), plane(576374, 1),
                         bytes(layout.visibility_size))
    players, participants, _, _ = _native_records(native, world, participant_mask=mask, mission=mission)
    _validate_fac(forms, layout, players, participants, original_roster=True, standard_mission=mission)


def native_route_summary(book: bytes, native: bytes, *, participants: int | None = None) -> tuple[dict, ...]:
    """Validate the game-side continuation descriptors and project their goals.

    The route book preserves the exact native order kind, approach, bridge
    flag, target identity and last generation, including after orders expire.
    A building target may have disappeared while its army was moving. Native
    replanning checks that identity before issuing another segment.
    """
    from .native_routes import ARMIES, BUILDING, LEGACY_QUEUE, NEAR_BUILDING, PORT, ROUTE_BYTES, TILE

    _require(type(book) is bytes and len(book) == ROUTE_BYTES, "invalid native route book size")
    _require(type(native) is bytes and len(native) == NATIVE_STATE_BYTES, "native state size differs")
    owners = (0, 1) if participants is None else _participant_slots(participants)
    end = ARMIES * ROUTE_ENTRY.size
    counter, = struct.unpack_from("<I", book, end)
    _require(not any(book[end + 4:]), "nonzero native route book padding")
    generations = set()
    routes = []
    for slot in range(ARMIES):
        fields = ROUTE_ENTRY.unpack_from(book, slot * ROUTE_ENTRY.size)
        if not any(fields):
            continue
        mode, owner, x, y, hx, hy, bridges, reserved, generation, target = fields
        _require(TILE <= mode <= PORT and bridges <= 1 and reserved == 0,
                 "invalid native route mode or flags")
        _require(max(x, y, hx, hy) < 200, "native route outside world")
        _require(target < 100 if mode in (BUILDING, NEAR_BUILDING) else target == 0,
                 "invalid native route target")
        _require(0 < generation <= counter and generation not in generations,
                 "invalid native route generation")
        generations.add(generation)
        army = ARMY_BASE + slot * ARMY_STRIDE
        _require(owner in owners and owner == native[army + 4] and
                 0 <= struct.unpack_from("<h", native, army + 6)[0] <= 40,
                 "native route references an inactive or differently owned army")
        if participants is not None:
            _require(struct.unpack_from("<i", native, PLAYER_BASE + owner * PLAYER_STRIDE)[0] == 1,
                     "native route owner is inactive")
        count, = struct.unpack_from("<i", native, army + 316)
        _require(0 <= count <= 100 and (hx, hy) == struct.unpack_from("<BB", native, army + 320),
                 "native route handoff differs from its queue")
        if not count:
            _require((hx, hy) == struct.unpack_from("<hh", native, army)
                     and struct.unpack_from("<I", native, army + 716)[0] == LEGACY_QUEUE,
                     "empty route queue lacks a matching legacy handoff")
        routes.append(dict(army_id=slot, army_generation=generation,
                           owner=owner, x=x, y=y, purpose="move"))
    return tuple(routes)


@dataclass(frozen=True)
class SaveSnapshot:
    label: bytes
    native_state: bytes
    world: WorldBuffers
    fac: bytes
    seed: int
    generator_revision: str = GENERATOR_REVISION
    routes: tuple[Mapping[str, int | str], ...] = ()
    native_routes: bytes | None = None
    participants: int | None = None

    def __post_init__(self) -> None:
        _require(self.native_routes is None or type(self.native_routes) is bytes,
                 "native route bytes must be immutable")
        _require(type(self.routes) is tuple and len(self.routes) <= 500, "invalid route collection")
        frozen = []
        for route in self.routes:
            _require(type(route) in (dict, MappingProxyType), "invalid route record")
            copied = dict(route)
            _require(set(copied) == ROUTE_KEYS and all(type(key) is str for key in copied), "route keys differ")
            _require(all(type(value) in (int, str) for value in copied.values()),
                     "route fields must be immutable integer or string scalars")
            frozen.append(MappingProxyType(copied))
        object.__setattr__(self, "routes", tuple(frozen))


def validate_snapshot(snapshot: SaveSnapshot) -> None:
    _require(isinstance(snapshot, SaveSnapshot), "expected SaveSnapshot")
    _require(type(snapshot.label) is bytes and len(snapshot.label) == 16, "label must contain exactly 16 bytes")
    _require(isinstance(snapshot.world, WorldBuffers), "expected WorldBuffers")
    world = snapshot.world
    _require((world.layout.width, world.layout.height) == (200, 200), "HD save requires a 200x200 world")
    WorldBuffers(world.layout, world.terrain, world.occupancy, world.traps, world.visibility)
    _uint(snapshot.seed, 0xFFFFFFFF, "seed")
    _require(type(snapshot.generator_revision) is str and snapshot.generator_revision in (*REVISIONS, XL_GENERATOR_REVISION),
             "unsupported generator revision. A newer Clash HD made this save")
    original_roster = snapshot.generator_revision == XL_GENERATOR_REVISION
    if original_roster:
        _participant_slots(snapshot.participants)
        _require(snapshot.native_routes is not None, "XL saves require the live native route book")
    else:
        _require(snapshot.participants is None, "legacy saves cannot carry XL participants")
    players, participants, armies, _ = _native_records(snapshot.native_state, world,
                                                      participant_mask=snapshot.participants)
    _validate_fac(_fac_forms(snapshot.fac), world.layout, players, participants, original_roster=original_roster)
    _require(type(snapshot.routes) is tuple and len(snapshot.routes) <= 500, "invalid route collection")
    seen = set()
    for route in snapshot.routes:
        _require(type(route) is MappingProxyType and set(route) == ROUTE_KEYS, "route keys differ")
        for key, maximum in (("army_id", 499), ("army_generation", 0xFFFFFFFF), ("owner", 4), ("x", 199), ("y", 199)):
            _uint(route[key], maximum, "route " + key)
        _require(route["purpose"] == "move", "unsupported route purpose")
        _require(armies.get(route["army_id"]) == route["owner"], "route references an inactive or differently owned army")
        _require(route["army_id"] not in seen, "duplicate army route")
        seen.add(route["army_id"])
    if snapshot.native_routes is not None:
        projected = native_route_summary(snapshot.native_routes, snapshot.native_state,
                                         participants=snapshot.participants)
        _require(projected == snapshot.routes, "route metadata differs from the native route book")


def encode_save(snapshot: SaveSnapshot) -> bytes:
    validate_snapshot(snapshot)
    world = snapshot.world
    sections = (snapshot.label, snapshot.native_state, world.terrain, world.occupancy,
                world.traps, world.visibility, snapshot.fac)
    names, version = SECTION_NAMES, VERSION
    if snapshot.native_routes is not None:
        names, version = LIVE_SECTION_NAMES, LIVE_VERSION
        sections += (snapshot.native_routes,)
    if snapshot.participants is not None:
        version = XL_VERSION
    table, offset = [], 0
    for name, section in zip(names, sections):
        table.append({"name": name, "offset": offset, "size": len(section)})
        offset += len(section)
    fields = {"width": 200, "height": 200, "seed": snapshot.seed,
              "generator_revision": snapshot.generator_revision,
              "routes": [dict(route) for route in snapshot.routes], "sections": table}
    if version == XL_VERSION:
        fields["participants"] = snapshot.participants
    header = _json(fields)
    _require(len(header) <= MAX_HEADER_BYTES, "save header exceeds bound")
    payload = PREFIX.pack(MAGIC, version, len(header)) + header + b"".join(sections)
    _require(len(payload) + 32 <= MAX_FILE_BYTES, "save exceeds bound")
    return payload + hashlib.sha256(payload).digest()


def decode_save(data: bytes) -> SaveSnapshot:
    _require(type(data) is bytes and PREFIX.size + 32 < len(data) <= MAX_FILE_BYTES, "invalid save size")
    magic, version, header_size = PREFIX.unpack_from(data)
    _require(magic == MAGIC and version in (VERSION, LIVE_VERSION, XL_VERSION), "unsupported HD save magic or version")
    names = SECTION_NAMES if version == VERSION else LIVE_SECTION_NAMES
    _require(0 < header_size <= MAX_HEADER_BYTES and PREFIX.size + header_size < len(data) - 32, "invalid save header length")
    _require(hashlib.sha256(data[:-32]).digest() == data[-32:], "save digest differs")
    raw_header = data[PREFIX.size:PREFIX.size + header_size]
    try:
        header = json.loads(raw_header)
        _require(_json(header) == raw_header, "save header is not canonical")
    except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError) as error:
        raise ValueError("malformed save header") from error
    keys = {"width", "height", "seed", "generator_revision", "routes", "sections"}
    if version == XL_VERSION:
        keys.add("participants")
    _require(type(header) is dict and set(header) == keys, "save header keys differ")
    _require((version == XL_VERSION) == (header["generator_revision"] == XL_GENERATOR_REVISION),
             "save version and generator revision differ")
    _require(type(header["width"]) is type(header["height"]) is int and (header["width"], header["height"]) == (200, 200), "unsupported save dimensions")
    _require(type(header["sections"]) is list and len(header["sections"]) == len(names), "save section count differs")
    start, offset, sections = PREFIX.size + header_size, 0, {}
    for expected_name, row in zip(names, header["sections"]):
        _require(type(row) is dict and set(row) == {"name", "offset", "size"}, "section keys differ")
        _require(row["name"] == expected_name and type(row["offset"]) is int and row["offset"] == offset, "save sections are not contiguous or ordered")
        _uint(row["size"], MAX_FILE_BYTES, "section size")
        end = offset + row["size"]
        _require(start + end <= len(data) - 32, "save section exceeds payload")
        sections[expected_name] = data[start + offset:start + end]
        offset = end
    _require(start + offset == len(data) - 32, "unexpected save payload suffix")
    _require(type(header["routes"]) is list, "invalid route collection")
    world = WorldBuffers(WorldLayout(200, 200), *(sections[name] for name in ("terrain", "occupancy", "traps", "visibility")))
    snapshot = SaveSnapshot(sections["label"], sections["native_state"], world, sections["fac"],
                            header["seed"], header["generator_revision"], tuple(header["routes"]),
                            sections.get("native_routes"), header.get("participants"))
    validate_snapshot(snapshot)
    return snapshot


def _checked_path(path: str | os.PathLike) -> Path:
    path = Path(os.path.abspath(os.fspath(path)))
    _require(path.suffix.lower() == ".chdsav", "HD save path must end in .chdsav")
    for item in reversed((path, *path.parents)):
        try:
            info = item.lstat()
        except FileNotFoundError:
            _require(item == path, "save parent does not exist")
            continue
        _require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                 "save paths cannot contain links or reparse points")
        _require(stat.S_ISREG(info.st_mode) if item == path else stat.S_ISDIR(info.st_mode), "save path has wrong file type")
    return path


def _identity(path: Path):
    try:
        info = path.lstat()
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
    except FileNotFoundError:
        return None


def load_save(path: str | os.PathLike) -> SaveSnapshot:
    path = _checked_path(path)
    before = _identity(path)
    _require(before is not None and before[2] <= MAX_FILE_BYTES, "save missing or exceeds bound")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        info = os.fstat(handle.fileno())
        _require((info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns) == before, "save changed before read")
        data = handle.read(MAX_FILE_BYTES + 1)
        _checked_path(path)
        _require(_identity(path) == before, "save changed during read")
    return decode_save(data)


class SaveDestinationChanged(ValueError):
    """The caller's previously observed destination can no longer be replaced."""


_UNCHECKED = object()


def save_atomic(path: str | os.PathLike, snapshot: SaveSnapshot, *,
                expected_identity=_UNCHECKED) -> None:
    """Stage and fsync a complete bundle, then atomically replace one file.

    An optional (device, inode, size, mtime_ns) tuple pins an earlier read.
    Explicit None expects an absent file. Checks detect observed path changes.
    Hostile processes racing ancestor replacement remain outside this contract.
    """
    data = encode_save(snapshot)
    path = _checked_path(path)
    previous = _identity(path)
    if expected_identity is not _UNCHECKED and previous != expected_identity:
        raise SaveDestinationChanged("save destination changed before staging")
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        _checked_path(path)
        if _identity(path) != previous:
            raise SaveDestinationChanged("save destination changed during staging")
        os.replace(temporary, path)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)
