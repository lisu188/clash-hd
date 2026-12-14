#!/usr/bin/env python3
"""Entry point for the Clash95 HD launcher.

Starts the Tkinter GUI by default. ``--dry-run`` prints the environment
report and candidate plan as JSON without writing anything. A headless
launch needs the explicit double flag ``--launch --yes-launch``; that is the
CLI equivalent of the GUI Play button and is the only non-GUI path that
starts the game.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import bootstrap

bootstrap.ensure_repo_paths()

import core  # noqa: E402
import framed
import classic
import completehd
import modalwidgets
import multires
import ini as ini_mod  # noqa: E402
import presets  # noqa: E402
import settings as settings_mod  # noqa: E402
from src.display_plan import (BATTLE_COMPLETE_1080_REVISION, BATTLE_COMPLETE_FACILITIES_REVISION,
    BATTLE_COMPLETE_MOUSE_REVISION, BATTLE_COMPLETE_PANEL_REVISION, BATTLE_COMPLETE_LOAD_ROWS_REVISION,
    PREVIOUS_COMPLETE_BATTLE_SUFFIXES,
    BATTLE_RECIPES, HD_MULTIRES_RESOLUTIONS,
    PresentationTransform, battle_resolution, battle_stage, latest_repair_stage, multires_repair_stage,
    previous_complete_battle_stage)


class _ProfileSelection(argparse.Action):
    def __call__(self, parser, namespace, value, option_string=None):
        setattr(namespace, self.dest, value)
        namespace.profile_explicit = True


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--describe-plan", action="store_true", help="inspect a display plan without needing game files")
    parser.add_argument("--list-resolutions", action="store_true", help="list recipe eligibility and profile-scoped status")
    parser.add_argument("--map-size", nargs=2, type=int, metavar=("WIDTH", "HEIGHT"), help="world tile dimensions for inspection only")
    parser.add_argument("--client-size", nargs=2, type=int, metavar=("WIDTH", "HEIGHT"), help="hypothetical client pixels for inspection only")
    parser.set_defaults(profile_explicit=False)
    parser.add_argument("--profile", choices=("classic", "framed", "completehd", "modalwidgets"),
                        default="classic", action=_ProfileSelection,
                        help="select a legacy profile explicitly instead of automatic HD")
    parser.add_argument("--prepare", action="store_true", help="build and deploy without starting the game")
    parser.add_argument("--resolution", default=None)
    parser.add_argument("--scaling", default=None)
    stage_group = parser.add_mutually_exclusive_group()
    stage_group.add_argument("--stage", default=None)
    stage_group.add_argument("--battle-hd", action="store_true",
                             help="use the expanded tactical battle for a supported profile and resolution")
    stage_group.add_argument("--hd-repairs", action="store_true",
                             help="use the latest experimental minimap and profile-specific castle repairs on HD presets")
    parser.add_argument("--clash-dir", type=Path, default=None)
    parser.add_argument("--candidates-root", type=Path, default=None)
    parser.add_argument(
        "--launch",
        action="store_true",
        help="build, deploy, and start the game (requires --yes-launch)",
    )
    parser.add_argument(
        "--yes-launch",
        action="store_true",
        help="second explicit confirmation required by --launch",
    )
    parser.add_argument("--gui-selftest", action="store_true")
    parser.add_argument("--package-selftest", type=Path, metavar="REPORT_JSON",
                        help="write source preflight and every HD successor plan without opening the GUI or game")
    args = parser.parse_args(argv)
    # Explicit profile and stage flags still reproduce earlier builds.
    # A normal launch follows the same automatic resolution policy as Tk.
    args.automatic = not (args.profile_explicit or args.stage is not None or args.battle_hd or args.hd_repairs)
    if args.automatic:
        if args.resolution is None and (args.dry_run or args.prepare or args.launch or args.describe_plan):
            args.resolution = presets.hd_resolution(settings_mod.load_settings())
        args.profile, args.stage = presets.hd_recipe(args.resolution or presets.HD_DEFAULT)
    if args.battle_hd:
        args.resolution = args.resolution or next((size for profile, size in BATTLE_RECIPES if profile == args.profile), None)
        if (args.profile, args.resolution) not in BATTLE_RECIPES:
            choices = ", ".join(f"{profile} {size}" for profile, size in BATTLE_RECIPES)
            parser.error(f"--battle-hd supports {choices}")
        args.stage = battle_stage(args.profile, args.resolution)
    if args.hd_repairs:
        args.stage = latest_repair_stage(args.profile)
    if args.package_selftest and any((args.launch, args.yes_launch, args.prepare, args.dry_run,
                                     args.gui_selftest, args.describe_plan, args.list_resolutions,
                                     args.map_size, args.client_size)):
        parser.error("--package-selftest cannot be combined with runtime or inspection modes.")
    if args.prepare and (args.launch or args.dry_run or args.gui_selftest):
        parser.error("--prepare cannot be combined with --launch, --dry-run, or --gui-selftest")
    if (args.describe_plan or args.list_resolutions) and sum(bool(value) for value in
            (args.describe_plan, args.list_resolutions, args.dry_run, args.prepare, args.launch, args.gui_selftest)) != 1:
        parser.error("Inspection modes cannot be combined with other modes.")
    if (args.map_size or args.client_size) and not args.describe_plan:
        parser.error("--map-size and --client-size require --describe-plan; they do not change a live game.")
    return args


def build_plan(args: argparse.Namespace) -> core.CandidatePlan:
    saved = settings_mod.load_settings()
    backend = {"classic": classic, "framed": framed, "completehd": completehd, "modalwidgets": modalwidgets}[args.profile]
    return backend.plan_candidate(
        stage=args.stage,
        resolution=args.resolution or settings_mod.resolution_for_profile(saved, args.profile),
        scaling_mode=args.scaling or saved["scaling_mode"],
        clash_dir=args.clash_dir or Path(saved["clash_dir"]),
        candidates_root=args.candidates_root or Path(saved["candidates_root"]),
    )


def _experimental_stage(profile, stage):
    return battle_resolution(profile, stage) is not None or stage in (multires_repair_stage(profile), latest_repair_stage(profile))


def _source_preflight(profile, stage):
    if _experimental_stage(profile, stage):
        return multires.source_status(profile, stage)
    return {"framed": framed, "completehd": completehd, "modalwidgets": modalwidgets}[profile].source_status()


def inspect_display(args: argparse.Namespace) -> int:
    manifest = presets.load_manifest()
    if args.list_resolutions:
        if args.automatic:
            rows, checks, preflights = [], {}, {}
            for option in presets.hd_options(manifest):
                profile, stage = presets.hd_recipe(option.key)
                row = presets.resolution_info(option.key, renderer=profile, stage=stage,
                    scaling_mode=args.scaling or ini_mod.DEFAULT_SCALING_MODE, manifest=manifest)
                rows.append(row)
                if profile != "classic":
                    if (profile, stage) not in preflights:
                        preflights[profile, stage] = _source_preflight(profile, stage)
                    checks[option.key] = preflights[profile, stage]
            payload = {"schema": 1, "profile": "hd", "default": presets.HD_DEFAULT,
                       "resolutions": rows, "source_checks": checks, "game_runtime_executed": False}
            print(json.dumps(payload, indent=2))
            return 0 if all(row["recipe_eligible"] for row in rows) and all(c["passed"] for c in checks.values()) else 1
        resolutions = [presets.resolution_info(option.key, renderer=args.profile, stage=args.stage,
                        scaling_mode=args.scaling or ini_mod.DEFAULT_SCALING_MODE, manifest=manifest)
                       for option in presets.load_options(manifest, args.profile)]
        payload = {"schema": 1, "profile": args.profile, "default": presets.default_key(manifest, args.profile),
                   "resolutions": resolutions, "game_runtime_executed": False}
        if args.profile != "classic" or _experimental_stage(args.profile, args.stage):
            payload["source_preflight"] = _source_preflight(args.profile, args.stage)
        print(json.dumps(payload, indent=2))
        return 0 if payload.get("source_preflight", {"passed": True})["passed"] else 1
    saved = settings_mod.load_settings()
    display = presets.resolve_plan(renderer=args.profile, resolution=args.resolution or settings_mod.resolution_for_profile(saved, args.profile),
                                   stage=args.stage, scaling_mode=args.scaling or saved["scaling_mode"], manifest=manifest)
    payload = {"schema": 1, "inspection_only": True,
               "plan": {"renderer": display.renderer, "resolution": display.resolution, "stage": display.stage,
                        "scaling_mode": display.scaling_mode, "display_plan": display.to_dict()},
               "requested_paths": {"clash_dir": str(args.clash_dir or saved["clash_dir"]),
                                   "candidates_root": str(args.candidates_root or saved["candidates_root"])},
               "candidate_paths_validated": False,
               "path_policy": "Geometry inspection does not validate host deployment paths; use --dry-run before preparation.",
               "compatibility": presets.resolution_info(display.resolution, renderer=args.profile,
                    stage=display.stage, scaling_mode=display.scaling_mode, manifest=manifest),
               "game_runtime_executed": False}
    compatible = True
    if args.profile != "classic" or _experimental_stage(args.profile, display.stage):
        payload["source_preflight"] = _source_preflight(args.profile, display.stage)
        compatible = payload["source_preflight"]["passed"]
    if args.map_size:
        world = display.world_view(*args.map_size)
        payload["world_plan"] = world.to_dict()
        admitted = world.native_full_loop_safe or getattr(display, "bounded_world_renderer", False)
        compatible = compatible and admitted
        if not admitted:
            payload["blocked_reason"] = "The current native full renderer cannot admit this world/viewport combination."
    if args.client_size:
        transform = PresentationTransform.integer_fit(display.width, display.height, *args.client_size)
        payload["presentation_plan"] = {"requested_client_size": args.client_size,
            "content_rectangle": [transform.left, transform.top, transform.width, transform.height],
            "rectangle_format": "left,top,width,height", "observed_runtime_geometry": False}
    print(json.dumps(payload, indent=2))
    return 0 if compatible else 1


def package_selftest(report_path: Path) -> int:
    """Exercise the real bundled source/plan path with no installation dependency."""
    report_path = report_path.resolve()
    if report_path.is_relative_to(core.REPO_ROOT.resolve()):
        raise core.LauncherError("Package selftest reports must be outside the source/resource tree.")
    manifest = presets.load_manifest()
    profiles = ("classic", "framed", "completehd", "modalwidgets")
    resolutions = HD_MULTIRES_RESOLUTIONS
    sources = {profile: multires.source_status(profile) for profile in profiles}
    native_checks = []
    for profile, backend in (("classic", classic), ("framed", framed), ("completehd", completehd),
                             ("modalwidgets", modalwidgets)):
        native = presets.resolve_plan(renderer=profile, resolution="800x600", manifest=manifest)
        status = backend.source_status()
        native_checks.append(dict(profile=profile, resolution=native.resolution, stage=native.stage,
            revision=native.recipe_revision, passed=status["passed"] and native.resolution == "800x600"))
    repair_sources = {profile: multires.source_status(profile, multires_repair_stage(profile)) for profile in profiles}
    latest_sources = {profile: multires.source_status(profile, latest_repair_stage(profile)) for profile in profiles}
    def check_battle(profile, resolution, stage, revision):
        battle = presets.resolve_plan(renderer=profile, resolution=resolution, stage=stage, manifest=manifest)
        return {"stage": battle.stage, "revision": battle.recipe_revision, "resolution": battle.resolution,
                "passed": battle.stage == stage and battle.recipe_revision == revision
                          and multires.source_status(profile, stage)["passed"]}

    battle_checks = {(profile, size): check_battle(profile, size, battle_stage(profile, size), revision)
                     for (profile, size), (_, revision) in BATTLE_RECIPES.items()}
    previous_battles = {revision: check_battle("completehd", "1920x1080", previous_complete_battle_stage(revision), revision)
                        for revision in PREVIOUS_COMPLETE_BATTLE_SUFFIXES}
    cells = []
    repair_cells = []
    latest_cells = []
    for profile in profiles:
        for resolution in resolutions:
            display = presets.resolve_plan(renderer=profile, resolution=resolution, manifest=manifest)
            info = presets.resolution_info(resolution, renderer=profile, stage=display.stage, manifest=manifest)
            cells.append({"cell_id": profile + "/" + resolution, "display_plan": display.to_dict(),
                          "compatibility": info, "passed": sources[profile]["passed"] and info["recipe_eligible"]})
            for stage, checks, rows in ((multires_repair_stage(profile), repair_sources, repair_cells),
                                        (latest_repair_stage(profile), latest_sources, latest_cells)):
                candidate = presets.resolve_plan(renderer=profile, resolution=resolution, stage=stage, manifest=manifest)
                rows.append({"cell_id": profile + "/" + resolution, "stage": candidate.stage,
                             "revision": candidate.recipe_revision,
                             "passed": checks[profile]["passed"] and candidate.stage == stage and stage != display.stage})
    automatic = []
    for option in presets.hd_options(manifest):
        profile, stage = presets.hd_recipe(option.key)
        display = presets.resolve_plan(renderer=profile, resolution=option.key, stage=stage, manifest=manifest)
        automatic.append(dict(resolution=option.key, renderer=profile, stage=display.stage,
                              revision=display.recipe_revision, status=presets.resolution_info(
                                  option.key, renderer=profile, stage=stage, manifest=manifest)["status"]))
    default_profile, default_stage = presets.hd_recipe(presets.HD_DEFAULT)
    frozen = bool(getattr(sys, "frozen", False))
    bundle_verified = bootstrap.bundled_sources_verified() if frozen else False
    settings_checks = []
    with tempfile.TemporaryDirectory(prefix="clash-hd-settings-", dir=report_path.parent) as directory:
        path = Path(directory) / "settings.json"
        data = settings_mod.defaults()
        for profile in profiles:
            for resolution in resolutions:
                previous_classic = data["last_resolution"]
                settings_mod.remember_selection(data, profile, resolution)
                settings_mod.save_settings(data, path)
                data = settings_mod.load_settings(path)
                settings_checks.append({"cell_id": profile + "/" + resolution,
                    "passed": data["last_profile"] == profile
                        and settings_mod.resolution_for_profile(data, profile) == resolution
                        and (profile == "classic" or data["last_resolution"] == previous_classic)})
    passed = (all(item["passed"] for item in cells) and len(cells) == len(profiles) * len(resolutions)
              and len(repair_cells) == len(cells) and all(item["passed"] for item in repair_cells)
              and len(latest_cells) == len(cells) and all(item["passed"] for item in latest_cells)
              and all(check["passed"] for check in battle_checks.values())
              and all(check["passed"] for check in previous_battles.values())
              and all(row["passed"] for row in native_checks) and (not frozen or bundle_verified)
              and manifest.get("default_renderer") == "classic" and manifest.get("default") == "800x600"
              and (default_profile, presets.HD_DEFAULT, default_stage) ==
                  ("completehd", "1920x1080", battle_stage("completehd", "1920x1080"))
              and all(row["passed"] for row in settings_checks))
    report = {"schema": "clash_hd_launcher_package_selftest_v1", "passed": passed,
              "standalone_executable": frozen, "bundled_sources_verified": bundle_verified,
              "default_profile": default_profile, "default_resolution": presets.HD_DEFAULT, "default_stage": default_stage,
              "automatic_recipes": automatic, "classic_default_resolution": manifest["default"],
              "source_preflight": sources, "cells": cells,
              "native_800x600": native_checks,
              "repair_source_preflight": repair_sources, "experimental_repair_cells": repair_cells,
              "latest_repair_source_preflight": latest_sources, "latest_repair_cells": latest_cells,
              "experimental_battle": battle_checks["classic", "1280x720"],
              "experimental_framed_battle": battle_checks["framed", "1280x720"],
              "experimental_framed_battle_1080": battle_checks["framed", "1920x1080"],
              "experimental_completehd_battle_1080": battle_checks["completehd", "1920x1080"],
              "previous_completehd_battle_1080": previous_battles[BATTLE_COMPLETE_1080_REVISION],
              "previous_completehd_facilities_battle_1080": previous_battles[BATTLE_COMPLETE_FACILITIES_REVISION],
              "previous_completehd_mouse_battle_1080": previous_battles[BATTLE_COMPLETE_MOUSE_REVISION],
              "previous_completehd_castle_panel_battle_1080": previous_battles[BATTLE_COMPLETE_PANEL_REVISION],
              "previous_completehd_load_rows_battle_1080": previous_battles[BATTLE_COMPLETE_LOAD_ROWS_REVISION],
              "settings_roundtrips": settings_checks, "settings_scope": "temporary_files_only",
              "game_runtime_executed": False, "input_executed": False, "runtime_acceptance": False}
    with report_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    return 0 if passed else 1


def _main(args: argparse.Namespace) -> int:
    backend = {"classic": classic, "framed": framed, "completehd": completehd, "modalwidgets": modalwidgets}[args.profile]

    if args.package_selftest:
        return package_selftest(args.package_selftest)

    if args.describe_plan or args.list_resolutions:
        return inspect_display(args)

    if args.gui_selftest:
        try:
            import gui
        except ImportError as exc:
            print(f"Tk is not available in this Python: {exc}")
            print("Install a python.org Python 3.10+ build with Tk support.")
            return 1
        print(f"gui-selftest: {gui.widget_selftest()}")
        return 0

    if args.dry_run:
        plan = build_plan(args)
        report = core.check_environment(
            clash_dir=plan.clash_dir, candidates_root=plan.candidates_root
        )
        payload = {
            "dry_run": True,
            "launcher_version": core.LAUNCHER_VERSION,
            "environment": report.to_dict(),
            "plan": plan.to_dict(),
            "launch_policy": core.LAUNCH_POLICY,
            "write_policy": core.WRITE_POLICY,
        }
        payload["profile"] = args.profile
        if args.profile != "classic" or _experimental_stage(args.profile, plan.stage):
            payload["source_preflight"] = _source_preflight(args.profile, plan.stage)
            payload["warning"] = multires.WARNING if multires.is_plan(plan) else backend.WARNING
        print(json.dumps(payload, indent=2))
        return 0 if report.ready_to_patch and payload.get("source_preflight", {"passed": True})["passed"] else 1

    if args.launch or args.prepare:
        if args.launch and not args.yes_launch:
            print(
                "--launch starts a visible game process; pass --yes-launch as "
                "the second explicit confirmation."
            )
            return 2
        plan = build_plan(args)
        with completehd.preparation(plan):
            result = backend.ensure_candidate(plan, progress=print)
            deploy = backend.deploy_runtime_files(plan, result, progress=print)
            if args.prepare:
                print(json.dumps({"prepared": True, "runtime_deployed": deploy["wrapper"] == "copied",
                                  "profile": args.profile, "plan": plan.to_dict(), "candidate": result,
                                  "game_runtime_executed": False}, indent=2))
                return 0
            if deploy["wrapper"] != "copied":
                print(
                    f"Launch blocked: {core.WRAPPER_DLL_NAME} missing in "
                    f"{plan.clash_dir}. The launcher never ships DLLs."
                )
                return 1
            if backend is not core:
                backend.verify_launch(plan)
        process = core.launch_game(plan, confirmed=True)
        print(f"Launched PID {process.pid}: {plan.candidate_exe}")
        return 0

    try:
        import gui
    except ImportError as exc:
        print(f"Tk is not available in this Python: {exc}")
        print("Install a python.org Python 3.10+ build with Tk support.")
        return 1
    if args.automatic:
        return gui.start_gui(initial_resolution=args.resolution)
    return gui.start_gui(initial_profile=args.profile, initial_stage=args.stage, initial_resolution=args.resolution)


def main(argv: list[str] | None = None) -> int:
    try:
        return _main(parse_args(argv))
    except (core.LauncherError, core.DisplayPlanError, presets.ManifestError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
