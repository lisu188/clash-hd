"""Alternate two independent Standard or XL save pairs in one native session.

Before exit from the current match, preflight reads the complete row and
freezes its marker. After cleanup the loader requires exactly that generation
and both checksums again. It restores the checked snapshot from memory and
holds the facts file against changes through the original parser's close.
"""
from __future__ import annotations

import hashlib

from . import native_start as start, xl_files, xl_layout, xl_slots
from .native_start import (_Body, _hook, LABEL_BYTES, LAYOUT_TAGS, PLAYER_BASE,
                           PLAYER_STRIDE, SLOT_BYTES)
from .patch_plan import FIXED_BYTES, GAME_BYTES, GAME_DATA, ROUTES, ROUTE_BYTES, PatchPlan
from .persistence import MAX_FAC_BYTES, XL_PRIVATE_TAG
from .xl_slots import DAT_BYTES, MARKER_BYTES

MAGIC, MODE, SLOT, GENERATION, SIZE, CHECKSUM, FAC_SIZE, FAC_CRC, COMMIT = range(16, 52, 4)
SEEN_BYTES = MARKER_BYTES + 1
STAGE = "complete-hd-map-keys-1920x1080-xl-pairs-validation"
IMAGE_SHA256 = "0376933c93e3c97f500f9464520c6590b0b7b89941a7795931ead2257b0bfe95"


def _set(a: _Body, field: int, value: int):
    a.ptr("c705", field)
    a.u32(value)


