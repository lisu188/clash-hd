# XL elimination and match endings

`src/world200/xl_end.py` supplies outcome scrolls for the experimental
integrated XL build. Install it after [the session flow](XL_FLOW.md), which
owns `xl_mode` and `xl_ready`. It adds no playable recipe or launcher option.
The standalone World200 ending module remains separate.

Only a live XL free game uses these scrolls: mode and readiness must both be
1, and the active mission must be −1. Standard games and campaigns replay
the original hide-pointer call and continue through their existing music,
fade and video path. No global movie or audio routine is replaced.

The installer changes the calls at `0x4510F3` and `0x451187`. It authenticates
their original bytes and uses the existing native decisions and returns:

| Native outcome | XL notice | What follows |
| --- | --- | --- |
| A human is eliminated; another human and an opponent remain | Elimination; the match continues | The original survivor check returns 0 and the normal turn handoff continues. |
| A human is eliminated; exactly one human remains | Elimination, without a continuation or menu-return claim | The original turn handoff reaches that player; its sole-survivor check then declares victory. |
| The last human is eliminated, including with multiple computers left | Defeat; return to the main menu | The original survivor check returns 1 and the caller sets its loss and exit flags. |
| The native sole-survivor check finds a winner | Victory; return to the main menu | The original winning epilogue returns 1 and the caller sets completion and exit flags. |

The defeat site runs after the original code clears that player's active
field. The notice scan uses the same five active and human-controller fields
as the native survivor check. A closed or eliminated seat with a retained
human flag does not count. A continuing match requires at least two active
seats and at least one active human after elimination.

Every notice is available in Polish, English and German; an unknown language
uses Polish. The native modal is called before the displaced hide-pointer
call. After dismissal the XL path hides the pointer, stops music and resumes
the native survivor scan or winning epilogue. Continuing hotseat retains the
native map-music restart. The session flow owns world cleanup and menu return;
the ending module does not exit the program, select a layout or change a turn.

## Verification on 1 January 2027

```powershell
python -B tools/test_world200_xl_end.py -v
python -B tools/test_world200_xl_end.py --parent $parent -v
```

The local parent must have SHA-256
`81804ba80e41eff45c5cb6ff0f6607306b1bddbf0494d85c3a45c27d2c2ce2ef`.
All 11 checks passed with Unicorn 2.1.4. At preferred base `0x400000` and
relocated base `0x2400000`, 810 remaining-roster cases check the notice choice.
Every notice is checked in each language and with the fallback language.

The optional original-backed lane runs the parent's defeat and winner bodies,
the human-loop outcome flags and the next-player/view selection. It compares
Standard and campaign presentation, video arguments and game records against
the unmodified parent. The handoff changes only its expected game fields; it
does not rewrite player visibility. The parent's existing centered-camera
adapter converts saved coordinates `(24, 33)` to live coordinates `(14, 28)`.
That isolated handoff uses the parent's Standard camera bounds; integrated
200×200 rendering and handoff remain a separate validation requirement.

The native modal's final presentation and button-wait span also runs with
modeled left and right button results. Both reach dismissal after presentation.
Drawing, cursor presentation, sound, movie and button callbacks are modeled.
These CPU checks establish no visible pointer, text fit, actual input, complete
Windows match, cleanup or menu-rendering result. Hidden integrated gameplay is
still required. No game, wrapper, display or save file is started or produced.
