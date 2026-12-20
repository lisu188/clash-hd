"""In-place x86 fixes for the validation build of the original Clash95.

The caller authenticates the input image. Each replace also checks the
complete instruction span independently. No code or pointer is relocated.
"""


def build(p):
    """Apply the five combat, event and building-effect corrections."""
    # 04. Stack fatigue. Keep the existing predicate, type exemptions and
    # signed low-byte delta. Add in 32 bits and clamp before the only store.
    # EBX holds the predicate for subsequent slots. The loop immediately
    # increments ECX and advances EDX at 0x41284E, replacing arithmetic flags.
    p.replace(
        0x41282E,
        "8a442404 8a620a 00c4 88620a 0fbec4 85c0 7c2e "
        "0fbe420a 83f864 7e04 c6420a64",
        bytes.fromhex(
            "0fbe442404 "  # movsx eax, byte [esp+4] (delta)
            "53 0fbe5a0a "  # push ebx / movsx ebx, byte [edx+10]
            "01d8 5b "      # add eax, ebx / pop ebx
            "85c0 7902 31c0 "  # test eax, eax / jns +2 / xor eax, eax
            "83f864 7e05 b864000000 "  # cmp eax, 100 / jle +5 / mov eax, 100
            "88420a"        # mov [edx+10], al
        ),
        "04 Clamp stack fatigue to 0..100 before narrowing the signed sum",
    )

    # 06. Temple and treasure rolls are zero-based. The current row owns
    # draws strictly below the cumulative total, excluding its upper bound.
    p.replace(
        0x4401F2,
        "39da 7d05",
        bytes.fromhex("39da 7f05"),  # cmp edx, ebx / jg selected
        "06 Use half-open weighted draw intervals for temples and treasure",
    )

    # 08. After the first pass, EAX is the minimum HP (0..100) and EDI is
    # zero. Swap so EDI retains that minimum and reset EAX for the second
    # search. ESI still names the first minimum. For seven intact sections
    # the >= comparison skips every row before ESI is consulted.
    p.replace(
        0x41C43A,
        "89e9 01c7 31d2 31db 8a99a6010000 39c3 7d06 39f2 7402 "
        "89d8 42 41 83fa07 7ce7",
        bytes.fromhex(
            "89e9 97 b064 31d2 "  # mov ecx, ebp / xchg eax, edi / mov al, 100 / xor edx, edx
            "0fb699a6010000 "  # 0x41C441: movzx ebx, byte [ecx+422]
            "39c3 7d06 39f2 7402 89d8 "  # retain smallest HP outside the first index
            "42 41 83fa07 7ce8"  # next index and section / jl 0x41C441
        ),
        "08 Average two distinct weakest wall sections in siege calculations",
    )

    # 09. Keep the stock AP divisor, melee-only branch and exemption bit.
    # The compact zero-extension frees space for a signed floor at zero.
    # EDX is reloaded and EAX replaced by the slot at 0x41C25C. The original
    # effective attack call and multiplication at 0x41C260 remain intact.
    p.replace(
        0x41C23C,
        "31d2 8a5118 bf05000000 89d0 c1fa1f f7ff 8a7112 8d78ff "
        "f6c601 7504 2b7c2404",
        bytes.fromhex(
            "0fb64118 31d2 "  # movzx eax, byte [ecx+24] / xor edx, edx
            "bf05000000 f7ff "  # mov edi, 5 / idiv edi
            "8d78ff f6411201 7504 "  # lea edi, [eax-1] / test byte [ecx+18], 1 / jnz +4
            "2b7c2404 "  # sub edi, [esp+4] (wall penalty)
            "85ff 7902 31ff"  # test edi, edi / jns +2 / xor edi, edi
        ),
        "09 Prevent a negative melee multiplier from reducing allied attack",
    )

    # 11. Use the same signed Y byte as the upper check and the increment.
    # Keep the absolute operand at the existing HIGHLOW relocation site.
    p.replace(
        0x4165CE,
        "0fbe81b8695200",
        bytes.fromhex("0fbe81b9695200"),  # movsx eax, byte [ecx+0x5269B9]
        "11 Check the vertical offset for the lower building-effect Y bound",
    )
