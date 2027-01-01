"""Add letter aliases to the two adventure-map scroll loops only."""

from . import pe_extension as pe
from .complete_center_battle_info import _branch

SOURCE = "src/patcher/map_wasd.py"
GROUP = "adventure-map-wasd"
RATIONALE = "Read WASD alongside the arrows during map play and army movement."
KEY_DOWN = 0x461570
# Direction, DirectInput letter, ordinary map CALL, army animation CALL.
DIRECTIONS = (
    ("left", 0x1E, 0x407D74, 0x40FEFB),
    ("right", 0x20, 0x407DB9, 0x40FF3F),
    ("up", 0x11, 0x407E07, 0x40FF65),
    ("down", 0x1F, 0x407E4C, 0x40FF82),
)


def emit(base):
    """Emit one relative helper per direction, shared by both scroll loops."""
    code = bytearray()
    calls = []
    for direction, letter, ordinary, moving in DIRECTIONS:
        entry = base + len(code)
        # EAX holds the arrow scan code. The native reader returns 0 or 1.
        # Return a pressed arrow immediately so holding both keys pans once.
        # On a miss EAX is zero, so setting AL supplies the entire letter code.
        code.extend(_branch(entry, KEY_DOWN))
        code.extend(bytes.fromhex("85c0 7507 b0") + bytes([letter]))
        code.extend(_branch(base + len(code), KEY_DOWN, 0xE9))
        code.append(0xC3)
        for va in (ordinary, moving):
            calls.append((va, _branch(va, KEY_DOWN), entry, f"scroll {direction} with arrow or WASD"))
    return bytes(code), calls


def install(image, base, limit):
    """Use a reserved, zero-filled part of an authenticated HD code section."""
    view = pe.inspect_pe(image)
    code, calls = emit(base)
    pe._require(base + len(code) <= limit, "WASD helpers exceed reserved code")
    rva = base - view.image_base
    hooks = [pe.HookPatch(view.file_offset(rva, len(code)), rva, base, bytes(len(code)), code, RATIONALE)]
    for va, old, target, purpose in calls:
        rva = va - view.image_base
        hooks.append(pe.HookPatch(view.file_offset(rva, len(old)), rva, va, old, _branch(va, target),
                                  purpose, (pe.CodeRelocation(1, "rel32", target, purpose),)))
    _, fields = pe._old_relocations(image, view)
    edits, added, _, removed = pe._prepare_hooks(image, view, hooks, (), fields, base, len(code))
    pe._require(not added and not removed, "unexpected WASD relocation")
    output = bytearray(image)
    for edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    return bytes(output), edits
