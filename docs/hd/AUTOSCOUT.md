# Autoscout

## Using the experimental build

In the launcher's settings choose **1920 × 1080** and check **Shift bar and
Autoscout (1080p)**. This optional Complete HD build is for standard maps.
It is separate from the gameplay and save fixes, Framed and World200 builds.
The launcher forgets this choice on exit. The ordinary resolution presets
and the stable build are unchanged.

On the ordinary human map, holding either Shift key temporarily replaces the
six action buttons with a second page. Its upper-left button shows an
original brass compass on a rolled chart. The green check marks an assigned
army. A lock means no whole army is selected, and an hourglass means the
player has a pending order. The other five recesses have no commands.
Release Shift to recover all six actions, including Build. If you release
Shift during a click, the second page stays visible until you release the
mouse button. A small compass marks the selected scout on the normal bar.
Hover over the Shift compass before assigning an army to see how many
units will move. The caption also explains why the button is locked or
whether an enemy sighting or trap stopped the selected scout.

1. Select the whole army, including any builders and escorts.
2. Hold either Shift key and click the compass once. Repeat for as many
   of your armies as you want. The army keeps its points until your next turn.
3. After the usual turn notices, each scout moves in army-slot order.
   The turn stays open for your commands.
4. Hold Shift and click the compass again to turn scouting off. A manual order takes
   priority. Finish or cancel an existing route before enabling Autoscout.

An enemy sighting switches that scout off until you explicitly assign it
again. It keeps any unspent movement. If an ambush forces combat, the
game's combat rules can spend all remaining points. Other scouts may finish.
Assignments are in memory only. Saving does not cancel them. Loading a game
or starting another map clears them. No save conversion is needed.

On the ordinary map, System and Map stay at the top left and End Turn
at the top right. Use Tab to select the next army, Space to center the
view, N for the next building and B to open Build. F5 and F9 open Save
and Load. E ends the turn. Opening and cancelling Build, Save or Load
leaves your assignment in place. When using Build, Road or Trap, both
Shift keys leave the six construction buttons in place.

For a command-line preview without launching the game, use
`python -B src/launcher/run.py --autoscout --describe-plan`. To play, use
`python -B src/launcher/run.py --autoscout --launch --yes-launch` with your
own copy of Clash.

## Movement and visibility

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
python -B tools/test_map_shift_bar.py -v
python -B tools/test_autoscout_candidate.py -v
```

For a locally prepared executable, add `--candidate PATH_TO_EXE` to the last
command. It checks the candidate hash, both scout sections, all 22 call
sites, the inherited map shortcut callbacks and the corner controls.

For intentional updates use `--write` and review the generated changes.
The compiler helper accepts only a single code section with internal relative
calls. It rejects imports, external data, unmanaged fixups and malformed
objects. The Unicorn tests execute the generated instructions at two image
bases against synthetic callbacks. They test turn ownership, affordability,
single-step orders, visibility changes, independent armies and session reset.
An independent search enumerates paths on 32 small maps and checks the
first waypoint against the cheapest reachable destinations and their
visibility gains. These tests do not establish native movement, visual
or physical input behavior.

The Shift tests exercise the game's two map call sites with synthetic
buffers and callbacks. They check page switching, click ownership, the five
empty cells, focus and modal guards, map redraws and all four tile bounds.
The compass is a new indexed sprite in `src/patcher/map_shift_bar.py`.
No originals or captured pixels are bundled.
