"""Opt-in 200×200 skirmish. Preparation never starts a process."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import secrets
import struct
import sys
import tempfile

import bootstrap
import core
import ini
import large_world_assets as assets
import package_resources
import settings
import skirmish_sessions as sessions
from src.world200 import candidate, generator, landscape, landscape_v4, live_slots, persistence, publication

MODE = "large200"
RESOLUTION = candidate.RESOLUTION
STAGE = candidate.STAGE
RESUME_SLOT = live_slots.RESUME_SLOT
# Includes the candidate, its full edit log, staged slots and working space.
SESSION_SPACE = 128 * 1024**2
WARNING = ("Experimental 200 × 200 skirmish at 1920 × 1080. "
           "One human plays against one computer opponent. "
           "HD saves are separate from campaign saves.")


LAYOUTS = {generator.GENERATOR_REVISION: "2 (older)", landscape.REVISION: "3 (older)",
           landscape_v4.REVISION: "4"}


def _layout(revision: str) -> str:
    """The number of a map layout. One without an entry above shows its plain number."""
    return LAYOUTS.get(revision) or revision.rpartition("_v")[2]
# Day counter of the native game state, in front of the current player's flags.
_DAY = 0x222F6


def save_folder() -> Path:
    return settings.settings_dir() / "saves" / "world200"


def options_file() -> Path:
    """Options of the last 200×200 game. The game's own folder never changes."""
    return settings.settings_dir() / "world200-options.cfg"


@dataclass(frozen=True)
class SavedGame:
    """One line of the Resume list. A problem says why the file cannot be used."""

    path: Path
    name: str
    saved: float
    day: int | None = None
    seed: int | None = None
    layout: str = ""
    problem: str = ""


def _reason(exc: Exception) -> str:
    text = str(exc)
    if isinstance(exc, FileNotFoundError) or "save missing" in text or "parent does not exist" in text:
        return "The file no longer exists."
    if isinstance(exc, OSError):
        return "Windows could not read the file. Another program may be using it."
    if "must end in" in text:
        return "Only Clash HD saves with the ending .chdsav can be resumed."
    if "magic or version" in text or "generator revision" in text:
        return "It is not a 200 × 200 save, or a newer Clash HD wrote it."
    if "digest differs" in text or "save size" in text or "header" in text:
        return "The file is damaged or incomplete."
    return f"Its contents are not valid ({text})."


def _load(path: Path) -> persistence.SaveSnapshot:
    try:
        item = persistence.load_save(path)
    except (ValueError, OSError) as exc:
        raise ValueError(f"{Path(path).name} cannot be resumed. {_reason(exc)}") from exc
    return live_slots.skirmish_input(item)


def saved_game(path: Path) -> SavedGame:
    """Describe a save after the same complete check that a resume makes."""
    path = Path(path)
    try:
        saved = path.stat().st_mtime
    except OSError:
        saved = 0.0
    try:
        item = _load(path)
    except ValueError as exc:
        return SavedGame(path, path.name, saved, problem=str(exc))
    label = item.label.split(b"\0")[0].decode("cp1250", "replace")
    name = "".join(char if char.isprintable() else " " for char in label).strip()
    day, = struct.unpack_from("<H", item.native_state, _DAY)
    return SavedGame(path, name or path.name, saved, day, item.seed, _layout(item.generator_revision))


def saved_games() -> tuple[SavedGame, ...]:
    """All HD saves of this player, the most recent first."""
    folder = save_folder()
    games = [saved_game(path) for path in folder.glob("*.chdsav")] if folder.is_dir() else []
    return tuple(sorted(games, key=lambda game: (game.saved, game.path.name), reverse=True))


def parse_seed(value: str) -> int:
    if not value.isascii() or not value.isdecimal() or len(value) > 10 or int(value) > 0xFFFFFFFF:
        raise ValueError("Enter a whole number from 0 to 4294967295 or leave the seed blank.")
    return int(value)


def source_status() -> dict:
    try:
        if getattr(sys, "frozen", False) and not bootstrap.bundled_sources_verified():
            raise ValueError("World200 requires verified bundled launcher sources.")
        with package_resources.checking_1080_sources():
            sources = candidate.source_hashes()
        missing = set(sources).difference(package_resources.SOURCE_FILES)
        if missing:
            raise ValueError(f"World200 sources missing from launcher inventory: {sorted(missing)}")
        return {"passed": True, "stage": STAGE, "parent_sha256": candidate.PARENT_SHA256,
                "source_count": len(sources)}
    except (ValueError, OSError, ImportError) as exc:
        return {"passed": False, "error": str(exc)}


