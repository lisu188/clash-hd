"""Checked native file primitives for the experimental Standard/XL session.

Use the session executable's directory even when the working directory is
the original installation. Only the fixed table of names is addressable.
Win32 calls use the authenticated parent's imports. The game is single
threaded here, with a single outstanding read lock during reconstruction.
"""
from __future__ import annotations

import struct
import zlib

from .native_start import _Body, _body
from .patch_plan import PatchPlan
from .xl_slots import ROWS, extension, stem

CLOSE_HANDLE = 0x4EA474
CREATE_FILE = 0x4EA480
DELETE_FILE = 0x4EA490
FLUSH_FILE = 0x4EA4C4
ATTRIBUTES = 0x4EA500
LAST_ERROR = 0x4EA50C
MODULE_PATH = 0x4EA514
MOVE_FILE = 0x4EA564
READ_FILE = 0x4EA584
SEEK = 0x4EA5AC
WRITE_FILE = 0x4EA5F4
MAX_PATH = 260
MAX_EXE = 240
PATHS = ("binary", "facts", "marker", "temporary")


def function(plan: PatchPlan, name: str, emit) -> int:
    body, fields = _body(emit)
    return plan.code("xl_" + name, body, fixups=fields)


def _paths() -> bytes:
    names = bytearray()
    for mode in range(2):
        for slot in range(ROWS):
            for bank in range(2):
                prefix = "slots\\" + stem(mode, slot, bank)
                for suffix in (extension(mode), "fac", "ok", "tmp"):
                    name = f"{prefix}.{suffix}".encode("ascii")
                    if len(name) >= 16:
                        raise ValueError("private save name exceeds native record")
                    names.extend(name.ljust(16, b"\0"))
    return bytes(names)


def _path(a: _Body, s: dict) -> None:
    """EAX=row, EDX=mode, ECX=bank. Fill four absolute names, return BOOL."""
    a.emit("60 fc 83f809")
    a.branch("0f87", "fail")
    for test in ("83fa01", "83f901"):
        a.emit(test)
        a.branch("0f87", "fail")
    a.emit("8d2c41 6bd214 01d5 c1e506")  # (mode * 20 + row * 2 + bank) * 64
    a.imm("68", MAX_PATH)
    a.ptr("68", s["xl_module_path"])
    a.emit("6a00")
    a.ptr("ff15", MODULE_PATH)
    a.imm("3d", MAX_EXE)
    a.branch("0f87", "fail")
    a.emit("89c1")
    a.ptr("05", s["xl_module_path"])
    a.label("slash")
    a.emit("85c9")
    a.branch("0f84", "fail")
    a.emit("48 80385c")
    a.branch("0f84", "found")
    a.emit("49")
    a.branch("e9", "slash")
    a.label("found")
    a.emit("89cb")
    for i, name in enumerate(PATHS):
        a.ptr("be", s["xl_module_path"])
        a.ptr("bf", s["xl_path_" + name])
        a.emit("89d9 f3a4")
        a.ptr("8db5", s["xl_path_table"] + 16 * i)
        a.copy(16)
    # Reject a missing or redirected slots directory, including junctions.
    a.ptr("bf", s["xl_path_binary"])
    a.emit("01df 8a4705 50 c6470500")
    a.ptr("68", s["xl_path_binary"])
    a.ptr("ff15", ATTRIBUTES)
    a.emit("5a 885705 2510040000 83f810")
    a.branch("0f85", "fail")
    a.result()


def _crc(a: _Body, table: int) -> None:
    """CRC32(EAX=buffer, ECX=length), compatible with zlib.crc32."""
    a.emit("56 51 52 89c6 83c8ff 85c9")
    a.branch("0f84", "done")
    a.label("byte")
    a.emit("0fb616 30c2 c1e808")
    a.ptr("330495", table)
    a.emit("46 49")
    a.branch("0f85", "byte")
    a.label("done")
    a.emit("f7d0 5a 59 5e c3")


def _remove(a: _Body) -> None:
    """Remove only an inactive name. A missing file is already absent."""
    a.emit("60 50")
    a.ptr("ff15", DELETE_FILE)
    a.emit("85c0")
    a.branch("0f85", "done")
    a.ptr("ff15", LAST_ERROR)
    a.emit("83f802")  # ERROR_FILE_NOT_FOUND. Access/parent errors must fail.
    a.branch("0f85", "fail")
    a.label("done")
    a.result()


