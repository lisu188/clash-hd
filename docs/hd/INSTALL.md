# Install Clash95 HD on Windows

**Start with your own complete, legally obtained [GOG Windows edition of Clash](https://www.gog.com/en/game/clash).** The HD source cannot run the game by itself. It verifies the original `clash95.exe`, builds a separate copy and uses the installed game data. It does not supply or download the game or its DirectDraw wrapper.

## 1. Find the game folder

Install the game from GOG Galaxy or your GOG offline installer. Close the game and back up your saved games. The folder name can vary. Choose the folder that contains these items.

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

## 2. Extract the mod and start the launcher

1. Download the project source ZIP. Extract the **whole ZIP** into a separate folder such as `C:\Games\ClashHD-source`. Keep it outside the game and generated HD folders. Do not copy game files into the source tree.
2. Install [Python for Windows](https://www.python.org/downloads/windows/) with Tcl/Tk. Python 3.12 is the CI version. The launcher uses the standard library. The source ZIP has no prebuilt `ClashHDLauncher.exe`.
3. In Explorer, open the extracted folder containing `README.md` and `src`. Open PowerShell there. Verify the interpreter and start the launcher.

```powershell
python --version
python -B .\src\launcher\run.py --version
python -B .\src\launcher\run.py
```

The second command prints the mod version without starting the launcher window or the game. The same version appears on the **Information** tab. For the first 1.0 release candidate it reads `Clash95 HD 1.0.0-rc.1`.

If Windows opens the Store, use `py -3.12` in place of `python` when that interpreter is installed, or invoke the full path to your Python executable. If the launcher reports that Tk is missing, modify your Python installation to include Tcl/Tk.

## 3. Select folders and play

1. Open **Launcher settings**. Under **Game folder**, choose the directory containing `clash95.exe`, one level above `DATA`.
2. Under **Candidates**, keep `C:\ClashTests\launcher` or use a new, writable subfolder of `C:\ClashTests`. Keep it outside the original game and the extracted source. Choose **Apply folders**.
3. In **Main settings**, choose **800×600** for stable Classic or **1920×1080** for the experimental first-run default. Select **Create HD exe** to build without playing, or **Play** to build and start. Confirm the experimental warning if shown.
4. Wait for the progress indicator to finish. First preparation can take a few minutes. Open **Diagnostics** for details if a check fails.

Always start HD sessions through the launcher. Ordinary games use the installed game directory for data and saves. The optional [200 × 200 skirmish](LAUNCHER.md#how-to-play-a-200--200-map) uses separate session folders and HD-only saves. Let the launcher finish collecting these saves after the game closes.

## Check setup without starting the game

Use the same PowerShell window as in step 1 or reset `$Game` to your actual game folder. Run from the extracted source folder.

```powershell
$Game = 'C:\Clash'
python -B .\src\launcher\run.py --resolution 1920x1080 --clash-dir "$Game" --candidates-root 'C:\ClashTests\launcher' --dry-run
```

Look for `passed` under `environment.base_exe`, `environment.wrapper_dll` and `environment.candidates_root`. Check `source_preflight` when present. A successful dry run checks preparation prerequisites. **Play still requires the wrapper and complete game data.** The command does not create an HD executable or test gameplay.

| Symptom | What to do |
| --- | --- |
| Python cannot find `src\launcher\run.py` | Extract the whole ZIP. Change to the directory containing `src` and `README.md`. |
| Wrong executable or missing data | Select the original installation root. Check the SHA-256 above and repair the GOG installation. |
| Missing `ddraw.dll` | Restore the wrapper from your installation. Avoid DLL download sites. |
| Folder, space or existing-build error | Free space and choose a new writable subfolder under `C:\ClashTests`. Keep any existing saves and working builds. |
| A preview fails during play | Close the game and select **800×600** in the launcher. Retain your backups. |

## Return to the original game

Close HD and its launcher. Start the unmodified game from GOG as usual. There is no need to replace or rename `clash95.exe`. Back up ordinary saves and, if used, `%LOCALAPPDATA%\ClashHD\saves\world200\` before removing generated files. The launcher stores preferences in `%LOCALAPPDATA%\ClashHD\settings.json`. Leave the game installation and saves in place.

For support, share the error text with personal paths removed, your resolution and the last action. Do not upload game files, screenshots, saved games, diagnostics dumps or generated folders. See [NOTICE](../../NOTICE.md) for rights and [the launcher guide](LAUNCHER.md) for advanced options.
