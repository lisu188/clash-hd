# Clash95 HD Launcher

**[Install Clash95 HD on Windows](INSTALL.md)** before your first session.
You need a complete, lawfully obtained [GOG installation of Clash](https://www.gog.com/en/game/clash).
Keep the original `clash95.exe`, `goggame-2056790662.info`, the entire `DATA` folder
and your local `ddraw.dll` together. The launcher prepares a separate patched copy
on your PC. It does not include or download the game or wrapper.

For Windows x64, extract [ClashHD-Windows-x64.zip](https://github.com/lisu188/clash-hd/releases/download/v1.0.0-rc.1/ClashHD-Windows-x64.zip)
and open **ClashHDLauncher.exe**. Select **Choose game folder…** if prompted.
Choose the folder containing `clash95.exe`. **Play** handles preparation.

For the optional source ZIP, open PowerShell in the extracted folder containing `src` and run

```powershell
python -B .\src\launcher\run.py
```

### Menu in the current source

1. On first use, select **Choose game folder…**. Even if the launcher finds
   Clash, confirm the installed folder. You can also select its `DATA` folder.
2. After verification the menu shows the Clash title picture, your resolution,
   **200 × 200 skirmish…** and **Play**. Choosing the folder does not start
   the game. Next time the launcher checks the remembered installation again.
3. Choose **Settings** for custom sizes, **Create HD exe**, folder options,
   **Information** and **Diagnostics**. Choose **Back to menu** or press
   **Esc** when you are ready to play.

The first screen is drawn by the launcher. The title picture is decoded in
memory from your verified `DATA/GFX3.RES`. No copy of the picture is written
to disk by the menu or included in the download. If the launcher cannot read
the picture, it can still display the original folder chooser design.

The **Launcher settings** tab lets you change **Game folder** and **Candidates**.
On Windows, keep the default `C:\ClashTests\launcher` or choose another writable
subfolder of `C:\ClashTests`. Use **Apply folders** to save changes.
Use the [setup checks](INSTALL.md#check-setup-without-starting-the-game) if
the launcher reports a missing file or an unsupported version.

Game launches are user-initiated. Click **Play** or run the source launcher
with both `--launch --yes-launch`. Spell out each option in full.
Starting the game is never part of the evidence refresh.
The launcher never ships or downloads DLLs for the game. It uses the DirectDraw
wrapper already in your GOG folder.

## Experimental windowed fullscreen on Windows

In the current source, open **Settings → Main settings → Display** and
choose **Windowed fullscreen** under **Display mode**. Check **Scaling**
for the expected size and margins. Choose **Back to menu** and **Play**.
The launcher remembers your choice. Select **Windowed** there to go back
on the next launch. There is no in-game mode switch.

**Automatic** uses the display containing most of the launcher when you
press Play. To use another screen, choose it under **Monitor**. For generic
or matching monitor names, **Primary**, **Left**, **Right**, **Above** and
**Below** describe the current Windows layout relative to the primary
display. The launcher remembers the device even if its position changes.
If it is disconnected, the launcher explains that it will use Automatic
temporarily. Reconnect the display before the next game to use it again.

If the picture is too large, **Use once** prepares a compatible resolution
for this game. The prompt names the new HD preset and any experimental
status. Your selected resolution stays the same. **Cancel**, **Esc** and
closing the prompt all return to the launcher before preparation. The
200 × 200 skirmish, **Gameplay and save fixes** and **Shift bar and Autoscout**
each need 1920×1080. Select a larger display or choose Windowed to keep those features.

Some presets use longer folder names than others. If Windows reports a
long output path after **Use once**, open **Launcher settings** and set
**Candidates** to a shorter path such as `C:\ClashTests\launcher`. Choose
**Apply folders** and retry. Leave the game folder unchanged.

Closing the launcher window during play hides it. The launcher continues
to manage the game window and exits after the game ends and any skirmish
saves have been collected. If a display disappears during play, it tries
another screen. When no screen fits, it attempts to restore an ordinary
window. Check **Diagnostics** for display errors.

The command line opts into this mode for one game with both launch flags.
Ordinary commands remain windowed, including after saving a different
preference in the launcher.

```powershell
python -B src/launcher/run.py --display-mode borderless --resolution 1920x1080 --launch --yes-launch
```

Keep the launcher running until the game ends. The command returns the game
exit code. It uses the saved monitor when available and the primary monitor
for Automatic. If a saved display is disconnected, the launcher explains
the temporary choice and remembers the original display.

The launcher centers the largest whole-number image that fits. For instance,
1920×1080 at 2× fills a 3840×2160 monitor. At 1× on 2560×1440, the black
margins are 320 pixels on each side and 180 above and below. The launcher
requests mouse confinement inside the picture while the game has focus
and releases its restriction when you switch apps.
The desktop resolution and `dxcfg_windowed.ini` stay unchanged.

[Headless checks](../../reports/windowed-fullscreen-20270101.json) verified
the game window sizes. The installed GOG wrapper stopped at a startup
dialog on the hidden desktop in both modes. Final scaling, mouse alignment
and Alt+Tab still need verification on a visible desktop.

If 1× cannot fit, the command stops before preparation and suggests a
compatible `--resolution` when possible. The launcher checks again
before starting the game in case a monitor was disconnected during the build.
`--prepare`, dry runs and plan inspection never manage a game window.
`--client-size` describes a hypothetical client for `--describe-plan`.
Use `--display-mode windowed` to return to an ordinary window on the next launch.

## Python source on Linux

Run `python3 -B src/launcher/run.py` from the extracted source directory with
Tk installed. Choose the folder containing the Windows GOG files. Leave the
output folder at `~/.local/share/ClashHD/builds/launcher`. Earlier versions
could mistake the Windows default for a path inside the repository. The
launcher now recognizes both spellings of that default on Linux and keeps
your other folder choices. You can leave your settings file in place.

**Create HD exe** prepares a Windows executable. **Play** on Linux looks
for system Wine with 32-bit support. **Open folder** uses `xdg-open`.
Linux launcher and folder tests do not establish game or wrapper compatibility.

## Required GOG files

Choose the folder from your Windows installation of [Clash on GOG](https://www.gog.com/en/game/clash).
Keep the original `clash95.exe`, `goggame-2056790662.info`, `DATA` directory and
your DirectDraw wrapper together. The launcher checks the GOG game ID, the
supported executable and frame archive hashes, and the presence of the core
archives. A loose executable cannot be prepared or launched. If the check
fails, verify the game files with GOG or reinstall from your offline installer.

The check works offline. It reads no account credentials and never runs a
command from the GOG manifest. Inspection with `--list-resolutions` and
`--describe-plan` works without a game. The standalone launcher and the
source launcher use the same local checks, including for a prepared game.
The root patcher also rejects the legacy unknown-hash override.

## Optional Shift bar and Autoscout

For standard maps at 1920×1080, open settings and select **Shift bar and
Autoscout (1080p)**. Choose this build or **Gameplay and save fixes** for
the current session. Selecting one clears the other. On the map, select an
army, hold Shift and click the compass. Scouting starts next turn. Release
Shift for the original six buttons, including Build. See [Autoscout](AUTOSCOUT.md)
for the movement rules, stop conditions and command-line option.

## Optional gameplay and save fixes

For standard maps at **1920×1080**, open **Settings** → **Main settings** and
check **Gameplay and save fixes (1080p)**. Choose **Create HD exe** to prepare
the separate experimental build, or **Back to menu** and **Play** to use it.
The menu shows **1080p · Fixes on** while this build is selected. The command-line
equivalent for preparation is `python -B src/launcher/run.py --retail-fixes --prepare`.
The box starts unchecked. Both builds skip the opening movies.
Single-player turns on the map and battlefield
start without an acknowledgement whether the box is checked or clear.
Hotseat still asks for one. The optional build uses the earlier tactical
window. Uncheck the box for the dimmed **Lead** and **Auto** prompt.
Other sizes and the 200×200 skirmish use their existing recipes.
Back up the entire save folder before testing. See the
[fix list and save recovery notes](RETAIL_FIXES.md).

## One HD setup

Choose **Play** on the main screen. The first launch selects
**1920×1080** with the framed adventure map, minimap, centered menus and
castle screens, army controls and expanded tactical battles. The launcher
asks before starting an experimental build. **Create HD exe** only prepares
a copy. The original executable stays intact.

At **1920×1080**, the current launcher starts directly at the game menu.
Later movies stay enabled. For **800×600 Classic**, it uses the game's
own `-n` switch. That disables all movies for this session and leaves the
stable build unchanged. RC1 predates this change.

While the launcher works, the footer shows elapsed time and a moving bar.
The first 1080p preparation can take a few minutes. The footer reports
the outcome when preparation or launch finishes. Open **Diagnostics** for
details if a check fails.

Changing **Resolution** updates the included features. The launcher remembers
this size separately from older profile settings. A previous Classic selection
cannot disable HD on the first run. Existing game paths and valid scaling
preferences carry over.

| Resolution | Automatic selection in the current source |
| --- | --- |
| 1920×1080 | Complete HD with a framed battle window and centered controls |
| 800×600 | Stable Classic layout |
| 802×602, 1024×768, 1280×720, 1280×960, 1366×768, 2560×1440, 3440×1440, 3840×2160 | Experimental framed map, castle rooms, System dialogs and battle window |
| Other supported custom sizes | Same experimental layout as the eight presets above |

In automatic HD builds from **current source**, you can give orders as
soon as your turn starts in single-player. The map skips the player
picture and the battlefield skips “Your turn”, including after the
computer moves. This works at all nine experimental presets and supported
custom sizes. There is no setting to change. Lead or Auto, mission
briefings and retreat confirmation still appear.

The game checks for active human players at each turn, including after
loading a save. With two or more, both handoff windows stay in place,
even in battles against the computer. When only one human is left,
the prompts stop. Classic 800×600 and the RC1 download keep both prompts.
See the hidden replays at [1920×1080](../../reports/solo-turns-1080-20270101.json)
and [1366×768](../../reports/solo-turns-framed-20270101.json).

In the eight Framed presets and custom sizes, adventure notices such as
marriage offers appear over a dimmed map. The original parchment forms
the outline. Close the notice to return to the same map view.
See the [1366×768 turn replay](../../reports/framed-notices-20270101.json).

### Adventure map shortcuts

In these HD builds, hold **W** to scroll up,
**A** left, **S** down or **D** right on the adventure map. The arrow
keys still work. Pressing both keys for one direction keeps the same
speed, and save names still accept all four letters. This applies to
the nine experimental presets and to custom sizes. Classic 800×600
and the RC1 download keep their original keyboard controls.

On your turn, press **E** by itself on the adventure map. It has the
same effect as choosing **End Turn** in the top menu. Release the key
before using it again. Holding it through the other players' turns
leaves you in control when your next turn starts. You can still type
**E** in save names. See the [End Turn replay](../../reports/map-end-turn-20270101.json).
The [200×200 skirmish](WORLD200.md) from recipe v15 and the optional
[gameplay and save fixes](RETAIL_FIXES.md) from version 4 use the same keys.
In single-player the skirmish also skips both turn announcements, including
after you resume a save. You still choose **Lead** or **Auto**.

The nine automatic HD presets, custom Framed sizes, the optional 1080p
gameplay fixes and [200×200 skirmishes from v16](WORLD200.md) add six more keys.
Press one at a time without a modifier
and release it before the next command.

| Key | On your turn |
| --- | --- |
| **Tab** | Select the next army, just like Next Unit. After the last army the list wraps. |
| **Space** | Center the map on your selected army. |
| **N** | Go to the next eligible building you own. If there are none the camera stays put. |
| **B** | Open the six construction choices when your selected army has a builder. |
| **F5** | Open Save. Choose a slot, type the name and confirm. |
| **F9** | Open Load. Choose a slot and confirm. |

You can cancel either dialog without changing a save. You can still type
these letters in save names. To leave Build without plotting a route,
click an empty space in the army roster. Clicking terrain can plot a route,
just as it does when you open Build with the mouse.
See the [Framed checks](../../reports/map-shortcuts-framed-20270101.json),
[1080p checks](../../reports/map-shortcuts-1080-20270101.json) and
[1080p checks with fixes enabled](../../reports/map-shortcuts-retail-fixes-20270101.json).

At the eight Framed presets and custom sizes, **Play** opens the main
menu without the logo or intro sequence. The game centers its 640×480
menu pages and keeps the movies you can reach later. The portraits,
names and map list on **Multi player** move with the picture.

At these sizes and at 1920×1080 with or without the gameplay fixes,
**System** and **Map** stay visible at the top left during your turn. **End Turn** shows the day at the top right. If you open the
minimap, the button covers its top edge as in the original game. Click
below the button to move the camera.

For a custom size, enter even numbers for both dimensions. Width can range
from 800 to 3840 pixels and height from 600 to 2160. The game centers native
640×480 panels on whole pixels. At sizes such as 1918×1078, the last tiles
along the right or bottom edge may be only partly visible.

**Stay at 1920×1080 or 800×600 in the RC1 download.** RC1 predates the
castle fixes for the other sizes.

In builds from **current source**, those eight presets and custom sizes
use the same camera, relative pointer and castle layout. The minimap centers
the view on the chosen tile within the map edges. The selected army’s
movement bar follows the bottom frame. The patcher checks the original
unit records and menu hints again after moving six castle controls out of
those tables.

When a map is smaller than the available space, the game centers it on
each axis that fits. The last visible terrain colors fade into the empty
margin over up to 32 pixels. The fade is decorative. It cannot reveal
hidden tiles, and clicking it cannot select a unit or order a move. The
minimap and the six command buttons stay in their usual corners.

Hold the **right mouse button** over an army on the map. A row of units
appears beside the pointer. The preview moves left or up near an edge so
you can see the whole group. Release the button to close it. Left-click
the army to select it. With an engineer in the group, the hammer opens six
construction commands in the same bottom-right panel.

Open a castle to see the last map view dim behind it. The game supplies the
frame, colors and terrain from your installation. Barracks and Court use
the same window. Back returns to the previous map position. At small sizes
the window can cover the dimmed action buttons until you leave the castle.

Open **System** at the top of the map and choose **Save**, **Load** or
**Options**. The map stays visible behind the parchment. Each dialog keeps
its own illustrated outline. Use the curved arrow on Save or Load, or the
check mark on Options, to go back to the map.

The [castle checks](../../reports/framed-castle-haze-20261227.json),
[System menu checks](../../reports/framed-system-menu-20261227.json) and
[army checks](../../reports/framed-map-commands-20261227.json) used a
100×100 map and muted virtual controls.

**Battles in the current source.** When two armies meet, **Auto** lets
the game resolve the fight. **Lead** opens a battle window. The battlefield
keeps its original 64-pixel cells and seven rows. A 16-column field and its
controls fit together at 1280×720 and 1366×768. Smaller screens show fewer
columns at a time. The [battle checks](../../reports/framed-tactical-20261228.json)
include muted virtual play at 1280×720 and 1366×768. Both tests reached the
player turn, selected the next unit and moved it. These builds remain
experimental. Use **1920×1080** for tactical battles in RC1.

Plain `--dry-run`, `--describe-plan`, `--prepare` and `--launch --yes-launch`
use the same resolution and builder as the window. An explicit `--resolution`
overrides the saved size for the command. Use `--list-resolutions` to see
the concrete renderer and status at each size. Only Classic 800×600 is stable.

## Standard and XL in one game

The current source offers an experimental 1920 × 1080 build with both
map sizes in the same game. Choose **New Game** to pick a map or **Load**
to open a numbered save. The Standard and XL views have ten rows each.
The [direct-start skirmish](#how-to-play-a-200--200-map) remains available
separately. The RC1 download predates the integrated build.

Use the following commands from the source directory. The first three
inspect or prepare the build without starting the game. Only the last
command starts it.

```powershell
python -B src/launcher/run.py --world-mode xl --describe-plan
python -B src/launcher/run.py --world-mode xl --dry-run
python -B src/launcher/run.py --world-mode xl --prepare
python -B src/launcher/run.py --world-mode xl --launch --yes-launch
```

Keep the launcher running until the game ends. This applies to both
Windowed and Windowed fullscreen. Standard uses your installation's
`save` folder. XL shares numbered `.chdsav` files with the direct-start
skirmish in `%LOCALAPPDATA%\ClashHD\saves\world200\`. The two modes
use different map choices. The direct-start skirmish cannot resume a
five-seat XL map.

To open a renamed or recovered save, add both `--import-save` and
`--import-row`. Choose a Standard `.dat` next to its matching `.fac`
or an XL `.chdsav`. This example places the selected copy in the top
row of **Load → XL** for one start.

```powershell
python -B src/launcher/run.py --world-mode xl --import-save "C:\My saves\turn.chdsav" --import-row 0 --launch --yes-launch
```

Rows run from 0 to 9, starting at the top. Loading a copy leaves the
numbered original untouched. Choosing **Save** in that same row during
play can replace the original after exit. If a row changed elsewhere,
the launcher keeps the new turn separately. See
[save recovery](XL_SESSIONS.md#loading-a-copy-into-one-row) for details.

The XL option uses its own build. Leave out `--seed`, `--resume-save`,
`--autoscout`, `--retail-fixes` and stage overrides. To use the normal
resolution and map selection, omit `--world-mode xl`.

## How to play a 200 × 200 map

This experimental mode is a skirmish between you and one computer opponent on
a generated map at 1920 × 1080. It builds on the 1080p game and starts
directly on the skirmish map. Your campaigns, their saves and your normal
resolution stay as they are.

Choose **200 × 200 skirmish…** on the main screen. In RC1, look under
**Main settings → Adventure map**. Leave **Map seed** blank for a random map or enter a number
from 0 to 4294967295. The same seed gives the same map again. Seed 13 is a
tested example. Then choose **Play**. The first start builds the 1080p game and
copies the game archives, which takes a few minutes at most and about 1 GB.
Another 1 GB must stay free on the drive. Later starts take about 10 to 20
seconds. If you use another program meanwhile, the launcher asks for one more
click when the game is ready, because Windows gives the game the mouse only when
its window opens in front.

**Save.** Save in any slot inside the game, as usual. When the game ends, the
launcher copies your saves to `%LOCALAPPDATA%\ClashHD\saves\world200\`. You may
close the launcher window during the game. It hides, finishes this work and
then ends. If the launcher or the PC stopped too early, the next start of the
launcher finds the saves and keeps them.

**Resume.** Open the same dialog. It lists your saved games with name, day,
date, map seed and layout, the latest first. Choose a line and then **Play**.
Your other saves are also in the load window of the game. A save with an older
layout keeps its terrain. A grey line cannot be used and says why when you
select it. **Other file…** opens a `.chdsav` from another folder, for example
a backup.

A save that this version cannot read does not stop your other games. Its place
looks empty in the game, and the launcher never changes the file. This happens
to a damaged file and to a save from a newer Clash HD. Launchers from before
24 December 2026 refuse every 200 × 200 game while such a file is in the folder.
Update the launcher, or move the file to another folder.

Options that you change in a 200 × 200 game apply to your next one. They do not
change the normal game. The launcher keeps them in
`%LOCALAPPDATA%\ClashHD\world200-options.cfg`. Delete this file to start again
with the options of your normal game.

| Message | What it means |
| --- | --- |
| **Clash HD is already open** | A launcher is already there. If its window is hidden, a game or a preparation has not ended yet. |
| **Clash is already running** | Close the game that the message names and choose **Check again**, or start a second one anyway. |
| **Clash HD is ready** | You were in another program. Choose **Start the game**. |
| A save called `recovered-slot-…` | The numbered save changed in the save folder during the game, or could not be read. Both versions are kept. |

Each game runs in its own folder under
`C:\ClashTests\launcher\world200\sessions\`. The launcher removes this folder
when the game has ended and its saves are safe. Explorer shows about 800 MB for
such a folder, but nearly all of it is shared with the other folders. A folder
from **Prepare only**, from an older launcher or with a save that could not be
kept stays there. You can delete it yourself after you have checked its saves.

### 200 × 200 maps from PowerShell

Run these commands from the repository root. The first three inspect or prepare
the game. The last two start a visible game and wait until it ends, so that
the launcher can collect the saves.

```powershell
python -B src/launcher/run.py --world-mode large200 --seed 13 --describe-plan
python -B src/launcher/run.py --world-mode large200 --seed 13 --dry-run
python -B src/launcher/run.py --world-mode large200 --seed 13 --prepare
python -B src/launcher/run.py --world-mode large200 --seed 13 --launch --yes-launch
python -B src/launcher/run.py --world-mode large200 --resume-save "$env:LOCALAPPDATA\ClashHD\saves\world200\3.chdsav" --launch --yes-launch
```

Use the slot number you saved in place of `3`. `--map-size` remains a geometry
inspection option. See [World200 validation](WORLD200.md) for the tested builds
and the remaining limitations.

## Start The Launcher

Windows players can open **ClashHDLauncher.exe** directly. For a source
checkout, use Python with Tkinter and run the following from the repository root.

```powershell
python -B src/launcher/run.py
```

The PowerShell wrapper accepts an explicit interpreter when the PATH command is
missing or points at a Windows Store alias:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\launcher\run_launcher.ps1 -Python C:\path\to\python.exe
```

| Operation | Behavior |
| --- | --- |
| `--list-resolutions` | Lists automatic selections and status without game files or writes |
| `--describe-plan --resolution 1920x1080` | Inspects geometry without game files or writes |
| `--dry-run` | Reports the local environment and candidate plan without writes; missing game/source prerequisites can return failure |
| `--prepare` / GUI **Create HD exe** | Builds/deploys a candidate without starting the game |
| GUI **Play** / `--launch --yes-launch` | Explicitly starts a visible game process |
| `--gui-selftest` | Checks that a hidden Tk window receives progress from its worker thread |

During preparation, the launcher shows the selected resolution.
Closing the window cancels a pending Play action. The launcher finishes any
ongoing file operation before releasing its instance lock.

CLI launch does not make the game headless. `--prepare` cannot be combined with
`--launch`, `--dry-run` or `--gui-selftest`. Preparation can succeed without a
wrapper and reports `runtime_deployed=false`; Play requires the wrapper.
The [UI guide](LAUNCHER_UI.md) explains controls, path settings and diagnostics.

## Reproducing individual builds from the command line

The [resolution registry](../../src/launcher/resolutions.json) and source
builders still determine the available builds. Use `--profile`, `--stage`,
`--hd-repairs` or `--battle-hd` for an explicit selection. These switches
retain the previous command-line behavior and do not change the automatic
HD preference.

| Profile | Scope and status | Recipe guide |
| --- | --- | --- |
| `classic` | 800x600 is the sole stable entry. Other sizes remain experimental. Larger presets use multi-resolution successors that retain the applicable wide-menu checks. | [Wide Classic menus](CLASSIC_MENU_LAUNCHER.md) |
| `framed` | Four-sided adventure frame and minimap correction; all sizes experimental. | [Framed launcher](FRAMED_LAUNCHER.md) |
| `completehd` | Integrated framed adventure map, minimap, owned native modal canvas and army panel; all sizes experimental. | [Complete candidate](COMPLETE_HD_CANDIDATE.md) |
| `modalwidgets` | Adds primary composition, barracks quantity text and context-bound widget comparisons to the Complete HD foundation; all sizes experimental. | [Modal-widget launcher](MODAL_WIDGET_LAUNCHER.md) |

The profiles cover ten preset sizes. At 1280×720 the automatic choice
uses the centered battle window. The previous tactical versions are still
available from the command line. Choose `--profile classic --battle-hd` or
`--profile framed --battle-hd` with `--resolution 1280x720`. Each uses its own
build folder. Run `--profile <name> --list-resolutions` to check availability.

To prepare the separate Framed 1920×1080 tactical build, run

```powershell
ClashHDLauncher.exe --profile framed --resolution 1920x1080 --battle-hd --prepare
```

The arena retains native 64-pixel tiles and displays up to 20 columns and
seven rows. A hidden run exercised the native 16×7 arena on the test save,
its retreat and result routines, and the first map poll after returning.
The map had its four borders, centered footer and all six action buttons.
The debugger triggered the route. Physical selection and command clicks
still need a player session. [1080p battle measurements](../../reports/battle-framed-1080-20261204.json)

**Complete HD** also offers **Expanded tactical battle** at **1920×1080**.
The window keeps the game's original tactical cells. The following observations
refer to earlier builds. The hidden battle primary showed a
clear margin beyond the 16-column arena. Retreat restored all four map
edges, the footer and all six map buttons on the first frame. That
build also drew the castle Peasants panel, its destination list, all ten
controls and seven quantity fields at their centered positions. After the
battle, the complete hidden primary matched the independent retail reference
with its cursor. [Complete HD battle-to-Peasants measurements](../../reports/battle-completehd-facilities-list-peasants-20261204.json)

The earlier tactical build remains available through its exact `--stage`
ending in `-minimap-bounds-tactical-1080-nativepresent-validation`. Its
school screen retained adventure-map pixels around the centered panel.
[Earlier school measurements](../../reports/battle-completehd-1080-native-present-20261204.json)

The earlier 1080p tactical candidate `7b2cd099` remains selectable by the
exact stage ending in `-presentbounds-tactical-nativepresent-mousepoll-validation`. The
game discards a failed DirectInput mouse read before copying its packet into
the input state. A hidden battle with the original AI returned to the map
with all six buttons after victory. A separate retreat followed by a castle
visit and Back returned to the map, but only two of six action buttons
appeared after four redraws. The preceding `1a163630` build remains available
at the exact stage ending in `-castle-primary-peasants-list-tactical-nativepresent-validation`.
[DirectInput observations](../../reports/hd-complete-tactical-mouse-input-1080-20261204.json)
and [castle-return pixels](../../reports/battle-completehd-mouse-castle-map-20261204.json).

At 1920×1080 the source launcher defaults to experimental build `5dee95ea`.
System, Map and End Turn keep their original corner spacing. The
[map shortcuts](#adventure-map-shortcuts) still work. The previous
keyboard build `81804ba8` ends in `-haze-hotkeys-validation`.
Its parent `4cda6c8a` opens at the main menu and keeps later movies enabled.
Use the full stage ending in `-haze-start-validation` to select it.
The earlier End Turn build `c25d216b` remains available with a
stage ending in `-haze-endturn-validation`.
The English main menu now spells **Campaign** correctly and centers the
word on the button in both states. The other automatic Framed presets and
custom Framed sizes use the same [menu correction](../../reports/campaign-label-20270101.json).
The correction changes only the in-memory artwork. The 200×200 game
opens directly on the map. Classic 800×600, the optional gameplay fixes
and the RC1 download keep their original menu artwork.

Use the full stage ending in `-haze-campaign-validation` to request `b7522beb`.
The previous `bd62a795` and `8e007a53` builds remain available by stages
ending in `-haze-solo-validation` and `-haze-wasd-validation` respectively. See the [keyboard replay](../../reports/map-wasd-1080-20270101.json).

The map dims behind [Lead and Auto](../../reports/completehd-battle-choice-1080-20261229.json)
and [marriage proposals](../../reports/completehd-map-notices-1080-20261230.json).
Both keep their own parchment outline. Dismissing them restores the map.
The earlier `de31739e` stage ends in `-relative-return-haze-box-validation`.

The battlefield and unit panel share one centered frame over the shaded map.
The window adjusts to the field width. Each tile stays 64 pixels across, the
buttons sit beside the field and the lower frame has one caption. This also
applies to the 200×200 skirmish. The older `fa27547b` build remains
available by the exact stage ending in `-haze-unit-validation`.

[Earlier virtual mouse checks](../../reports/completehd-window-integration-1080-20261226.json)
cover movement during castle defense and retreat from 14- and 16-column
fields. These Windows sessions used an isolated display with sound disabled.
The two retreat cases used a debugger to arrange the encounter. Physical
input with the player's graphics wrapper is still open.

Castles and their facilities have a carved frame and a soft shadow
outside the centered window. The frame uses the border on your map.
Save, Load and Options keep their own shaped outlines.
When you open a castle, its facilities, Save, Load or Options from
the adventure map, the map stays visible in the background. The active
window keeps the game's original colors. Closing the window restores the
map, including the terrain next to the six action buttons. Unit tooltips
stay beside the pointer. The effect uses only the map already on screen.

[Frame checks](../../reports/completehd-window-frame-1080-20261220.json)
on the earlier build `730d9ebc` cover a castle visit, the return to the
map and the Barracks layout at 1920×1080. The automated test checked the
border and background against the game buffers and did not click on the map.
Player input remains unverified.

The earlier framed build `730d9ebc` and the shaded-map build `3d94bb09` drew
garbage over the map when you clicked a castle. The default build opens a
clicked castle in its centered window and repaints the whole map when you
leave. [Click checks](../../reports/completehd-castle-click-1080-20261223.json)
cover hidden Windows sessions. The framed build remains available by the
stage ending in `-haze-trim-validation`. The still earlier `53e25676` opens
a clicked castle correctly but leaves the last map row black afterwards.

After a game the main menu and the title pages of later missions open once, in
the middle of the screen. In the earlier build `fe98e208` they lay three times
side by side. There the page for several players took no clicks, and a bright
square stayed on the map beside Save, Load and Options.
[Page checks](../../reports/completehd-pages-1080-20261224.json) cover hidden
Windows sessions. That build remains available by the stage ending in
`-haze-bolt-validation`.

If you give no order for two rounds of a battle, the angry gods throw
lightning. It now strikes the battlefield beside its message. In the earlier
build `a694dd9b` it hit the black ground at the upper left.
[Lightning checks](../../reports/completehd-lightning-1080-20261224.json)
cover hidden Windows battles. That build remains available by the stage
ending in `-haze-menu-validation`.

The earlier build `d803d70d` damages the map frame and hides most of the
action buttons when you leave a Keep. The default build brings the whole
map back. [Keep checks](../../reports/completehd-keep-return-1080-20261223.json)
cover hidden Windows sessions. The earlier build remains available by the
stage ending in `-haze-trim-tap-validation`.

[Window and return checks](../../reports/completehd-backdrop-1080-20261220.json)
cover automated, muted Windows sessions on the preceding build `3d94bb09`.
It remains available by the stage ending in `-relative-return-haze-validation`.

The explicit command below prepares the default HD build. Its mouse uses
relative movement and the game's **Mouse speed** setting. Windows reads the
per-monitor DPI setting directly from the executable. If input is lost,
the game discards the old keys and mouse packet and retries acquisition.

Moving outside the centered castle picture should select no building.
Returning to the map now requests a second paint after restoring the
map caption so that the last 24 rows of terrain can be drawn. The earlier
build `40283216` remains available by the exact stage name ending in
`-entryfooter-validation`. Its scripted jumps did not test hand movement,
and its castle return could leave a black strip above the bottom border.
[Controls and return checks](../../reports/completehd-controls-1080-20261220.json)
distinguish CPU tests from player verification.

The bottom frame now shows the original caption background as soon as
the map opens, even before you point at any terrain. Selecting an army
still shows its name and remaining action points.
[First map and turn checks](../../reports/completehd-entry-footer-1080-20261215.json)

When you move an army the game now sends the animated tiles to the
display together. On the muted virtual test display the same two-tile
move took about 1.7 seconds. Your timing will depend on the display and
wrapper. The earlier stage ending in `-briefingfooter-validation`
remains available by its full name.
[Movement and reload checks](../../reports/completehd-walk-batch-1080-20261215.json)

You can open **System** or **Map** at the top and drag away to cancel.
Closing either menu keeps unexplored terrain dark, including while you
have an army selected. The earlier stage ending in `-mapcaption-validation`
can leave a duplicate patch of terrain at the upper left.
[Menu and fog checks](../../reports/completehd-menu-backing-1080-20261215.json)

Opening a map or returning to your turn puts the original camera's center
tile near the middle of the expanded view. The camera stops at the map
edges and keeps the original tile size. You can scroll or use the minimap
as usual. Choosing a destination inside the visible map keeps the camera
steady on short moves. The saved position in an older HD save may shift
once when you first open it here. New saves preserve the current view
across reloads.
[Camera and turn checks](../../reports/completehd-camera-1080-20261213.json)

At the southern edge, terrain fades into the fog just above the single
bottom frame. Moving inland restores the terrain in that space. Hold the right
mouse button over an army on the map to see its portraits beside the
pointer. Release to dismiss the preview. Left-click still selects an
army and puts its portraits at the bottom left. Right-click a portrait
or building for details. Each panel flips inward when it needs space
and stays clear of the command buttons.

At the **Lead troops** or **Auto** prompt, hold the right mouse button
over a portrait in either army. A dark label below the portrait shows
the name and leaves its strength visible if the game displays it.
Release to hide the label. Left-click a button to choose how to fight.
Earlier stages ending in `-grouppreview-validation` and `-leadinfo-validation`
remain available by their exact names.

The first **Create HD exe** or **Play** builds the selected candidate.
On one Windows machine, an earlier launcher’s first 1080p preparation
took about 91 seconds and two repeats took 6 to 7 seconds. Times vary
by machine. Each check still reads the source files. On later runs,
the default 1080p build can reconstruct the game directly
from its verified patch records. It checks the original, source files,
executable, metadata and debugger script before reuse. Missing files
or an unrecognized metadata hash trigger a full build and comparison.
The current launcher prepares a separate copy when upgrading from the
earlier 1080p package. Both launchers keep their own files. If a file
inside the current folder differs, choose a new candidates folder.
[Standalone launcher timings](../../reports/completehd-first-prepare-1080-20261215.json)
· [First and repeat preparations](../../reports/completehd-launcher-repeat-1080-20261214.json)
· [Earlier timings](../../reports/completehd-launcher-time-1080-20261212.json)

When you select an army, the bottom panel shows its name and action points.
The dark segment shows remaining points and the red segment shows points spent.
The panel uses the original textured background. [Original and HD comparison](../../reports/completehd-army-footer-20261212.json)

Options, the confirmation prompt and castle panels open in the center.
Use the visible buttons in Barracks and Recruit. Right-click a castle
resource or the Peasants population for help. On a computer turn the
player's six commands give way to the current faction banner. The HD
presenter combines tile updates during pathfinding to reduce the time
spent copying the map. [Controls and turn checks](../../reports/completehd-overlays-1080-20261212.json)

Save, Load and battle dialogs are centered. The battlefield and its sidebar
move together. Open **System** or **Map** at the top left. Press **M** to
show or hide the minimap in the upper-right corner.
Click the minimap to center that location in the expanded view. Near the
edge, the camera stops at the last full row or column. The game now
presents animated map tiles together so short minimap clicks register
more reliably. After a minimap jump, return the pointer to the map
and pause to see the terrain description. This works even if the pointer
returns to exactly the same spot. While the pointer is over the minimap,
the status line can still show the last description. The globe button
controls map mode. [Minimap press checks](../../reports/completehd-map-batch-1080-20261215.json)

The first-day briefing opens over the map. Click to dismiss it. The
bottom caption uses the original background even before you move the
pointer. The red coordinates on Mission 1 also appear in the original
game. [Opening caption checks](../../reports/completehd-briefing-footer-1080-20261215.json)
[Briefing and terrain checks](../../reports/completehd-map-caption-1080-20261215.json) [Layout and navigation checks](../../reports/completehd-centered-1080-20261212.json)

In hotseat play, the game centers one of seven original pictures and
the next player's name. Click to return to the map. Closing Save or canceling
a slot menu restores the area beneath the pointer.
[Turn and save checks](../../reports/completehd-turn-slots-1080-20261212.json)

The earlier build `87106382` remains selectable by the exact stage ending
in `-savereturn-centered-validation`. It can show a black caption background
and draw the AP meter over the terrain.

Build `0a61fbbd` remains selectable by its exact stage ending
in `-castleoverlays-savereturn-validation`. It centers the startup
save rows and castle animations, aligns the castle Back button with its click
area and redraws the map when Save or a canceled Load closes. The standalone
launcher prepared the same executable, wrapper and configuration used for the
[muted virtual playtest](../../reports/completehd-1080-virtual-playtest-20261212.json).
The test disabled audio only in its private Wine environment.

The earlier 1920×1080 tactical build `31e2078d` used a hidden test. After retreat,
entering Peasants, pressing increment and returning to the map, the game
publishes all six command buttons to the DirectDraw primary. Both sampled
map presentations matched all six button sprites, four frame edges and the
footer. The route used the hidden Windows debugger and a nonpresenting proxy.
[Map-button measurements](../../reports/battle-completehd-castle-panel-map-20261204.json)

```powershell
ClashHDLauncher.exe --profile completehd --resolution 1920x1080 --battle-hd --prepare
```

## Complete-HD Validation Profile

For the 1080p player build, omit `--profile` and inspect
`--resolution 1920x1080 --describe-plan`. Its stage ends in
`-relative-return-haze-tabs-validation`. An explicit profile can select a
different recipe at the same size.

Use `--profile <name> --hd-repairs` with one of the eight HD presets to
inspect or prepare the corresponding repair candidate.
All four profiles correct the minimap drawing routine when Windows loads the
game at a different base address. They also skip redraws wholly below its
backing. Complete HD copies updated barracks portraits from the centered
castle canvas to the display. Complete HD and Modal Widgets restore the map
frame after returning from the castle.

The launcher puts each version in its own directory. The earlier Classic,
Framed and Complete HD repair family uses `hd_multires_minimap_bounds_v1`.
Modal Widgets uses `hd_multires_modal_widgets_repairs_v2` to combine both
repairs. To reproduce the earlier `hd_multires_repairs_v1` revision, pass
its full `-hd-multires-repairs-validation` stage using `--stage`.

```powershell
python -B src/launcher/run.py --profile completehd --resolution 1920x1080 --hd-repairs --prepare
```

Inspect the profile without executing a game or writing candidate files:

```powershell
python -B src/launcher/run.py --profile completehd --resolution 1920x1080 --describe-plan
python -B src/launcher/run.py --profile completehd --list-resolutions
```

Prepare its candidate and available user-owned wrapper without starting a game:

```powershell
python -B src/launcher/run.py --profile completehd --resolution 1920x1080 --prepare
```

The shared builder and source-bound verification are documented in
[COMPLETE_HD_CANDIDATE.md](COMPLETE_HD_CANDIDATE.md). Existing files are reused
only when byte-identical; changed recipes need a distinct candidates root or
reviewed cleanup. Candidate, probe, metadata, sources and deployment identities
must match before reuse or Play. A build or prepared bundle does not establish
release eligibility; see [COMPLETE_HD_EVIDENCE.md](COMPLETE_HD_EVIDENCE.md).

## What It Does

1. Verifies `clash95.exe` in your selected game folder against SHA-256
   `500055d77d03d514e8d3168506bd10f67cd8569bcc450604ff8192f46cdaf3ae`.
   The launcher refuses unknown originals and offers no hash override.
2. Selects the profile/resolution recipe and verifies the candidate bytes and
   metadata. It creates an isolated candidate outside the repository and never
   overwrites the original.
3. Copies the user's `ddraw.dll` when available and renders `dxcfg.ini` from
   [the tracked wrapper template](../../dxcfg_windowed.ini). The launcher
   never ships or downloads the game's wrapper or executable.
4. For ordinary sessions, starts the prepared copy with the game installation
   as its working directory only on Play or the explicit CLI launch flags.
   The 200 × 200 skirmish uses its own private session directory.

Each recipe uses its own folder. The default 1080p build includes the first
16 characters of its metadata hash in the path. Before reusing that build,
the launcher checks the full hash and replays the patches on your GOG copy.

| Recipe | Under `C:\ClashTests\launcher\` |
| --- | --- |
| Default 1080p | `battle\<revision>\bundle-c36be0937199634f\1920x1080\` |
| Optional 1080p gameplay fixes | `battle\<revision>\bundle-a7d4f496aaa838db\1920x1080\` |
| Previous 1080p Campaign label build | `battle\<revision>\bundle-ed82421eb5462a29\1920x1080\` |
| Previous 1080p single-player build | `battle\<revision>\bundle-ab2132b5e861f48a\1920x1080\` |
| Previous 1080p WASD build | `battle\<revision>\bundle-63d2ce0cc473f8f1\1920x1080\` |
| Other expanded battles | `battle\<revision>\<WxH>\` |
| HD repairs | `multires\<revision>\<profile>\<WxH>\` |
| Classic scalar path | `<WxH>\` |
| Classic wide-menu extension | `classic-menu-validation\<WxH>\` |
| Framed | `framed-minimap\<WxH>\` |
| Custom size from current source | `framed-custom-canvas-haze-system-commands-groups-entry-edges-encounter-tactical-turn-wasd-campaign-e-solo-pages-keys-tabs\<WxH>\` |
| Automatic castle presets from current source | `multires\modalwidgets_castle_canvas_haze_system_commands_groups_entry_edges_encounter_tactical_turn_wasd_campaign_e_solo_pages_keys_tabs_v16\modalwidgets\<WxH>\` |
| Complete HD | `completehd-validation\<WxH>\` |
| Modal widgets | `modalwidgets-validation\<WxH>\` |

Game resolution is the engine canvas. Wrapper scaling changes window
presentation without changing game pixels; the existing verified template uses
`integer` scaling. Profile implementation details belong in the linked recipe
guides.

## Resolution Status Badges

The badge describes one layout. To see the same decision from PowerShell, run
`python -B src/launcher/run.py --list-resolutions`. Each result includes a
`status_reason`. Custom sizes use the same check as the presets.

- **Stable** applies to the frozen Classic 800×600 map. Its private checks cover
  the original input bytes, normal and forced hidden map runs, and the smoke
  test. The scope excludes other layouts, physical input and release approval.
- **Validated** is reserved for a reviewed record that meets the required
  checks for that exact layout. No current entry has this status.
- **Experimental** means that checks are incomplete or the evidence no longer
  matches. The launcher asks before preparing or playing an experimental build.
  The command line prints the reason and requires both launch flags for Play.

The small [reviewed evidence manifest](../../src/launcher/resolution_evidence.json)
records file digests and capture identifiers. It contains no images, executable
or save data. The launcher checks the manifest digest, exact renderer, size,
stage, recipe revision, features, terrain grid, patcher source (LF line endings),
patch count and patch table digest against the selected plan. The checked
input and output digests also bind the frozen executable before it is written
and again before the process starts. Editing the label or pointing a preset at
another capture cannot promote a layout.

When the manifest is missing, malformed or stale, the launcher shows
Experimental and withholds the evidence references. A packaging self-test requires the one reviewed
Classic result. Keep the matching launcher files together when updating.
A future promotion needs its own record, tests and explicit review.

## Runtime Policy Carve-Out

The launcher permits only user-initiated launches. Its explicit Play action or
`--launch --yes-launch` combination is the documented launch boundary.
The launcher is never part of the evidence refresh.
`tools/launcher_policy_guard.py` checks that policy from source. Creating a
launcher plan is not runtime authorization, and a normal launch is not an
evidence capture. Automated runtime and manual/visible validation follow
[AGENTS.md](../../AGENTS.md) and their own protocol guides.

## Per-Resolution Evidence Lanes

Keep each lane bound to the selected stage, recipe, resolution, exact candidate
and source revision. Follow [the current handoff](AGENT_HANDOFF.md) and the
[owning protocol guide](README.md#engineering-guides) before executing a
lane. Historical Classic 800x600 observations cannot validate Framed, Complete
HD, Modal widgets or expanded battle by implication.

Promotion requires the actual prescribed evidence and an explicit decision.
Do not flip a registry badge after only a successful build, a source fixture or
an unrelated archived smoke result. Review report provenance and missing local
artifacts before planning a new run.

## User State

Settings persist in `%LOCALAPPDATA%\ClashHD\settings.json`; a PID lock file in
the same folder prevents concurrent launcher instances. The GUI offers folder
selection and selected-candidate cleanup with confirmation.

Before cleanup, check for active users and whether exact candidates, metadata or
source snapshots are still referenced by retained evidence. A directory holding
regenerable executables can also contain provenance needed for replay; its name
alone does not make it disposable. Follow [the disk and artifact policy](../../AGENTS.md).

## Local launcher packaging

For a complete ZIP with the setup guide and runtime notices, use the
[Windows packaging workflow](PUBLICATION.md#windows-player-zip). Developers
can build an executable separately with the
[packaging helper](../../scripts/launcher/build_launcher_exe.ps1).
Its default command prints a plan.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\launcher\build_launcher_exe.ps1 -Python C:\path\to\python.exe
```

After installing PyInstaller in the selected Python environment, add `-Execute`
to build locally. Outputs default to `C:\ClashTests\launcher\build`; the helper
refuses a repository output directory. Do not commit the generated executable.
The standalone package includes verified source resources for all four profiles.
At 800×600 the automatic selection uses Classic. Explicit profiles use their own native recipes. Its package
self-test checks those four recipes separately from the eight larger presets.
Use `--profile framed --resolution 800x600 --prepare`, for example, to build
the native Framed candidate from the installed game.
The selected 1920x1080, 2560x1440 and 3840x2160 modes use a separate experimental
recipe; see [the multi-resolution launcher](MULTIRES_LAUNCHER.md). The package
runs without Python or a checkout. Building it does not certify gameplay or
release acceptance.

To check a package as a player gets it, copy `ClashHDLauncher.exe` into an empty
folder outside the checkout and run this there. It prepares a 200 × 200 map from
the installed game and starts nothing. The package has no console, so the
messages go to a file.

```powershell
Start-Process .\ClashHDLauncher.exe -ArgumentList '--world-mode large200 --seed 13 --prepare' -Wait -RedirectStandardOutput result.json -RedirectStandardError messages.txt
```

The first preparation at 1080p writes the check texts of the recipe with a fast
function. It accepts a text only if its digest is listed in
`src/launcher/probe_digests.py`. Renew the list after a new step of the recipe.
An outdated list never changes a build, it only makes the first preparation
slower.

```powershell
python -B tools/list_probe_digests.py C:\path\to\clash95.exe --write
```
