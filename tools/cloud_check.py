#!/usr/bin/env python3
"""Run public source-only checks without retail game inputs."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(label: str, command: list[str]) -> int:
    print(f"== {label}")
    result = subprocess.run(command, cwd=ROOT, text=True)
    print(f"{label}: {'PASS' if result.returncode == 0 else 'FAIL'}")
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["cloud"], default="cloud")
    parser.parse_args()

    py = sys.executable
    checks = [
        ("public boundary", [py, "tools/check-public-boundary.py"]),
        ("public boundary fixtures", [py, "-B", "tools/test_public_boundary.py"]),
        ("launcher core", [py, "tools/test_launcher_core.py"]),
        ("GOG installation", [py, "-B", "tools/test_launcher_gog.py"]),
        ("launcher policy", [py, "tools/test_launcher_policy_guard.py"]),
        ("retail gameplay and saves", [py, "-B", "tools/test_retail_fixes.py"]),
        ("launcher 200x200 skirmish", [py, "-B", "tools/test_launcher_world200.py"]),
        ("launcher Standard and XL saves", [py, "-B", "tools/test_launcher_xl_sessions.py"]),
        ("launcher Standard pair publication", [py, "-B", "tools/test_launcher_xl_standard.py"]),
        ("launcher integrated save collection", [py, "-B", "tools/test_launcher_xl_collection.py"]),
        ("launcher integrated game lifetime", [py, "-B", "tools/test_launcher_xl_runs.py"]),
        ("launcher Standard and XL game preparation", [py, "-B", "tools/test_launcher_xl_game.py"]),
        ("launcher Standard and XL command line", [py, "-B", "tools/test_launcher_xl_cli.py"]),
        ("patch resolution", [py, "tools/test_patch_resolution.py"]),
        ("patch definition guard", [py, "tools/test_patch_definition_guard.py"]),
        ("resolution manifest guard", [py, "tools/test_resolution_manifest_guard.py"]),
        ("stable stage guard", [py, "tools/test_stable_stage_guard.py"]),
        ("autoscout compiler fixtures", [py, "-B", "tools/test_compile_autoscout.py"]),
        ("autoscout movement and sight", [py, "-B", "tools/test_map_autoscout.py"]),
        ("map Shift actions", [py, "-B", "tools/test_map_shift_bar.py"]),
        ("installed Autoscout hooks", [py, "-B", "tools/test_autoscout_candidate.py"]),
        ("world200 storage and geometry", [py, "-B", "tools/test_world200_model.py"]),
        ("world200 authored x86 bank", [py, "-B", "tools/test_world200_native_bank.py"]),
        ("world200 authored x86 bank lifecycle", [py, "-B", "tools/test_world200_bank_lifecycle.py"]),
        ("world200 Windows storage ownership", [py, "-B", "tools/test_world200_native_storage.py"]),
        ("world200 native map import", [py, "-B", "tools/test_world200_native_map_import.py"]),
        ("world200 expanded native allocation", [py, "-B", "tools/test_world200_native_memory.py"]),
        ("world200 movement cost adapters", [py, "-B", "tools/test_world200_native_costs.py"]),
        ("world200 neighbor and placement bounds", [py, "-B", "tools/test_world200_native_neighbors.py"]),
        ("world200 map scan coverage", [py, "-B", "tools/test_world200_native_coverage.py"]),
        ("world200 native route engine", [py, "-B", "tools/test_world200_native_routes.py"]),
        ("world200 native draw and minimap", [py, "-B", "tools/test_world200_native_draw.py"]),
        ("world200 native planes", [py, "-B", "tools/test_world200_native_planes.py"]),
        ("Standard and XL map selection", [py, "-B", "tools/test_xl_layout.py"]),
        ("Standard and XL save generations", [py, "-B", "tools/test_xl_slots.py"]),
        ("Standard and XL native file calls", [py, "-B", "tools/test_xl_files.py"]),
        ("Standard and XL interrupted overwrites", [py, "-B", "tools/test_xl_pairs.py"]),
        ("XL saved order cohorts", [py, "-B", "tools/test_xl_pair_orders.py"]),
        ("XL destroyed building cohorts", [py, "-B", "tools/test_xl_destroy.py"]),
        ("Standard and XL dialog decisions", [py, "-B", "tools/test_xl_dialogs.py"]),
        ("world200 native start and private slots", [py, "-B", "tools/test_world200_native_start.py"]),
        ("Standard and XL session flow", [py, "-B", "tools/test_world200_xl_flow.py"]),
        ("Standard and XL menu notices", [py, "-B", "tools/test_xl_notice.py"]),
        ("Standard and XL New Game picker", [py, "-B", "tools/test_world200_xl_picker.py"]),
        ("XL hotseat outcomes", [py, "-B", "tools/test_world200_xl_end.py"]),
        ("world200 live save conversion", [py, "-B", "tools/test_world200_live_slots.py"]),
        ("world200 x86 slot contract", [py, "-B", "tools/test_world200_slot_cpu.py"]),
        ("world200 image contract", [py, "-B", "tools/test_world200_candidate.py"]),
        ("world200 surface route fixtures", [py, "-B", "tools/test_world200_surface.py"]),
        ("world200 skirmish receipts", [py, "-B", "tools/test_world200_session.py"]),
    ("world200 hidden hand", [py, "-B", "tools/test_world200_play.py"]),
        ("world200 route segments", [py, "-B", "tools/test_world200_pathfinding.py"]),
        ("world200 seeded scenarios", [py, "-B", "tools/test_world200_generator.py"]),
        ("world200 landscape", [py, "-B", "tools/test_world200_landscape.py"]),
        ("world200 landscape v4", [py, "-B", "tools/test_world200_landscape_v4.py"]),
        ("world200 HD save container", [py, "-B", "tools/test_world200_persistence.py"]),
        ("world200 XL participant contract", [py, "-B", "tools/test_world200_xl_roster.py"]),
        ("world200 XL generator", [py, "-B", "tools/test_world200_xl_generator.py"]),
        ("XL native constructor", [py, "-B", "tools/test_xl_start.py"]),
        ("Integrated Standard and XL game", [py, "-B", "tools/test_xl_candidate.py"]),
        ("world200 native inventory fixtures", [py, "-B", "tools/test_world200_native_audit.py"]),
        ("world200 direct transition caller fixtures", [py, "-B", "tools/test_world200_transition_callers.py"]),
        ("world200 consumer review fixtures", [py, "-B", "tools/test_world200_consumer_audit.py"]),
        ("world200 native consumer CPU authentication", [py, "-B", "tools/test_world200_native_consumers_cpu.py"]),
        ("world200 native lifecycle CPU authentication", [py, "-B", "tools/test_world200_native_lifecycle_cpu.py"]),
        ("world200 native storage CPU authentication", [py, "-B", "tools/test_world200_native_storage_cpu.py"]),
        ("world200 scenario publication", [py, "-B", "tools/test_world200_scenario.py"]),
        ("git diff check", ["git", "diff", "--check"]),
    ]

    failures = sum(1 for label, command in checks if run(label, command))
    return 2 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
