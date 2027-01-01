# Publishing Clash95 HD

Review rights to the code, build dependencies and any separate previews before sharing the launcher or its source. Every player supplies the original Windows game. A compatible file hash, a disclaimer or a passing automated check cannot grant distribution rights.

## Before publishing

1. **Check rights.** Review the [project license](../../LICENSE), [notice](../../NOTICE.md), the game's license and the [GOG User Agreement](https://support.gog.com/hc/en-us/articles/212632089-GOG-User-Agreement), especially sections 2, 11 and 14. Obtain any necessary permission for the patch, the material it uses and the planned way of sharing it. Keep permission records private.
2. **Check the files.** Use original source, synthetic tests and the technical information needed to recognize and patch a supported installation. Prefer lengths and fingerprints for comparisons. Review old and new instruction sequences individually. A byte count alone cannot show whether a sequence may be distributed.
3. **Check the history.** Work in an isolated full repository containing all branches and tags you intend to publish. Inspect more than the default branch. A deletion commit or an ignore rule leaves earlier copies in Git. Never publish from a working directory that also contains old private history.
4. **Check the distribution channels.** Review release attachments, tags, source ZIPs, large-file storage, Actions artifacts and logs, package contents, issues, pull requests, comments and linked media. A screenshot uploaded separately is still a publication of game artwork.
5. **Verify the result.** Test the exact proposed archive with the [installation guide](INSTALL.md). Repeat the checks in a fresh clone. Confirm that game material is absent and that the launcher requires a supported input. Keep all generated data outside the repository.

## Local checks

Run these commands from the root of a full Git checkout.

```powershell
git status --short --branch
git diff --cached --check
git diff --cached
python -B tools/check-public-boundary.py
python -B tools/check-public-history.py
python -B tools/cloud_check.py --mode cloud
```

The boundary check screens tracked working files. The history check examines the index and local Git object store, including staged filenames, earlier revisions, duplicate paths and objects left behind by a rewrite. It requires a full clone by default. It does not retrieve remote objects or check what a hosting service retains. CI uses `--allow-shallow` to check only the available snapshot. Before publication, run the full check above. If either check fails, review the cause before sharing anything.

Public CI must use authored or synthetic inputs. Never supply the game to a public job, fetch a retail runtime, run a game capture or upload private diagnostics. The [development guide](DEVELOPMENT.md) separates local, original-backed checks from public tests.

## Windows player ZIP

The player download is **ClashHD-Windows-x64.zip**. Use
[HD contracts and Windows ZIP](../../.github/workflows/hd-multires-contracts.yml)
for the automatic build on applicable pull requests, pushes to `main` and
version tags. Linux and Windows source checks must finish successfully first.
For a standalone rebuild, open **Actions → Build Windows ZIP → Run workflow**,
choose the reviewed revision and verify the resulting commit ID.
The [manual workflow](../../.github/workflows/windows-player.yml)
runs the same package job on Windows Server 2022.

1. Open a successful run. Under **Artifacts**, download **ClashHD-Windows-x64.zip**.
   The workflow uploads the file directly for 30 days. The separate
   **launcher-verification** artifact contains the package record and
   self-test results for seven days.
2. Compare the download's SHA-256 with the job summary and `package.json`.
   Confirm the commit, version and executable hash match the intended build.
   An Actions test for a pull request can use a temporary merge commit.
   Use the reviewed release commit for a public download.
3. Check the contents. The root has `ClashHDLauncher.exe`, `START HERE.txt`
   and `Licenses/`. The ten notices cover the project and runtime components.
   Keep game files, wrapper DLLs, prepared builds and screenshots out of this ZIP.
4. Extract to an empty folder. Verify first use without a Python installation.
   The launcher must refuse to prepare a game from missing or incompatible files.
   Test preparation with a local GOG installation only in private.
5. For a release, attach the verified player ZIP and record its digest in the notes.
   Mark a candidate as a prerelease. Confirm the direct link and download hash.
   The automatic GitHub source archives do not include the EXE.

The [build](../../.github/workflows/windows-player.yml) verifies the Python
3.14.11 x64 distribution and interpreter. It installs the
[hash-pinned tools](../../tools/requirements-launcher-build.txt) in isolation.
The standalone self-tests run without Python on the search path.
The [packer](../../tools/pack_player_windows.py) checks the embedded source
inventory, native files and notices before accepting that exact executable.
The workflow has read-only repository access. It cannot publish a release or
establish gameplay acceptance.

## Compact source ZIP

Use a clean checkout of the reviewed commit after the checks above. In an
existing folder outside the checkout, choose a filename that does not exist.

```powershell
python -B tools/pack_player_source.py C:\ClashTests\launcher\ClashHD-source.zip
```

The command prints the SHA-256 and records the commit in the ZIP comment.
It takes only the [launcher inventory](../../src/launcher/package_resources.py),
license, notice, security policy, README and installation guide from Git.
Links to omitted documentation open that revision on GitHub. Images stay on
the separate preview release. Extract the ZIP, follow [INSTALL.md](INSTALL.md)
and verify that a missing game is rejected before sharing a copy.

## Approved screenshot gallery

The exception covers the fifteen listed PNGs on the [preview release](https://github.com/lisu188/clash-hd/releases/tag/hd-1080p-preview-images). The [gallery list](../../tools/update_readme_screenshots.py) records the release ID, tag, filenames and SHA-256 values. Compare each attachment with that list before publication. Leave the preview as a separate prerelease. A new or modified image needs a separate rights review and explicit authorization.

The README displays ten images by link. The other five stay on the preview page for comparison. Regenerate the links with `python -B tools/update_readme_screenshots.py`. Use `--check` to verify the two image sections offline. The history check accepts the generated sections only in the root README and still checks the surrounding text. The previous eight-view layout still has to match its generated sections exactly. The two older root READMEs with the seven-view gallery are recognized by whole-file SHA-256. Changing either breaks that historical match. These checks do not contact GitHub or verify remote content. Keep all image bytes out of Git.

## What stays private

- Original or patched **game** executables, the generated HD folder, wrapper binaries, game archives, saves and installer media.
- Extracted graphics, audio, text, manuals, recordings and all screenshots outside the approved gallery.
- Memory or debugger dumps, raw traces, decompiler output, disassembly exports and reverse-engineering databases.
- Private asset locations, credentials, personal paths and raw evidence from local testing.

If something was already public, restrict further access and review every copy. Rewriting branches and tags does not clear GitHub's read-only pull-request references, caches, forks or existing clones. See [GitHub's history-removal guidance](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository). Support reviews eligibility separately. Do not assume GitHub can purge every copy.

After a rewrite, start from a fresh clone. Preserve old local work privately and reapply only reviewed source changes. Merging an old branch, pushing an old tag or restoring an unfiltered mirror can bring the removed history back.
