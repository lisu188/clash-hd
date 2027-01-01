"""Checked, position-independent hooks for the standard 1080p human map."""

import struct

from . import autoscout_native as native, battle_hd_complete_shortcuts as parent
from . import complete_center_backdrop as bg, map_shift_bar as bar, pe_extension as pe

GROUP = "adventure-map-autoscout"
RATIONALE = "Let the player assign whole armies to explore with one native order per step."
TURN_SITE = 0x40B0BB
STORE_EXIT = bytes.fromhex("8915 f8025200")
# autoscout.c uses no absolute fields. Its private scratch follows the artwork.
CODE_WINDOW, ART_WINDOW, STATE_BYTES = 0x40000, 0x4000, 0x24000
STATUS, TOGGLE, TURN, RESET, INVALIDATE, POINTER, EXECUTE, BEFORE, AFTER, TRAP, HINT = range(11)


class Overlay:
    """Append separate code and data sections. All transfers are image-relative."""

    def __init__(self, image):
        pe._identity(image, parent.CANDIDATE_SHA256, "Autoscout parent")
        self.image = image
        self.view = v = pe.inspect_pe(image)
        self.table = v.sections[-1].header_offset + 40
        pe._require(
            self.table + 80 <= v.headers_size and image[self.table : self.table + 80] == bytes(80),
            "no room for Autoscout headers",
        )
        self.code_va = v.image_base + v.image_size
        self.data_va = self.code_va + CODE_WINDOW
        self.text = bytearray()
        self.art = bytearray()
        self.symbols = {"scout_state": self.data_va + ART_WINDOW}
        self.hooks = []

    def data(self, name, payload):
        pe._require(
            name not in self.symbols and payload and len(self.art) + len(payload) <= ART_WINDOW,
            "invalid Shift bar data",
        )
        self.symbols[name] = self.data_va + len(self.art)
        self.art.extend(payload)
        return self.symbols[name]

    def code(self, name, body):
        pe._require(name not in self.symbols, "duplicate Autoscout entry")
        self.text.extend(b"\xcc" * (-len(self.text) % 16))
        address = self.code_va + len(self.text)
        blob = body(address)
        pe._require(type(blob) is bytes and blob, "empty Autoscout code")
        self.text.extend(blob)
        self.symbols[name] = address
        return address

    def edit(self, va, before, after, reason):
        rva = va - self.view.image_base
        offset = self.view.file_offset(rva, len(before))
        pe._require(
            len(after) >= 5 and after[0] == 0xE8 and after[5:] == b"\x90" * (len(after) - 5),
            "expected one relative call",
        )
        target = va + 5 + struct.unpack_from("<i", after, 1)[0]
        pe._require(self.code_va <= target < self.code_va + len(self.text), "invalid Autoscout entry")
        rel = pe.CodeRelocation(1, "rel32", target, reason)
        self.hooks.append(pe.HookPatch(offset, rva, va, before, after, reason, (rel,)))

    def build(self):
        v, image = self.view, self.image
        _, old = pe._old_relocations(image, v)
        # Re-emit the single displaced absolute store through the relocated EBP.
        remove = (TURN_SITE + 2 - v.image_base,)
        edits, added, _, _ = pe._prepare_hooks(
            image, v, self.hooks, remove, old, self.code_va, len(self.text)
        )
        pe._require(not added, "unexpected absolute Autoscout reference")
        fields = sorted(set(old) - set(remove))
        reloc = pe._relocation_blocks(fields)
        start = pe._align(len(self.text), 4)
        code = bytes(self.text).ljust(start, b"\xcc") + reloc
        rx = pe._align(len(code), v.file_alignment)
        rw = pe._align(len(self.art), v.file_alignment)
        total = ART_WINDOW + STATE_BYTES
        pe._require(rx <= CODE_WINDOW and 0 < rw <= ART_WINDOW, "Autoscout section overflow")
        output = bytearray(image)
        for edit in edits:
            output[edit.offset : edit.offset + len(edit.old)] = edit.new

        def write(offset, content, why, rva=None):
            location = offset if rva is None else rva
            edits.append(
                pe.ByteEdit(
                    offset,
                    location,
                    v.image_base + location,
                    image[offset : offset + len(content)],
                    content,
                    why,
                )
            )
            output[offset : offset + len(content)] = content

        for i, (name, virtual, rva, size, payload, flags) in enumerate(
            (
                (b".scout", CODE_WINDOW, v.image_size, rx, code, pe.RX_CODE),
                (b".scstate", total, v.image_size + CODE_WINDOW, rw, self.art, 0xC0000040),
            )
        ):
            section = struct.pack("<8sIIIIIIHHI", name, virtual, rva, size, len(output), 0, 0, 0, 0, flags)
            write(self.table + i * 40, section, "Describe the Autoscout section")
            write(
                len(output),
                bytes(payload).ljust(size, b"\0"),
                (
                    "Add scout code and relocation blocks"
                    if not i
                    else "Add Shift artwork and reserve private state"
                ),
                rva,
            )
        opt = v.optional_offset
        (initialized,) = struct.unpack_from("<I", image, opt + 8)
        write(v.pe_offset + 6, struct.pack("<H", len(v.sections) + 2), "Count both scout sections")
        write(
            opt + 4,
            struct.pack("<II", v.size_of_code + rx, initialized + rw),
            "Account for both file-backed ranges",
        )
        write(
            opt + 56,
            struct.pack("<I", v.image_size + CODE_WINDOW + pe._align(total, v.section_alignment)),
            "Include the zero-filled, non-executable scout workspace",
        )
        write(
            opt + 136, struct.pack("<II", v.image_size + start, len(reloc)), "Move the reviewed HIGHLOW table"
        )
        final = bytes(output)
        check = pe.inspect_pe(final)
        pe._require(
            sorted(pe._old_relocations(final, check)[1]) == fields, "Autoscout relocation replay differs"
        )
        return final, edits


