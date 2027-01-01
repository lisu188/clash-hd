# HD documentation index

**Playing on Windows?** [Download the launcher ZIP](https://github.com/lisu188/clash-hd/releases/download/v1.0.0-rc.1/ClashHD-Windows-x64.zip),
extract it and open `ClashHDLauncher.exe`. [Setup help](INSTALL.md) covers the
required GOG installation. For Linux with Python, see
[the Linux launcher notes](LAUNCHER.md#python-source-on-linux).

The [release notes](RELEASE_1080P_200X200.md) distinguish private automated checks
from physical play. Keep captures and reverse-engineering exports private.
Only the [approved gallery](PUBLICATION.md#approved-screenshot-gallery)
has a narrow exception, outside Git.

## Entry points

| Document | Purpose |
| --- | --- |
| [Installation](INSTALL.md) | Required original game files, Windows setup, troubleshooting and recovery |
| [Publication](PUBLICATION.md) | Windows ZIP, source package, approved previews and rights review |
| [Root README](../../README.md) | Public scope, launcher entry point and repository boundary |
| [AGENTS.md](../../AGENTS.md) | Contributor rules and local/runtime boundaries |
| [Working with this repo](WORKING_WITH_THIS_REPO.md) | Short operating guide |
| [Development and verification](DEVELOPMENT.md) | Python setup and source-only checks |
| [Launcher](LAUNCHER.md) | Automatic resolution selection, game folders and the optional 200 × 200 map |
| [1080p and 200×200 release notes](RELEASE_1080P_200X200.md) | What the current candidate contains, how it was checked and what a person still has to try |
| [Resolution release matrix](RESOLUTION_RELEASE_MATRIX.md) | Resolution support and validation status |
| [Release runbook](FINISH_LINE_RUNBOOK.md) | Local candidate/release requirements |

## Controlled 1080p route

The [December 20 test record](../../reports/completehd-controlled-route-1080-20261220.json)
covers the authenticated GOG build `40283216` at 1920×1080.
Seven hidden Windows sessions used the same executable, probe, source
hashes and memory proxy. The verifier checked 1,814,918 loaded bytes at
each initial stop. The map, menu and battle tests used separate starts.

| Step | Observed result |
| --- | --- |
| Menu | Five identical captures over 120 seconds |
| Load and scroll | Slot 0 opened a 100×100 map. The camera followed 179 scripted positions. All 31 minimap outlines matched. |
| Battle | Two adjacent armies entered combat. On 16×7 and forced 14×7 fields, the disabled command did nothing and the enabled command registered. |
| Return | All four battles restored the same map image as a forced redraw. The retreat routes also reached the castle overview and school. Both AI routes reached the next player. |

The tests called game routines through CDB with sound off and read the
game buffers. They establish the recorded transitions on this candidate
only. Visible presentation, physical input and release qualification
remain separate. Later builds need their own results.

## Engineering guides

The [experimental XL roster contract](XL_ROSTER.md) defines original player
membership for five-seat saves and keeps the existing v2/v3 rules separate.
The [two XL landscapes](XL_GENERATOR.md) provide deterministic terrain and
equal five-seat openings for a separate native constructor.

Implementation guides under this directory document rendering, input,
resolution, launcher, and patching work. Some historical notes describe local
runtime observations that are no longer retained as public capture artifacts.
Treat such references as historical descriptions, not as downloadable evidence.

For new public claims, prefer reproducible source tests and concise patch
metadata. For runtime claims, record results locally without committing
screenshots, dumps, executable-derived fixture bundles, or proprietary files.

## Repository evidence policy

Public source control may contain the minimal offsets, old-byte signatures,
new-byte sequences, and structural facts necessary to apply and validate a
patch. It must not contain:

- original or patched game executable files, or a compiled launcher binary;
- game assets, saves, manuals, audio, video, or CD/ISO data;
- screenshots or raw captures of the retail game;
- debugger/memory dumps;
- Ghidra/IDA/decompiler exports or generated source reconstructions.

See [Development and verification](DEVELOPMENT.md) and [NOTICE](../../NOTICE.md).
