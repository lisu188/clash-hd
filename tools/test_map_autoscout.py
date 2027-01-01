"""Run the shipping x86 scout with synthetic game callbacks. No game required."""

import hashlib
from pathlib import Path
import random
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.patcher import autoscout_native as native

try:
    import unicorn as uc
    from unicorn import x86_const as x86
except ImportError:
    uc = x86 = None

GAME, PATH, SP, STOP = 0x20000000, 0x200A0000, 0x200FF000, 0x200FF100
STATUS, TOGGLE, TURN, RESET, INVALIDATE, POINTER, EXECUTE, BEFORE, AFTER, TRAP, HINT = range(11)
ARMIES = GAME + 0x23EE6
COST, PLAN, MOVE = 0x413F50, 0x4147A0, 0x410330


def army(i):
    return ARMIES + 725 * i


def cell(x, y):
    return GAME + 0x87D56 + x * 200 + y * 2


class Source(unittest.TestCase):
    def test_module_is_tied_to_its_only_source(self):
        src = Path(native.__file__).with_name("autoscout.c").read_bytes()
        self.assertEqual(native.SOURCE_SHA256, hashlib.sha256(src.replace(b"\r\n", b"\n")).hexdigest())
        self.assertEqual(set(native.ENTRIES), {"dispatch"})
        self.assertIn(native.ENTRIES["dispatch"], range(len(native.TEXT)))


