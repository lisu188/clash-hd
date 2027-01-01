"""Checked in-place fixes for castle satisfaction and AI garrison selection."""


def build(p):
    """Apply four instruction replacements through the caller's checked writer."""
    # EDX holds the signed sum, EBX points at the satisfaction byte. Compare
    # the full sum before narrowing it. Rejoin the native signed reload/test
    # at 0x43EF19 with EDX unchanged. That test supplies the flags for the
    # next branch. The tax and population formulas themselves are unchanged.
    p.replace(
        0x43EF07,
        "88 13 0f be 81 b2 01 00 00 83 f8 64 0f 8f 14 01 00 00",
        bytes.fromhex(
            "31 c0 "       # xor eax, eax
            "85 d2 "       # test edx, edx
            "7e 0a "       # jle store
            "b0 64 "       # mov al, 100
            "83 fa 64 "    # cmp edx, 100
            "7d 03 "       # jge store
            "0f b6 c2 "    # movzx eax, dl  (1 through 99)
            "88 03"        # store: mov [ebx], al
        ),
        "Clamp castle satisfaction to 0..100 before storing it in a signed byte.",
    )

    # A castle has twelve 31-byte slots, starting at +18. Its per-slot
    # activity bytes follow at +390. Both typed searches use byte offsets.
    # The shared dispatch routine takes source *indices* and copies selected
    # records into a separate army. Its ten-unit destination bound stays intact.
    for va, operation in (
        (0x455F46, "unit presence check"),
        (0x455C1E, "dispatch by unit type"),
    ):
        p.replace(
            va,
            "3d 36 01 00 00",             # cmp eax, 10 * 31
            bytes.fromhex("3d 74 01 00 00"),  # cmp eax, 12 * 31
            f"Search all twelve garrison slots for AI {operation}.",
        )

    # Group selection counts slots in EAX. EDX is the size of the selected
    # index list in bytes. Leave its separate five-index check at 0x45596D.
    p.replace(
        0x455968,
        "83 f8 0a",
        bytes.fromhex("83 f8 0c"),
        "Check all twelve garrison slots when selecting up to five ready units.",
    )
