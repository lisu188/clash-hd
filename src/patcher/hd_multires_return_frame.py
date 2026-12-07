"""Repaint the ordinary map frame after releasing a centered modal canvas."""
from __future__ import annotations

import struct

MAP_REDRAW = 0x40AD40
RETURN_SITE = 0x4224B7
NATIVE_FLAG = 0x526E84
NATIVE_COMPARE = bytes.fromhex("833d846e520000")


def emit(bundle, owner, pe, clip, canvas, layout):
    """Append a guarded repaint entry immediately after the immutable slots adapter."""
    state = owner["state_va"]
    entries = owner["base_candidate"]["entry_vas"]
    painter, presenter = entries["draw_frame"], entries["frame_presentation.present_frame_bands"]
    pe._require(owner["modal_state_offsets"] == canvas.STATE, "owned canvas state layout differs")
    asm = clip._Assembler(bundle.base_va)
    asm.code.extend(bundle.code)
    asm.relocations.extend(bundle.relocations)
    entry = asm.base + len(asm.code)

    def transfer(opcode, va, purpose):
        asm.emit(opcode)
        pos = len(asm.code)
        asm.relocations.append(clip.Relocation(pos, "rel32", va, purpose))
        asm.u32(va - asm.base - pos - 4)

    def require_word(address, purpose, value):
        asm.emit("833d")
        asm.absolute(address, purpose)
        asm.emit(f"{value:02x}")
        asm.branch("0f85", "resume")

    asm.emit("9c60")  # Preserve the original caller's registers and flags.
    # try_leave resets leave_status on every invocation. It sets success only
    # after checking the original owner thread, both heaps, and root stack,
    # restoring the physical map, and destroying the owned native canvas.
    for field in ("leave_status", "phase", "fault", "native", "owner_tid"):
        require_word(state + canvas.STATE[field], "released modal " + field, int(field == "leave_status"))
    asm.emit("813d")
    asm.absolute(clip.RENDER_HOOK_GLOBAL, "render owner global")
    asm.absolute(MAP_REDRAW, "ordinary map redraw owner")
    asm.branch("0f85", "resume")
    require_word(clip.POST_TILE_CALLBACK_GLOBAL, "post-tile callback", 0)
    require_word(clip.LOWER_ROW_OWNER_GLOBAL, "lower-row owner", 0)
    # draw_frame validates the source-owned FRAME table and exact map surface
    # dimensions, memory vtable and pixel pointer before issuing any sprite call.
    transfer("e8", painter, "repaint map frame bands and footer")
    asm.emit("83f801")
    asm.branch("0f85", "resume")
    transfer("e8", presenter, "publish four ordinary map bands after a successful repaint")
    after_present = asm.base + len(asm.code)
    asm.label("resume")
    asm.emit("619d")
    # Replay the displaced CMP to produce the original EFLAGS for the
    # following native conditional branch. No register or caller stack changes.
    asm.emit("833d")
    asm.absolute(NATIVE_FLAG, "native post-redraw flag")
    asm.emit("00")
    transfer("e9", RETURN_SITE + len(NATIVE_COMPARE), "resume native castle return branch")
    pointer = asm.base + len(asm.code)
    asm.absolute(entry, "post-redraw continuation pointer")
    contract = dict(entry_va=entry, pointer_va=pointer, draw_frame_va=painter, present_bands_va=presenter,
                    native_redraw_va=MAP_REDRAW, handoff_va=RETURN_SITE, after_present_va=after_present,
                    frame_bands_inclusive=[list(rect.as_tuple()) for rect in layout.frame_bands])
    return asm.finish(), tuple(asm.relocations), contract


def install_handoff(image, contract, pe, *, stage):
    """Redirect the native continuation using its existing absolute operand fixup."""
    view = pe.inspect_pe(image)
    handoff, entry = contract["handoff_va"], contract["entry_va"]
    source, target = handoff - view.image_base, entry - view.image_base
    for name, rva in ((b"AUTO", source), (b".hdslots", target),
                      (b".hdslots", contract["pointer_va"] - view.image_base),
                      (b".hdcode", contract["draw_frame_va"] - view.image_base),
                      (b".hdcode", contract["present_bands_va"] - view.image_base)):
        pe._require(any(s.name.rstrip(b"\0") == name and s.rva <= rva < s.rva + s.raw_size
                        and s.characteristics == pe.RX_CODE for s in view.sections),
                    "frame repaint endpoint is outside its expected RX section")
    offset = view.file_offset(source, len(NATIVE_COMPARE))
    old = NATIVE_COMPARE
    new = b"\xff\x25" + struct.pack("<I", contract["pointer_va"]) + b"\x90"
    pe._require(image[offset:offset + len(old)] == old, "native map return comparison differs")
    # Both seven-byte instructions have a HIGHLOW operand at +2. The new
    # absolute indirect JMP uses a relocated pointer in the same RX section.
    _, fields = pe._old_relocations(image, view)
    pe._require([f for f in fields if f < source + len(old) and source < f + 4] == [source + 2]
                and contract["pointer_va"] - view.image_base in fields, "return pointer fixups differ")
    pointer_offset = view.file_offset(contract["pointer_va"] - view.image_base, 4)
    pe._require(struct.unpack_from("<I", image, pointer_offset)[0] == entry, "repaint entry pointer differs")
    edit = pe.ByteEdit(offset, source, handoff, old, new, "restore map borders after owned castle release")
    result = image[:offset] + new + image[offset + len(old):]
    return result, dict(contract, group="modal-return-frame", stage=stage, input_sha256=pe._sha(image),
                        output_sha256=pe._sha(result), patch_records=[edit.metadata()])