@dataclass(frozen=True)
class Request:
    clash_dir: Path
    candidates_root: Path
    scaling_mode: str
    seed: int
    resume_save: Path | None = None
    snapshot: persistence.SaveSnapshot | None = None

    @property
    def output(self) -> Path:
        return self.candidates_root / "world200"

    def describe(self) -> dict:
        return {"world_mode": MODE, "world_size": [200, 200], "stage": STAGE,
                "renderer": "completehd", "resolution": RESOLUTION, "scaling_mode": self.scaling_mode,
                "seed": self.seed, "resume_save": str(self.resume_save) if self.resume_save else None,
                "resume_slot": RESUME_SLOT if self.snapshot is not None else None,
                "clash_dir": str(self.clash_dir), "sessions": str(self.output / "sessions"),
                "hd_save_directory": str(save_folder()), "validation_stage_only": True}


def request(*, clash_dir: Path, candidates_root: Path, scaling_mode: str,
            seed: int | None = None, resume_save: Path | None = None) -> Request:
    if scaling_mode not in ini.VERIFIED_SCALING_MODES:
        raise ValueError("This skirmish requires verified integer scaling.")
    snapshot = None
    if resume_save is not None:
        if seed is not None:
            raise ValueError("A resumed map uses the seed stored in the save.")
        snapshot = _load(resume_save)
        seed = snapshot.seed
    elif seed is None:
        seed = secrets.randbits(32)
    if type(seed) is not int or not 0 <= seed <= 0xFFFFFFFF:
        raise ValueError("The map seed must be an unsigned 32-bit integer.")
    return Request(Path(clash_dir), Path(candidates_root), scaling_mode, seed, resume_save, snapshot)


@dataclass(frozen=True)
class SkirmishPlan(core.CandidatePlan):
    """The game resolves data and slot filenames relative to its working folder."""

    @property
    def working_directory(self) -> Path:
        return self.candidate_dir

    def to_dict(self) -> dict:
        return {key: str(value) if isinstance(value, Path) else value for key, value in vars(self).items()}


@dataclass(frozen=True)
class Session:
    plan: SkirmishPlan
    save_directory: Path
    candidate_sha256: str
    staged_slots: tuple[int, ...]
    files: tuple[assets.Resource, ...]

    def started(self) -> None:
        """Note the start before the game exists. A later launcher then takes over its saves."""
        sessions.update(self.plan.candidate_dir.parent, state="started")

    def collect(self) -> live_slots.Collection:
        return live_slots.collect(self.plan.candidate_dir / "world200", self.save_directory,
                                  require_baseline=True)

    def finish(self) -> bool:
        """After the saves: keep changed options, then remove the play folder if it is no longer needed."""
        run = self.plan.candidate_dir
        with live_slots.collection_lock(self.save_directory):
            item = sessions.Earlier(run.parent, run, sessions.read(run.parent))
            sessions.keep_options(item, options_file())
            return sessions.remove(item, self.save_directory)

    def verify(self) -> None:
        plan = self.plan
        core.assert_plan_paths(plan)
        run = publication.checked_directory(plan.candidate_dir)
        if (plan.stage != STAGE or plan.resolution != RESOLUTION or plan.renderer != "completehd"
                or plan.candidate_exe != run / candidate.FILENAME or plan.manifest_path != run / candidate.MANIFEST
                or plan.wrapper_target != run / core.WRAPPER_DLL_NAME or plan.dxcfg_target != run / core.DXCFG_NAME
                or run.name != self.candidate_sha256[:12] or run.parent.parent != plan.candidates_root / "world200" / "sessions"):
            raise ValueError("Invalid World200 session layout.")
        if assets.measure(plan.clash_dir, core.BASE_EXE_NAME).sha256 != candidate.ORIGINAL_SHA256:
            raise ValueError("Original executable changed during World200 preparation.")
        for item in self.files:
            if assets.measure(run, item.name) != item:
                raise ValueError(f"World200 file changed after preparation: {item.name}")
        metadata = json.loads(plan.manifest_path.read_bytes())
        candidate._identity(plan.candidate_exe.read_bytes(), metadata)
        if metadata["candidate_sha256"] != self.candidate_sha256:
            raise ValueError("Unexpected World200 candidate identity.")


