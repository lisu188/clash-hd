# Clash95 HD

Play the 1998 strategy game [Clash](https://www.gog.com/en/game/clash) on Windows
with more of the map in view. Right-click an army to inspect it beside the
pointer. Follow its movement on the minimap as you explore the world.
The launcher starts at **1920×1080** and picks the layout for your resolution.

**Requires the original GOG edition of Clash.** This unofficial mod builds a
separate executable on your PC. The download contains source code and no game
files or graphics wrapper.

<!-- hd-cover:start -->

[![Explored terrain across the adventure map, with the minimap and six action buttons](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/adventure-map-2ac1615f.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/adventure-map-2ac1615f.png)

<!-- hd-cover:end -->

## Play at 1920×1080

1. Install the Windows edition of **Clash** from GOG. Keep the complete game
   folder, including `clash95.exe`, `goggame-2056790662.info`, `DATA` and
   `ddraw.dll`. Back up your saves before trying HD.
2. Install Python 3.12 for Windows with Tcl/Tk. [Download the source](https://github.com/lisu188/clash-hd/archive/refs/heads/main.zip),
   extract it, then open PowerShell in the folder containing this README.
3. Start the launcher.

   ```powershell
   python -B src/launcher/run.py
   ```

4. In **Launcher settings**, set **Game folder** to the folder containing
   `clash95.exe`. Leave **Candidates** at `C:\ClashTests\launcher` or choose
   a writable subfolder of `C:\ClashTests` outside the game and source folders.
   Select **Apply folders**.
5. In **Main settings**, choose **1920×1080**, select **Play** and confirm the
   experimental build. The first preparation can take a few minutes. To build
   without starting a game, select **Create HD exe**.

The original executable stays intact. Start future sessions through the
launcher so it can check the game and use the correct working folder. See the
[launcher guide](docs/hd/LAUNCHER.md) for scaling, other resolutions and the
separate experimental [200 × 200 skirmish](docs/hd/LAUNCHER.md#play-on-a-200--200-map).

## In the game

<!-- hd-gallery:start -->

| Inspect a unit | Move west |
| :---: | :---: |
| [![Light Cavalry statistics beside the selected army on the adventure map](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/cavalry-inspection-40283216.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/cavalry-inspection-40283216.png) | [![The same army one tile west with the minimap in the upper right](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/map-movement-40283216.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/map-movement-40283216.png) |

| Meet an opponent | Lead a battle |
| :---: | :---: |
| [![Two opposing armies and the Lead and Auto choices in the Valley](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/valley-encounter-40283216.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/valley-encounter-40283216.png) | [![Centered tactical field with the command panel on the right](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/tactical-field-40283216.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/tactical-field-40283216.png) |

| Enter a castle | Visit the Barracks |
| :---: | :---: |
| [![Centered castle in a carved frame over the dimmed adventure map](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/castle-frame-730d9ebc.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/castle-frame-730d9ebc.png) | [![Two rows of troops in the framed Barracks with the minimap still visible](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/barracks-730d9ebc.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/barracks-730d9ebc.png) |

<!-- hd-gallery:end -->

The castle and Barracks open in a carved frame over a dimmed view of your
map. Leave the castle to restore the map to full brightness. The wider view
respects the fog of war, so unexplored land and hidden units stay concealed.

Open any screenshot at its original **1920×1080** size. The framed windows
come from build `730d9ebc`. The map is from `2ac1615f` and the army and
battle views are from `40283216`. These captures use automated tests.
Physical mouse and keyboard testing is still pending.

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
