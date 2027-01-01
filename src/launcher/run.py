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
import presentation
import presets  # noqa: E402
import settings as settings_mod  # noqa: E402
from src.display_plan import (BATTLE_COMPLETE_1080_REVISION, BATTLE_COMPLETE_FACILITIES_REVISION,
    BATTLE_COMPLETE_MOUSE_REVISION, BATTLE_COMPLETE_PANEL_REVISION, BATTLE_COMPLETE_LOAD_ROWS_REVISION,
    PREVIOUS_COMPLETE_BATTLE_SUFFIXES,
    BATTLE_RECIPES, HD_MULTIRES_RESOLUTIONS,
    PresentationTransform, battle_resolution, battle_stage, framed_presets, latest_repair_stage, multires_repair_stage,
    previous_complete_battle_stage, is_retail_fixes_stage, retail_fixes_stage,
    AUTOSCOUT_REVISION, RETAIL_TABS_REVISION, autoscout_stage)


class _ProfileSelection(argparse.Action):
    def __call__(self, parser, namespace, value, option_string=None):
        setattr(namespace, self.dest, value)
        namespace.profile_explicit = True


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    # A partial flag must never count as either of the two launch confirmations.
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=f"Clash95 HD {core.LAUNCHER_VERSION}")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--describe-plan", action="store_true", help="inspect a display plan without needing game files")
    parser.add_argument("--list-resolutions", action="store_true", help="list recipe eligibility and profile-scoped status")
    parser.add_argument("--map-size", nargs=2, type=int, metavar=("WIDTH", "HEIGHT"), help="world tile dimensions for inspection only")
    parser.add_argument("--world-mode", choices=("standard", "large200", "xl"), default="standard",
                        help="use xl for Standard and XL in one menu, or large200 for a generated skirmish")
    parser.add_argument("--import-save", type=Path, help="copy a Standard .dat with .fac or an XL .chdsav into one XL session")
    parser.add_argument("--import-row", type=int, choices=range(10), help="private Load slot for --import-save, 0 at top")
    scenario = parser.add_mutually_exclusive_group()
    scenario.add_argument("--seed", help="unsigned 32-bit decimal seed for a new large200 map")
    scenario.add_argument("--resume-save", type=Path, help="resume a large200 .chdsav instead of generating a map")
    parser.add_argument("--client-size", nargs=2, type=int, metavar=("WIDTH", "HEIGHT"), help="hypothetical client pixels for inspection only")
    parser.set_defaults(profile_explicit=False)
    parser.add_argument("--profile", choices=("classic", "framed", "completehd", "modalwidgets"),
                        default="classic", action=_ProfileSelection,
                        help="select a legacy profile explicitly instead of automatic HD")
    parser.add_argument("--prepare", action="store_true", help="build and deploy without starting the game")
    parser.add_argument("--resolution", default=None)
    parser.add_argument("--scaling", default=None)
    parser.add_argument("--display-mode", choices=("windowed", "borderless"),
                        help="use experimental windowed fullscreen on Windows with borderless")
    stage_group = parser.add_mutually_exclusive_group()
    stage_group.add_argument("--stage", default=None)
    stage_group.add_argument("--autoscout", action="store_true",
                             help="enable Shift actions and Autoscout on standard maps at 1920x1080")
    stage_group.add_argument("--retail-fixes", action="store_true",
                             help="test gameplay and save repairs on standard maps in Complete HD at 1920x1080")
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
    if args.retail_fixes or args.autoscout:
        flag = "--autoscout" if args.autoscout else "--retail-fixes"
        if (args.world_mode != "standard" or (args.profile_explicit and args.profile != "completehd")
                or args.resolution not in (None, "1920x1080")):
            parser.error(f"{flag} requires standard maps and Complete HD at 1920x1080.")
        args.profile, args.resolution = "completehd", "1920x1080"
        args.stage = autoscout_stage() if args.autoscout else retail_fixes_stage()
    # Explicit profile and stage flags still reproduce earlier builds.
    # A normal launch follows the same automatic resolution policy as Tk.
    if args.import_save is not None or args.import_row is not None:
        if args.world_mode != "xl" or args.import_save is None or args.import_row is None:
            parser.error("Use --import-save and --import-row together with --world-mode xl.")
    if args.world_mode != "large200" and (args.seed is not None or args.resume_save is not None):
        parser.error("--seed and --resume-save require --world-mode large200.")
    if args.world_mode in ("large200", "xl"):
        if args.world_mode == "xl":
            from xl_game import RESOLUTION, STAGE
        else:
            from large_world import RESOLUTION, STAGE
        if ((args.profile_explicit and args.profile != "completehd") or args.stage is not None
                or args.battle_hd or args.hd_repairs or args.resolution not in (None, RESOLUTION)):
            parser.error(f"{args.world_mode} requires its own Complete HD 1920x1080 stage.")
        if args.package_selftest or args.gui_selftest or args.list_resolutions:
            parser.error(f"{args.world_mode} supports --describe-plan, --dry-run, --prepare or --launch --yes-launch.")
        if args.map_size and args.map_size != [200, 200]:
            parser.error("The 200x200 map preview uses --map-size 200 200.")
        if args.seed is not None:
            from large_world import parse_seed
            try:
                args.seed = parse_seed(args.seed)
            except ValueError as exc:
                parser.error(str(exc))
        if args.yes_launch and not args.launch or args.launch and args.dry_run:
            parser.error("Use --launch --yes-launch together and separately from --dry-run.")
        args.profile, args.stage, args.resolution = "completehd", STAGE, RESOLUTION
        if not (args.prepare or args.launch or args.dry_run):
            args.describe_plan = True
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
    return (battle_resolution(profile, stage) is not None
            or (profile == "modalwidgets" and stage in framed_presets())
            or stage in (multires_repair_stage(profile), latest_repair_stage(profile)))