def _environment(r: Request, checked: dict) -> tuple[dict, tuple[assets.Resource, ...]]:
    status = source_status()
    if not status["passed"]:
        raise core.LauncherError(status["error"])
    publication.checked_directory(r.output)
    game, saves = r.clash_dir, save_folder()
    if not game.is_absolute() or not saves.is_absolute():
        raise ValueError("The game and HD saves need absolute paths.")
    if any(core.is_under(a, b) or core.is_under(b, a)
           for a, b in ((r.output, game), (saves, game), (saves, r.output), (saves, core.REPO_ROOT))):
        raise ValueError("Game, World200 sessions and HD saves need separate directories outside the source tree.")
    publication._plain(game)
    publication._plain(saves)
    report = core.check_environment(clash_dir=game, candidates_root=r.candidates_root)
    if not report.base_exe.passed:
        raise core.LauncherError("World200 needs the original Clash95 executable with its expected SHA-256.")
    if not report.gog_installation.passed:
        raise core.LauncherError(report.gog_installation.detail["error"])
    if not report.wrapper_dll.passed:
        raise core.LauncherError(f"Missing {core.WRAPPER_DLL_NAME} in {game}. Supply your own DirectDraw wrapper.")
    if not report.candidates_root.passed:
        raise core.LauncherError(f"Check the output folder and free space at {r.candidates_root}.")
    rows = assets.inventory(game, core.WRAPPER_DLL_NAME)
    required = SESSION_SPACE + assets.required(rows, r.output / "archives", game, checked)
    publication.reserve(r.output, required)
    publication.reserve(saves, live_slots.SLOT_COUNT * persistence.MAX_FILE_BYTES)
    return {"source_preflight": status, "environment": report.to_dict(),
            "resource_count": len(rows), "reservation_bytes": required}, rows


def farewell(code: int, kept: live_slots.Collection) -> str:
    """One sentence about the saves when a game has ended."""
    text = "The game stopped with an error." if code & 0xFFFFFFFF >= 0x80000000 else "The game has ended."
    count = len(kept.written) + len(kept.recovered)
    if count:
        text += f" {count} new {'save is' if count == 1 else 'saves are'} in the Resume list."
    elif not kept.problems:
        text += " There is no new save."
    return text + (" One save could not be kept." if len(kept.problems) == 1 else
                   " Some saves could not be kept." if kept.problems else "")


def collect_earlier(candidates_root: Path, *, clash_dir: Path | None = None,
                    progress=lambda message: None) -> sessions.Sweep:
    """Keep finished saves of earlier games that no launcher has collected yet."""
    import xl_runs
    if clash_dir is not None and (Path(candidates_root) / xl_runs.ROOT).is_dir():
        return xl_runs.collect(Path(candidates_root), clash_dir, save_folder(), options=options_file(),
                               progress=progress)
    return sessions.collect(Path(candidates_root) / "world200", save_folder(), options=options_file(),
                            progress=progress)


def _with_options(rows: tuple[assets.Resource, ...], run: Path) -> tuple[assets.Resource, ...]:
    """Give a new game the options that the player chose in the last 200×200 game."""
    try:
        data = options_file().read_bytes()
    except OSError:
        return rows
    result = []
    for row in rows:
        if row.name == sessions.OPTIONS and len(data) == row.size:
            (run / row.name).write_bytes(data)
            row = assets.measure(run, row.name)
            if row.sha256 != core.sha256_bytes(data):
                raise ValueError("The options for the new game could not be written.")
        result.append(row)
    return tuple(result)


def inspect(r: Request) -> dict:
    return _environment(r, {})[0]


def parent_image(candidates_root: Path, original: bytes, progress, *, builder) -> bytes:
    """Direct-start and integrated games may share only their exact verified HD parent."""
    candidate.authenticate_original(original)
    expected = builder.CANDIDATE_SHA256
    directory = publication.checked_directory(candidates_root / "world200" / "parents" / expected)
    cache = directory / "completehd.bin"
    publication._plain(cache)
    if cache.exists():
        if not cache.is_file() or cache.stat().st_nlink != 1 or cache.stat().st_size != 2_093_056:
            raise ValueError(f"Unexpected World200 parent cache. Left untouched at {cache}")
        image = cache.read_bytes()
        if core.sha256_bytes(image) != expected:
            raise ValueError(f"World200 parent cache failed verification. Left untouched at {cache}")
        progress("Checked the 1080p game of an earlier start.")
        return image
    progress("Building the 1080p game from your original. This happens once and can take a few minutes…")
    image, ancestry, probe = builder.build_candidate(original, RESOLUTION)
    if (core.sha256_bytes(image) != expected
            or ancestry["candidate_sha256"] != expected
            or ancestry["probe_sha256"] != builder.PROBE_SHA256
            or core.sha256_bytes(probe.encode("ascii")) != builder.PROBE_SHA256):
        raise ValueError("World200 parent authentication failed.")
    publication.reserve(directory, SESSION_SPACE + len(image))
    directory.mkdir(parents=True, exist_ok=True)
    publication._publish_file(cache, image)
    return image


