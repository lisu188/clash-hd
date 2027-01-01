# Autoscout

The experimental movement code targets human turns on standard Complete HD maps.
The first checkpoint contains the movement policy and its CPU tests. It has no
launcher selection or effect on the default game.

An assignment belongs to one whole army and its player. At the start of a
human turn, the scout searches the player's explored tiles for the cheapest
reachable edge of the unknown area. Within one point of that cost it favors
the destination likely to show the most new terrain. Ties use map order.
The search calls the game's merged movement costs on known tiles. The
directional movement planner must confirm one adjacent waypoint and the
whole army must be able to afford it. A bridge conversion or other detour
that produces a longer order cannot run as one step.

Clash owns the movement charge, occupancy, sight, traps and encounters.
A scout stops on a newly visible foreign army. This includes a hidden unit
exposed on already explored ground, or one exposed before the first charge.
Other scouts can continue after the game returns control to the map. A
blocked army keeps its unspent points and can try again next turn.

## Developer checks

`src/patcher/autoscout.c` is the original, freestanding 32-bit implementation.
`autoscout_native.py` contains its position-independent instructions. The
player needs no compiler. Changes to the C source require regeneration with
the x86 MSVC 14.44.35207 toolchain. Pass an absolute path to the compiler.

```powershell
$compiler = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC\14.44.35207\bin\Hostx64\x86\cl.exe"
python -B tools/compile_autoscout.py --compiler $compiler --check
python -B tools/test_compile_autoscout.py -v
python -B tools/test_map_autoscout.py -v
```

For intentional updates use `--write` and review the generated changes.
The compiler helper accepts only a single code section with internal relative
calls. It rejects imports, external data, unmanaged fixups and malformed
objects. The Unicorn tests execute the generated instructions at two image
bases against synthetic callbacks. They test turn ownership, affordability,
single-step orders, visibility changes, independent armies and session reset.
They do not establish native movement, visual or physical input behavior.
