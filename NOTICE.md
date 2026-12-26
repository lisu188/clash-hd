# Notice

Clash95 HD is an independent, unofficial compatibility patch and launcher for the Windows version of [Clash (1998)](https://www.gog.com/en/game/clash), developed by Leryx Longsoft. The name identifies the compatible game. This project has no affiliation with or endorsement from GOG, the developer, the publisher or other rightsholders.

## What you need

Supply your own legally obtained GOG installation, including the original `clash95.exe`, game data and graphics wrapper. The launcher checks compatibility and creates a separate copy locally. Compatibility checks cannot establish ownership. See [installation](docs/hd/INSTALL.md).

Before using or distributing the patch, check the terms that apply to your copy, including the [GOG User Agreement](https://support.gog.com/hc/en-us/articles/212632089-GOG-User-Agreement), game-specific terms and applicable law. Section 11.1(e) lists restrictions on mods and tools that affect GOG content. Sections 11.1(b) and 14.1 direct users to the content owner for permission. Confirm which terms apply and obtain any required permission before proceeding. This notice grants no such permission.

## Scope of the project license

The [license](LICENSE) applies only to original contributions that the contributors are entitled to license. All rights in Clash, the original code and data, artwork, characters, audio, text, manuals, names and marks remain with their respective owners. Third-party wrappers and tools have their own licenses.

The source uses technical information such as addresses, fingerprints, expected instruction bytes and replacement instructions to apply and verify local changes. No rights in any underlying third-party material are granted by the project license.

## Windows launcher distribution

The Windows ZIP contains the project's standalone launcher, a short setup guide
and license texts in `Licenses`. The launcher bundles a Python interpreter,
Tcl/Tk and the PyInstaller bootloader. The corresponding terms apply to those
components. The launcher checks the installed game before it builds an HD copy.
That local copy and its graphics wrapper belong on the player's computer.

## Keep game material private

Do not upload an original or modified game executable, the generated HD directory, wrapper binaries, archives, saves, screenshots, recordings, dumps, disassembly or decompiler exports to this project. This applies to issues, pull requests, releases and CI artifacts as well as commits. Share steps to reproduce the problem and redacted error text instead.

The only exception is the [approved preview gallery](https://github.com/lisu188/clash-hd/releases/tag/hd-1080p-preview-images). It contains thirteen specific screenshots, eight of which the README displays by link. Their filenames and SHA-256 values are recorded in the [gallery list](tools/update_readme_screenshots.py). The images remain outside Git. This exception grants no permission to upload other material.
