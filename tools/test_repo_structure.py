#!/usr/bin/env python3
"""Regression tests for repo_structure.py."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "repo_structure.py"
sys.path.insert(0, str(ROOT / "tools"))

import repo_structure  # noqa: E402


def write(path: Path, text: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_minimal_repo(root: Path) -> None:
    write(root / "README.md", "# fixture\n")
    write(root / "AGENTS.md", "# fixture\n")
    write(root / ".gitignore", "*.exe\n")
    write(root / "dxcfg_windowed.ini", "[window]\n")
    write(
        root / "patch_clash95_hd.py",
        "import runpy\nfrom pathlib import Path\nrunpy.run_path(str(Path('src') / 'patcher' / 'patch_clash95_hd.py'))\n",
    )
    write(
        root / "src/patcher/patch_clash95_hd.py",
        "EXPECTED_SHA256 = 'x'\nDEFAULT_STAGE = 'stage'\nPATCHES = ()\n",
    )
    write(root / "src/ddraw_surfdump_proxy/ddraw_surfdump_proxy.cpp", "// cpp\n")
    write(root / "src/ddraw_surfdump_proxy/ddraw_surfdump_proxy.def", "EXPORTS\n")
    write(root / "src/launcher/core.py", "LAUNCH_POLICY = 'fixture'\n")
    write(root / "src/launcher/gui.py", "# fixture gui\n")
    write(root / "src/launcher/resolutions.json", "{}\n")
    write(root / "scripts/launcher/run_launcher.ps1", "# fixture entry\n")
    write(root / "docs/hd/LAUNCHER.md", "# fixture launcher doc\n")
    for rel_path in repo_structure.REQUIRED_DIRS:
        (root / rel_path).mkdir(parents=True, exist_ok=True)
    for rel_path in repo_structure.REQUIRED_FILES:
        if not (root / rel_path).exists():
            write(root / rel_path, "# index\n")
    write(root / "docs/hd/AGENT_HANDOFF.md", "[Test summary](../../reports/result.json)\n")
    write(root / "reports/result.json", "{}\n")


def assert_all_pass(checks: list[repo_structure.Check]) -> None:
    failures = [check for check in checks if not check.passed]
    assert not failures, failures


def main() -> int:
    output = repo_structure.build_output(ROOT)
    assert output.startswith("# Compact Repository Structure\n"), output
    assert f"{ROOT.name}/" in output, output
    assert "|-- src/" in output, output
    assert "|-- scripts/" in output, output
    assert "|-- tools/" in output, output
    assert "|-- probes/" in output, output
    assert "|-- captures/" not in output, output
    assert "world200/" in output and "NOTICE.md" in output, output
    # The raw/, wiki/, and meta/ LLM-knowledge-base sections were removed with the
    # wiki scaffold (a44098ce) and must stay absent from the structure listing.
    for removed in ("raw/", "wiki/", "meta/", "User-owned source material", "Obsidian-compatible"):
        assert removed not in output, (removed, output)

    counted = repo_structure.build_output(ROOT, include_counts=True)
    assert "tools/" in counted and " files)" in counted, counted

    with tempfile.TemporaryDirectory() as tmp:
        separate = Path(tmp) / "linked"
        subprocess.run(["git", "init", "--quiet", "--separate-git-dir", str(Path(tmp) / "metadata"),
                        str(separate)], check=True)
        assert (separate / ".git").is_file()
        assert repo_structure.check_root_contents(separate).passed
        broken_tree = Path(tmp) / "broken"
        write(broken_tree / ".git", "gitdir: missing-directory\n")
        assert not repo_structure.check_root_contents(broken_tree).passed

        fixture = Path(tmp) / "fixture"
        fixture.mkdir()
        make_minimal_repo(fixture)
        assert_all_pass(repo_structure.run_checks(fixture))

        write(fixture / ".agents/session.json", "{}\n")
        assert_all_pass(repo_structure.run_checks(fixture))

        report = fixture / "reports/result.json"
        report.unlink()
        assert not repo_structure.check_current_evidence(fixture).passed
        write(report, "{}\n")
        handoff = fixture / "docs/hd/AGENT_HANDOFF.md"
        link = handoff.read_text(encoding="utf-8")
        for broken in ("", "[Invalid](../../reports/../README.md)"):
            write(handoff, broken)
            assert not repo_structure.check_current_evidence(fixture).passed
        write(handoff, link)
        for private in ("saves/slot.chdsav", "cloud/fixtures/record.md", "captures/current/report.md",
                        "reports/frame.png", "local/clash95.asm", "reports/game.exe"):
            write(fixture / private, "fixture")
            assert not repo_structure.check_forbidden_artifacts(fixture).passed, private
            (fixture / private).unlink()
        notice = fixture / "NOTICE.md"
        notice.unlink()
        assert not repo_structure.check_required_paths(fixture).passed
        write(notice, "Fixture notice\n")
        assert repo_structure.check_current_evidence(fixture).passed

        write(fixture / "notes.txt", "not approved at root\n")
        checks = repo_structure.run_checks(fixture)
        assert any(check.name == "root_contents" and not check.passed for check in checks), checks
        (fixture / "notes.txt").unlink()

        write(fixture / "README.md", ".\\run_cdb_surface_dump.ps1\n")
        checks = repo_structure.run_checks(fixture)
        assert any(check.name == "stale_references" and not check.passed for check in checks), checks

    run = subprocess.run(
        [sys.executable, str(SCRIPT), "--counts", "--require-pass"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert "# Compact Repository Structure" in run.stdout, run.stdout
    assert "Structure Checks" in run.stdout, run.stdout

    print("repo_structure tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
