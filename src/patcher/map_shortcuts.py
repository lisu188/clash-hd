"""Plain adventure-map keys share the human turn's input and menu decision."""

from . import complete_center_backdrop as bg, map_end_turn as end, pe_extension as pe

SOURCE = "src/patcher/map_shortcuts.py"
GROUP = "adventure-map-shortcuts"
RATIONALE = "Dispatch one unmodified human-map command per press through the game's own controls."
TAB, B, N, SPACE, F5, F9 = 0x0F, 0x30, 0x31, 0x39, 0x3F, 0x43
COMMANDS = (end.E, TAB, SPACE, N, B, F5, F9)
BUTTONS, RENDER_DEVICE = 0x544D04, 0x511230
GAME, PLAYER, SELECTED = 0x5202E4, 0x5202EC, 0x511B58
CENTER, HAS_BUILDER = 0x40FAD0, 0x411AB0
WIDGETS = {TAB: (0x511D75, 0x409DF0), N: (0x511DAA, 0x409F00), B: (0x511E14, 0x40A0E0)}
DIALOGS = {F5: (0x51207A, bg.ACTIONS[0]), F9: (0x5120A2, bg.ACTIONS[1])}
MENU_DISPATCH = 0x40EBF4


def _available(a, reject):
    end._require_map(a, reject)
    a.ref("f685", BUTTONS)
    a.emit("03")                                  # let a real mouse click win
    a.branch("0f85", reject)


def _sample(a, state, complete):
    # The single state byte carries BLOCKED, UP, READY, ARMED or a pending
    # scan code. Only the human pump arms it. A dialog, bad read or chord
    # blocks it until a new release. Preserve taps over a second redraw poll.
    a.save()
    a.ref("8db5", state)
    a.emit("31c9 85c0")                           # default to BLOCKED
    a.branch("0f88", "store")
    _available(a, "store")
    a.emit("31d2")
    for scan in COMMANDS:
        # Count pressed command keys in DH and keep their scan code in DL.
        # EBX+34h points at DirectInput's 256-byte array.
        a.emit(f"f643{0x34 + scan:02x}80 7404 fec6 b2{scan:02x}")
    a.emit("8a06 84f6")                           # AL = prior state
    a.branch("0f84", "up")
    a.emit("80fe01")
    a.branch("0f85", "store")
    a.emit(f"3c{end.ARMED:02x}")
    a.branch("0f84", "modifiers")
    a.emit("38d0")                                # same pending key only
    a.branch("0f85", "store")
    a.label("modifiers")
    a.emit("31c0")
    for modifier in end.MODIFIERS:
        a.emit("0a83")
        a.u32(0x34 + modifier)
    a.emit("a880")
    a.branch("0f85", "store")
    a.emit("88d1")
    a.branch("e9", "store")
    a.label("up")
    a.emit(f"88c1 84c9 7502 b1{end.UP:02x}")
    a.label("store")
    a.emit("880e 619d")
    if complete:
        a.native(end.controls.KEY_CODE, 0xE9)     # existing failed-read cleanup
    else:
        a.emit("3d1e000780 c3")                   # native Framed input-lost comparison


def _selection(a):
    # EDI points at game data. A stale selection must never enter the
    # unchecked native center routine or the construction loop.
    a.ref("8b85", SELECTED)
    a.emit("3df4010000")                          # unsigned index < 500
    a.branch("0f83", "done")
    a.emit("69d0d5020000 8d9417e63e0200")        # record at +23ee6h, stride 725
    a.ref("8b9d", PLAYER)
    a.emit("385a04")
    a.branch("0f85", "done")
    a.emit("66837a06ff")
    a.branch("0f84", "done")
    for load, extent in (("0fb71a", 0x222E0), ("0fb75a02", 0x222E4)):
        a.emit(load + " 3b9f")
        a.u32(extent)
        a.branch("0f83", "done")
    a.emit(f"80f9{B:02x}")
    a.branch("0f84", "builder")
    a.emit("8b6c2408")                            # restore caller EBP from PUSHAD
    a.native(CENTER)
    a.branch("e9", "done")
    a.label("builder")
    a.emit("55 8b6c240c")                         # keep the module base across the check
    a.native(HAS_BUILDER)
    a.emit("5d 85c0")
    a.branch("0f84", "done")
    a.branch("e9", "build")


def _building(a):
    # Next Building falls through to a nonmatching record after its 100th
    # miss. Check for any eligible record before letting it cycle the cursor.
    a.label("find")
    a.ref("8b95", PLAYER)
    a.emit("8d87eac60700 b964000000")
    a.label("scan")
    a.emit("80780404")                            # kind 0..3
    a.branch("0f83", "advance")
    a.emit("66837810ff")                          # active record
    a.branch("0f84", "advance")
    a.emit("385002")                              # owned by the current player
    a.branch("0f84", "building")
    a.label("advance")
    a.emit("05d3010000 49")                       # next 467-byte record
    a.branch("0f85", "scan")
    a.branch("e9", "done")


