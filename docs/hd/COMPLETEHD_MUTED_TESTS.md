# Silent 1080p diagnostics

For `de31739e`, see [map and unit checks](../../reports/completehd-map-controls-1080-20261226.json) and
[the current 1080p handoff](AGENT_HANDOFF.md). Keep this earlier schedule
bound to its own hashes. The [player ZIP](INSTALL.md) needs no debugger.

Use `tools/completehd_muted_session.py` to check the CompleteHD
1920×1080 framed castle build on a private Windows desktop. The runner
accepts one reviewed command stream per step. It never uses the foreground
desktop or sends operating system input. Run one step at a time.

The schedule in this guide targets `complete_hd_tactical_trim_1080_v1`.
Its candidate SHA-256 is `730d9ebccecc7ef629301011ae20697ed0f67dac19ee988e8de5b338870fa81a`
and its canonical probe SHA-256 is `ecc60d305b2391da0ad3c8ff72ce738eeda81696fc7d47e39fda7d37670e1806`.
The 12 command hashes include the full probe. Keep older backdrop and
entry-footer observations with their original producer and source files.
Always restart the sequence on a different candidate.

The launcher's default has since moved to `de31739e`. This schedule was not
moved with it, so prepare its bundle with the exact stage ending in
`-haze-trim-validation`. The schedule has no castle step and could not show
that `730d9ebc` refuses a castle opened with a click on the map.

## Before the first run

1. Run the public boundary, cloud suite and `python -B tools/test_completehd_muted.py`.
   They use synthetic inputs and do not start the game.
2. Use a local authenticated bundle and a separate, existing v2 asset stage
   under `C:\ClashTests`. The stage must hold its original inventory and a
   private save directory. The private music and effects flags must already
   be off. The runner never edits installed options or Windows audio settings.
3. Review a successful `tools/hd_multires_hidden_session_v2.py --smoke-only`
   execution for this bundle and asset stage. This is the image-only stop.
   Inspect its non-presenting proxy build, image marker, cleanup and launch
   references. Keep the report and proxy SHA-256 values independently.
   Use those reviewed values when invoking the diagnostic. A fresh digest
   computed from untrusted input at launch cannot establish provenance.
4. Check the disk before each step. The runner stops at the 10% free-space
   boundary plus 3 GiB. Keep enough additional space for logs and captures.
   Keep the output root separate from both the runtime and the smoke run.

## Dry run

Supply local paths and the two reviewed SHA-256 values in these PowerShell
variables. This command authenticates the bundle and the original startup
record and builds the selected command stream in memory.

```powershell
$sessionArgs = @(
    '--bundle', $bundle,
    '--asset-root', $privateAssets,
    '--output-root', $newResults,
    '--smoke-report', $smokeReport,
    '--smoke-sha256', $reviewedReportHash,
    '--proxy-sha256', $reviewedProxyHash,
    '--step', 'menu-idle-120'
)
python -B tools/completehd_muted_session.py @sessionArgs
```

Adding `--execute` runs the selected step. Inspect its result before moving
on. Roll forward through the five short checks in the order shown. Keep
each failed run, diagnose the first failure and repeat that step after
correction. Keep the same candidate and producer for the full series.

| Step | Observation |
| --- | --- |
| `menu-idle-120` | Two minutes of menu control and surface sampling |
| `map-idle-120` | Two minutes on the loaded map |
| `map-idle-600` | Ten minutes with no camera commands |
| `map-pan-600` | Ten minutes of native arrow handling |
| `map-pan-1800` | Thirty minutes of native arrow handling |
| `map-idle-7200` | Two hours on the idle map after the short checks |
| `map-pan-7200` | Two hours of scrolling after the short checks |

The five continuity steps below additionally require
`--allow-isolated-save-writes` to execute. The runner lists the exact
destination pairs during the dry run and retains the prior private files
under `prior-saves` before launch. The game writes only to the isolated
stage. Keep the outputs of the first step for the corresponding reload.

| Step | Private slots |
| --- | --- |
| `save` then `reload_save` | Load 0, save 7, reload 7 and save 8 |
| `turn` | Load 0 and save 5 and 6 around the next player |
| `campaign` then `reload_end` | Load 0, save 3 and 4 around three days, reload 4 and save 2 |

## Interpreting a result

The initial 12-second debugger hold lets the host verify the loaded
image and take ownership before the simulation starts. This time is
excluded from the measured route. The runner leaves video worker sleeps
alone, starts the private game with `-n`, reports no DirectSound or wave
device and aborts on a wave open or write. The report records both
the startup markers and the four live playback flags at entry and exit.

Each run retains its exact local probe, candidate, debugger commands,
memory proxy, raw log, indexed frames and telemetry. The menu uses the
disclosed acquisition bypass and startup sleep skips. Map checks force the
load and skip drag scrolling. Pan checks use the steady key handler and
neutralize failed mouse reads. Continuity checks use debugger-directed
game calls. See the report for the exact mechanisms and changed slots.

The replay tools recognize the separate `completehd_muted_session_v1`
schema. Each step must match the pinned game bytes, producer sources,
command hash, memory-only proxy, initial marker, task-owned process,
audio events and allowed private outputs. A pan replay also reconstructs
the command file from the original probe and centered Load geometry.
The ordinary telemetry, image, camera and save checks still apply.

A session pass covers that diagnostic only. Review the retained data
separately for duration, growth, visual quality and continuity. These
private checks leave the canonical historical soak records intact.
Visible composition, physical input and stable promotion remain separate.
Never commit local game files, captures, logs, settings or save data.
