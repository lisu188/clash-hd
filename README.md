# Clash95 HD

Play the 1998 strategy game [Clash](https://www.gog.com/en/game/clash) on Windows
with a wider adventure map, a corner minimap, centered menus and larger tactical
battlefields. The launcher picks the layout for your resolution. **1920×1080**
is the default for a fresh setup.

**You need your own GOG installation.** This unofficial mod prepares a separate
copy of the game on your PC. The source download contains no game, wrapper or
prebuilt game executable.

<!-- hd-cover:start -->

| Inspect a unit | Move west |
| :---: | :---: |
| [![Light Cavalry statistics beside the selected army on the adventure map](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/cavalry-inspection-40283216.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/cavalry-inspection-40283216.png) | [![The same army one tile west with the minimap in the upper right](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/map-movement-40283216.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/map-movement-40283216.png) |

<!-- hd-cover:end -->

## Play at 1920×1080

1. Install the Windows edition of **Clash** from GOG. Keep its `DATA` folder
   and `ddraw.dll` with `clash95.exe`. Back up your saves before trying HD.
2. Install Python 3.12 for Windows with Tcl/Tk. [Download the source](https://github.com/lisu188/clash-hd/archive/refs/heads/main.zip),
   extract it, then open PowerShell in the folder containing this README.
3. Start the launcher.

   ```powershell
   python -B src/launcher/run.py
   ```

4. In **Launcher settings**, set **Game folder** to the folder containing
   `clash95.exe`. Choose a writable **Candidates** folder outside both the
   game and source folders, then select **Apply folders**.
5. In **Main settings**, choose **1920×1080**, select **Play** and confirm the
   experimental build. The first preparation can take a few minutes. To build
   without starting a game, select **Create HD exe**.

The original executable stays intact. Start future sessions through the
launcher so it can check the game and use the correct working folder. See the
[launcher guide](docs/hd/LAUNCHER.md) for scaling, other resolutions and the
separate experimental [200 × 200 skirmish](docs/hd/LAUNCHER.md#play-on-a-200--200-map).

## In the game

<!-- hd-gallery:start -->

| Meet an opponent | Lead a battle |
| :---: | :---: |
| [![Two opposing armies and the Lead and Auto choices in the Valley](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/valley-encounter-40283216.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/valley-encounter-40283216.png) | [![Centered tactical field with the command panel on the right](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/tactical-field-40283216.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/tactical-field-40283216.png) |

| Enter a castle | Return to the map |
| :---: | :---: |
| [![Castle buildings and controls in a centered overview](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/castle-overview-53e25676.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/castle-overview-53e25676.png) | [![Restored terrain, lower frame and all six map buttons after leaving the castle](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/castle-return-53e25676.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/castle-return-53e25676.png) |

<!-- hd-gallery:end -->

Open an image to see the full 1920×1080 frame. The first two pairs show
build `40283216` and the castle pair shows `53e25676`.

Unexplored land stays dark. The HD viewport shows more of the world without
revealing hidden units. The screenshots come from automated sessions on
specific builds. They illustrate the screens and do not establish physical
mouse or keyboard support.

## Compatibility

| Choice | Status |
| --- | --- |
| **1920×1080** | Complete HD preview. Physical input, extended play and final release checks are still in progress. |
| **800×600** | Stable Classic layout. Select this size to return to the stable option. |
| Other sizes | Experimental. The [resolution table](docs/hd/LAUNCHER.md#one-hd-setup) lists the available features. |

If preparation stops, open **Diagnostics**. Check the game folder, free space
and installed files. For an executable mismatch, verify or reinstall your GOG
copy. You can compare the installed file with the supported SHA-256 below.

```powershell
Get-FileHash -Algorithm SHA256 'C:\Clash\clash95.exe'
```

```text
500055d77d03d514e8d3168506bd10f67cd8569bcc450604ff8192f46cdaf3ae
```

Replace the example path with your installation path. When
[reporting a problem](https://github.com/lisu188/clash-hd/issues), include
the resolution, the last successful action and the error message. Keep
game files, saves, dumps and personal paths private.

## Development

These commands inspect the default plan and check the source tree without
starting the game or downloading any game files.

```powershell
python -B src/launcher/run.py --list-resolutions
python -B src/launcher/run.py --resolution 1920x1080 --describe-plan
python -B tools/check-public-boundary.py
python -B tools/update_readme_screenshots.py --check
```

See [development and verification](docs/hd/DEVELOPMENT.md),
[release criteria](docs/hd/FINISH_LINE_RUNBOOK.md), the
[documentation index](docs/hd/README.md) and [contributor rules](AGENTS.md).

## Credits and rights

Clash95 HD is an independent compatibility project. The original game is
by Leryx Longsoft. The game's names, artwork and other content remain with
their respective owners. The project claims no endorsement or affiliation.
The [screenshot preview](https://github.com/lisu188/clash-hd/releases/tag/hd-1080p-preview-images)
is hosted separately for illustration. See [NOTICE](NOTICE.md).
