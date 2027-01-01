"""Skip only the two human turn announcements when one human is active."""

from . import pe_extension as pe
from .complete_center_backdrop import _Code
from .complete_center_battle_info import _branch

SOURCE = "src/patcher/solo_turns.py"
GROUP = "single-player-turns"
RATIONALE = "Return control without a turn announcement when only one human is playing."
MAP_CALL, MAP_PICTURE = 0x40AC1A, 0x40A820
BATTLE_CALL, BATTLE_CARD = 0x42E4B2, 0x42D730
GAME, CURRENT = 0x5202E4, 0x5202EC
MOUSE, SPRITE = 0x544CD8, 0x545150
RANDOM, RELEASE = 0x415DF0, 0x4609D0
SET_SPRITE, HIDE, CENTER, SHOW = 0x460D80, 0x460F90, 0x460AF0, 0x460EA0


def _solo(a):
    """Return ZF set only if the incoming player is the sole active human."""
    a.label("solo")
    a.ref("8bb5", GAME)                   # ESI = loaded game
    a.emit("85f6")
    a.branch("0f84", "invalid")
    a.ref("8bbd", CURRENT)                # EDI = incoming player
    a.emit("81c6 f8220200 31c9 31db")     # first record, index and human count
    a.label("player")
    a.emit("8b06 85c0")                   # inactive slots may retain a human flag
    a.branch("0f84", "next")
    a.emit("83f801")
    a.branch("0f85", "invalid")
    a.emit("8b461b 85c0")                 # controller at +27, not the setting at +23
    a.branch("0f84", "next")
    a.emit("83f801")
    a.branch("0f85", "invalid")
    a.emit("39f9")                        # any other human requires a handoff
    a.branch("0f85", "invalid")
    a.emit("43")
    a.label("next")
    a.emit("81c6 8f050000 41 83f905")     # five records of 0x58f bytes each
    a.branch("0f82", "player")
    a.emit("83fb01 c3")
    a.label("invalid")
    a.emit("31c0 40 c3")                  # ZF clear


def emit(base):
    """Use relative calls and the relocated module base, with no global input hook."""
    a = _Code(base)
    calls = []
    for name, site, target in (("map", MAP_CALL, MAP_PICTURE), ("battle", BATTLE_CALL, BATTLE_CARD)):
        calls.append((site, _branch(site, target), base + len(a.code), f"skip the solo {name} turn prompt"))
        a.save()
        a.branch("e8", "solo")
        a.branch("0f84", name)
        a.emit("619d")
        a.native(target, 0xE9)            # original arguments and return PC for shared games
        a.label(name)
        if site == MAP_CALL:
            # The picture normally consumes a draw even though it doesn't affect game rules.
            a.emit("b801000000 ba07000000")
            a.native(RANDOM)
        else:
            a.ref("8b95", SPRITE)
            a.ref("8d85", MOUSE)
            a.native(SET_SPRITE)
        a.ref("8d85", MOUSE)
        a.emit("31d2")
        a.native(RELEASE)                 # drain a held button, never wait for a new press
        if site == BATTLE_CALL:
            a.ref("8d85", MOUSE)
            a.native(HIDE)
            # Reuse the installed dialog's center. Complete HD and Framed differ.
            a.ref("8b9d", 0x42DA33)
            a.ref("8b95", 0x42DA38)
            a.ref("8d85", MOUSE)
            a.native(CENTER)
            a.ref("8d85", MOUSE)
            a.native(SHOW)
        a.emit("619dc3")                  # both callers keep EDI live
    _solo(a)
    return a.finish(), calls


def install(image, base, limit):
    """Install in reserved, file-backed RX storage of a verified HD predecessor."""
    view = pe.inspect_pe(image)
    code, calls = emit(base)
    pe._require(base + len(code) <= limit, "solo turn code exceeds reservation")
    pos = view.file_offset(0x42DA32 - view.image_base, 10)
    pe._require(image[pos:pos+10:5] == b"\xbb\xba", "battle center instructions differ")
    rva = base - view.image_base
    hooks = [pe.HookPatch(view.file_offset(rva, len(code)), rva, base, bytes(len(code)), code, RATIONALE)]
    for site, old, target, purpose in calls:
        rva = site - view.image_base
        hooks.append(pe.HookPatch(view.file_offset(rva, len(old)), rva, site, old, _branch(site, target),
                                  purpose, (pe.CodeRelocation(1, "rel32", target, purpose),)))
    _, fields = pe._old_relocations(image, view)
    edits, added, _, removed = pe._prepare_hooks(image, view, hooks, (), fields, base, len(code))
    pe._require(not added and not removed, "unexpected turn relocation")
    result = bytearray(image)
    for edit in edits:
        result[edit.offset:edit.offset + len(edit.old)] = edit.new
    return bytes(result), edits
