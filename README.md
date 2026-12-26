# Clash95 HD

**You need your own lawfully obtained Windows installation of [Clash (1998) from GOG](https://www.gog.com/en/game/clash), including the original `clash95.exe`.** Keep the game data and graphics wrapper installed. A loose executable is insufficient for play.

Clash95 HD is an unofficial compatibility patch and launcher. It gives you a wider view of the adventure map and moves menus, army controls and battle panels into position for the selected resolution. It builds a separate HD executable on your PC. The source download contains no game executable, graphics wrapper or game assets.

<!-- hd-cover:start -->

[![Explored terrain across the adventure map, with the minimap and six action buttons](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/adventure-map-2ac1615f.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/adventure-map-2ac1615f.png)

<!-- hd-cover:end -->

## Install on Windows

1. **Install the original game** from your GOG library. Keep `clash95.exe`, `goggame-2056790662.info`, the complete `DATA` folder and `ddraw.dll` together. Close the game and back up your saves.
2. **Install [Python for Windows](https://www.python.org/downloads/windows/)** with Tcl/Tk. Python 3.12 is the version used in CI.
3. [**Download the HD source ZIP**](https://github.com/lisu188/clash-hd/archive/refs/heads/main.zip) and extract it outside the game installation. If you already have the compact source package, extract that instead. Open PowerShell in the folder containing this README and `src`, then run

   ```powershell
   python -B .\src\launcher\run.py
   ```

4. Open **Launcher settings**. Set **Game folder** to the folder containing `clash95.exe`. Leave **Candidates** at `C:\ClashTests\launcher` or choose another writable subfolder of `C:\ClashTests` outside the game and source folders. Select **Apply folders**.
5. In **Main settings**, choose a resolution. Select **Create HD exe** to prepare a copy without starting the game, or **Play** to prepare and launch. Confirm the warning if you chose an experimental build. First preparation can take a few minutes.

Start later sessions through the launcher. The original executable stays in place. Normal games still use the installed game's data and save folders.

| Resolution | What to expect |
| --- | --- |
| **800×600** | Stable Classic layout. A good first choice for a new installation. |
| **1920×1080** | First-run default. Experimental Complete HD keeps the battlefield and commands in one centered window over the dimmed map. Manual input and extended play are still under test. |
| Other sizes | Experimental. See the [resolution table](docs/hd/LAUNCHER.md#one-hd-setup). |

See the **[installation and troubleshooting guide](docs/hd/INSTALL.md)** for the supported file hash, a no-launch check and how to return to the original game. The optional [200 × 200 skirmish](docs/hd/LAUNCHER.md#how-to-play-a-200--200-map) uses a separate HD save format.

## In the game

Select an image to open it at 1920×1080. Inspect the cavalry, move west and meet a rival army. The two battle views show how the window adjusts to the field while keeping the troops at the same size.

<!-- hd-gallery:start -->

| Inspect a unit | Move west |
| :---: | :---: |
| [![Light Cavalry statistics beside the selected army on the adventure map](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/cavalry-inspection-40283216.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/cavalry-inspection-40283216.png) | [![The same army one tile west with the minimap in the upper right](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/map-movement-40283216.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/map-movement-40283216.png) |

[![Two opposing armies and the Lead and Auto choices in the Valley](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/valley-encounter-40283216.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/valley-encounter-40283216.png)

| Lead a 14-column battle | Lead a 16-column battle |
| :---: | :---: |
| [![Fourteen-column battlefield with unit statistics and commands in one frame over the shaded map](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/battle-14x7-de31739e.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/battle-14x7-de31739e.png) | [![Wider battlefield with the same tile size and the command panel beside the troops](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/battle-16x7-de31739e.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/battle-16x7-de31739e.png) |

| Enter a castle | Visit the Barracks |
| :---: | :---: |
| [![Centered castle in a carved frame over the dimmed adventure map](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/castle-frame-730d9ebc.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/castle-frame-730d9ebc.png) | [![Two rows of troops in the framed Barracks with the minimap still visible](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/barracks-730d9ebc.png)](https://github.com/lisu188/clash-hd/releases/download/hd-1080p-preview-images/barracks-730d9ebc.png) |

<!-- hd-gallery:end -->

The [preview gallery](https://github.com/lisu188/clash-hd/releases/tag/hd-1080p-preview-images) includes all 13 approved screenshots. The two battles show [the compact battle window](https://github.com/lisu188/clash-hd/pull/291) in build `de31739e`. The castle and Barracks show [the earlier framed windows](https://github.com/lisu188/clash-hd/pull/284). These are automated captures of experimental builds. Colors can vary with the installed graphics wrapper.

## If setup stops

Open **Diagnostics** and check the game folder, original executable and wrapper. If the hash differs or a file is missing, verify or reinstall your GOG copy. Do not download a replacement executable or DLL from a file-sharing site.

For a bug report, include the resolution, last action and error text. Remove personal paths. Keep game files, wrapper DLLs, saves, screenshots, dumps and the entire generated HD folder private.

## Development

The following commands show the available resolutions and the 1080p plan without starting the game.

```powershell
python -B .\src\launcher\run.py --list-resolutions
python -B .\src\launcher\run.py --resolution 1920x1080 --describe-plan
```

Read the [development guide](docs/hd/DEVELOPMENT.md) and [contributor rules](AGENTS.md). Before sharing source, check the [publication checklist](docs/hd/PUBLICATION.md), including the Git history and any separately hosted downloads. To build a [compact source ZIP](docs/hd/PUBLICATION.md#compact-source-zip), use a clean checkout of the full repository. The [documentation index](docs/hd/README.md) covers technical details.

## Rights

Clash was developed by Leryx Longsoft. This project has no affiliation with or endorsement from the game's rightsholders or GOG. The [license](LICENSE) covers the contributors' own work. It grants no rights to the game, its art, music, code or third-party components. Use the patch only where your license and applicable law permit. See [NOTICE](NOTICE.md).
