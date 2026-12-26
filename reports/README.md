# Reports

This directory records the checks behind the HD builds. Follow the
[current handoff](../docs/hd/AGENT_HANDOFF.md) for recent results.

For players, start with [Windows setup](../docs/hd/INSTALL.md) and
[the current 1080p release notes](../docs/hd/RELEASE_1080P_200X200.md).
For the ZIP contents and build checks, see [publication](../docs/hd/PUBLICATION.md#windows-player-zip).

Keep durable public planning and concise source-level reports here. Raw runtime
evidence, screenshots and retail-derived captures remain outside source control.

The [documentation index](../docs/hd/README.md) explains the test methods.
The [earlier tree](https://github.com/lisu188/clash-hd/tree/11fb954624258db46bd3393134437542a6631e32/reports)
preserves the May PR draft and the June cleanup plans and inventories.
Report filenames and words such as "final" or "complete" are not acceptance
claims. Read the report's date, exact stage/candidate and remaining gates.

| Question | Report or owning guide |
| --- | --- |
| How do selection, fog and repeated castle visits behave? | [1080p map checks](completehd-map-controls-1080-20261226.json) |
| What was checked in the 1080p battle window? | [Frame, input and return checks](completehd-battle-window-1080-20261226.json), [launcher and World200](completehd-window-integration-1080-20261226.json) |
| What remains for an integrated release? | [Release runbook](../docs/hd/FINISH_LINE_RUNBOOK.md), [candidate-bound evaluator](../docs/hd/COMPLETE_HD_EVIDENCE.md) |
| What did the latest resolution-screen review establish? | [September 24 screen audit](resolution-playability-screen-audit-20260924.md) |
| What did controlled ordinary input establish? | [September 26 driver checkpoint](ordinary-map-driver-20260926.json), [native runtime guide](../docs/hd/ORDINARY_MAP_RUNTIME.md) |
| Why is ordinary castle admission a separate successor? | [Castle diagnostic](ordinary-castle-entry-20260924.md), [matrix guide](../docs/hd/ORDINARY_CASTLE_ENTRY_MATRIX.md) |
| What is the expanded-battle experiment's scope? | [Battle validation](battle_hd_1280_validation.md), [September 26 checkpoint](battle_hd_merge_checkpoint_20260926.md) |
| How were implementation sources combined? | [Foundation import guide](../docs/hd/HD_FOUNDATION_IMPORT.md) |

Preserve prior failures and their provenance when recording a successor. Some
reports reference local workstation artifacts that are unavailable in a public
checkout; a historical description alone cannot support replay or new acceptance.
