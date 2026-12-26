# Expanded tactical battle: 1280x720 validation

> Historical report · [Battle window](../docs/hd/RELEASE_1080P_200X200.md) · [Report index](README.md) · [Player setup](../docs/hd/INSTALL.md)

The new `-castlecenter-all-battlehd` suffix selects an expanded tactical battle
lane. It accepts only `1280x720`; the existing centered battle stages and the
800x600 stable default remain unchanged. This lane is not promoted.

The September 24 input repair (private `battle-hd-input-fix-20260924.md`)
supersedes the earlier review executable with candidate `99D92EC7…B3C7E87`.
Its native relative-input and cursor-bounds fixtures pass. Hidden helpers pass
7/7; the forced lifecycle remains incomplete at 11/14. The user kept visible
validation pending and selected headless operation as the default.

The [September 26 checkpoint](battle_hd_merge_checkpoint_20260926.md) records
the subsequent candidate `0EDEF38D…1946CA0`. It also covers native banner/results
intervals that use the default renderer while a battle object remains live.
The completed hidden observer sees the relative path during the banner;
failed device reads still prevent cursor/input acceptance. Source checks and
the exact candidate are reviewable independently of that missing evidence.
The earlier `99D92` observations remain in their own
headless follow-up (private `battle-hd-headless-followup-20260924.md`).

The September 19 approved visible attempt (private `battle-hd-visible-attempt-20260919.md`)
was reviewed on September 24. It stopped at a startup worker debugger breakpoint
before battle readiness; cleanup passed, while visible/input acceptance remains
pending. The new standalone probe preserves native acquisition and the isolated
controller binds approval, artifacts and exact process ownership.

The September 24 reruns (private `battle-hd-visible-rerun-20260924.md`)
subsequently display the real 16x7 battle, observe six native descriptors and
successful mouse/keyboard acquisition, and retain an automated banner dismissal.
Their 853x480 logical JPEG captures show the frame/sidebar; the final three
are identical and pass advisory tear checks. Relative cursor motion then exposes
an inherited mapping defect. Command/movement/attack, map return, manual input
and full acceptance remain unproven. Both reruns have verified owned cleanup.
The report binds the exact tested 7D04 bytes independently of corrective work.

## Layout and implementation

- Battlefield capacity: 17 columns by 7 rows of native 64-pixel tiles, in the
  half-open rectangle `(32,136)-(1120,584)`.
- Original right sidebar: `(1120,120)-(1280,600)`. Six command descriptors,
  stats, hover tests, animation destinations, banners and dialogs follow the
  displayed coordinates. Border strips repeat across the widened frame.
- The shared results message is scoped at its battle call site. Its original
  640-pixel width is retained; artwork, text, capture and restoration share a
  centered origin. Other users of that shared message keep native placement.
- Arena data, combat rules and saves remain native. Render only real cells;
  short maps leave cleared, noninteractive slots. Horizontal camera range is
  `0..max(0, arena_columns-17)` and vertical camera position remains zero.
- `src/patcher/battle_hd_layout.py` is the geometry contract. The separate
  core/HUD modules contain original-byte records and assembly with its exact
  generated encodings. Production patching requires only the Python standard
  library. Keystone and Unicorn are optional development verification tools.
- The `.btlhd` section is appended at original EOF `0x12CE00`, maps at
  VA `0x562000` / RVA `0x162000`, and reserves 64 KiB. The original SHA, file
  size, zero section-header slot, every old instruction, and nonoverlapping
  patch/code ranges are checked. This stage never accepts unknown-SHA input.
- Battle teardown clears both shared HD surfaces before the native map graphics
  reload. The first complete hidden lifecycle exposed old sidebar pixels in the
  map's right gutter; a fresh map baseline and the subsequent hidden rerun
  confirmed that clearing removes them without changing map geometry.

## Reproduce a candidate without launching