class Board:
    """Stand-ins for the game's register calls. The search, gates and loop are real x86."""

    def __init__(self, base=0x400000, width=12, height=5):
        self.base = base
        self.code = base + 0x644000
        self.state = base + 0x684000
        self.cpu = cpu = uc.Uc(uc.UC_ARCH_X86, uc.UC_MODE_32)
        cpu.mem_map(base, 0x700000)
        cpu.mem_map(GAME, 0x100000)
        cpu.mem_write(self.code, native.TEXT)
        self.width, self.height = width, height
        self.charges, self.orders, self.cost_reads = [], [], set()
        self.prices = {}
        self.reject, self.expand = set(), set()
        self.on_move = None
        self.before_move = None
        self.put(self.va(0x5202E4), GAME)
        self.put(self.va(0x5199D8), self.va(0x40AD40))
        self.put(GAME + 0x222E0, width)
        self.put(GAME + 0x222E4, height)
        self.put(GAME + 0x222F6, 1, "H")
        self.put(GAME + 0x8F286, 0xFFFFFFFF)
        self.put(GAME + 0x8F28A, 0xFFFFFFFF)
        cpu.mem_write(cell(0, 0), b"\xff" * 20000)
        self.player(0)
        self.select(0)
        for f in (COST, PLAN, MOVE, 0x408200, 0x40F8B0, 0x413920, 0x410010, 0x461C70, 0x411F60):
            cpu.mem_write(self.va(f), b"\xc2\x04\x00" if f == PLAN else b"\xc3")
            cpu.hook_add(uc.UC_HOOK_CODE, self.callback, begin=self.va(f), end=self.va(f))

    def va(self, address):
        return address - 0x400000 + self.base

    def get(self, address, fmt="I"):
        return struct.unpack("<" + fmt, self.cpu.mem_read(address, struct.calcsize("<" + fmt)))[0]

    def put(self, address, value, fmt="I"):
        self.cpu.mem_write(address, struct.pack("<" + fmt, value))

    def player(self, p, human=1):
        self.put(self.va(0x5202EC), p)
        self.put(GAME + 0x23EC3, p)
        self.put(GAME + 0x23EC7, p)
        self.put(GAME + 0x222F8 + 1423 * p, 1)
        self.put(GAME + 0x22313 + 1423 * p, human)
        self.p = p

    def select(self, i):
        self.put(self.va(0x511B58), i)

    def stack(self, i, x, y, ap=(20,), owner=0, hidden=0):
        a = army(i)
        self.cpu.mem_write(a, bytes(725))
        self.put(a, x, "H")
        self.put(a + 2, y, "H")
        self.put(a + 4, owner, "B")
        self.put(a + 720, hidden, "B")
        for j in range(10):
            self.put(a + 6 + 31 * j, 1 if j < len(ap) else 65535, "H")
            if j < len(ap):
                self.put(a + 14 + 31 * j, ap[j], "B")
        self.put(cell(x, y), i, "H")

    def budgets(self, i):
        return [
            self.get(army(i) + 14 + 31 * j, "B")
            for j in range(10)
            if self.get(army(i) + 6 + 31 * j, "H") != 65535
        ]

    def reveal(self, right):
        for x in range(min(self.width, right + 1)):
            for y in range(self.height):
                addr = GAME + 0x22331 + 1423 * self.p + 13 * x + y // 8
                self.put(addr, self.get(addr, "B") | (1 << (y % 8)), "B")

    def run(self, event, arg=0):
        self.cpu.mem_write(SP, struct.pack("<5I", STOP, self.state, self.base, event, arg))
        self.cpu.reg_write(x86.UC_X86_REG_ESP, SP)
        self.cpu.emu_start(self.code + native.ENTRIES["dispatch"], STOP, count=15_000_000)
        if self.cpu.reg_read(x86.UC_X86_REG_EIP) != STOP or self.cpu.reg_read(x86.UC_X86_REG_ESP) != SP + 4:
            raise AssertionError("unbalanced native call or non-terminating scout loop")
        return self.cpu.reg_read(x86.UC_X86_REG_EAX)

    def callback(self, cpu, pc, *_):
        f = pc - self.base + 0x400000
        a, d, b, c = [cpu.reg_read(getattr(x86, "UC_X86_REG_E" + name)) for name in ("AX", "DX", "BX", "CX")]
        result = 0
        if f == 0x40F8B0:
            result = 2
        elif f == 0x410010:
            result = min(self.budgets((a - ARMIES) // 725))
        elif f == 0x408200:
            i = self.get(cell(a, d), "H")
            result = int(self.get(army(i) + 4, "B") != self.p and not self.get(army(i) + 720, "B"))
        elif f == COST:
            self.cost_reads.add((b, c))
            result = self.prices.get((b, c), 4)
        elif f == PLAN:
            y = self.get(cpu.reg_read(x86.UC_X86_REG_ESP) + 4)
            self.orders.append((a, d, b, c, y))
            price = self.prices.get((c, y), 4)
            if d != c and b != y:
                price = price * 23 // 16
            self.put(PATH, 2 if (c, y) in self.expand else 1)
            self.put(PATH + 4, (price << 16) | (y << 8) | c)
            if (c, y) not in self.reject:
                result = PATH
        elif f == 0x411F60:
            result = int(
                self.get(army(a) + 316) == 1 and self.get(army(a) + 322, "H") <= min(self.budgets(a))
            )
        elif f == MOVE:
            stack = army(a)
            if self.before_move:
                self.before_move(self, a)
            if self.get(stack + 316) != 1 or d != 1:
                raise AssertionError("only a single animated waypoint can be submitted")
            step = self.get(stack + 320)
            x, y, price = step & 255, (step >> 8) & 255, step >> 16
            self.charges.append((a, x, y, price))
            self.put(cell(self.get(stack, "H"), self.get(stack + 2, "H")), 65535, "H")
            self.put(stack, x, "H")
            self.put(stack + 2, y, "H")
            self.put(cell(x, y), a, "H")
            for j, points in enumerate(self.budgets(a)):
                self.put(stack + 14 + j * 31, points - price, "B")
            self.put(stack + 316, 0)
            if self.on_move:
                self.on_move(self, a)
        cpu.reg_write(x86.UC_X86_REG_EAX, result)


@unittest.skipUnless(uc, "Unicorn needed to execute the emitted scout")
class Scouting(unittest.TestCase):
    def board(self, *args, ap=(20,), **kwargs):
        b = Board(*args, **kwargs)
        b.stack(0, 1, 2, ap)
        b.reveal(3)
        self.assertEqual(b.run(TOGGLE), 2)
        self.assertEqual(b.charges, [])
        return b

    def test_paid_step_reveal_and_manual_only_restart(self):
        for base in (0x400000, 0x10400000):
            b = self.board(base, ap=(15, 15, 19, 21))
            b.stack(1, 5, 2, owner=1)
            b.on_move = lambda game, _: game.reveal(4)
            b.run(TURN)
            self.assertEqual(b.charges, [(0, 2, 2, 4)])
            self.assertEqual(b.budgets(0), [11, 11, 15, 17])
            self.assertEqual(b.get(army(0) + 316), 0)
            self.assertEqual(b.run(STATUS), 1)
            self.assertEqual(b.run(HINT), 4)
            b.put(GAME + 0x222F6, 2, "H")
            b.run(TURN)
            self.assertEqual(len(b.charges), 1)
            self.assertEqual(b.run(HINT), 4)
            self.assertEqual(b.run(TOGGLE), 2)
            self.assertEqual(b.run(HINT), 2)
            b.run(TURN)
            self.assertEqual(len(b.charges), 1)
            b.put(GAME + 0x222F6, 3, "H")
            b.run(TURN)
            self.assertGreater(len(b.charges), 1)

    def test_contact_hint_is_local_to_the_army_and_its_lifetime(self):
        for event in (RESET, INVALIDATE, POINTER, EXECUTE):
            b = self.board()
            b.stack(1, 5, 2, owner=1)
            b.stack(2, 0, 0)
            b.on_move = lambda game, _: game.reveal(4)
            b.run(TURN)
            b.select(2)
            self.assertEqual(b.run(HINT), 1)
            b.select(0)
            self.assertEqual(b.run(HINT), 4)
            if event == EXECUTE:
                b.put(army(0) + 316, 1)
            b.run(event, army(0) if event == POINTER else 0)
            b.put(army(0) + 316, 0)
            self.assertEqual(b.run(HINT), 1)

    def test_hover_counts_the_whole_army_without_changing_click_state(self):
        from src.patcher.map_shift_bar import HINTS

        b = Board()
        for n in range(1, 11):
            b.stack(0, 1, 2, ap=(20,) * n)
            prompt = HINTS[b.run(HINT)]
            self.assertEqual(prompt[1], f"Autoscout next turn ({n} unit{'s' if n > 1 else ''})")
            for language in prompt:
                self.assertIn(f"({n} ", language)
            self.assertEqual(b.run(STATUS), 1)
            self.assertEqual(b.run(TOGGLE), 2)
            self.assertEqual(b.run(HINT), 2)
            self.assertEqual(b.run(TOGGLE), 1)
        b.put(b.va(0x526F78), 1)
        self.assertEqual(b.run(HINT), 0)

    def test_enemy_unhidden_on_previously_known_ground(self):
        b = self.board()
        b.stack(1, 3, 1, owner=1, hidden=1)
        b.on_move = lambda game, _: game.put(army(1) + 720, 0, "B")
        b.run(TURN)
        self.assertEqual(len(b.charges), 1)
        self.assertEqual(b.run(STATUS), 1)

    def test_pre_spend_reveal_interrupts_only_a_scout_order(self):
        b = self.board()
        b.stack(1, 2, 1, owner=1)
        b.put(army(0) + 316, 1)
        b.run(BEFORE)
        self.assertEqual(b.get(army(0) + 316), 1)  # manual case
        b.put(b.state + 20, 1)  # inside turn
        b.put(b.state + 24, 0)  # the selected actor owns this pending order
        b.run(TURN)
        b.run(BEFORE)
        self.assertEqual(b.get(army(0) + 316), 0)
        self.assertEqual(b.charges, [])
        self.assertEqual(b.budgets(0), [20])
        b.put(b.state + 20, 0)
        self.assertEqual(b.run(STATUS), 1)

    def test_interrupted_order_never_leaves_an_automatic_step_in_a_save(self):
        for replacement in (False, True):
            b = self.board()

            def suspend(board, i):
                board.put(board.va(0x52698C), 1)
                board.put(army(i) + 316, 1)
                if replacement:
                    board.put(army(i) + 320, 0x00040203)

            b.on_move = suspend
            b.run(TURN)
            self.assertEqual(b.get(army(0) + 316), int(replacement))
            self.assertEqual(len(b.charges), 1)

    def test_replacing_the_game_allocation_cannot_transfer_assignments(self):
        b = self.board()
        copy = GAME + 0x400000
        b.cpu.mem_map(copy, 0x100000)
        b.cpu.mem_write(copy, bytes(b.cpu.mem_read(GAME, 586398)))
        b.put(b.va(0x5202E4), copy)
        self.assertEqual(b.run(STATUS), 1)

    def test_partial_selection_full_stack_and_manual_order(self):
        b = Board()
        b.stack(0, 1, 2, ap=(20,) * 10)
        b.put(b.va(0x526F78) + 9 * 4, 1)
        self.assertEqual(b.run(TOGGLE), 0)
        b.put(b.va(0x526F78) + 9 * 4, 0)
        self.assertEqual(b.run(TOGGLE), 2)
        b.run(EXECUTE, 0)
        self.assertEqual(b.run(STATUS), 2)
        b.put(army(0) + 316, 1)
        b.run(EXECUTE, 0)
        self.assertEqual(b.run(STATUS), 3)
        self.assertEqual(b.get(army(0) + 316), 1)

    def test_search_does_not_use_hidden_terrain_or_enemies(self):
        controls = []
        for hidden in (False, True):
            b = self.board(ap=(6, 17))
            if hidden:
                b.stack(1, 8, 2, owner=1)
                b.prices[5, 3] = 100
            b.run(TURN)
            self.assertTrue(all(x <= 3 for x, _ in b.cost_reads))
            self.assertEqual(b.budgets(0), [2, 13])
            self.assertEqual(b.run(STATUS), 2)
            controls.append((b.orders, b.charges))
        self.assertEqual(*controls)

    def test_already_visible_does_not_stop(self):
        b = self.board(ap=(8,))
        b.stack(1, 4, 0, owner=1)
        b.run(TURN)
        self.assertEqual(b.charges, [(0, 2, 2, 4), (0, 3, 2, 4)])
        self.assertEqual(b.run(STATUS), 2)

    def test_first_step_matches_exhaustive_known_paths(self):
        # A three-column strip ending at x=2. At radius two, interior
        # destinations gain three cells and corners gain two. All steps
        # cost at least two, so continuing past a frontier cannot win.
        rng = random.Random(95)
        for case in range(32):
            budget = rng.randrange(3, 10)
            prices = {(x, y): rng.choice((0, 0, 2, 3, 4, 5, 6, 8))
                      for x in range(3) for y in range(4)}
            paths = []

            def walk(route, spent):
                x, y = route[-1]
                if x == 2:
                    paths.append((spent, y, route[1]))
                    return
                for (u, v), price in prices.items():
                    if not price or (u, v) in route or max(abs(x - u), abs(y - v)) != 1:
                        continue
                    cost = price if x == u or y == v else price * 23 // 16
                    if len(route) > 1 or cost <= budget:
                        walk(route + [(u, v)], spent + cost)

            walk([(0, 1)], 0)
            b = Board(base=0x10400000 if case % 2 else 0x400000, width=5, height=4)
            b.stack(0, 0, 1, (budget,))
            b.reveal(2)
            b.prices = prices
            b.on_move = lambda game, _: game.reveal(4)
            self.assertEqual(b.run(TOGGLE), 2)
            b.run(TURN)
            with self.subTest(case=case):
                if not paths:
                    self.assertFalse(b.orders)
                    continue
                cheapest = min(paths)[0]
                _, cost, target = min((y in (0, 3), d, y) for d, y, _ in paths if d <= cheapest + 1)
                legal = {step for d, y, step in paths if (d, y) == (cost, target)}
                self.assertEqual(len(b.charges), 1)
                self.assertIn(b.charges[0][1:3], legal)

    def test_no_useful_move_no_charge(self):
        for case in ("all explored", "too expensive", "blocked", "rejected", "expanded", "occupied", "port"):
            with self.subTest(case=case):
                b = self.board(ap=(3,) if case == "too expensive" else (10,))
                if case == "all explored":
                    b.reveal(11)
                for y in range(b.height):
                    if case == "blocked" or (case == "port" and y != 2):
                        b.prices[2, y] = 0
                    elif case == "occupied":
                        b.stack(1 + y, 2, y, owner=y % 2)
                    elif case in ("expanded", "rejected"):
                        # Every first step must fail. A wall two cells away
                        # still leaves legal ways to approach its other end.
                        failed = b.expand if case == "expanded" else b.reject
                        failed.update((x, y) for x in range(3))
                if case == "port":
                    b.put(GAME + 0x8F286, 2)
                    b.put(GAME + 0x8F28A, 2)
                b.run(TURN)
                self.assertEqual(b.charges, [])
                self.assertLessEqual(len(b.orders), 8)
                self.assertEqual(b.get(army(0) + 316), 0)
                self.assertEqual(b.run(STATUS), 2)

    def test_obstruction_detour_rejected_steps_and_diagonal_rounding(self):
        for obstruction in ("cost", "rejected", "expanded"):
            b = self.board(ap=(5,))
            if obstruction == "rejected":
                b.reject.add((2, 2))
            elif obstruction == "expanded":
                b.expand.add((2, 2))
            else:
                b.prices[2, 2] = 12
            b.run(TURN)
            self.assertEqual(len(b.charges), 1)
            self.assertIn(b.charges[0], [(0, 2, 1, 5), (0, 2, 3, 5)])
            self.assertEqual(b.budgets(0), [0])

    def test_ownership_splits_identity_and_load(self):
        b = self.board()
        b.run(POINTER, army(0) + 1)
        self.assertEqual(b.run(STATUS), 2)
        b.run(POINTER, army(0))
        self.assertEqual(b.run(STATUS), 1)
        self.assertEqual(b.run(TOGGLE), 2)
        b.run(INVALIDATE, 0)
        b.stack(0, 1, 2)
        self.assertEqual(b.run(STATUS), 1)
        b.put(army(0) + 316, 1)
        self.assertEqual(b.run(TOGGLE), 3)
        self.assertEqual(b.get(army(0) + 316), 1)
        b.put(army(0) + 316, 0)
        b.run(TOGGLE)
        b.run(RESET)
        self.assertEqual(b.run(STATUS), 1)
        b.select(500)
        self.assertEqual(b.run(TOGGLE), 0)
        b.select(0)
        b.player(1)
        self.assertEqual(b.run(TOGGLE), 0)

    def test_human_turn_guards_and_reentry(self):
        b = self.board(ap=(8,))
        b.player(0, 0)
        b.run(TURN)
        b.player(0)
        for address in (GAME + 0x23EC7, GAME + 0x23EC3, b.va(0x52698C), b.va(0x545140)):
            b.put(address, 1)
            b.run(TURN)
            b.put(address, 0)
        self.assertEqual(b.charges, [])
        b.run(TURN)
        b.put(army(0) + 14, 10, "B")
        b.run(TURN)
        self.assertEqual(len(b.charges), 2)
        self.assertEqual(b.budgets(0), [10])

    def test_every_army_slot_can_be_assigned_at_once(self):
        b = Board(width=100, height=100)
        for i in range(500):
            b.stack(i, i % 100, i // 100, ap=(0,))
            b.select(i)
            self.assertEqual(b.run(TOGGLE), 2)
        b.select(500)
        self.assertEqual(b.run(TOGGLE), 0)
        b.run(TURN)
        self.assertFalse(b.orders)
        for i in range(500):
            b.select(i)
            self.assertEqual(b.run(STATUS), 2)
        b.run(RESET)
        for i in range(500):
            b.select(i)
            self.assertEqual(b.run(STATUS), 1)

    def test_multiple_armies_independent_per_player(self):
        b = Board(height=26)
        b.reveal(3)
        for i in range(5):
            b.stack(i, 1, 2 + 5 * i, (20,) if i == 2 else (4,))
            b.select(i)
            self.assertEqual(b.run(TOGGLE), 2)
        b.stack(5, 3, 13, owner=1, hidden=1)

        def sighting(game, i):
            if i == 2 and game.budgets(i) == [12]:
                game.put(army(5) + 720, 0, "B")

        b.on_move = sighting
        b.run(TURN)
        self.assertEqual([i for i, *_ in b.charges], [0, 1, 2, 2, 3, 4])
        self.assertEqual(b.budgets(2), [12])
        for i in range(5):
            b.select(i)
            self.assertEqual(b.run(STATUS), 1 if i == 2 else 2)
        b.player(1)
        b.reveal(5)
        b.stack(499, 1, 20, (4,), owner=1)
        b.select(499)
        self.assertEqual(b.run(TOGGLE), 2)
        b.run(TURN)
        self.assertEqual(b.charges[-1][0], 499)
        b.run(RESET)
        for p, i in ((0, 1), (1, 499)):
            b.player(p)
            b.select(i)
            self.assertEqual(b.run(STATUS), 1)


if __name__ == "__main__":
    unittest.main()
