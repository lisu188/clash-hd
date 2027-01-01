"""Handle a fresh, unmodified E at the human adventure map's End Turn decision."""

from . import complete_center_backdrop as bg, complete_center_controls as controls, pe_extension as pe

SOURCE = "src/patcher/map_end_turn.py"
GROUP = "adventure-map-end-turn"
RATIONALE = "End one human map turn with E using the same loop exit as the menu."
PUMP_CALL, PUMP = 0x40B0CF, 0x4605D0
MENU_CALL, MENU = 0x40B0E5, 0x40E8B0
DISABLED = 0x545140
E = 0x12
MODIFIERS = (0x1D, 0x9D, 0x2A, 0x36, 0x38, 0xB8, 0xDB, 0xDC)  # Ctrl, Shift, Alt, Windows
BLOCKED, UP, READY, ARMED, PRESSED = range(5)


def _require_map(a, reject):
    a.check(DISABLED, 0, reject)
    a.ref("8d95", bg.MAP_OWNER)
    a.ref("3995", bg.RENDERER)
    a.branch("0f85", reject)


def emit(base, state, *, complete):
    """Track E only between the human map's input pump and its menu decision."""
    a = bg._Code(base)
    # Observe the keyboard HRESULT before either version retries acquisition.
    # A failed read is never a release. Only an up sample seen by the human
    # map can arm the next down sample. Check ownership both here and at
    # dispatch: the game can close a dialog without another keyboard read.
    a.save()
    a.ref("8db5", state)                       # ESI = private, zero-initialized byte
    a.emit("31c9 85c0")                        # CL = blocked unless we accept the read
    a.branch("0f88", "sample")
    _require_map(a, "sample")
    # Both the explicit pump and the redraw may read the keyboard. Latch
    # a valid tap across all successful map reads up to this frame's menu.
    a.emit(f"803e{PRESSED:02x}")
    a.branch("0f84", "pressed")
    a.emit(f"f643{0x34 + E:02x}80")           # EBX + 0x34 is the device's 256-key buffer
    a.branch("0f84", "up")
    a.emit(f"803e{ARMED:02x}")
    a.branch("0f85", "sample")
    a.emit("31c0")
    for modifier in MODIFIERS:
        a.emit("0a83")                          # OR AL, [EBX + keyboard + scan code]
        a.u32(0x34 + modifier)
    a.emit("a880")
    a.branch("0f85", "sample")
    a.label("pressed")
    a.emit(f"b1{PRESSED:02x}")
    a.branch("e9", "sample")
    a.label("up")
    a.emit("8a0e 84c9")                        # repeated up reads preserve READY and ARMED
    a.branch("0f85", "sample")
    a.emit(f"b1{UP:02x}")
    a.label("sample")
    a.emit("880e 619d")
    if complete:
        old = bg._branch(controls.KEY_RESULT, controls.KEY_CODE)
        a.native(controls.KEY_CODE, 0xE9)        # existing failed-read cleanup and sign test
    else:
        old = bytes.fromhex("3d1e000780")
        a.code.extend(old)                      # native Framed input-lost comparison
        a.emit("c3")

    # The top menu can continue to use the map renderer. Open the window
    # for E only when the human turn loop calls its own input pump.
    a.label("pump")
    a.save()
    a.ref("8db5", state)
    a.emit(f"803e{READY:02x}")
    a.branch("0f85", "native_pump")
    a.emit(f"c606{ARMED:02x}")
    a.label("native_pump")
    a.emit("619d")
    a.native(PUMP, 0xE9)

    # This call belongs to the human turn loop alone. Return zero exactly
    # where the caller tests the menu result. Leave all turn bookkeeping,
    # encounters, save names and the tactical command loop to the game.
    a.label("map")
    a.save()
    a.ref("8db5", state)
    a.emit(f"8a06 c606{BLOCKED:02x}")           # consume even if the map is blocked
    _require_map(a, "menu")
    a.emit(f"3c{PRESSED:02x}")
    a.branch("0f84", "end")
    a.emit("84c0")
    a.branch("0f84", "menu")
    a.emit(f"c606{READY:02x}")                  # close the window before running the menu
    a.label("menu")
    a.emit("619d")
    a.native(MENU, 0xE9)
    a.label("end")
    a.emit("619d 31c0 c3")
    return a.finish(), (
        (controls.KEY_RESULT, old, base, "Track E edges without modifying the keyboard buffer."),
        (PUMP_CALL, bg._branch(PUMP_CALL, PUMP), a.address("pump"), "Arm E during human map polling only."),
        (MENU_CALL, bg._branch(MENU_CALL, MENU), a.address("map"), RATIONALE),
    )


def install_complete(image, base, limit, state):
    """Install in reserved space of an authenticated Complete HD predecessor."""
    view = pe.inspect_pe(image)
    code, calls = emit(base, state, complete=True)
    pe._require(base + len(code) <= limit, "End Turn code exceeds reservation")
    rva = base - view.image_base
    hooks = [pe.HookPatch(view.file_offset(rva, len(code)), rva, base, bytes(len(code)), code, RATIONALE)]
    for va, old, target, purpose in calls:
        rva = va - view.image_base
        hooks.append(pe.HookPatch(view.file_offset(rva, len(old)), rva, va, old, bg._branch(va, target),
                                  purpose, (pe.CodeRelocation(1, "rel32", target, purpose),)))
    _, fields = pe._old_relocations(image, view)
    edits, added, _, removed = pe._prepare_hooks(image, view, hooks, (), fields, base, len(code))
    pe._require(not added and not removed, "unexpected End Turn relocation")
    output = bytearray(image)
    for edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    return bytes(output), edits
