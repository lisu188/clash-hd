"""Prepare one opt-in 1080p game with both Standard and XL maps."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import sys

import bootstrap
import core
import ini
import large_world
import large_world_assets as assets
import package_resources
import xl_runs
from src.launcher import xl_sessions
from src.patcher import battle_hd_complete_shortcuts as parent
from src.world200 import live_slots, persistence, publication, xl_slots


MODE = "xl"
RESOLUTION = "1920x1080"
STAGE = "complete-hd-map-keys-1920x1080-xl-validation"
REVISION = "complete_hd_xl_1080_v1"
WARNING = ("Experimental Standard and XL maps at 1920 × 1080. "
           "Keep the launcher open until the game ends. Standard saves use the game’s own slots. "
           "XL saves use the same numbered files as the 200 × 200 skirmish.")


def _recipe():
    from src.world200 import xl_candidate
    return xl_candidate


def _sources(recipe) -> dict[str, str]:
    if getattr(sys, "frozen", False) and not bootstrap.bundled_sources_verified():
        raise ValueError("XL maps require verified bundled launcher sources.")
    if ((recipe.STAGE, recipe.REVISION, recipe.PARENT_SHA256) != (STAGE, REVISION, parent.CANDIDATE_SHA256)
            or not re.fullmatch("[0-9a-f]{64}", recipe.CANDIDATE_SHA256)):
        raise ValueError("The XL build does not match the reviewed 1080p recipe.")
    sources = recipe.source_hashes()
    missing = set(sources).difference(package_resources.SOURCE_FILES)
    if not sources or missing or any(not re.fullmatch("[0-9a-f]{64}", digest) for digest in sources.values()):
        raise ValueError(f"Check the XL source inventory. Missing or invalid entries. {sorted(missing)}")
    return sources


def _status(recipe, sources: dict[str, str]) -> dict:
    return {"passed": True, "stage": STAGE, "revision": REVISION, "resolution": RESOLUTION,
            "parent_sha256": recipe.PARENT_SHA256, "candidate_sha256": recipe.CANDIDATE_SHA256,
            "source_count": len(sources)}


def source_status() -> dict:
    try:
        recipe = _recipe()
        with package_resources.checking_1080_sources():
            return _status(recipe, _sources(recipe))
    except (ValueError, OSError, ImportError) as exc:
        return {"passed": False, "error": str(exc)}


@dataclass(frozen=True)
class Request:
    clash_dir: Path
    candidates_root: Path
    scaling_mode: str
    imported: xl_sessions.SaveCopy | None = None

    def describe(self) -> dict:
        return {"world_mode": MODE, "stage": STAGE, "resolution": RESOLUTION, "renderer": "completehd",
                "scaling_mode": self.scaling_mode, "validation_stage_only": True, "xl_map_size": [200, 200],
                "clash_dir": str(self.clash_dir), "sessions": str(self.candidates_root / xl_runs.ROOT),
                "standard_saves": str(self.clash_dir / "save"), "xl_saves": str(large_world.save_folder()),
                "import_save": str(self.imported.path) if self.imported else None,
                "import_target": self.imported.target if self.imported else None}


def request(*, clash_dir: Path, candidates_root: Path, scaling_mode: str,
            imported: xl_sessions.SaveCopy | None = None) -> Request:
    if scaling_mode not in ini.VERIFIED_SCALING_MODES:
        raise ValueError("XL maps require verified integer scaling.")
    return Request(Path(clash_dir), Path(candidates_root), scaling_mode, imported)


def _environment(r: Request, recipe, *, play: bool) -> dict:
    saves = large_world.save_folder()
    output = xl_runs.check_output(r.candidates_root, r.clash_dir, saves, play=play)
    cache = publication.checked_directory(r.candidates_root / "world200")
    xl_sessions.Session(cache, r.clash_dir, saves).check_directories(creating=True)
    report = core.check_environment(clash_dir=r.clash_dir, candidates_root=r.candidates_root,
                                    expected_sha=recipe.ORIGINAL_SHA256)
    if not report.base_exe.passed:
        raise core.LauncherError("XL maps require the original Clash95 executable with its expected SHA-256.")
    if not report.gog_installation.passed:
        raise core.LauncherError(report.gog_installation.detail["error"])
    if not report.wrapper_dll.passed:
        raise core.LauncherError(f"Missing {core.WRAPPER_DLL_NAME} in {r.clash_dir}. Supply your own wrapper.")
    if not report.candidates_root.passed:
        raise core.LauncherError(f"Check the output folder and free space at {r.candidates_root}.")
    for filename in (core.BASE_EXE_NAME, core.WRAPPER_DLL_NAME):
        publication._plain(r.clash_dir / filename)
    if r.imported is not None:
        r.imported.read()
    # Two banks for each view, a build and its full edit log. Also allow
    # a failed Standard publication to leave a separate copy in the profile.
    pairs = xl_slots.ROWS * (sum(xl_slots.SIZES) + 2 * persistence.MAX_FAC_BYTES)
    publication.reserve(output, large_world.SESSION_SPACE + 2 * pairs)
    publication.reserve(saves, xl_slots.ROWS * (persistence.MAX_FILE_BYTES
                                               + xl_slots.DAT_BYTES + persistence.MAX_FAC_BYTES))
    return report.to_dict()


def inspect(r: Request) -> dict:
    recipe = _recipe()
    with package_resources.checking_1080_sources():
        status = _status(recipe, _sources(recipe))
    return {"source_preflight": status, "environment": _environment(r, recipe, play=False)}


@dataclass(frozen=True)
class Plan(core.CandidatePlan):
    """The game always finds its archives and campaigns in the installation."""

    def to_dict(self) -> dict:
        return {key: str(value) if isinstance(value, Path) else value for key, value in vars(self).items()}


@dataclass(frozen=True)
class Session:
    plan: Plan
    slots: xl_sessions.Session
    staging: xl_sessions.Staging
    candidate_sha256: str
    files: tuple[tuple[str, str], ...]

    def verify(self, *, release: bool = False) -> None:
        plan, slots = self.plan, self.slots
        core.assert_plan_paths(plan)
        run = publication.checked_directory(slots.run)
        if (plan.stage != STAGE or plan.resolution != RESOLUTION or plan.renderer != "completehd"
                or plan.candidate_dir != run or run.parent != plan.candidates_root / xl_runs.ROOT
                or plan.candidate_exe != run / xl_runs.EXE or plan.clash_dir != slots.clash_dir
                or plan.base_exe != slots.clash_dir / core.BASE_EXE_NAME
                or plan.wrapper_target != run / core.WRAPPER_DLL_NAME or plan.dxcfg_target != run / core.DXCFG_NAME
                or plan.manifest_path != run / xl_runs.MANIFEST):
            raise ValueError("Invalid XL game layout.")
        if assets.measure(plan.clash_dir, core.BASE_EXE_NAME).sha256 != plan.expected_base_sha:
            raise ValueError("The original executable changed while preparing XL maps.")
        xl_runs.read(slots)
        if _files(slots) != self.files:
            raise ValueError("A file in the XL game changed after preparation.")
        if release:
            xl_runs.release(slots)

    def attach(self, pid: int, progress) -> None:
        try:
            xl_runs.attach(self.slots, pid)
        except (ValueError, OSError) as exc:
            # The launcher still owns the play folder. Always wait for
            # this child even if Windows refused to update the record.
            progress(f"Could not record the game process. Keeping the launcher open. {exc}")

    def finish(self, progress=lambda message: None) -> live_slots.Collection:
        # A cancelled start can be discarded only with its original staged
        # inputs. A changed pending row is never evidence of a game save.
        if xl_runs.read(self.slots).get("pending"):
            self.verify(release=True)
        report = xl_runs.collect(self.plan.candidates_root, self.slots.clash_dir, self.slots.saves,
                                 options=large_world.options_file(), finished=self.slots, progress=progress)
        if self.slots.run not in report.integrated:
            raise core.LauncherError(f"Kept the game for later save recovery at {self.slots.run}.")
        return report.integrated[self.slots.run]


def _files(session: xl_sessions.Session) -> tuple[tuple[str, str], ...]:
    run = session.run
    files = [p for p in run.iterdir() if p != session.directory] + list(session.directory.iterdir())
    return tuple((p.relative_to(run).as_posix(), xl_runs._digest(p)) for p in sorted(files))


def _build(r: Request, recipe, sources, progress) -> tuple[bytes, bytes]:
    original = (r.clash_dir / core.BASE_EXE_NAME).read_bytes()
    base = large_world.parent_image(r.candidates_root, original, progress, builder=parent)
    if core.sha256_bytes(original) != recipe.ORIGINAL_SHA256 or core.sha256_bytes(base) != recipe.PARENT_SHA256:
        raise ValueError("The original game or 1080p parent changed during XL preparation.")
    progress("Adding XL maps and checking every change…")
    result = recipe.build_candidate(original, base)
    image = result.image
    if core.sha256_bytes(image) != recipe.CANDIDATE_SHA256:
        raise ValueError("The XL build differs from the reviewed image.")
    edits = result.plan.records(image)
    replay = bytearray(base)
    for row in edits:
        offset = row["file_offset"]
        before, after = bytes.fromhex(row["old_hex"]), bytes.fromhex(row["new_hex"])
        if (row["stage"] != STAGE or offset < 0 or replay[offset:offset + len(before)] != before
                or (not before and offset != len(replay))):
            raise ValueError("An XL edit does not match the verified 1080p parent.")
        replay[offset:offset + len(before)] = after
    if not edits or replay != image or sources != _sources(recipe):
        raise ValueError("The XL edit log or sources changed while building.")
    metadata = dict(schema="clash_hd_xl_manifest_v1", stage=STAGE, revision=REVISION, resolution=RESOLUTION,
                    original_sha256=recipe.ORIGINAL_SHA256, parent_sha256=recipe.PARENT_SHA256,
                    candidate_sha256=recipe.CANDIDATE_SHA256, parent_stage=parent.STAGE,
                    source_hashes=sources, stage_edits=edits, symbols=result.plan.symbols)
    return image, json.dumps(metadata, sort_keys=True, allow_nan=False).encode("ascii") + b"\n"


def prepare(r: Request, *, play: bool = False, progress=lambda message: None) -> Session:
    """Recover earlier turns, build once and stage both views. Never start the game here."""
    progress("Checking the installation and the files for XL maps…")
    recipe = _recipe()
    saves = large_world.save_folder()
    with package_resources.checking_1080_sources():
        sources = _sources(recipe)
        _environment(r, recipe, play=play)
        xl_runs.collect(r.candidates_root, r.clash_dir, saves, options=large_world.options_file(), progress=progress)
        image, manifest = _build(r, recipe, sources, progress)
    slots = xl_runs.new(r.candidates_root, r.clash_dir, saves, play=play)
    run = slots.run
    plan = Plan(stage=STAGE, resolution=RESOLUTION, scaling_mode=r.scaling_mode,
                clash_dir=r.clash_dir, candidates_root=r.candidates_root, renderer="completehd",
                candidate_dir=run, candidate_exe=run / xl_runs.EXE, manifest_path=run / xl_runs.MANIFEST,
                base_exe=r.clash_dir / core.BASE_EXE_NAME, expected_base_sha=recipe.ORIGINAL_SHA256,
                wrapper_source=r.clash_dir / core.WRAPPER_DLL_NAME, wrapper_target=run / core.WRAPPER_DLL_NAME,
                dxcfg_target=run / core.DXCFG_NAME)
    core.assert_plan_paths(plan)
    wrapper = plan.wrapper_source.read_bytes()
    config = ini.render_dxcfg(r.scaling_mode).replace("\n", "\r\n").encode("ascii")
    deployment = {plan.candidate_exe: image, plan.manifest_path: manifest,
                  plan.wrapper_target: wrapper, plan.dxcfg_target: config}
    for path, data in deployment.items():
        publication._publish_file(path, data)
    progress("Checking your Standard and XL saves…")
    staging = slots.stage(imported=r.imported)
    for mode, slot, reason in staging.skipped:
        kind = "Standard" if mode == xl_slots.STANDARD else "XL"
        progress(f"Skipped {kind} slot {slot}. The original stays in place. {reason}")
    if r.imported is not None:
        progress(f"The selected copy is in {r.imported.target}. Open Load to use it.")
    xl_runs.register(slots)
    if xl_runs.read(slots)["files"] != {p.name: core.sha256_bytes(data) for p, data in deployment.items()}:
        raise ValueError("An XL game file changed while staging the saves.")
    result = Session(plan, slots, staging, recipe.CANDIDATE_SHA256, _files(slots))
    result.verify()
    return result
