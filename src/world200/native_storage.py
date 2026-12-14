"""Caller-driven x86 ownership of one OS-allocated World200 storage bank.

This emitter is pure: it does not authenticate, install or launch an image.
Its caller must bind the supported original KERNEL32 import names and RVAs,
provide trusted runtime OS imports, and exclusively own a writable 64-byte
record and a live native owner. Numeric checks reject known bad ranges; they
do not establish arbitrary mapping, allocation provenance or owner lifetime.

The owner OS thread must outlive the wrapper, since thread IDs can be reused.
All calls are serialized, the wrapper is its record's sole writer, and every
consumer is quiescent before mutation. Previously returned raw pointers cannot
be revoked. The wrapper and its unchanged embedded controller outlive handles.
No native hook, scenario admission or change to a native size guard is made.

EAX is the wrapper and sole result register. Initialize takes ECX=64 and
returns one for fresh zero-filled storage. Acquire takes EDX=native owner and
returns a new generation after allocating and initializing empty storage.
Resolve/release take EDX=recorded owner and ECX=generation, returning a bank
pointer or successful-release Boolean. All rejected calls return zero. Other
registers, EFLAGS and the caller stack survive, including an incoming set DF.

Acquire/resolve require the current gameData identity. Release uses its own
recorded receipt even after gameData changes. It revokes and detaches before
VirtualFree, consumes the active receipt, and retains pending ownership until
the OS reports success. A failed free is terminal quarantine without retries.
READY means initialized storage, never a playable expanded world.
"""

from __future__ import annotations

from dataclasses import dataclass
import struct

from src.patcher.partial_tile_clip import Relocation, _Assembler
from . import bank_lifecycle as lifecycle
from . import native_bank as bank
from .model import NATIVE_STATE_BYTES


MAGIC = int.from_bytes(b"W2S1", "little")
STORAGE_BYTES = 64
OFFSETS = dict(magic=32, owner_tid=36, busy=40, active_receipt=44,
               receipt_owner=48, receipt_generation=52, pending_release=56,
               fault=60)
FAULT_NONE, FAULT_BAD_ALLOCATION, FAULT_STATE_CHANGED, FAULT_TRANSITION, FAULT_RELEASE_FAILED = range(5)
THREAD_IAT_RVA = 0xEA4E8
ALLOC_IAT_RVA = 0xEA5DC
FREE_IAT_RVA = 0xEA5E0
GAME_DATA_RVA = 0x1202E4
NATIVE_IMAGE_BYTES = 0x162000
BANK_BYTES = bank.BANK_BYTES
LOCAL_BYTES = 96
STACK_GUARD_BELOW_FRAME = 256


@dataclass(frozen=True)
class StorageCode:
    base_va: int
    image_base: int
    code: bytes
    entries: tuple[tuple[str, int], ...]
    relocations: tuple[Relocation, ...]
    lifecycle_offset: int
    bank_offset: int

    def offset(self, name: str) -> int:
        return dict(self.entries)[name]


