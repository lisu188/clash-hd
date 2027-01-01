# Install Clash95 HD

You need a complete, legally obtained [GOG Windows copy of Clash](https://www.gog.com/en/game/clash). The launcher checks your installation and builds a separate HD copy locally. The mod supplies no game files or graphics wrapper.

## Play on Windows

1. **Install Clash** from GOG Galaxy or your GOG offline installer. Close the game and back up your saved games.
2. **[Download ClashHD-Windows-x64.zip](https://github.com/lisu188/clash-hd/releases/download/v1.0.0-rc.1/ClashHD-Windows-x64.zip)** for 64-bit Windows. On the [release page](https://github.com/lisu188/clash-hd/releases/tag/v1.0.0-rc.1), choose that exact file under **Assets**. The two files called **Source code** are for developers.
3. In Explorer, right-click the download and choose **Extract All…**. Use a separate folder such as `C:\Games\ClashHD`. Keep the original game in its own folder.
4. Open the extracted folder and double-click **`ClashHDLauncher.exe`**. You can leave `START HERE.txt` and the `Licenses` folder next to it. No Python installation or command prompt is needed.
5. If the launcher shows **Choose game folder…**, select your installed GOG folder. You should see `clash95.exe` and the `DATA` folder together. Select their parent folder.
6. Keep **1920×1080** selected, click **Play** and confirm the experimental build. Wait for the progress indicator. First preparation can take a few minutes.

To play again, open **ClashHDLauncher.exe** and click **Play**. Select **800×600** for the stable Classic layout. Find the version on the **Information** tab. This release candidate is **1.0.0-rc.1**.

**Stay at 1920×1080 or 800×600 in RC1.** Other resolutions can show invalid recruits or crash when scrolling the Barracks list or pointing at the castle walls upgrade. If you already picked a different resolution, change it in **Main settings** before clicking **Play**.

The Windows launcher is unsigned. Use the project's release page and check the download against its published SHA-256 if in doubt. Do not disable your security software to run a download.

### Windowed fullscreen in the current source

Windows launchers built from the current source include experimental [windowed fullscreen](LAUNCHER.md#experimental-windowed-fullscreen-on-windows). RC1 predates this option. Open **Settings → Main settings → Display** and select **Windowed fullscreen**. Leave **Monitor** on **Automatic** to follow the launcher, or pick a screen. Select **Back to menu** and **Play**. Integer scaling can leave black margins. To return to an ordinary window, select **Windowed** before the next game.

## Troubleshooting

Open **Diagnostics** in the launcher to check your installation. On the new menu, open **Settings** first. Use **Refresh** after fixing a problem.

| What you see | What to do |
| --- | --- |
| The ZIP contains `src` but no launcher EXE | You downloaded source code. [Get the Windows ZIP](https://github.com/lisu188/clash-hd/releases/download/v1.0.0-rc.1/ClashHD-Windows-x64.zip) and extract it. |
| **Choose game folder…** stays visible | Select the installed Windows game folder, one level above `DATA`. Repair the installation through GOG if the launcher rejects it. |
| The game is recognized but **Play** is grey | Check **DirectDraw wrapper** in **Diagnostics**. Restore `ddraw.dll` from your GOG installation. Avoid DLL download sites. |
| The launcher reports a running game or debugger | Close that program normally and select **Refresh**. |
| The launcher reports a folder or space error | Free space. Under **Launcher settings**, keep **Candidates** at `C:\ClashTests\launcher` or choose a new writable subfolder of `C:\ClashTests` outside the game and mod folders. Click **Apply folders**. Preserve existing builds and saves. |
| A preview fails during play | Close the game and choose **800×600** in the launcher. Keep your backups. |
| Python on Linux reports a Windows folder inside the repository | Update the source and restart the launcher. It recognizes the old Windows defaults. [Check the Linux paths](LAUNCHER.md#python-source-on-linux) if you entered custom folders. |

## Saves and the original game

Ordinary games read and write the installed game's saves. Back them up before trying a new version. The optional [200 × 200 skirmish](LAUNCHER.md#how-to-play-a-200--200-map) uses separate session folders and HD-only saves. Let the launcher finish collecting these saves after the game closes.

## Return to the original game

Close HD and its launcher. Start the unmodified game from GOG as usual. The launcher leaves the original `clash95.exe` in place. Before removing generated files, back up ordinary saves and, if used, `%LOCALAPPDATA%\ClashHD\saves\world200\`. The launcher stores Windows preferences in `%LOCALAPPDATA%\ClashHD\settings.json`.

## Check setup without starting the game

Use **Diagnostics** for a quick check. To prepare the files without playing, choose **Create HD exe** after selecting a valid installation. This writes a separate copy. **Play** handles the same step automatically.

### Files to check

| Installed item | Why to keep it |
| --- | --- |
| `clash95.exe` | The original Windows executable. The DOS `CLASH.EXE` and previously patched files are unsuitable. |
| `goggame-2056790662.info` | The GOG installation record for this title. Keep it with the game. |
| `DATA\` | The original game archives. Keep the whole directory, including `GFX3.RES`, `IS.RES`, `minimum.res` and `normal.res`. |
| `ddraw.dll` | The local DirectDraw wrapper needed by **Play**. The launcher copies it into the HD folder. |

Keep the rest of the installation intact too. These items help identify the correct folder. Compatibility checks cannot establish ownership or grant permission.

To verify the input, replace the example folder with yours and run the following in PowerShell.

```powershell
$Game = 'C:\Clash'
Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $Game 'clash95.exe')
```

The supported file is **1,232,384 bytes**. Its expected SHA-256 is

```text
500055d77d03d514e8d3168506bd10f67cd8569bcc450604ff8192f46cdaf3ae
```

Uppercase and lowercase hex digits are equivalent. If the hash differs, stop. Check that you selected the unmodified Windows game, then verify or reinstall it through GOG. Other builds may require different patches. Never disable the check or substitute a downloaded executable.

## Run from source

The [new launcher menu](LAUNCHER.md#menu-in-the-current-source) is in the current source. Choose your installed game folder once. The launcher checks the files and shows the title picture from your game. Use **Settings** for the tabs and **Back to menu** for **Play**.

This section is optional. Download the [project source ZIP](https://github.com/lisu188/clash-hd/archive/refs/heads/main.zip) or use a compact source package. Extract it outside the game and output folders. Install Python 3 with Tcl/Tk. The source checks use Python 3.12.

On **Linux**, open a terminal in the folder containing `src` and run `python3 -B src/launcher/run.py`. The launcher uses `~/.local/share/ClashHD/builds/launcher` for generated copies. The [Linux launcher notes](LAUNCHER.md#python-source-on-linux) cover Wine and the original Windows game. The Linux tests cover launcher setup. Playing through Wine with the installed wrapper still needs verification.

On **Windows**, open PowerShell in that folder and run

```powershell
python -B .\src\launcher\run.py --version
python -B .\src\launcher\run.py
```

If Windows opens the Store, use `py -3.12` in place of `python` when that interpreter is installed. If Tk is missing, modify your Python installation to include Tcl/Tk.

To check the installed game from source without creating an HD copy, replace the example folder with yours.

```powershell
$Game = 'C:\Clash'
python -B .\src\launcher\run.py --resolution 1920x1080 --clash-dir "$Game" --candidates-root 'C:\ClashTests\launcher' --dry-run
```

Look for `passed` under `environment.base_exe`, `environment.wrapper_dll` and `environment.candidates_root`. Check `source_preflight` when present. A successful dry run checks preparation prerequisites. **Play still requires the wrapper and complete game data.** The command does not create an HD executable or test gameplay.

For support, share the error text with personal paths removed, your launcher version, resolution and last action. Keep game files, screenshots, saved games, diagnostic dumps and generated folders private. See [NOTICE](../../NOTICE.md) for rights and the [launcher guide](LAUNCHER.md) for advanced options.
