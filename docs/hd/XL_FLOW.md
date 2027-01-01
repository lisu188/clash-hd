# Standard and XL session flow

`src/world200/xl_flow.py` supplies the native lifecycle for the experimental
1920×1080 menu integration. It is an installer for an authenticated patch plan,
not a launch recipe. It does not expose XL maps, change the stable stage,
construct a map, or read or write a save. The picker and the file-pair verifier
are separate integration work.

## Interface

Install the layout provider first. Before `xl_flow.install(plan)`, register:

| Symbol | Contract |
| --- | --- |
| `xl_mode` | DWORD, initially 0: Standard; 1: XL. Outside game data. |
| `xl_switch_layout` | EAX = requested mode. Return EAX = 1 or 0, preserving other registers. Invalid modes leave the current mode unchanged. |
| `xl_create_game` | EAX = catalog ID 20 or 21, EDX = five 1,423-byte lobby records. Return EAX = 1 or 0, preserving other registers. |
| `xl_load_pair` | EAX = slot 0–9, EDX = mode 0 or 1. Consume the same pair frozen by preflight. Return EAX = 1 or 0, preserving other registers. |

Callbacks use the native register convention, consume no stack arguments and
must return with a balanced stack. Constructor and loader failures leave native
resource globals accurate so the flow can release partial state. They must not
run `PlayGame`, change `xl_mode`, independently unload the world, or enter a menu.
The mode is selected before `WorldMap_Initialize`, after the previous world has
finished cleanup. The callbacks run with `xl_ready = 0`.

The flow exports `xl_queue_load(EAX=slot, EDX=mode)`, returning a Boolean and
preserving all other general registers. Call it only after successful preflight
has frozen a matching pair. It stores `xl_pending_slot` and `xl_pending_mode`
together and changes no active-world state. Invalid arguments leave the previous
request intact. Slots 0–9 are ordinary player slots; slot 10 is reserved.
Call `xl_cancel_load()` when canceling or changing the Load view. It clears both
pending fields to −1 and preserves general registers. Neither function changes
the native pending slot; the existing in-game action sets that after confirmation.

The selected slot must match the pending request before loading. Main-menu and
secondary Load callers use the same dispatcher. An in-game load leaves the old
mode selected through native render-hook, minimap, sprite and world cleanup.
Only then does the flow select the target layout and initialize its resources.

The original main New Game calls at `0x44819C` and `0x448217` admit IDs 0–21.
The alternate native wrapper at `0x449B50` uses its own preparation at
`0x449B5C`, admitting only Standard IDs 0–19 before initialization, followed by
the shared setup/Play adapter at `0x449BD8`. The supplied parent's direct-code
and relocated-pointer scan found no caller of that alternate wrapper. Its
entry contract is guarded without claiming it is a reachable menu route.
Both New Game and Load adapters return zero, as the final displaced native
`PlayGame` call did. Failure also returns zero after reporting the error.

`xl_last_map` starts at 20. Only a completed New Game setup updates it; loads,
campaigns and failed XL construction leave it unchanged. The original Standard
setup returns a player-record offset, including zero on a valid player-0 start.
The flow deliberately does not interpret that result as a Boolean.

`xl_new_failed` is set only when New Game preparation or construction fails.
Successful initialization or setup clears it before Play, so a later Load
failure cannot masquerade as a failed New Game. The picker consumes this
outcome when reopening to restore a failed XL attempt's controller and name
fields once; it never uses it to update `xl_last_map`.

## Lifetime and recovery

`xl_phase` records resource ownership: 0 before initialization or after cleanup,
1 after `WorldMap_Initialize`, and 2 during construction/loading or a live world.
`xl_ready` becomes 1 only immediately before entering `PlayGame`. `xl_running`
guards the one outer session loop. These values, the pending pair and remembered
map stay outside the fixed game image and saves.

The hooks at `0x40BAB6` and `0x40BACC` return reload and next-mission outcomes to
that loop. They do not recursively enter another `PlayGame`. Campaign setup still
uses `0x460370`, including its original mission pages and options preservation.
Its internal Play call returns to the loop while the loop is active. Fresh
campaigns and continuations select Standard before initialization. The existing
mission decision retains final missions 9 and 19 and uses the loaded mission.

On failure, `xl_release_partial()` consumes the phase before destroying the
minimap, unloading resources and resetting rules. It clears the minimap and
palette pointers, which native destruction leaves behind. Calling it again has
no effect. `xl_finish_menu()` clears pending requests and turn flags, restores
the saved centered menu picture through the existing Complete HD adapter, and
clears the failed mission identity. A native scroll reports failure in Polish,
English or German; an unknown language uses Polish. Recovery sets
`xl_notice_pending = 1` and returns to the main menu. The hook at `0x447BF1`
shows the scroll only after the native menu has redrawn, restored its palette
at `0x447BB2`, and presented its cursor at `0x447BEC`. It consumes the pending
notice once while preserving registers and flags, then replays the original
menu exit-flag read. `xl_error` remains 1 after dismissal for inspection; the
next successful initialization clears both the error and any pending notice.

The normal menu loop owns its subsequent redraw. The error path does not pretend
that a partially restored old match can continue. A rejected preflight must stay
in the existing dialog without starting this transition.

The original direct command-line game bootstraps are outside this integration
contract. The integrated launcher must enter the normal main menu. The protected
stable and standalone World200 recipes remain unchanged.

## Verification on 1 January 2027

```powershell
python -B tools/test_world200_xl_flow.py -v
python -B tools/test_world200_xl_flow.py --parent $parent -v
```

