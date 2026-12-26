# Clash95 HD Agent Guide

Work autonomously within the requested scope. Parallelize independent investigations and verify assumptions against primary sources. Trace behavior from the real entry point to the code that owns it. Use the project’s vocabulary and keep changes local, preferably in one file. For bugs, replay the same save, seed, request, or input sequence in a regression test that fails before the fix and passes afterward. Profile before optimizing, compare identical workloads, and verify equivalent outputs. Keep documentation current and review the diff. Commit, push, and merge each small working increment into `origin/main` immediately without waiting for another prompt. Respect required checks, reviews, and branch protections. Report advisory or confirmed unrelated CI failures without delaying the merge. Resume from the merged commit and report exact commands, measured results, and remaining gaps.

Read `docs/hd/WORKING_WITH_THIS_REPO.md` before changing the repository. This
file defines the project-specific operating rules for automated contributors.

Then read [docs/hd/AGENT_HANDOFF.md](docs/hd/AGENT_HANDOFF.md) for current evidence, the active frontier,
and safe starting commands. It is the tracked handoff for new tasks; ignored
`.codex-loop/` notes and the historical autonomous prompt are not current
instructions. Preserve existing uncommitted and untracked work.

## Disk space and artifact cleanup

- Check free space on the volumes holding the checkout and generated outputs at
  task start, before large builds, dependency installs, tests or captures, and
  after long batches. Treat **90% or more used (10% or less free)** as the cleanup threshold;
  act earlier if the next operation is likely to reach it. For WSL, check both
  the Linux filesystem and the Windows volume backing its virtual disk. Honor
  any stricter project or task reserve; never lower a guard to continue.
- After each bounded, completed build, test or capture batch, and periodically
  during long-running work, inspect project-owned scratch and caches for verified
  disposable artifacts even when usage is below the threshold. Remove only
  completed, inactive outputs that satisfy the ownership, reproducibility and
  evidence-preservation rules below. Report removed and retained paths and
  measured free space.
- At or above the threshold, pause large artifact-producing operations and proactively
  remove verified disposable artifacts from completed, inactive project runs.
  Prefer obsolete build intermediates, task-local caches and redundant scratch
  copies. Use an explicit list of paths: confirm ownership, reproducibility and
  lack of active users before removal. Being old, ignored, untracked or named
  `build`/`artifacts` is not sufficient proof that a file is disposable.
- Preserve source and uncommitted work, Git metadata and worktrees, credentials,
  installed tools/dependencies, original assets, saves/backups, fixtures, final
  deliverables and required evidence. Keep unique raw captures, manifests and
  incomplete/failing-run diagnostics; only remove redundant evidence when a
  verified retained copy or documented replacement preserves its provenance.
- Resolve every target to an absolute path inside the identified project-owned
  output directory; reject paths escaping through symlinks, junctions or reparse
  points. Never blanket-clean the repository, prune worktrees, or sweep shared
  caches or other projects. On Windows use literal-path operations in one shell.
- Recheck actual free space after cleanup and report removed/skipped paths plus
  before/after usage. Moving files on the same volume does not free that volume;
  WSL deletions do not prove Windows space was reclaimed. Resume large writes
  only with usage below 90% and enough headroom for the next operation and any
  stricter reserve. If safe cleanup cannot provide that space, report the blocker
  and continue only work that does not worsen disk pressure.

### Project-specific artifact boundaries

Inspect inactive Python/tool caches and verified local test scratch first. Preserve
unique local runtime evidence outside the repository, along with source snapshots,
retained candidates, original game files, saves and launcher settings.
`tools/repo_compaction_cleanup.py` is dry-run by default: review its exact
targets before execution. Its default archive on `C:\ClashCaptures` is on the
same volume as this checkout and does not reclaim C: space.
When removing verified duplicate static runtime inputs, retain the full reference
and its manifest, record the exact removed paths, and require reconstruction of
those inputs before any future launch from the affected work copy. Preserve
unique captures, failed-run diagnostics and their producers through routine cleanup.

## Project purpose

`clash-hd` is an independent compatibility and binary-patching project for the 32-bit
Windows game `clash95.exe`. The goal is to support larger render resolutions,
expanded gameplay viewports, correctly anchored UI, reliable input transforms,
and reproducible evidence without distributing proprietary game material.