```powershell
$stage = 'gameplay-menu640-centered-map12-dynorigin-mapsurface-scrollclamp-presentbounds-minimapright-dynvswitch-castlecenter-all-battlehd'
python patch_clash95_hd.py --input C:\Clash\clash95.exe --output C:\ClashTests\battle-hd-1280x720\clash95_battlehd.exe --stage $stage --resolution 1280x720
python src/launcher/run.py --dry-run --stage $stage --resolution 1280x720
```

Use a unique candidate filename; the patcher refuses an existing output by
default. Launcher defaults and resolution statuses are not changed.

## Checks and evidence classes

Repo-only fixtures are `tools/test_battle_hd_patch.py`,
`tools/test_battle_hd_core.py`, `tools/test_battle_hd_hud.py`, and
`tools/test_battle_hd_summary.py`. Core/HUD tests accept explicit
`--toolchain-path`, `--source-exe`, and `--require-machine-tools` for additional
assembly reproduction and actual x86 emulator checks. They never execute the
game. Default fixtures do not require a game installation.

The independent `tools/battle_hd_summary.py` binds each log to a run manifest
and patch-stage report by SHA, stage, resolution and wrapper. Owner visits,
forced helper diagnostics, route/action proof, software rendering, visible
composition and lifecycle completion are distinct claims. A forced helper
result is not manual input or a completed battle route.

The tracked `clash95_battle_hd_validation_extra.cdb`,
`clash95_battle_hd_camera_fixture_extra.cdb`, and
`clash95_battle_hd_lifecycle_extra.cdb` probes separate full/dirty rendering,
camera fixtures, and the actual results/return control flow. They explicitly
label debugger changes to unit placement, arena dimensions, input state and
callback dispatch. They do not inject OS input or write save commands.

The hidden surface-dump harness now accepts `-Resolution`. Its main-menu
injection follows relocated descriptors; load-list injection remains native
because that stock helper directly compares native coordinates. Use
`-FastForwardStartAnims` to preserve resource initialization. The default blunt
startup skip reproduced the known `00487CF4` / address `0x38` AV in both the
unchanged 800x600 baseline and the 1280x720 baseline; these are harness failures,
not battle HD patch evidence.

Runtime results and remaining acceptance items are recorded in
`captures/current/battle-hd-validation-current.json` and its Markdown report.
The helper, camera and lifecycle reports use their own current filenames and
bind their exact runtime candidate independently. Older candidates remain
diagnostics and cannot satisfy the final candidate's identity checks.
Final colors/composition and actual user input require fresh approved visible
runtime. Results/exit and restored HD-map rendering/input require explicit
lifecycle evidence. Neither existing centered-mode evidence nor a nonblack
frame satisfies those new-lane requirements.

The native cursor setter queues `(576,360)` for battle dialogs. The September 19
diagnostic observes failed hidden device reads that leave the 16-byte stack
buffer unchanged; the native updater then consumes those values. Banner/results
return X=`4`. That hidden run does not establish valid device input or visible
cursor behavior. The separately approved September 24 visible rerun above
records successful native reads and a distinct relative-motion defect; the
earlier forced hidden route alone does not justify changing generic map input.

## Current review candidate

The final 283-patch executable is
`C:\ClashTests\battle-hd-1280x720\clash95_battlehd_review_v3.exe`, SHA-256
`7D04FE9005515DAD4E618DF507103946265D7E2A6421287281C1FC5F112D1E47`.
The adjacent `patch-stage-review-v3.json` records every offset, VA/RVA,
old/new byte sequence and rationale; all 283 records verify as patched.

Final hidden runs `20260908-111019`, `20260908-111125`, and
`20260908-111326` bind identical executable bytes and separate wrapper hashes.
They establish 6/7 helper diagnostics, 7/7 forced camera cases, and 12/14
forced lifecycle diagnostics respectively. The helper's dedicated phase-14
present marker is absent; banner/results post-poll cursor targets remain
unresolved. Full redraw visited all 112 cells of the real 16x7 arena and
dirty redraw reached tile (8,0), using zero-based coordinates. The 17th slot remains cleared. Camera
fixtures temporarily used widths 17 and 20 without rendering artificial cells.