# Values are offsets in PUSHAD's saved register frame. Every tail transfer
# first restores the original registers, flags and stack arguments.
EAX, EDX, EBX = 28, 20, 16


def _dispatch(a, state, entry, event, saved=EAX):
    a.emit(f"ff7424{saved:02x} 6a{event:02x} 55")
    a.ref("8d85", state)
    a.emit("50")
    a.native(entry)
    a.emit("83c410")


def install(plan):
    """Reuse the game callbacks without editing any global dispatcher."""
    state = plan.symbols["scout_state"]
    entry = plan.code("scout", lambda _: native.TEXT) + native.ENTRIES["dispatch"]

    def action(event):
        def emit(base):
            a = bg._Code(base)
            a.save()
            _dispatch(a, state, entry, event)
            a.emit("8944241c 619d c3")
            return a.finish()

        return emit

    status = plan.code("status", action(STATUS))
    toggle = plan.code("toggle", action(TOGGLE))
    hint = plan.code("hint", action(HINT))
    bar.install(plan, status, toggle, hint)

    def start(base):
        a = bg._Code(base)
        a.save()
        # At human loop entry the player notices have returned. Restore
        # the exit flag once, before the live loop's first iteration.
        a.ref("8995", 0x5202F8)
        _dispatch(a, state, entry, TURN)
        a.emit("619d c3")
        return a.finish()

    target = plan.code("human_turn", start)
    plan.edit(
        TURN_SITE,
        STORE_EXIT,
        bg._branch(TURN_SITE, target) + b"\x90",
        "Run once after human turn notices and before the first normal command.",
    )

    def observe(site, dest, event, reason, *, reg=EAX, second=None, after=False):
        def adapter(base):
            a = bg._Code(base)
            if after:
                a.native(dest)
            a.save()
            if site == 0x40B67B:
                # A cancelled/failed in-game reload can re-enter PlayGame
                # without replacing anything. A successful load has its own site.
                a.ref("8d85", 0x40BACA)
                a.emit("39442438")
                a.branch("0f84", "restore")
            if event == RESET:
                a.store(plan.symbols["shift_bar_state"], 3)
                a.store(plan.symbols["shift_bar_state"] + bar.HINT, 0)
            _dispatch(a, state, entry, event, reg)
            if second is not None:
                _dispatch(a, state, entry, event, second)
            a.label("restore")
            a.emit("619d")
            if after:
                a.emit("c3")
            else:
                a.native(dest, 0xE9)
            return a.finish()

        target = plan.code("observe_%x" % site, adapter)
        plan.edit(site, bg._branch(site, dest), bg._branch(site, target), reason)

    observe(0x40B67B, 0x4476A0, RESET, "Start a fresh map without assignments.")
    observe(0x44468D, 0x40D330, RESET, "Reset assignments only after the native restore succeeds.")
    observe(0x40F663, 0x40F900, INVALIDATE, "Forget any prior occupant of a newly allocated army slot.")
    for site in (0x40F74C, 0x40F835):
        observe(site, 0x452250, POINTER, "Release scouting when a stack is removed.")
    observe(0x4550F6, 0x454ED0, POINTER, "Release scouting when an army changes hands.")
    observe(0x422DA3, 0x454F50, POINTER, "Forget the receiving army after a whole merge.")
    observe(0x423224, 0x454F50, POINTER, "Invalidate both armies after a partial transfer.", second=EBX)
    observe(0x4124F7, 0x454F50, POINTER, "Invalidate a changed army after capture.")
    observe(0x41035B, 0x411420, EXECUTE, "Respect manual movement, including directional and road orders.")
    observe(0x409B62, 0x41AD20, INVALIDATE, "Respect an army attack.")
    observe(0x409749, 0x41B7D0, INVALIDATE, "Respect a building attack.")
    observe(0x41D331, 0x43E500, INVALIDATE, "Return the builder to manual control on construction.")
    observe(0x42B5C1, 0x4101E0, INVALIDATE, "Return the trap setter to manual control.")
    observe(0x443D8E, 0x440250, POINTER, "Return the digger to manual control.", reg=EDX)
    observe(0x4440FA, 0x40FEC0, POINTER, "Respect a successful manual Hide order.")
    observe(0x4104D7, 0x444150, BEFORE, "Stop on contact before the first debit.", after=True)
    observe(0x410B41, 0x444150, AFTER, "Yield after a forced encounter during a move.", after=True)
    observe(0x410AF7, 0x42B770, TRAP, "Leave a triggered trap to the game.", after=True)