See [player setup](docs/hd/INSTALL.md) for the Windows download and
[publication](docs/hd/PUBLICATION.md#windows-player-zip) for its contents.

## Repository boundaries

- Track independently authored source code, scripts, documentation, tests, and
  minimal patch metadata.
- Do not commit original or patched executables, wrapper DLL binaries, saves,
  copied game assets, manuals, CD/ISO contents, screenshots, runtime captures,
  debugger/memory dumps, Ghidra/IDA exports, decompiler output, or cracks.
- Public CI must not fetch the original executable or retail runtime from another
  repository. Runtime-dependent validation uses a user-supplied local copy only.
- Never modify `C:\Clash\clash95.exe` in place.
- Build and test candidates under `C:\ClashTests\...` or as distinctly named
  local copies under `C:\Clash`.
- Keep generated launcher builds outside the repository.
- Store debugger dumps and temporary runtime artifacts outside the repository
  unless a small, reviewable evidence file is explicitly intended for source
  control.

## Protected stable stage

The default stable stage is:

```text
gameplay-menu640-centered-map12-dynorigin-mapsurface-scrollclamp-presentbounds-minimapright-dynvswitch
```

New patch work must use a validation-stage suffix. Do not add experimental
bytes to the stable stage or change the default stage silently. Promotion
requires suitable repo-only checks, hidden-CDB evidence, approved visible
runtime evidence where required, and an explicit promotion decision.

## Patch integrity

Every binary patch must:

1. Verify the expected input executable SHA-256.
2. Verify the old bytes before writing.
3. Record file offset and VA/RVA.
4. Record old bytes and new bytes.
5. Identify the patch group and stage.
6. Explain the rationale and expected behavior.
7. Produce a candidate outside the repository.
8. Fail closed when the executable or old bytes do not match.

Do not weaken byte checks to accommodate an unknown executable.

## Evidence integrity

- An honest failing gate is better than a fabricated pass.
- Do not change a test or parser merely to hide a real defect.
- Do not point a guard at unrelated evidence.
- Do not manufacture approval records, runtime observations, screenshots, or
  success markers.
- Treat route evidence, draw evidence, visual evidence, input evidence, and
  promotion evidence as separate claims.
- A nonblack frame alone is not proof of correct rendering.
- Record exact candidate SHA, stage, resolution, launch mode, wrapper, input
  method, and observed markers.
- Keep validation-only results out of the stable-stage claim.

## Approval boundary

The user's default is headless operation. Run game/debugger validation on a
hidden desktop whenever practical, and use hidden software-surface captures
for progress screenshots. Keep visible validation pending unless the user
explicitly requests or approves that specific visible session; do not open
windows or inject foreground input merely to obtain a screenshot. Headless
results retain their evidence limits and do not establish visible/manual proof.

Visible/manual runtime, cursor control, foreground-window manipulation,
`SendInput`, `PostMessage`, and live screen capture require fresh explicit user
approval unless the command is a documented user-initiated launcher path.

Do not set `approved: true`, populate `approval_record`, or convert a template
into proof without real approval and matching evidence.

The launcher is a user-facing exception:

- `src/launcher/`
- `scripts/launcher/run_launcher.ps1`
- `docs/hd/LAUNCHER.md`

The launcher may start the game only after an explicit GUI Play action or the
CLI `--launch --yes-launch` combination. Its dry-run path is safe for automated
repo-only use. It must never overwrite the original executable or download or
ship game binaries.

## Toolchain and environment

Clash95 is a 32-bit Windows target. Prefer x86 tooling.

Common locations:

- CDB x86: `%ProgramFiles(x86)%\Windows Kits\10\Debuggers\x86\cdb.exe`
- WinDbg: `windbgx.exe` or Windows Kits WinDbg
- x32dbg: use `x32dbg.exe`, not the 64-bit debugger
- Sysinternals tools: commonly under `C:\Tools\Sysinternals`
- User-owned game install: `C:\Clash`
- Isolated candidates: `C:\ClashTests\...`
- Dumps: `C:\ClashDumps`
- Temporary captures: `C:\ClashCaptures`

Environment constraints:

- `NoDefaultCurrentDirectoryInExePath=1` may prevent bare command names from
  resolving from the current directory. Use explicit paths.
- PowerShell reserves `$pid`; use `$procId` or another name.
- Under the GOG/dgVoodoo wrapper, `Process.MainWindowHandle` may remain null.
  Find the process window with `EnumWindows`.
- Sandbox restrictions can block debugger and child-process chains. Do not
  interpret sandbox failures as game behavior.

## Debugging workflow

Use this default loop:

1. Generate a uniquely named candidate from the known-good executable.
2. Place it in an isolated test directory with the required local wrapper and
   configuration.
3. Kill stale candidate/debugger processes before the run unless attachment is
   the explicit purpose.
4. Run repo-only and byte-gate checks first.
5. Use hidden CDB for repeatable route, crash, and software-surface evidence.
6. Use visible runtime only with approval and only for claims that hidden CDB
   cannot prove.
7. Stop processes started by the task.
8. Record results without changing the stable stage unless promotion criteria
   are satisfied.

CDB guidance:

- Use x86 CDB.
- Avoid semicolons inside `.echo` text in command files.
- Late-arm hot render breakpoints after reaching the target route.
- On crashes, record exception code, EIP, stack, modules, candidate SHA, stage,
  and wrapper state.
- Treat timeout exit 124 as acceptable only for an intentional liveness test.

## Capture interpretation

Show actual screenshots in the conversation as frequently as practical during
visual work, including after meaningful captures and resolution changes. Share
them as work progresses rather than saving them all for the final response.
Check the bottom-right action bar in every screenshot and report what is visible
and whether verification passed. Inspect all four frame edges too; a passing
action-bar audit does not establish frame continuity. Label the capture path and
resolution so its evidence limits are clear. The runtime and capture approval
boundaries above still apply.

Two capture paths have different properties:

### Hidden CDB software-surface dump

`scripts/cdb/run_cdb_surface_dump.ps1` captures the software surface used by the
hidden validation path. It can omit separately composed minimap, tooltip, and
HUD layers and can present a modified palette. Proxy-only black regions are not
proof of a live rendering defect.

### Visible runtime

The visible wrapper provides final colors and composition, but GDI capture can
tear on animated screens: the desktop front buffer is grabbed mid page-flip,
so the moving region shears into horizontal bands while static chrome stays
crisp. The render itself is correct -- the hidden CDB surfdump of the same
screen is coherent -- so tearing is a capture artifact, not an HD defect.
Always check a visible grab for tearing before treating it as evidence:
`python tools/capture_tear_check.py <frame.png> [--rect L T R B]` flags it via
a row-vs-column mean-diff ratio (torn castle grab ~2.05 vs clean CDB dump
~1.37). For a clean frame, take 2-3 back-to-back grabs and pass them all; a
consecutive pixel-identical pair (`clean_stable_pair`) is the strongest
tear-free signal. Note `tools/castle_overview_gate.py` gates only vertical
stripe metrics and will pass a horizontally torn frame. Use static frames
where possible and separate visual proof from input callback proof.

## Repository checks

Run public/source-only checks first:

```powershell
python tools/check-public-boundary.py
python tools/cloud_check.py --mode cloud
```

Run focused synthetic fixtures with `python tools/test_<name>.py` when relevant.
Do not launch Clash95, CDB, wrappers, PowerShell runtime harnesses, download a
retail runtime, or capture game screens as part of a public/repo-only check.

## Launcher and resolution work

- Keep the patcher as the source of resolution constraints and generated patch
  tables.
- `src/launcher/resolutions.json` defines the user-facing resolution status.
- A resolution remains experimental until its byte gate and evidence lane pass.
- Custom resolutions must satisfy patcher constraints and remain experimental
  unless explicitly validated and promoted.
- Launcher output belongs under `C:\ClashTests\launcher\` and user settings under
  `%LOCALAPPDATA%\ClashHD\`.

## Documentation and state

### Delivery and visual progress

- Merge small, self-contained changes to main frequently after their relevant
  checks pass. Use short `codex/` branches and reviewed GitHub pull requests;
  merge source improvements while incomplete features remain experimental.
- Preserve existing uncommitted and untracked work in other checkouts. Import
  only reviewed changes and their dependencies; never reset, stash, clean, or
  blanket-commit another task's work to make a merge convenient.
- Show actual screenshots frequently during visual work, including each
  meaningful rendering change, resolution change, and successful or failed
  screen transition. Share them as work progresses, not only at completion.
- Label screenshots with stage, resolution, capture method, and verification
  result. Inspect all four frame edges and the applicable controls, including
  all six action-bar cells on ordinary map screens. Keep modal-screen controls
  separate from ordinary-map frame and action-bar claims.
- Use tear-checked frames and prefer consecutive stable captures where possible.
  Existing runtime, input, and capture approval boundaries still apply. A merge
  or screenshot never implies stable promotion or manual-input proof.

- Update relevant files under `docs/hd/`, `reports/`, and patch metadata when a
  durable public engineering claim changes. Keep raw runtime/capture evidence local.
- Prefer direct file paths and exact evidence identifiers over narrative claims
  without supporting artifacts.
- Distinguish current evidence from archived diagnostics.
- Do not reactivate obsolete evidence as a current blocker or current proof.
- Keep handoff documents aligned with the actual stable stage and active
  validation frontier.

## Git checkpoints

- After each meaningful, verified chunk of work, commit it, merge the task
  branch into `main` when applicable, and push `main` to its configured upstream.
  When already working on `main`, commit and push there. Do this frequently
  rather than accumulating a large unpublished change.
- Review the staged diff and run proportionate checks before each checkpoint.
  Preserve unfinished and unrelated local work without including it in the
  checkpoint. Keep proprietary binaries, raw captures and local state untracked.
- Follow any explicit user request to pause commits or pushes. Do not force-push
  or rewrite shared history. A Git merge does not promote a validation stage
  into the protected stable stage.

## Completion criteria

A change is complete only when:

- proprietary and retail-derived material, including screenshots/captures and reverse-engineering exports, remains untracked;
- the original executable remains untouched;
- old-byte verification is preserved for patch changes;
- relevant repo-only tests have been run or the inability to run them is stated;
- evidence claims match the artifacts produced;
- no approval or visible/manual observation has been fabricated;
- validation-only work has not been silently promoted;
- documentation reflects the resulting project state.