def emit(*, base_va: int, image_base: int = 0x400000) -> StorageCode:
    """Emit one relocatable bundle with unchanged embedded bank/controller code."""
    if type(base_va) is not int or not 0 < base_va < 2**32 or base_va % 4:
        raise ValueError("code base must be an aligned positive PE32 address")
    if (type(image_base) is not int or image_base <= 0 or image_base % 0x10000
            or image_base + NATIVE_IMAGE_BYTES >= 2**32):
        raise ValueError("native image base/range must fit PE32")
    a = _Assembler(base_va)
    entries, code_sizes = [], []
    r = dict(eax=0, ecx=1, edx=2, ebx=3, ebp=5, esi=6, edi=7)
    owner, requested_generation, receipt, generation, os_result = 64, 68, 72, 76, 80
    result_slot = LOCAL_BYTES + 28

    def instruction(opcode, base, register, offset):
        a.emit(opcode + f"{0x40 + r[register] * 8 + r[base]:02x}{offset:02x}")

    def load(register, offset, base="esi"):
        instruction("8b", base, register, offset)

    def store(register, offset, base="esi"):
        instruction("89", base, register, offset)

    def compare(register, offset, base="esi"):
        instruction("3b", base, register, offset)

    def immediate(offset, value, base="esi"):
        a.emit("c7" + f"{0x40 + r[base]:02x}{offset:02x}")
        a.u32(value)

    def equal_value(offset, value, failure, base="esi"):
        a.emit("81" + f"{0x78 + r[base]:02x}{offset:02x}")
        a.u32(value)
        a.branch("0f85", failure)

    def move(destination, source):
        a.emit("89" + f"{0xC0 + r[source] * 8 + r[destination]:02x}")

    def constant(register, value, purpose=None):
        a.emit(f"{0xB8 + r[register]:02x}")
        if purpose is None:
            a.u32(value)
        else:
            a.absolute(value, purpose)

    def test(register, failure):
        a.emit("85" + f"{0xC0 + 9 * r[register]:02x}")
        a.branch("0f84", failure)

    def pointer(register, size, failure):
        test(register, failure)
        a.emit("f7" + f"{0xC0 + r[register]:02x}")
        a.u32(3)
        a.branch("0f85", failure)
        a.emit("81" + f"{0xF8 + r[register]:02x}")
        a.u32(0xFFFFFFFF - size)
        a.branch("0f87", failure)

    def size_value(size):
        if size is None:
            code_sizes.append(len(a.code))
            a.u32(0)
        else:
            a.u32(size)

    def disjoint(left, left_size, right, right_size, failure):
        accepted = "disjoint_" + str(len(a.code))
        move("eax", left)
        a.emit("05")
        size_value(left_size)
        a.emit("39" + f"{0xC0 + r[right] * 8:02x}")
        a.branch("0f86", accepted)
        move("eax", right)
        a.emit("05")
        size_value(right_size)
        a.emit("39" + f"{0xC0 + r[left] * 8:02x}")
        a.branch("0f87", failure)
        a.label(accepted)

    def outside_image_and_code(register, size, failure):
        constant("ecx", image_base, "native image range")
        disjoint(register, size, "ecx", NATIVE_IMAGE_BYTES, failure)
        constant("ecx", base_va, "storage adapter code range")
        disjoint(register, size, "ecx", None, failure)

    def snapshot():
        for offset in range(0, STORAGE_BYTES, 4):
            load("eax", offset)
            store("eax", offset, "ebp")

    def unchanged(failure):
        for offset in range(0, STORAGE_BYTES, 4):
            load("eax", offset)
            compare("eax", offset, "ebp")
            a.branch("0f85", failure)

    def os_call(rva, purpose, arguments=()):
        snapshot()
        a.emit("fc")
        for kind, value in reversed(arguments):
            if kind == "local":
                a.emit("ff75" + f"{value:02x}")
            else:
                a.emit("68")
                a.u32(value)
        a.emit("ff15")
        a.absolute(image_base + rva, purpose)
        store("eax", os_result, "ebp")

    def begin(name):
        entries.append((name, len(a.code)))
        a.label(name)
        a.emit("9c60 83ec" + f"{LOCAL_BYTES:02x}" + " 89e5 89c6")
        immediate(result_slot, 0, "ebp")
        store("edx", owner, "ebp")
        store("ecx", requested_generation, "ebp")
        immediate(receipt, 0, "ebp")
        immediate(generation, 0, "ebp")
        pointer("esi", STORAGE_BYTES, name + "_done")
        outside_image_and_code("esi", STORAGE_BYTES, name + "_done")

    def child_header(failure):
        for offset, value in ((0, lifecycle.MAGIC), (4, lifecycle.REVISION), (28, 0)):
            equal_value(offset, value, failure)

    def wrapper_header(failure):
        equal_value(OFFSETS["magic"], MAGIC, failure)
        load("eax", OFFSETS["owner_tid"])
        test("eax", failure)
        for key in ("busy", "pending_release", "fault"):
            equal_value(OFFSETS[key], 0, failure)
        child_header(failure)

    def owner_range(failure):
        load("edx", owner, "ebp")
        pointer("edx", NATIVE_STATE_BYTES, failure)
        disjoint("edx", NATIVE_STATE_BYTES, "esi", STORAGE_BYTES, failure)
        outside_image_and_code("edx", NATIVE_STATE_BYTES, failure)

    def bank_range(failure):
        pointer("ebx", BANK_BYTES, failure)
        disjoint("ebx", BANK_BYTES, "esi", STORAGE_BYTES, failure)
        load("edx", owner, "ebp")
        disjoint("ebx", BANK_BYTES, "edx", NATIVE_STATE_BYTES, failure)
        outside_image_and_code("ebx", BANK_BYTES, failure)
        a.emit("8d95")
        a.u32(-STACK_GUARD_BELOW_FRAME)
        disjoint("ebx", BANK_BYTES, "edx",
                 STACK_GUARD_BELOW_FRAME + LOCAL_BYTES + 40, failure)

    def current_owner(failure):
        a.emit("a1")
        a.absolute(image_base + GAME_DATA_RVA, "live native gameData identity")
        compare("eax", owner, "ebp")
        a.branch("0f85", failure)

    def thread(name):
        immediate(OFFSETS["busy"], 1)
        os_call(THREAD_IAT_RVA, "GetCurrentThreadId IAT")
        unchanged(name + "_changed")
        load("eax", os_result, "ebp")
        compare("eax", OFFSETS["owner_tid"])
        a.branch("0f85", name + "_unlock")

    def child_call(name, use_length=False):
        move("eax", "esi")
        load("edx", owner, "ebp")
        if use_length:
            constant("ecx", BANK_BYTES)
            load("ebx", receipt, "ebp")
        else:
            load("ecx", generation, "ebp")
        a.branch("e8", "lifecycle_" + name)

    def require_one(failure):
        a.emit("83f801")
        a.branch("0f85", failure)

    def clear_active():
        for key in ("active_receipt", "receipt_owner", "receipt_generation"):
            immediate(OFFSETS[key], 0)

    def pending_receipt():
        load("eax", receipt, "ebp")
        store("eax", OFFSETS["pending_release"])

    def release_call(name, success):
        os_call(FREE_IAT_RVA, "VirtualFree IAT",
                (("local", receipt), ("immediate", 0), ("immediate", 0x8000)))
        unchanged(name + "_free_changed")
        load("eax", os_result, "ebp")
        test("eax", name + "_free_failed")
        immediate(OFFSETS["pending_release"], 0)
        if success:
            immediate(result_slot, 1, "ebp")
        a.branch("e9", name + "_unlock")
        a.label(name + "_free_changed")
        pending_receipt()
        load("eax", os_result, "ebp")
        test("eax", name + "_changed")
        immediate(OFFSETS["pending_release"], 0)
        a.branch("e9", name + "_changed")
        a.label(name + "_free_failed")
        immediate(OFFSETS["fault"], FAULT_RELEASE_FAILED)
        a.branch("e9", name + "_unlock")

    def finish(name):
        a.label(name + "_transition")
        immediate(OFFSETS["fault"], FAULT_TRANSITION)
        a.branch("e9", name + "_unlock")
        a.label(name + "_changed")
        immediate(OFFSETS["fault"], FAULT_STATE_CHANGED)
        a.label(name + "_unlock")
        immediate(OFFSETS["busy"], 0)
        a.label(name + "_done")
        a.emit("89ec 83c4" + f"{LOCAL_BYTES:02x}" + " 619dc3")

    begin("initialize")
    equal_value(requested_generation, STORAGE_BYTES, "initialize_done", "ebp")
    for offset in range(0, STORAGE_BYTES, 4):
        equal_value(offset, 0, "initialize_done")
    immediate(OFFSETS["busy"], 1)
    os_call(THREAD_IAT_RVA, "GetCurrentThreadId IAT")
    unchanged("initialize_changed")
    load("eax", os_result, "ebp")
    test("eax", "initialize_unlock")
    move("eax", "esi")
    constant("ecx", lifecycle.CONTROLLER_BYTES)
    a.branch("e8", "lifecycle_initialize")
    require_one("initialize_transition")
    load("eax", os_result, "ebp")
    store("eax", OFFSETS["owner_tid"])
    immediate(OFFSETS["magic"], MAGIC)
    immediate(result_slot, 1, "ebp")
    a.branch("e9", "initialize_unlock")
    finish("initialize")

    begin("acquire")
    wrapper_header("acquire_done")
    for offset in (8, 16, 20, 24, OFFSETS["active_receipt"],
                   OFFSETS["receipt_owner"], OFFSETS["receipt_generation"]):
        equal_value(offset, 0, "acquire_done")
    load("eax", 12)
    a.emit("83f8ff")
    a.branch("0f84", "acquire_done")
    owner_range("acquire_done")
    current_owner("acquire_done")
    thread("acquire")
    current_owner("acquire_unlock")
    os_call(ALLOC_IAT_RVA, "VirtualAlloc IAT",
            (("immediate", 0), ("immediate", BANK_BYTES),
             ("immediate", 0x3000), ("immediate", 4)))
    load("ebx", os_result, "ebp")
    a.emit("85db")
    a.branch("0f84", "acquire_null")
    bank_range("acquire_bad_allocation")
    store("ebx", receipt, "ebp")
    unchanged("acquire_receipt_changed")
    current_owner("acquire_rollback_unbound")
    child_call("prepare", True)
    test("eax", "acquire_rollback_unbound")
    store("eax", generation, "ebp")
    store("eax", OFFSETS["receipt_generation"])
    load("eax", receipt, "ebp")
    store("eax", OFFSETS["active_receipt"])
    load("eax", owner, "ebp")
    store("eax", OFFSETS["receipt_owner"])
    load("eax", receipt, "ebp")
    constant("ecx", BANK_BYTES)
    a.branch("e8", "bank_initialize")
    require_one("acquire_rollback_bound")
    current_owner("acquire_rollback_bound")
    child_call("publish")
    require_one("acquire_rollback_bound")
    load("eax", generation, "ebp")
    store("eax", result_slot, "ebp")
    a.branch("e9", "acquire_unlock")
    a.label("acquire_null")
    unchanged("acquire_changed")
    a.branch("e9", "acquire_unlock")
    a.label("acquire_bad_allocation")
    immediate(OFFSETS["fault"], FAULT_BAD_ALLOCATION)
    a.branch("e9", "acquire_unlock")
    a.label("acquire_receipt_changed")
    pending_receipt()
    a.branch("e9", "acquire_changed")
    a.label("acquire_rollback_bound")
    child_call("revoke")
    require_one("acquire_transition")
    child_call("detach")
    compare("eax", receipt, "ebp")
    a.branch("0f85", "acquire_transition")
    clear_active()
    a.label("acquire_rollback_unbound")
    pending_receipt()
    release_call("acquire", False)
    finish("acquire")

    for name in ("resolve", "release"):
        begin(name)
        wrapper_header(name + "_done")
        if name == "resolve":
            equal_value(8, lifecycle.READY, name + "_done")
        else:
            load("eax", 8)
            a.emit("48 83f802")
            a.branch("0f87", name + "_done")
        equal_value(24, BANK_BYTES, name + "_done")
        load("eax", requested_generation, "ebp")
        test("eax", name + "_done")
        compare("eax", 12)
        a.branch("0f85", name + "_done")
        compare("eax", OFFSETS["receipt_generation"])
        a.branch("0f85", name + "_done")
        store("eax", generation, "ebp")
        load("eax", owner, "ebp")
        compare("eax", 16)
        a.branch("0f85", name + "_done")
        compare("eax", OFFSETS["receipt_owner"])
        a.branch("0f85", name + "_done")
        load("ebx", 20)
        compare("ebx", OFFSETS["active_receipt"])
        a.branch("0f85", name + "_done")
        owner_range(name + "_done")
        bank_range(name + "_done")
        store("ebx", receipt, "ebp")
        if name == "resolve":
            current_owner(name + "_done")
        thread(name)
        if name == "resolve":
            current_owner(name + "_unlock")
            child_call("resolve")
            compare("eax", receipt, "ebp")
            a.branch("0f85", name + "_unlock")
            store("eax", result_slot, "ebp")
            a.branch("e9", name + "_unlock")
        else:
            child_call("revoke")
            require_one(name + "_transition")
            child_call("detach")
            compare("eax", receipt, "ebp")
            a.branch("0f85", name + "_transition")
            clear_active()
            pending_receipt()
            release_call(name, True)
        finish(name)

    lifecycle_code, bank_code = lifecycle.emit(), bank.emit()
    lifecycle_offset = len(a.code)
    for name, offset in lifecycle_code.entries:
        a.labels["lifecycle_" + name] = lifecycle_offset + offset
    a.code.extend(lifecycle_code.code)
    bank_offset = len(a.code)
    for name, offset in bank_code.entries:
        a.labels["bank_" + name] = bank_offset + offset
    a.code.extend(bank_code.code)
    for offset in code_sizes:
        struct.pack_into("<I", a.code, offset, len(a.code))
    if base_va + len(a.code) >= 2**32:
        raise ValueError("emitted code range overflows PE32")
    if base_va < image_base + NATIVE_IMAGE_BYTES and image_base < base_va + len(a.code):
        raise ValueError("emitted code overlaps the original native image")
    return StorageCode(base_va, image_base, a.finish(), tuple(entries),
                       tuple(a.relocations), lifecycle_offset, bank_offset)