def _release(a: _Body, handle: int) -> None:
    a.emit("60 31c0")
    a.ptr("8705", handle)
    a.emit("85c0")
    a.branch("0f84", "fail")
    a.emit("50")
    a.ptr("ff15", CLOSE_HANDLE)
    a.emit("85c0")
    a.branch("0f84", "fail")
    a.result()


def _file(a: _Body, s: dict, op: str) -> None:
    """EAX=path, EDX=buffer, EBX=maximum read count or exact write count.

    Return bytes transferred, -1 for a missing input, -2 for any error.
    Require EOF at the size measured under the same handle. 'pin' keeps
    that handle open, sharing only reads, for the native CLIPS parser.
    'sync' opens the just-closed native facts file and flushes it to disk.
    """
    writing, pin = op == "write", op == "pin"
    flush = writing or op == "sync"
    count, high, handle = (s["xl_" + key] for key in ("count", "high", "lock"))
    a.emit("60 89d7 bdfeffffff 85db")
    a.branch("0f84", "done")
    if pin:
        a.ptr("833d", handle)
        a.emit("00")
        a.branch("0f85", "done")
    a.emit("6a00")
    a.imm("68", 0x00200080)  # OPEN_REPARSE_POINT, NORMAL
    a.emit("6a01" if writing else "6a03")  # CREATE_NEW / OPEN_EXISTING
    a.emit("6a00")
    a.emit("6a00" if flush else "6a01")  # exclusive or FILE_SHARE_READ
    a.imm("68", 0x40000000 if writing else 0xC0000000 if flush else 0x80000000)
    a.emit("50")
    a.ptr("ff15", CREATE_FILE)
    a.emit("83f8ff")
    a.branch("0f85", "opened")
    if not writing:
        a.ptr("ff15", LAST_ERROR)
        a.emit("83f802")
        a.branch("0f85", "done")
        a.emit("45")
    a.branch("e9", "done")
    a.label("opened")
    a.emit("89c6")
    if not writing:
        a.ptr("c705", high)
        a.u32(0)
        a.emit("6a02")
        a.ptr("68", high)
        a.emit("6a00 56")
        a.ptr("ff15", SEEK)
        a.ptr("833d", high)
        a.emit("00")
        a.branch("0f85", "close")
        a.emit("85c0")
        a.branch("0f84", "close")
        a.emit("39d8")
        a.branch("0f87", "close")
        a.emit("89c3 6a00 6a00 6a00 56")
        a.ptr("ff15", SEEK)
        a.emit("85c0")
        a.branch("0f85", "close")
    a.emit("6a00")
    a.ptr("68", count)
    a.emit("53 57 56")
    a.ptr("ff15", WRITE_FILE if writing else READ_FILE)
    a.emit("85c0")
    a.branch("0f84", "close")
    a.ptr("391d", count)
    a.branch("0f85", "close")
    if flush:
        a.emit("56")
        a.ptr("ff15", FLUSH_FILE)
        a.emit("85c0")
        a.branch("0f84", "close")
    a.emit("89dd")
    if pin:
        a.ptr("8935", handle)
        a.branch("e9", "done")
    a.label("close")
    a.emit("56")
    a.ptr("ff15", CLOSE_HANDLE)
    a.emit("85c0")
    a.branch("0f85", "done")
    a.emit("bdfeffffff")
    a.label("done")
    a.emit("896c241c 61 c3")


def install(plan: PatchPlan) -> None:
    s = plan.symbols
    plan.data("xl_path_table", _paths())
    for name in ("module_path", *("path_" + key for key in PATHS)):
        plan.data("xl_" + name, bytes(MAX_PATH))
    for name in ("count", "high", "lock"):
        plan.data("xl_" + name, bytes(4))
    table = plan.data("xl_crc_table", struct.pack("<256I", *(
        zlib.crc32(bytes([n]), 0xFFFFFFFF) ^ 0xFFFFFFFF for n in range(256))))
    function(plan, "paths", lambda a: _path(a, s))
    function(plan, "crc32", lambda a: _crc(a, table))
    function(plan, "remove", _remove)
    function(plan, "release", lambda a: _release(a, s["xl_lock"]))
    for op in ("read", "write", "sync", "pin"):
        function(plan, op, lambda a, op=op: _file(a, s, op))