def _parent(r: Request, original: bytes, progress) -> bytes:
    if candidate.PARENT_SHA256 != candidate.parent.CANDIDATE_SHA256:
        raise ValueError("World200 parent authentication failed.")
    return parent_image(r.candidates_root, original, progress, builder=candidate.parent)


def prepare(r: Request, *, play: bool = False, progress=lambda message: None) -> Session:
    progress(f"Checking files for the 200 × 200 map, seed {r.seed}…")
    checked: dict = {}
    _, rows = _environment(r, checked)
    # The new game gets a copy of every slot. Bring those up to date first.
    collect_earlier(r.candidates_root, clash_dir=r.clash_dir, progress=progress)
    original = (r.clash_dir / core.BASE_EXE_NAME).read_bytes()
    with package_resources.checking_1080_sources():
        parent = _parent(r, original, progress)
        progress("Adding the 200 × 200 map and checking every change…")
        image, metadata = candidate.build_candidate(
            original, seed=r.seed, resume_slot=RESUME_SLOT if r.snapshot is not None else None,
            parent_image=parent)
    root = publication.checked_directory(r.output / "sessions")
    pool = publication.checked_directory(r.output / "archives")
    publication.reserve(root, SESSION_SPACE + assets.required(rows, pool, r.clash_dir, checked))
    root.mkdir(parents=True, exist_ok=True)
    session = Path(tempfile.mkdtemp(dir=root, prefix=f"seed-{r.seed}-"))
    sessions.create(session, seed=r.seed, play=play)
    exe = publication.publish(session, image, metadata)
    run = exe.parent
    plan = SkirmishPlan(stage=STAGE, resolution=RESOLUTION, scaling_mode=r.scaling_mode,
                        clash_dir=r.clash_dir, candidates_root=r.candidates_root,
                        candidate_dir=run, candidate_exe=exe, base_exe=r.clash_dir / core.BASE_EXE_NAME,
                        expected_base_sha=candidate.ORIGINAL_SHA256, renderer="completehd",
                        wrapper_source=r.clash_dir / core.WRAPPER_DLL_NAME,
                        wrapper_target=run / core.WRAPPER_DLL_NAME, dxcfg_target=run / core.DXCFG_NAME,
                        manifest_path=run / candidate.MANIFEST)
    core.assert_plan_paths(plan)
    progress(f"Copying the game files. The large archives are copied only once…\n{run}")
    assets.deploy(rows, pool, r.clash_dir, run, checked)
    rows = _with_options(rows, run)
    with plan.dxcfg_target.open("x", encoding="ascii", newline="\r\n") as config:
        config.write(ini.render_dxcfg(r.scaling_mode))
    saves = save_folder()
    progress(f"Checking your saved games…\n{saves}")
    skipped = []
    staged = live_slots.prepare_slots(run / "world200", saves, external=r.snapshot, skipped=skipped)
    for path, reason in skipped:
        progress(f"Left out {path.name}, because this version cannot read it ({reason}). Its place looks empty "
                 "in the game. The file itself stays as it is.")
    if r.snapshot is not None and RESUME_SLOT not in staged:
        raise ValueError("The selected HD save was not staged.")
    extras = (exe, plan.manifest_path, plan.dxcfg_target, *sorted((run / "world200").iterdir()))
    files = rows + tuple(assets.measure(run, path.relative_to(run).as_posix()) for path in extras)
    result = Session(plan, saves, metadata["candidate_sha256"], staged, files)
    progress("Checking the finished game…")
    result.verify()
    options = next(row for row in rows if row.name == sessions.OPTIONS)
    sessions.update(session, state="prepared", options_size=options.size, options_sha256=options.sha256)
    return result
