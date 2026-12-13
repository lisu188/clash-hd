"""Authored x86 ownership transitions for a separate World200 storage bank.

The caller supplies mapped, writable, exclusively owned allocations and runs
these operations on one serialized owner thread. Consumers must be quiescent
before prepare, revoke or detach. No reset, free or reentrant callback may
occur between resolve and the final use of its returned pointer. A previously
returned cell pointer cannot be retrospectively revoked.

The controller outlives every handle. Its identity, native owner and nonzero
generation together identify a binding. Generation survives detach and never
wraps. Initialize is for fresh zero-filled controller storage only. Numeric
range checks do not prove mapped memory, allocation ownership or a live owner.

All entries take EAX=controller and return EAX=zero on rejection. Initialize
takes ECX=32 and returns one. Prepare takes EDX=native owner, EBX=bank and
ECX=BANK_BYTES, returning the new generation. Publish, resolve, revoke and
detach take EDX=native owner and ECX=generation. Publish/revoke return one;
resolve/detach return the bank pointer. All other registers and EFLAGS survive.

Prepare invalidates the bank header before publishing PREPARING. The caller
then initializes or populates the bank before publish authenticates its header.
READY means storage is bound, not that native consumers or a scenario are ready.
Revoke publishes REVOKED before invalidating bank magic. Detach never touches
bank memory and transfers its recorded pointer at most once; the caller owns
any subsequent deallocation. These entries have no external calls or globals,
install no native hooks and never relax native world-size guards.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.patcher.partial_tile_clip import _Assembler
from . import native_bank as bank
from .model import NATIVE_STATE_BYTES


MAGIC = int.from_bytes(b"W2LC", "little")
REVISION = 1
CONTROLLER_BYTES = 32
BANK_BYTES = bank.BANK_BYTES
EMPTY, PREPARING, READY, REVOKED = range(4)
MAX_GENERATION = 0xFFFFFFFF


@dataclass(frozen=True)
class LifecycleCode:
    code: bytes
    entries: tuple[tuple[str, int], ...]

    def offset(self, name: str) -> int:
        return dict(self.entries)[name]


def emit() -> LifecycleCode:
    """Emit position-independent x86-32 without allocator or native callbacks."""
    a = _Assembler(0)
    entries = []
    registers = {"eax": 0, "ecx": 1, "edx": 2, "ebx": 3, "esi": 6, "edi": 7}

    def reject(opcode, name):
        a.branch(opcode, name + "_done")

    def pointer(name, register, size):
        code = registers[register]
        a.emit("85" + f"{0xC0 + code * 9:02x}")
        reject("0f84", name)
        a.emit("f7" + f"{0xC0 + code:02x}")
        a.u32(3)
        reject("0f85", name)
        a.emit("81" + f"{0xF8 + code:02x}")
        a.u32(0xFFFFFFFF - size)
        reject("0f87", name)

    def compare_field(name, offset, value):
        a.emit("817e" + f"{offset:02x}")
        a.u32(value)
        reject("0f85", name)

    def write_field(offset, value):
        a.emit("c746" + f"{offset:02x}")
        a.u32(value)

    def begin(name):
        entries.append((name, len(a.code)))
        a.emit("9c60 c744241c00000000 89c6")
        pointer(name, "esi", CONTROLLER_BYTES)

    def done(name):
        a.label(name + "_done")
        a.emit("619dc3")

    def success():
        a.emit("c744241c01000000")

    def header(name):
        for offset, value in ((0, MAGIC), (4, REVISION), (28, 0)):
            compare_field(name, offset, value)

    def disjoint(name, left, left_size, right, right_size):
        label = name + "_disjoint_" + left + "_" + right
        a.emit("89" + f"{0xC0 + registers[left] * 8:02x}" + "05")
        a.u32(left_size)
        a.emit("39" + f"{0xC0 + registers[right] * 8:02x}")
        a.branch("0f86", label)
        a.emit("89" + f"{0xC0 + registers[right] * 8:02x}" + "05")
        a.u32(right_size)
        a.emit("39" + f"{0xC0 + registers[left] * 8:02x}")
        reject("0f87", name)
        a.label(label)

    def allocations(name):
        pointer(name, "edx", NATIVE_STATE_BYTES)
        pointer(name, "ebx", BANK_BYTES)
        disjoint(name, "esi", CONTROLLER_BYTES, "edx", NATIVE_STATE_BYTES)
        disjoint(name, "esi", CONTROLLER_BYTES, "ebx", BANK_BYTES)
        disjoint(name, "edx", NATIVE_STATE_BYTES, "ebx", BANK_BYTES)

    def handle(name):
        a.emit("85c9")
        reject("0f84", name)
        a.emit("3b4e0c")
        reject("0f85", name)
        a.emit("3b5610")
        reject("0f85", name)
        compare_field(name, 24, BANK_BYTES)
        a.emit("8b5e14")
        allocations(name)

    def bank_header(name):
        for offset, value in ((0, bank.MAGIC), (4, bank.REVISION), (8, BANK_BYTES), (12, 0)):
            a.emit("817b" + f"{offset:02x}")
            a.u32(value)
            reject("0f85", name)

    begin("initialize")
    a.emit("83f920")
    reject("0f85", "initialize")
    for offset in range(0, CONTROLLER_BYTES, 4):
        compare_field("initialize", offset, 0)
    write_field(4, REVISION)
    write_field(0, MAGIC)
    success()
    done("initialize")

    begin("prepare")
    header("prepare")
    for offset, value in ((8, EMPTY), (16, 0), (20, 0), (24, 0)):
        compare_field("prepare", offset, value)
    a.emit("8b7e0c 83ffff")
    reject("0f84", "prepare")
    a.emit("81f9")
    a.u32(BANK_BYTES)
    reject("0f85", "prepare")
    allocations("prepare")
    a.emit("47 c70300000000 897e0c 895610 895e14 894e18")
    write_field(8, PREPARING)
    a.emit("897c241c")
    done("prepare")

    for name in ("publish", "resolve", "revoke", "detach"):
        begin(name)
        header(name)
        if name == "revoke":
            a.emit("8b4608 48 83f802")
            reject("0f87", name)
        else:
            compare_field(name, 8, {"publish": PREPARING, "resolve": READY,
                                   "detach": REVOKED}[name])
        handle(name)
        if name in ("publish", "resolve"):
            bank_header(name)
        if name == "publish":
            write_field(8, READY)
            success()
        elif name == "resolve":
            a.emit("895c241c")
        elif name == "revoke":
            write_field(8, REVOKED)
            a.emit("c70300000000")
            success()
        else:
            a.emit("895c241c 31c0 894610 894614 894618 894608")
        done(name)
    return LifecycleCode(a.finish(), tuple(entries))
