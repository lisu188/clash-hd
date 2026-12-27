#!/usr/bin/env python3
"""Repo-only tests for raw SendInput click helper."""

from __future__ import annotations

import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "raw_sendinput_click.py"
sys.path.insert(0, str(ROOT / "tools"))
from test_cli_fixture import fixture_directory, run_script  # noqa: E402

import raw_sendinput_click  # noqa: E402


def test_parse_points() -> None:
    assert raw_sendinput_click.parse_points("668,520; 588,440") == [(668, 520), (588, 440)]


def test_build_dry_run_shape() -> None:
    result = raw_sendinput_click.build_dry_run([(668, 520)], hold_ms=300, repeat=3)
    assert result == {
        "dry_run": True,
        "points": [
            {
                "requested_screen": [668, 520],
                "clicks": [
                    {"repeat_index": 0, "hold_ms": 300},
                    {"repeat_index": 1, "hold_ms": 300},
                    {"repeat_index": 2, "hold_ms": 300},
                ],
            }
        ],
    }


def test_cli_dry_run_writes_json(fixture: Path) -> None:
    fixture.mkdir(parents=True, exist_ok=True)
    out_json = fixture / "raw-click.json"
    run = run_script(
        SCRIPT,
        "--screen-points",
        "668,520;588,440",
        "--click-hold-ms",
        "250",
        "--click-repeat",
        "2",
        "--dry-run",
        "--json",
        str(out_json),
    )
    assert run.returncode == 0, run.stdout + run.stderr
    result = json.loads(out_json.read_text(encoding="ascii"))
    assert result["dry_run"] is True
    assert [point["requested_screen"] for point in result["points"]] == [[668, 520], [588, 440]]
    assert result["points"][0]["clicks"][1]["hold_ms"] == 250


def run_tests() -> None:
    with fixture_directory() as fixture:
        test_parse_points()
        test_build_dry_run_shape()
        test_cli_dry_run_writes_json(fixture)


def main() -> int:
    run_tests()
    print("raw SendInput click helper tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