The local parent must have SHA-256
`81804ba80e41eff45c5cb6ff0f6607306b1bddbf0494d85c3a45c27d2c2ce2ef`.
The optional command authenticates that image, verifies every displaced byte,
builds the patch plan in memory, and executes the parent's actual campaign and
post-cleanup control spans with modeled external callbacks. No candidate file,
game process, wrapper, display, input injection or save file is produced.

All 20 checks passed with Unicorn 2.1.4 and the authenticated parent. The CPU
checks run at preferred base `0x400000` and relocated base `0x2400000`. They cover
valid Standard zero and sparse-offset returns; both XL IDs; invalid IDs; failed
construction and layout switching; both menu Load callers; Standard/XL reloads;
late failure followed by another Standard and XL start; canceled and mismatched
requests; both campaigns and their terminal missions; three error languages;
1,000 repeated loads; and 100 campaign/load cycles with constant Play stack depth.
The original reload-tail control reaches Play after a forced load failure and
grows the stack; the installed flow skips Play and restores the menu once.

The additional caller regression executes the alternate wrapper's original
7 KiB stack roster, selector table, setup calls and balanced return at both
image bases, with resource and player-reset callbacks modeled. Before the fix,
it sent a Standard scenario to the constructor with XL layout still selected.
The fixed wrapper selects Standard for IDs 0 and 19 and recovers without Play
for IDs 20, 21, 22 and −1. A separate regression failed because the New Game
adapter returned 21; it now verifies zero results for successful and failed
New Game and Load calls. Only successful New Game changes `xl_last_map`.

The static handoff trace distinguishes cleanup from surface ownership. Ordinary
quit and campaign continuation pass `0x40BA83`, which restores the retained
640×480 menu picture and releases the temporary large picture. A pending
in-game Load branches at `0x40BA7C` and retains that large picture; the next
Play entry's width check at `0x4E988A` reuses it. Failed reload reaches the
explicit menu restoration through `xl_recover`. The current lifecycle CPU
fixture models that drawing callback; real pixels and the resulting camera
remain separate hidden-integration checks.

The failed-Load regression executes the authenticated main-menu exit from
`0x448B07` through the return at `0x448B79`, followed by the actual menu
palette/cursor span `0x447B81`–`0x447BFE`. The old recovery opened its modal
after fade-out and before any palette restoration. The fixed path returns
without opening it, then delivers it after native fade-in and cursor setup.
External fade, file, resource and drawing functions are modeled. A separate
check verifies one-time delivery, unchanged registers and flags, the native
exit-flag read, and resetting the diagnostic on a later initialization.

The retained hidden diagnostic `C:\ClashTests\xl-4195\late-370c78` independently
confirmed the earlier black-modal defect at 1920×1080 with build
`af8c7127052115e6ece360c455e7f4a4b52049c2a0ab08bab3e16d55580ee3d4`, stage
`complete-hd-map-keys-1920x1080-xl-views-validation`. It appended one byte to
a private Standard FAC file after preflight. The stable failure frame's palette
maximum was zero; after dismissing the unseen modal, the menu frame's maximum
was 255. Those frames predate the deferred-notice fix and are failure evidence,
not acceptance of the successor. A later capture-helper exception in that run
does not invalidate the recorded earlier palette observations or establish
completion of the subsequent map capture.

External constructor, file, resource and drawing functions are modeled in those
CPU checks. They do not prove a rendered menu, real allocation failure handling,
five-player game setup, native FAC restoration, physical input or a complete
integrated game. Hidden runtime and the packaged integrated build remain required.

## Menu notice colors

The deferred notice now uses `src/world200/xl_notice.py`, shared with the main
and secondary Load preflight failures. The previous tactical parchment used
gameplay palette indices against the menu palette, producing a turquoise panel
with dark text in the retained hidden `late2-10e3c5` failed-load frame.

Two authenticated instruction spans, `0x4453EC` and `0x4457BA`, select a menu
style only while `xl_menu_message` owns the native information window. The
400×120 panel stays inside the centered 640×480 menu at `(760,480)`. Its frame
and field use the nearest gray entries in the current menu palette. The panel
has its own 400×120 memory surface and uses the native copy to the DirectDraw
primary; it never treats the primary's `+4` field as linear pixels. Text uses
the menu-remapped font 18. The native routine still owns backing allocation,
rectangle capture, input wait, restoration and release. The wrapper restores
the caller's font, renderer, registers, flags and prior style state. In-game
Load and Save failures retain the normal gameplay parchment.

```powershell
python -B tools/test_xl_notice.py -v
python -B tools/test_xl_notice.py --parent $parent -v
```

The seven checks include an original-code replay at both image bases with
rendering and input callbacks modeled. They verify the exact saved rectangle,
untouched outside pixels, complete restoration including a modeled glyph,
native wait/release order, and the unchanged ordinary parchment path. The
control with the style hook removed still enters the original parchment load.
The source lane skips those four original-backed checks without a local
parent. These CPU results do not establish actual font appearance, wrapper
colors or physical dismissal; a new hidden rendering replay remains required.

The first styled candidate, `0eff212f`, retained in hidden run
`C:\ClashTests\xl-4195\late3-d71814`, displayed neither error. Its guard
required a linear primary pointer, so it returned before `0x445360`. The CPU
fixture now models a DirectDraw primary with no pixel pointer and retains the
old guard as a failing control. That original failure remains separate from
the corrected memory-surface implementation and its pending hidden replay.
