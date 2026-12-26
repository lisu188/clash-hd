# Tools

This directory contains dependency-light Python helpers for parsing CDB logs,
building evidence summaries, checking patch manifests, guarding policy, and
running repo-only tests.

## Distribution tools

| Command or script | Purpose |
| --- | --- |
| `tools/pack_player_windows.py` | Verify a tested standalone launcher and write [the player ZIP](../docs/hd/PUBLICATION.md#windows-player-zip). |
| `tools/pack_player_source.py` | Export a [compact source package](../docs/hd/PUBLICATION.md#compact-source-zip) from a reviewed Git revision. |
| `tools/update_readme_screenshots.py --check` | Check the approved links without downloading game images. |
| `tools/test_actions_inputs.py` | Compare automatic battle workflow triggers with the scripts and modules under test. |

For setup without a developer environment, use the [Windows download](../docs/hd/INSTALL.md).

## Verification

Keep tools separate by purpose. Do not merge unrelated validators just to reduce
file count; the compact structure comes from moving source families into the
right directories, not from hiding distinct checks inside larger scripts.

Start with [development and verification](../docs/hd/DEVELOPMENT.md) for
interpreter setup, focused tests and optional sweep commands. The broad sweep
and aggregate refresh write evidence reports; review those changes separately
from source changes. A manual loop that runs each test without checking every
exit code is not an equivalent failure-propagating validation command.

Run `python -B tools/repo_structure.py --require-pass` to check the layout,
required notices and report links. Run `python -B tools/repo_compaction_cleanup.py`
to preview exact local cleanup targets. A preview prints the plan to the console.
Use `--write-json` or `--write-markdown` with an external path to keep a copy.
Review the paths and the preservation rules in [AGENTS.md](../AGENTS.md) before
using `--execute`. Execution records default to the external archive directory.

Find the relevant protocol through the [documentation index](../docs/hd/README.md).
The tools below describe evidence classes, not a current task queue; the
[handoff](../docs/hd/AGENT_HANDOFF.md) owns current work.

Endurance-road helpers worth knowing:

- `tools/hd_soak_report.py`: validates one executed soak report, including
  canonical `C:\Clash`, `C:\ClashTests\hd-soak`, and `C:\ClashCaptures\hd-soak`
  roots. It also exposes a `visual_anomalies` check for missing nonblack bounds,
  black/blank patch risk, and palette/stripe risk in sampled frames.
- `tools/hd_soak_failure_triage.py`: classifies failed short-soak reports and
  refuses raw `passed=true` output when the soak report guard rejects the
  report contract. When available, it enriches missing route method fields from
  the referenced per-route `mouse_path_probe` JSON without launching the game.
- `tools/hd_soak_harness_guard.py`: source-inspects the opt-in soak harness and
  fails if the dry-run handoff can drift from `-RequirePass -Json`.
- `tools/hd_soak_execution_boundary.py`: runs negative approval-packet probes
  with repo-local temp paths and a nonexistent input executable, proving bad
  visible-runtime packets fail before candidate/output/report side effects.
- `tools/hd_soak_dry_run_plan.py`: runs the current soak harness in dry-run
  JSON mode and persists the approval handoff plan without launching the game.
  Approval handoffs treat plans older than 12 hours as stale and require at
  least 30 minutes of visible-runtime approval TTL before execution.
- `tools/hd_endurance_next_actions.py`: summarizes the next endurance action
  and surfaces the dry-run-plan verified execute command when available. It
  keeps focused soak validation separate from broader evidence refresh.
- `tools/hd_soak_approval_preflight.py`: emits the approval packet for the next
  visible-runtime soak and requires the current dry-run plan to match.
- `tools/current_evidence_refresh.py`: prefers the canonical first short-step
  soak report over the legacy compatibility report once that canonical report
  exists.
- `tools/hd_soak_long_report_guard.py`: fail-closed guard for future 2h+ representative-route soak evidence.
- `tools/hd_continuity_status.py`: fail-closed state-continuity guard for future save/load, turn, and campaign proofs.
- `tools/first_mission_visual_audit.py`: audits archived first-mission PNG
  frames for horizontal/vertical stripe signatures and large black UI patches.
- `tools/first_mission_minimap_surface_summary.py`: summarizes the focused
  first-mission CDB rows that sample minimap backing memory and final HD
  surface black-patch regions, with optional map coverage and visibility JSONs
  to separate visibility-zero map cells from render failures.
- `tools/hd_endurance_release_checklist.py`: aggregates the release-horizon gates.

Hidden play test:

- `tools/world200_play/catalogue.py`: plays a 200x200 build with a hand-like mouse on a private desktop and writes
  one verdict for each step. The [200x200 guide](../docs/hd/WORLD200.md#play-test-with-a-hand-like-mouse) explains it.