def _source_preflight(profile, stage):
    if profile == "framed" and stage in framed.CUSTOM_RECIPES:
        return framed.source_status(stage)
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
            payload = {"schema": 1, "launcher_version": core.LAUNCHER_VERSION, "profile": "hd", "default": presets.HD_DEFAULT,
                       "resolutions": rows, "source_checks": checks, "game_runtime_executed": False}
            print(json.dumps(payload, indent=2))
            return 0 if all(row["recipe_eligible"] for row in rows) and all(c["passed"] for c in checks.values()) else 1
        resolutions = [presets.resolution_info(option.key, renderer=args.profile, stage=args.stage,
                        scaling_mode=args.scaling or ini_mod.DEFAULT_SCALING_MODE, manifest=manifest)
                       for option in presets.load_options(manifest, args.profile)]
        payload = {"schema": 1, "launcher_version": core.LAUNCHER_VERSION, "profile": args.profile, "default": presets.default_key(manifest, args.profile),
                   "resolutions": resolutions, "game_runtime_executed": False}
        if args.profile != "classic" or _experimental_stage(args.profile, args.stage):
            payload["source_preflight"] = _source_preflight(args.profile, args.stage)
        print(json.dumps(payload, indent=2))
        return 0 if payload.get("source_preflight", {"passed": True})["passed"] else 1
    saved = settings_mod.load_settings()
    display = presets.resolve_plan(renderer=args.profile, resolution=args.resolution or settings_mod.resolution_for_profile(saved, args.profile),
                                   stage=args.stage, scaling_mode=args.scaling or saved["scaling_mode"], manifest=manifest)
    payload = {"schema": 1, "launcher_version": core.LAUNCHER_VERSION, "inspection_only": True,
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
    if report_path.exists():
        raise core.LauncherError(f"Report already exists. Choose a new file name for {report_path}.")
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
    retail = check_battle("completehd", "1920x1080", retail_fixes_stage(), RETAIL_TABS_REVISION)
    scouting = check_battle("completehd", "1920x1080", autoscout_stage(), AUTOSCOUT_REVISION)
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
    import large_world
    import xl_game
    skirmish = large_world.source_status()
    integrated = xl_game.source_status()
    certified = [(row["renderer"], row["resolution"], row["status"]) for row in automatic
                 if row["status"] != "experimental"]
    passed = (certified == [("classic", "800x600", "stable")] and skirmish["passed"] and integrated["passed"]
              and all(item["passed"] for item in cells) and len(cells) == len(profiles) * len(resolutions)
              and len(repair_cells) == len(cells) and all(item["passed"] for item in repair_cells)
              and len(latest_cells) == len(cells) and all(item["passed"] for item in latest_cells)
              and retail["passed"] and scouting["passed"] and all(check["passed"] for check in battle_checks.values())
              and all(check["passed"] for check in previous_battles.values())
              and all(row["passed"] for row in native_checks) and (not frozen or bundle_verified)
              and manifest.get("default_renderer") == "classic" and manifest.get("default") == "800x600"
              and (default_profile, presets.HD_DEFAULT, default_stage) ==
                  ("completehd", "1920x1080", battle_stage("completehd", "1920x1080"))
              and all(row["passed"] for row in settings_checks))
    report = {"schema": "clash_hd_launcher_package_selftest_v1", "passed": passed,
              "launcher_version": core.LAUNCHER_VERSION,
              "experimental_large200": skirmish,
              "experimental_xl": integrated,
              "experimental_retail_fixes": retail,
              "experimental_autoscout": scouting,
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


def _session_message(message: str, stream=None) -> None:
    # Losing a terminal or pipe must not interrupt window tracking or save collection.
    try:
        print(message, file=stream, flush=True)
    except (OSError, ValueError):
        pass


def _display_notice(message: str) -> None:
    _session_message(message, sys.stderr)


def _play_monitor(args: argparse.Namespace, resolution: str) -> presentation.Monitor | None:
    if not (args.launch and args.yes_launch and args.display_mode == "borderless"):
        return None
    selected = core.select_monitor(settings_mod.load_settings()["monitor"])
    if selected.temporary:
        _display_notice(selected.notice)
    required = ("World200" if args.world_mode == "large200" else
                "XL maps" if args.world_mode == "xl" else
                "Shift bar and Autoscout" if args.stage == autoscout_stage() else
                "Gameplay and save fixes" if is_retail_fixes_stage(args.stage) else "")
    offer = presentation.check_fit(selected.monitor, resolution, required=required,
                                   profile=None if args.automatic else args.profile,
                                   stage=None if args.automatic else args.stage)
    if offer:
        raise core.LauncherError(f"{resolution} cannot fit on {selected.monitor.size}. "
                                 + offer.describe(args.profile, cli=True))
    _display_notice(f"Experimental windowed fullscreen on {selected.monitor.size}. "
                    "Leave the launcher running until the game exits.")
    return selected.monitor


def _world_preview(args, request, payload, parent_stage, status) -> int:
    """Both 200 × 200 previews use the geometry of their own 1080p parent."""
    display = core.resolve_display_plan(renderer="completehd", resolution=args.resolution,
                                        stage=parent_stage, scaling_mode=request.scaling_mode)
    payload.update(inspection_only=True, source_preflight=status)
    payload["xl_world_plan" if args.world_mode == "xl" else "world_plan"] = {
        "map_size": [200, 200], "full_tiles": list(display.full_tiles),
        "max_scroll": [200 - size for size in display.full_tiles]}
    if args.client_size:
        fit = PresentationTransform.integer_fit(display.width, display.height, *args.client_size)
        payload["presentation_plan"] = {"requested_client_size": args.client_size,
            "content_rectangle": [fit.left, fit.top, fit.width, fit.height],
            "rectangle_format": "left,top,width,height", "observed_runtime_geometry": False}
    print(json.dumps(payload, indent=2))
    return 0 if status["passed"] else 1


def _skirmish(args: argparse.Namespace) -> int:
    import large_world
    if args.launch and not args.yes_launch:
        print("A visible game requires both --launch and --yes-launch.", file=sys.stderr)
        return 2
    saved = settings_mod.load_settings()
    request = large_world.request(clash_dir=args.clash_dir or Path(saved["clash_dir"]),
                                  candidates_root=args.candidates_root or Path(saved["candidates_root"]),
                                  scaling_mode=args.scaling or saved["scaling_mode"],
                                  seed=args.seed, resume_save=args.resume_save)
    payload = {"schema": 1, "launcher_version": core.LAUNCHER_VERSION,
               "plan": request.describe(), "game_runtime_executed": False,
               "warning": large_world.WARNING, "launch_policy": core.LAUNCH_POLICY}
    if args.describe_plan:
        return _world_preview(args, request, payload, large_world.candidate.parent.STAGE, large_world.source_status())
    if args.dry_run:
        payload.update(dry_run=True, **large_world.inspect(request))
        print(json.dumps(payload, indent=2))
        return 0
    if not (args.prepare or args.launch):
        raise core.LauncherError("Choose how to prepare or inspect the 200x200 map.")
    monitor = _play_monitor(args, large_world.RESOLUTION)
    session = large_world.prepare(request, play=args.launch,
                                  progress=lambda message: print(message, file=sys.stderr, flush=True))
    if args.prepare:
        payload.update(prepared=True, runtime_deployed=True, candidate=session.plan.to_dict(),
                       candidate_sha256=session.candidate_sha256, staged_slots=session.staged_slots)
        print(json.dumps(payload, indent=2))
        return 0
    try:
        monitor = core.recheck_monitor(monitor, large_world.RESOLUTION, _display_notice)
    except (ValueError, core.LauncherError, OSError):
        session.finish()
        raise
    session.started()
    process = core.launch_game(session.plan, confirmed=True)
    _session_message(f"Playing seed {request.seed} (PID {process.pid}). Leave this launcher running to collect HD saves.")
    code = core.wait_for_game(process, monitor, large_world.RESOLUTION, _display_notice)
    for line in session.collect().lines():
        _session_message(line)
    session.finish()
    return code


def _integrated(args: argparse.Namespace) -> int:
    import xl_game
    from src.launcher.xl_sessions import SaveCopy

    if args.launch and not args.yes_launch:
        _display_notice("A visible game requires both --launch and --yes-launch.")
        return 2
    saved = settings_mod.load_settings()
    imported = SaveCopy.choose(args.import_save, args.import_row) if args.import_save is not None else None
    request = xl_game.request(clash_dir=args.clash_dir or Path(saved["clash_dir"]),
                              candidates_root=args.candidates_root or Path(saved["candidates_root"]),
                              scaling_mode=args.scaling or saved["scaling_mode"], imported=imported)
    payload = {"schema": 1, "launcher_version": core.LAUNCHER_VERSION, "plan": request.describe(),
               "warning": xl_game.WARNING, "launch_policy": core.LAUNCH_POLICY, "game_runtime_executed": False}
    if args.describe_plan:
        return _world_preview(args, request, payload, xl_game.parent.STAGE, xl_game.source_status())
    if args.dry_run:
        payload.update(dry_run=True, **xl_game.inspect(request))
        print(json.dumps(payload, indent=2))
        return 0
    if not (args.prepare or args.launch):
        raise core.LauncherError("Choose how to prepare or inspect the XL game.")
    monitor = _play_monitor(args, xl_game.RESOLUTION)
    session = xl_game.prepare(request, play=args.launch, progress=_display_notice)
    if args.prepare:
        payload.update(prepared=True, runtime_deployed=True, candidate=session.plan.to_dict(),
                       candidate_sha256=session.candidate_sha256, staged_slots=session.staging.staged,
                       skipped_slots=session.staging.skipped)
        print(json.dumps(payload, indent=2))
        return 0
    try:
        monitor = core.recheck_monitor(monitor, xl_game.RESOLUTION, _display_notice)
        session.verify(release=True)
        process = core.launch_game(session.plan, confirmed=True)
    except (ValueError, OSError, core.LauncherError, presentation.DisplayError):
        try:
            session.finish(_display_notice)
        except (ValueError, OSError, core.LauncherError) as exc:
            _display_notice(f"Kept the unstarted game for inspection. {exc}")
        raise
    session.attach(process.pid, _display_notice)
    _session_message(f"Playing Standard and XL (PID {process.pid}). Leave the launcher open to keep your saves.")
    code = core.wait_for_game(process, monitor, xl_game.RESOLUTION, _display_notice)
    kept = session.finish()
    for line in kept.lines():
        _session_message(line)
    return code


def _main(args: argparse.Namespace) -> int:
    if args.world_mode == "xl":
        try:
            return _integrated(args)
        except (ValueError, ImportError) as exc:
            raise core.LauncherError(f"XL maps: {exc}") from exc
    if args.world_mode == "large200":
        try:
            return _skirmish(args)
        except (ValueError, ImportError) as exc:
            raise core.LauncherError(f"World200: {exc}") from exc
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
        payload["compatibility"] = presets.resolution_info(plan.resolution, renderer=plan.renderer,
            stage=plan.stage, scaling_mode=plan.scaling_mode)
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
        monitor = _play_monitor(args, plan.resolution)
        core.require_installation(plan.clash_dir)
        info = presets.resolution_info(plan.resolution, renderer=plan.renderer, stage=plan.stage,
                                       scaling_mode=plan.scaling_mode)
        if info["status"] == "experimental":
            print("Experimental. " + info["status_reason"])
        with completehd.preparation(plan):
            result = backend.ensure_candidate(plan, progress=print)
            deploy = backend.deploy_runtime_files(plan, result, progress=print)
            if args.prepare:
                print(json.dumps({"prepared": True, "launcher_version": core.LAUNCHER_VERSION,
                                  "runtime_deployed": deploy["wrapper"] == "copied",
                                  "profile": args.profile, "plan": plan.to_dict(), "candidate": result, "compatibility": info,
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
        monitor = core.recheck_monitor(monitor, plan.resolution, _display_notice)
        process = core.launch_game(plan, confirmed=True)
        _session_message(f"Launched PID {process.pid}: {plan.candidate_exe}")
        if monitor is not None:
            return core.wait_for_game(process, monitor, plan.resolution, _display_notice)
        return 0

    try:
        import gui
    except ImportError as exc:
        print(f"Tk is not available in this Python: {exc}")
        print("Install a python.org Python 3.10+ build with Tk support.")
        return 1
    options = {"initial_resolution": args.resolution}
    if args.display_mode is not None:
        options["initial_display_mode"] = args.display_mode
    if not args.automatic:
        options.update(initial_profile=args.profile, initial_stage=args.stage)
    return gui.start_gui(**options)


def main(argv: list[str] | None = None) -> int:
    try:
        return _main(parse_args(argv))
    except (core.LauncherError, core.DisplayPlanError, presets.ManifestError, presentation.DisplayError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