def _actions(a):
    for key, name in ((TAB, "unit"), (N, "building"), (B, "build")):
        widget, action = WIDGETS[key]
        a.label(name)
        a.ref("8d85", widget)
        a.ref("8d95", action)
        a.emit("395020")                          # widget must still own that callback
        a.branch("0f85", "done")
        a.ref("8b95", bg.MAP)
        a.ref("8995", RENDER_DEVICE)              # same target as the native widget poll
        a.emit("8b6c2408")
        a.native(action)
        a.branch("e9", "done")

    for key, name in ((F5, "save"), (F9, "load")):
        slot, callback = DIALOGS[key]
        a.label(name)
        a.ref("8d85", callback)
        a.ref("3985", slot)
        a.branch("0f85", "done")
        a.branch("e9", "dialog")
    a.label("dialog")
    # Recreate the native menu frame at its resource switch. [ESP+4]=0
    # keeps the turn open. [ESP+8] is the callback used by both the shaded
    # overlay and the return path, including the pending-load check.
    a.emit("8944241c 619d 535152565755 6a00 50 6a00 6a00")
    a.native(MENU_DISPATCH, 0xE9)


def emit(base, state, *, complete):
    a = bg._Code(base)
    _sample(a, state, complete)
    a.label("pump")
    a.save()
    a.ref("8db5", state)
    a.emit(f"803e{end.READY:02x} 7503 c606{end.ARMED:02x}")
    a.emit("619d")
    a.native(end.PUMP, 0xE9)

    a.label("map")
    a.save()
    a.ref("8db5", state)
    a.emit("8a0e c60600")                         # disarm before any nested poll
    _available(a, "menu")
    a.emit("84c9")
    a.branch("0f84", "menu")
    a.emit(f"80f9{end.ARMED:02x}")
    a.branch("0f87", "command")
    a.emit(f"c606{end.READY:02x}")
    a.label("menu")
    a.emit("619d")
    a.native(end.MENU, 0xE9)
    a.label("command")
    a.emit(f"80f9{end.E:02x}")
    a.branch("0f84", "end")
    a.ref("8bbd", GAME)
    a.emit("85ff")
    a.branch("0f84", "done")
    a.ref("83bd", bg.MAP)
    a.emit("00")
    a.branch("0f84", "done")
    for key, name in ((TAB, "unit"), (N, "find"), (F5, "save"), (F9, "load"), (B, "selection")):
        a.emit(f"80f9{key:02x}")
        a.branch("0f84", name)
    a.emit(f"80f9{SPACE:02x}")
    a.branch("0f85", "done")
    a.label("selection")
    _selection(a)
    _building(a)
    _actions(a)
    a.label("done")
    a.emit("619d b801000000 c3")
    a.label("end")
    a.emit("619d 31c0 c3")

    code = a.finish()
    pe._require(len(code) <= 1024 and not a.relocations, "unexpected shortcut extent or relocation")
    key_site = end.controls.KEY_RESULT
    old = bg._branch(key_site, end.controls.KEY_CODE) if complete else bytes.fromhex("3d1e000780")
    return code, (
        (key_site, old, base, "Latch one fresh shortcut during human map input."),
        (end.PUMP_CALL, bg._branch(end.PUMP_CALL, end.PUMP), a.address("pump"), "Arm at the human map pump."),
        (end.MENU_CALL, bg._branch(end.MENU_CALL, end.MENU), a.address("map"), RATIONALE),
    )


def install(image, digest, *, base, limit, state, previous, complete):
    """Replace the three End Turn calls on a verified predecessor, preserving their original bodies."""
    pe._identity(image, digest, "map shortcuts predecessor")
    view = pe.inspect_pe(image)
    code, calls = emit(base, state, complete=complete)
    prior, old_calls = end.emit(previous, state, complete=complete)
    pe._require(base + len(code) <= limit and view.image_base == bg.BASE,
                "map shortcuts exceed their code reservation")

    def require(va, expected):
        offset = view.file_offset(va - view.image_base, len(expected))
        pe._require(image[offset:offset + len(expected)] == expected, f"map control changed at {va:#x}")

    require(previous, prior)
    for widget, target in WIDGETS.values():
        require(widget + 32, target.to_bytes(4, "little"))
    for slot, target in DIALOGS.values():
        require(slot, target.to_bytes(4, "little"))
    # Validate the frame shape, the menu callback and both normal exits.
    require(end.MENU, bytes.fromhex("53515256575583ec10"))
    require(MENU_DISPATCH, bytes.fromhex("b8a017460039c00f84df000000"))
    require(0x40EC38, bytes.fromhex("7404ff542408"))
    require(0x40EC6E, bytes.fromhex("837c2404000f846afcffff"))
    require(0x40E8E3, bytes.fromhex("b80100000083c4105d5f5e5a595bc3"))

    rva = base - view.image_base
    hooks = [pe.HookPatch(view.file_offset(rva, len(code)), rva, base, bytes(len(code)), code, RATIONALE)]
    for (site, old, target, purpose), (prev_site, orig, prev_target, _) in zip(calls, old_calls, strict=True):
        pe._require((site, old) == (prev_site, orig), "keyboard call inventory differs")
        rva = site - view.image_base
        hooks.append(pe.HookPatch(view.file_offset(rva, 5), rva, site, bg._branch(site, prev_target),
                                  bg._branch(site, target), purpose,
                                  (pe.CodeRelocation(1, "rel32", target, purpose),)))
    _, fields = pe._old_relocations(image, view)
    edits, added, _, removed = pe._prepare_hooks(image, view, hooks, (), fields, base, len(code))
    pe._require(not added and not removed, "unexpected shortcut relocation")
    output = bytearray(image)
    for edit in edits:
        output[edit.offset:edit.offset + len(edit.old)] = edit.new
    return bytes(output), edits