def _same(a: _Body, first: int, second: int, count: int, fail="fail"):
    a.ptr("be", first)
    a.ptr("bf", second)
    a.imm("b9", count // 4)
    a.emit("f3a7")
    a.branch("0f85", fail)


def _crc(a: _Body, s, buffer: int, count: int, *, variable=False):
    a.ptr("b8", buffer)
    if variable:
        a.ptr("8b0d", count)
    else:
        a.imm("b9", count)
    a.transfer(s["xl_crc32"])


def _size(a: _Body):
    """Select the serialized length into EBX from EDX=layout."""
    a.imm("bb", DAT_BYTES)
    a.emit("85d2 7405")
    a.imm("bb", SLOT_BYTES)


def _read_marker(a: _Body, s):
    """EAX=row, EDX=mode, ECX=bank. Return 1, missing=2, or invalid=0."""
    buf = s["xl_seen"]
    a.emit("60 fc")
    a.checked(s["xl_paths"])
    a.ptr("b8", s["xl_path_marker"])
    a.ptr("ba", buf)
    a.imm("bb", MARKER_BYTES)
    a.transfer(s["xl_read"])
    a.emit("83f8ff")
    a.branch("0f84", "absent")
    a.imm("3d", MARKER_BYTES)
    a.branch("0f85", "fail")
    a.ptr("813d", buf + MAGIC)
    a.code.extend(xl_slots.MAGIC)
    a.branch("0f85", "fail")
    a.ptr("a1", buf + SLOT)
    a.emit("3b44241c")
    a.branch("0f85", "fail")
    a.emit("8b542414")
    a.ptr("3915", buf + MODE)
    a.branch("0f85", "fail")
    a.ptr("a1", buf + GENERATION)
    a.emit("83e001 39c8")
    a.branch("0f85", "fail")
    _size(a)
    a.ptr("391d", buf + SIZE)
    a.branch("0f85", "fail")
    a.ptr("a1", buf + FAC_SIZE)
    a.emit("48")
    a.imm("3d", MAX_FAC_BYTES - 1)
    a.branch("0f87", "fail")
    _crc(a, s, buf, COMMIT)
    a.ptr("3b05", buf + COMMIT)
    a.branch("0f85", "fail")
    a.emit("61 b801000000 c3")
    a.label("absent")
    a.emit("61 b802000000 c3")
    a.label("fail")
    a.emit("61 31c0 c3")


def _select(a: _Body, s):
    """Newest complete marker for EAX=row and EDX=mode. Never guess on I/O errors."""
    buf, best = s["xl_seen"], s["xl_marker"]
    a.emit("60 fc 31ed 31c9")
    a.label("again")
    a.emit("8b44241c")
    a.checked(s["xl_read_marker"])
    a.emit("83f802")
    a.branch("0f84", "next")
    a.emit("85ed")
    a.branch("0f84", "keep")
    a.ptr("a1", buf + GENERATION)
    a.ptr("3b05", best + GENERATION)
    a.branch("0f82", "next")
    a.label("keep")
    a.emit("51")
    a.ptr("be", buf)
    a.ptr("bf", best)
    a.copy(MARKER_BYTES)
    a.emit("59 bd01000000")
    a.label("next")
    a.emit("41 83f902")
    a.branch("0f82", "again")
    a.emit("85ed")
    a.branch("0f84", "empty")
    a.emit("8b44241c")
    a.ptr("8b0d", best + GENERATION)
    a.emit("83e101")
    a.checked(s["xl_paths"])
    a.emit("61 b801000000 c3")
    a.label("empty")
    a.emit("61 b802000000 c3")
    a.label("fail")
    a.emit("61 31c0 c3")


def _records(a: _Body, s):
    """EAX=layout. Verify dimensions, owners, cameras and the XL roster."""
    a.emit("60 fc 89c7")
    a.ptr("be", s["xl_binary"] + LABEL_BYTES)
    a.emit("85ff")
    a.branch("0f85", "xl")
    for offset in (140000, 140004):
        a.imm("8b86", offset)
        a.emit("48 83f863")
        a.branch("0f87", "fail")
    a.imm("8b86", 140017)
    a.emit("40 83f814")
    a.branch("0f87", "fail")
    a.emit("bb1f000000")
    a.branch("e9", "owners")
    a.label("xl")
    a.emit("83ff01")
    a.branch("0f85", "fail")
    for offset, value in ((140000, 200), (140004, 200), (140017, -1)):
        a.imm("81be", offset)
        a.u32(value)
        a.branch("0f85", "fail")
    a.imm("8b86", SLOT_BYTES - LABEL_BYTES - 4)
    a.emit("3d")
    a.code.extend(XL_PRIVATE_TAG)
    a.branch("0f84", "roster")
    for tag in (bytes(4), *LAYOUT_TAGS.values()):
        a.emit("3d")
        a.code.extend(tag)
        a.branch("0f84", "legacy")
    a.branch("e9", "fail")
    a.label("legacy")
    for offset, value in ((-8, 0), (PLAYER_BASE + 27, 1), (PLAYER_BASE + PLAYER_STRIDE + 27, 0)):
        a.imm("83be", offset if offset >= 0 else SLOT_BYTES - LABEL_BYTES + offset)
        a.emit(f"{value:02x}")
        a.branch("0f85", "fail")
    a.emit("bb03000000")
    a.branch("e9", "owners")
    a.label("roster")
    a.imm("8b9e", SLOT_BYTES - LABEL_BYTES - 8)
    a.emit("83fb1f")
    a.branch("0f87", "fail")
    a.emit("8d43ff 85d8")  # mask & (mask-1) must have a set bit
    a.branch("0f84", "fail")
    a.label("owners")
    for owner in (147139, 147143):
        a.imm("8b86", owner)
        a.emit("83f804")
        a.branch("0f87", "fail")
        a.imm("69c0", PLAYER_STRIDE)
        a.imm("83bc06", PLAYER_BASE)
        a.emit("01")
        a.branch("0f85", "fail")
    for offset in (140000, 140004):
        a.imm("8b86", offset + 8)
        a.imm("3b86", offset)
        a.branch("0f83", "fail")
    a.imm("8dae", PLAYER_BASE)
    a.emit("31c9 31d2")
    a.label("player")
    a.emit("837d0001")
    a.branch("0f87", "fail")
    a.emit("0fa3cb")  # BT EBX,ECX
    a.branch("0f82", "participant")
    a.emit("837d0000")
    a.branch("0f85", "fail")
    a.branch("e9", "next")
    a.label("participant")
    a.emit("85ff")
    a.branch("0f85", "check")
    a.emit("837d0000")
    a.branch("0f84", "next")
    a.label("check")
    for offset, limit in ((27, 1), (31, 2), (39, 1)):
        a.emit(f"837d{offset:02x}{limit:02x}")
        a.branch("0f87", "fail")
    a.emit("0b551b")  # remember any human, including a defeated XL player
    for camera, dimension in ((15, 140000), (19, 140004)):
        a.emit(f"8b45{camera:02x}")
        a.imm("3b86", dimension)
        a.branch("0f83", "fail")
    a.label("next")
    a.imm("81c5", PLAYER_STRIDE)
    a.emit("41 83f905")
    a.branch("0f82", "player")
    a.emit("85ff")
    a.branch("0f84", "done")
    a.emit("85d2")
    a.branch("0f84", "fail")
    a.label("done")
    a.result()


def _facts(a: _Body, s):
    """EAX=length. Refuse NULs, a short write or a visibly cut-off form."""
    a.emit("60 fc 83f817")
    a.branch("0f82", "fail")
    a.imm("3d", MAX_FAC_BYTES)
    a.branch("0f87", "fail")
    a.ptr("bf", s["xl_facts"])
    a.emit("89c1 31c0 f2ae")
    a.branch("0f84", "fail")
    a.emit("8b4c241c")
    a.label("tail")
    a.emit("4f 803f29")
    a.branch("0f84", "done")
    for value in (9, 10, 13, 32):
        a.emit(f"803f{value:02x}")
        a.branch("0f84", "blank")
    a.branch("e9", "fail")
    a.label("blank")
    a.emit("49")
    a.branch("0f85", "tail")
    a.branch("e9", "fail")
    a.label("done")
    a.result()


def _verify(a: _Body, s):
    """Selected row to RAM. Nonzero EAX also pins the facts until release."""
    meta, binary, facts = (s["xl_" + key] for key in ("marker", "binary", "facts"))
    a.emit("60 fc")
    a.ptr("b8", s["xl_path_binary"])
    a.ptr("ba", binary)
    a.ptr("8b1d", meta + SIZE)
    a.transfer(s["xl_read"])
    a.emit("39d8")
    a.branch("0f85", "fail")
    _same(a, meta, binary, LABEL_BYTES)
    _crc(a, s, binary, meta + SIZE, variable=True)
    a.ptr("3b05", meta + CHECKSUM)
    a.branch("0f85", "fail")
    a.ptr("a1", meta + MODE)
    a.checked(s["xl_records"])
    a.ptr("b8", s["xl_path_facts"])
    a.ptr("ba", facts)
    a.ptr("8b1d", meta + FAC_SIZE)
    a.emit("837c241c00")
    a.branch("0f84", "ordinary")
    a.transfer(s["xl_pin"])
    a.branch("e9", "read")
    a.label("ordinary")
    a.transfer(s["xl_read"])
    a.label("read")
    a.emit("39d8")
    a.branch("0f85", "bad_facts")
    a.transfer(s["xl_framed_facts"])
    a.emit("85c0")
    a.branch("0f84", "bad_facts")
    _crc(a, s, facts, meta + FAC_SIZE, variable=True)
    a.ptr("3b05", meta + FAC_CRC)
    a.branch("0f85", "bad_facts")
    a.emit("61 b801000000 c3")
    a.label("bad_facts")
    a.emit("837c241c00")
    a.branch("0f84", "fail")
    a.transfer(s["xl_release"])
    a.label("fail")
    a.emit("61 31c0 c3")


def _freeze(a: _Body, s):
    """Preflight EAX=slot, EDX=layout while the previous world is usable."""
    a.emit("60 fc")
    _set(a, s["xl_frozen_valid"], 0)
    a.transfer(s["xl_select"])
    a.emit("83f801")
    a.branch("0f85", "fail")
    a.emit("31c0")
    a.checked(s["xl_verify"])
    a.ptr("be", s["xl_marker"])
    a.ptr("bf", s["xl_frozen"])
    a.copy(MARKER_BYTES)
    _set(a, s["xl_frozen_valid"], 1)
    a.result()


def _copy(a: _Body, s, *, save: bool):
    """Use the native fixed prefix and, only in XL, the extension and order book."""
    a.ptr("8b2d", GAME_DATA)
    a.emit("85ed")
    a.branch("0f84", "fail")
    if save:
        a.emit("8b742414 85f6")  # incoming EDX, the 16-byte label
        a.branch("0f84", "fail")
        a.ptr("bf", s["xl_binary"])
        a.copy(LABEL_BYTES)
        a.emit("89ee")
    else:
        a.emit("89e8 31d2")
        a.imm("bb", GAME_BYTES)
        a.transfer(start.MEMSET)
        _set(a, s["xl_seed"], 0)
        a.ptr("be", s["xl_binary"] + LABEL_BYTES)
        a.emit("89ef")
    a.copy(FIXED_BYTES)
    a.ptr("833d", s["xl_mode"])
    a.emit("00")
    a.branch("0f84", "copied")
    for offset, size in start.PLANES[1:]:
        a.imm("8db5" if save else "8dbd", offset)
        a.copy(size)
    a.ptr("be" if save else "bf", s["xl_seed"])
    a.copy(4)
    a.imm("8db5" if save else "8dbd", ROUTES)
    a.copy(ROUTE_BYTES)
    a.label("copied")


def _load_pair(a: _Body, s):
    """Revalidate the selected pair after cleanup. Consume a pending request once."""
    a.emit("60 fc 31c9")
    a.ptr("870d", s["xl_frozen_valid"])
    a.emit("83f901")
    a.branch("0f85", "fail")
    a.ptr("3b15", s["xl_mode"])
    a.branch("0f85", "fail")
    a.transfer(s["xl_select"])
    a.emit("83f801")
    a.branch("0f85", "fail")
    _same(a, s["xl_frozen"], s["xl_marker"], MARKER_BYTES)
    a.emit("b801000000")
    a.checked(s["xl_verify"])
    a.emit("8b44241c")
    a.transfer(start.LOAD)
    a.emit("89c3")
    a.checked(s["xl_release"])
    a.emit("85db")
    a.branch("0f84", "fail")
    a.result()


def _restore(a: _Body, s):
    # The original LoadGame prologue saved all but EBX and reserved a local
    # name buffer. Allow only the call from _load_pair with the lock held.
    a.emit("60 fc")
    a.ptr("833d", s["xl_lock"])
    a.emit("00")
    a.branch("0f84", "fail")
    a.ptr("3b3d", s["xl_marker"] + SLOT)
    a.branch("0f85", "fail")
    _copy(a, s, save=False)
    a.emit("61 53")
    a.transfer(0x4444E9, "e9")
    a.label("fail")
    a.emit("61 31c0")
    a.transfer(0x4444B3, "e9")


def _load_facts(a: _Body, s):
    a.ptr("b8", s["xl_path_facts"])
    start._fac_load(a)


def _next(a: _Body, s):
    """Select the inactive side only after verifying the last published pair."""
    meta = s["xl_marker"]
    a.emit("60 fc")
    a.checked(s["xl_select"])
    a.emit("83f802")
    a.branch("0f84", "first")
    a.emit("31c0")
    a.checked(s["xl_verify"])
    a.ptr("8b0d", meta + GENERATION)
    a.emit("41")
    a.branch("0f84", "fail")  # no ambiguous generation wrap
    a.branch("e9", "chosen")
    a.label("first")
    # Generation zero belongs exclusively to unchanged launcher inputs.
    # A first-ever save must be collected even when no bank was staged.
    a.imm("b9", 1)
    a.label("chosen")
    a.emit("8b44241c")
    a.ptr("890d", meta + GENERATION)
    a.ptr("a3", meta + SLOT)
    a.ptr("8915", meta + MODE)
    _size(a)
    a.ptr("891d", meta + SIZE)
    a.emit("83e101")
    a.checked(s["xl_paths"])
    a.result()


def _save_pair(a: _Body, s):
    """EAX=row, EDX=label. Move the verified marker into place last."""
    meta, binary, facts = (s["xl_" + key] for key in ("marker", "binary", "facts"))
    a.emit("60 fc")
    a.ptr("8b15", s["xl_mode"])
    a.checked(s["xl_next"])
    _copy(a, s, save=True)
    a.ptr("a1", meta + MODE)
    a.checked(s["xl_records"])
    a.ptr("be", binary)
    a.ptr("bf", meta)
    a.copy(LABEL_BYTES)
    a.emit("c707")
    a.code.extend(xl_slots.MAGIC)
    _crc(a, s, binary, meta + SIZE, variable=True)
    a.ptr("a3", meta + CHECKSUM)
    # First remove the INACTIVE commit. An interruption can only leave
    # orphaned payloads. The current generation always retains its marker.
    for name in ("marker", "temporary", "binary", "facts"):
        a.ptr("b8", s["xl_path_" + name])
        a.checked(s["xl_remove"])
    a.ptr("b8", s["xl_path_binary"])
    a.ptr("ba", binary)
    a.ptr("8b1d", meta + SIZE)
    a.transfer(s["xl_write"])
    a.emit("39d8")
    a.branch("0f85", "fail")
    _set(a, s["xl_fac_error"], -1)
    a.ptr("b8", s["xl_path_facts"])
    a.emit("ba02000000 31db")
    a.checked(0x47B4C0)
    a.ptr("833d", s["xl_fac_error"])
    a.emit("00")
    a.branch("0f85", "fail")
    a.ptr("b8", s["xl_path_facts"])
    a.ptr("ba", facts)
    a.imm("bb", MAX_FAC_BYTES)
    a.transfer(s["xl_sync"])
    a.ptr("a3", meta + FAC_SIZE)
    a.checked(s["xl_framed_facts"])
    _crc(a, s, facts, meta + FAC_SIZE, variable=True)
    a.ptr("a3", meta + FAC_CRC)
    _crc(a, s, meta, COMMIT)
    a.ptr("a3", meta + COMMIT)
    a.emit("31c0")
    a.checked(s["xl_verify"])
    for op, buf in (("write", meta), ("read", s["xl_seen"])):
        a.ptr("b8", s["xl_path_temporary"])
        a.ptr("ba", buf)
        a.imm("bb", MARKER_BYTES)
        a.transfer(s["xl_" + op])
        a.emit("39d8")
        a.branch("0f85", "fail")
    _same(a, meta, s["xl_seen"], MARKER_BYTES)
    a.ptr("68", s["xl_path_marker"])
    a.ptr("68", s["xl_path_temporary"])
    a.ptr("ff15", xl_files.MOVE_FILE)
    a.emit("85c0")
    a.branch("0f84", "fail")
    a.result()


def _save(a: _Body, s):
    # Parent has saved the view player's camera, including conversion of
    # the Standard origin for the native 9 by 7 view where appropriate.
    a.emit("89f8 89ea")
    a.transfer(s["xl_save_pair"])
    a.transfer(0x444484, "e9")


def install(plan: PatchPlan) -> None:
    s = plan.symbols
    if "xl_mode" not in s:
        raise ValueError("the XL pair installer requires the layout selector")
    xl_files.install(plan)
    plan.scratch("xl_binary", SLOT_BYTES + 1)
    plan.scratch("xl_facts", MAX_FAC_BYTES + 1)
    for name in ("seed", "frozen_valid", "fac_error"):
        plan.data("xl_" + name, bytes(4))
    for name in ("marker", "frozen", "seen"):
        plan.data("xl_" + name, bytes(SEEN_BYTES))
    close = xl_files.function(plan, "close_stream", start._checked_close)
    for name, emit in (("read_marker", _read_marker), ("select", _select),
                       ("records", _records), ("framed_facts", _facts), ("verify", _verify),
                       ("freeze", _freeze), ("load_pair", _load_pair),
                       ("next", _next), ("save_pair", _save_pair)):
        xl_files.function(plan, name, lambda a, emit=emit: emit(a, s))
    _hook(plan, 0x44442F, "baaf944f00", lambda a: _save(a, s),
          "Commit a verified private save without overwriting the current generation")
    _hook(plan, 0x44449A, "89e2e81fffffff", lambda a: _restore(a, s),
          "Restore only the complete snapshot paired with locked facts")
    _hook(plan, 0x44467E, "e80d720300", lambda a: _load_facts(a, s),
          "Parse the verified facts path and propagate rejection before presentation", resume=True)
    _hook(plan, 0x47B599, "e825a8ffff", lambda a: start._fac_close(a, close, s["xl_fac_error"]),
          "Preserve the facts serializer's stream and close failure", resume=True)
    _hook(plan, 0x47B8E8, "e8d6a4ffff", lambda a: start._fac_close(a, close, None),
          "Reject a facts read or close failure before entering Play", resume=True)


def prepare(original: bytes, parent: bytes) -> xl_layout.LayoutPlan:
    """Local CPU gate only. No UI or launch recipe uses this incomplete stage."""
    plan = xl_layout.prepare(original, parent)
    plan.stage = STAGE
    install(plan)
    if hashlib.sha256(plan.build()).hexdigest() != IMAGE_SHA256:
        raise ValueError("the reviewed XL save-pair image changed")
    return plan