The final results snapshot `20260908-111818` copied the native primary surface
after dialog drawing and stopped before dismissal. It shows the centered
640x178 results message and all six native battle command controls. Its explicit
debugger allocation/copy is diagnostic software-surface evidence, not visible
runtime or an additional completed lifecycle. Raw logs retain CDB's command
skipping notice after `SURFDUMP_HOST_READY`; no natural post-dump interval is
claimed. The earlier snapshot `20260908-105738` also logged a later probe
failure and remains an archived diagnostic.

The current evidence report records focused tests, aggregate refresh failures,
launcher dry run, screenshots and remaining acceptance items. The separate
[source-binding integration report](battle_hd_source_binding_integration.md)
documents compatibility with merged `main` and the reviewed source-hash
updates required by its existing builders. The original foundation import
manifest retains its historical hashes.

The subsequent [PR60 integration check](battle_hd_source_binding_pr60.md)
confirms the latest modal-slot producers and harness changes remain compatible
without additional source repins or changes to the battle candidate bytes.

The [subsequent checkpoint integration](battle_hd_source_binding_checkpoint326.md)
records compatibility with main `326e703a`, including the source SHA updates
for its newly imported framed battle and army diagnostic producers. Historical
runtime identities and independently stale diagnostic pins remain preserved.

Implementation [PR #61](https://github.com/lisu188/clash-hd/pull/61) and
the [geometry guard compatibility fix](battle_hd_geometry_guard_compatibility.md),
[PR #63](https://github.com/lisu188/clash-hd/pull/63), are merged into main.
Their applicable GitHub checks passed: 19 for PR #61 and four for PR #63.
The candidate remains validation-only with the same executable SHA.

The completed aggregate at source `694988309f66966220677e88093c5492288ea116`
on **2026-09-08T12:17:37+02:00** has **9/167 failing checks**, with all
**326 framed fixtures in 32 suites passing and no skips or expected failures**.
The remaining checks concern missing castle raw evidence, long/manual release
proof, five inherited Python scanner findings and downstream guards. The
battle-specific evidence report (private `battle-hd-validation-current.md`)
binds the complete immutable archive and stdout log. This dated run includes
the geometry fix; it predates later upstream fixture additions and does not
claim a new aggregate of September 13 main. Global current reports remain
those imported from main. Visible composition, natural input and the listed
hidden-diagnostic gaps remain pending.

## September 19 present and cursor follow-up

The new evidence report (private `battle-hd-followup-20260919.md`)
reproduces the exact 283-patch candidate under `C:\ClashTests\battle-hd-20260919`.
Strict present dispatch/body/return/completion observations now pass all seven
helper diagnostics. Full redraw still covers the real 16x7 arena and dirty
redraw reaches tile (8,0); copy bounds, natural animation and final wrapper
composition retain separate acceptance requirements.

A read-only diagnostic bound to the native Device_UpdateRect wrapper observes
all three dialog cursor polls. Each device call returns `8007000C` with an
unchanged buffer; origin lookup succeeds at (0,0), and the updater consumes the
retained values. This explains the forced hidden symptom without establishing
valid input. Lifecycle diagnostics remain 12/14. Failed/incomplete probe
attempts and the raw-stack discovery run are retained alongside the final
strict run; earlier reports remain dated evidence.

All 16 focused suites pass. The follow-up records the new aggregate source
revision, every failing check, immutable report archive and exact cleanup
results. The software captures do not show complete command/map composition.
No visible runtime, OS input, live capture or manual approval is claimed, and
neither candidate bytes nor the stable stage/launcher defaults change.
