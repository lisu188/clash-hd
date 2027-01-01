#!/usr/bin/env python3
"""Core logic for the Clash95 HD launcher: verify, patch, deploy, launch.

Launch policy: the game process starts only on an explicit user action.
``launch_game`` requires confirmed=True (the GUI Play button or the CLI
``--launch --yes-launch`` double flag) and refuses everything else. This
module writes only under the launcher candidates root and the per-user
settings directory; it never modifies ``C:\\Clash\\clash95.exe`` and is never
part of the evidence refresh.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import bootstrap

REPO_ROOT = bootstrap.ensure_repo_paths()

import patch_clash95_hd  # noqa: E402
import process_hygiene_guard  # noqa: E402

import gog  # noqa: E402
import ini as ini_mod  # noqa: E402
import presets  # noqa: E402
import settings as settings_mod  # noqa: E402
from src.display_plan import DisplayPlan, DisplayPlanError, deployment_identity, resolve_display_plan
from src.display_plan import is_multires_selection


LAUNCHER_VERSION = "1.0.0-rc.2"
DEFAULT_CLASH_DIR = settings_mod.DEFAULT_CLASH_DIR
DEFAULT_CANDIDATES_ROOT = settings_mod.DEFAULT_CANDIDATES_ROOT
BASE_EXE_NAME = "clash95.exe"
WRAPPER_DLL_NAME = "ddraw.dll"
DXCFG_NAME = "dxcfg.ini"
MANIFEST_NAME = "candidate-manifest.json"
MANIFEST_SCHEMA = 1
MIN_FREE_BYTES = 50 * 1024 * 1024
LAUNCH_POLICY = (
    "user-initiated visible launch only; launch_game requires confirmed=True; "
    "the launcher is never part of the evidence refresh"
)
WRITE_POLICY = (
    "writes only under the launcher candidates root and the per-user settings "
    "directory; never modifies the base game executable"
)
PROCESS_EXACT_NAMES = ("cdb.exe",)
PROCESS_PREFIXES = ("clash95",)


class LauncherError(RuntimeError):
    """A launcher precondition failed; the message is user-facing."""


class FolderError(LauncherError):
    """The selected output folder cannot safely hold an HD build."""


@dataclass(frozen=True)
class CheckResult:
    name: str
    passed: bool
    detail: dict[str, Any]


@dataclass(frozen=True)
class EnvironmentReport:
    base_exe: CheckResult
    gog_installation: CheckResult
    wrapper_dll: CheckResult
    candidates_root: CheckResult
    running_processes: CheckResult

    @property
    def ready_to_patch(self) -> bool:
        return self.base_exe.passed and self.gog_installation.passed and self.candidates_root.passed

    def to_dict(self) -> dict[str, Any]:
        return {
            check.name: {"passed": check.passed, **check.detail}
            for check in (
                self.base_exe,
                self.gog_installation,
                self.wrapper_dll,
                self.candidates_root,
                self.running_processes,
            )
        }


@dataclass(frozen=True)
class CandidatePlan:
    stage: str
    resolution: str
    scaling_mode: str
    clash_dir: Path
    candidates_root: Path
    candidate_dir: Path
    candidate_exe: Path
    wrapper_source: Path
    wrapper_target: Path
    dxcfg_target: Path
    manifest_path: Path
    base_exe: Path
    expected_base_sha: str
    renderer: str = "classic"

    def in_directory(self, directory: Path) -> CandidatePlan:
        return replace(self, candidate_dir=directory,
                       candidate_exe=directory / f"clash95_hd_{self.resolution}.exe",
                       wrapper_target=directory / WRAPPER_DLL_NAME, dxcfg_target=directory / DXCFG_NAME,
                       manifest_path=directory / MANIFEST_NAME)

    @property
    def working_directory(self) -> Path:
        return self.clash_dir

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "resolution": self.resolution,
            "scaling_mode": self.scaling_mode,
            "clash_dir": str(self.clash_dir),
            "candidates_root": str(self.candidates_root),
            "candidate_dir": str(self.candidate_dir),
            "candidate_exe": str(self.candidate_exe),
            "wrapper_source": str(self.wrapper_source),
            "wrapper_target": str(self.wrapper_target),
            "dxcfg_target": str(self.dxcfg_target),
            "manifest_path": str(self.manifest_path),
            "base_exe": str(self.base_exe),
            "expected_base_sha": self.expected_base_sha,
            "renderer": self.renderer,
            "display_plan": display_for_plan(self).to_dict(),
        }


def display_for_plan(plan: CandidatePlan) -> DisplayPlan:
    try:
        return resolve_display_plan(renderer=plan.renderer, resolution=plan.resolution,
                                    stage=plan.stage, scaling_mode=plan.scaling_mode)
    except DisplayPlanError as exc:
        raise LauncherError(f"{exc.code}: {exc}") from exc


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _norm(path: Path | str) -> str:
    return os.path.normcase(str(Path(path).resolve()))


def is_under(path: Path | str, root: Path | str) -> bool:
    norm_path = _norm(path)
    norm_root = _norm(root)
    if norm_path == norm_root:
        return True
    return norm_path.startswith(norm_root.rstrip("\\/") + os.sep)


def _existing_ancestor(path: Path) -> Path | None:
    for candidate in (path, *path.resolve().parents):
        if candidate.exists():
            return candidate
    return None


def find_running_clash(
    snapshot_rows: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    if snapshot_rows is None:
        rows, returncode, error = process_hygiene_guard.process_snapshot_rows()
        if returncode != 0:
            return [{"image_name": "<snapshot-error>", "pid": "", "error": error}]
    else:
        rows = snapshot_rows
    return [
        row
        for row in rows
        if process_hygiene_guard.is_target_process(
            str(row.get("image_name", "")).lower(),
            PROCESS_EXACT_NAMES,
            PROCESS_PREFIXES,
        )
    ]


def in_use(exe: Path) -> bool:
    """Whether the game with this file still runs.

    The system does not let anybody write to the file of a running program.
    Opening it changes neither the file nor its date.
    """
    try:
        with exe.open("r+b"):
            return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def running_games(check: CheckResult) -> list[str]:
    """File names of running games. A debugger or a failed listing is no game."""
    names = [] if check.passed else [str(row.get("image_name", "")) for row in check.detail["matches"]]
    return sorted({name for name in names if name.lower().startswith(PROCESS_PREFIXES)})


def pid_alive(pid: int) -> bool:
    rows, returncode, _error = process_hygiene_guard.process_snapshot_rows()
    if returncode != 0:
        return True
    return any(str(pid) == str(row.get("pid", "")) for row in rows)


def _windows(library: str, name: str, result, *arguments):
    function = getattr(ctypes.WinDLL(library, use_last_error=True), name)
    function.restype, function.argtypes = result, arguments
    return function


def process_started(pid: int) -> float | None:
    """Unix time at which a process of this user started. None if it is gone.

    Windows reuses process numbers, above all after a restart. The number and
    the start time together identify one process.
    """
    if type(pid) is not int or pid <= 0:
        return None
    if os.name != "nt":
        try:
            fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace").rsplit(")", 1)[-1].split()
            boot = next(int(line.split()[1]) for line in Path("/proc/stat").read_text(encoding="ascii").splitlines()
                        if line.startswith("btime "))
            return None if fields[0] in "ZX" else boot + int(fields[19]) / os.sysconf("SC_CLK_TCK")
        except (OSError, ValueError, IndexError, StopIteration):
            return None
    void, dword = ctypes.c_void_p, ctypes.c_uint32
    close = _windows("kernel32", "CloseHandle", ctypes.c_int, void)
    # Query limited information and wait. Another account's process refuses
    # this. It cannot be a launcher that shares this user's profile folder.
    handle = _windows("kernel32", "OpenProcess", void, dword, ctypes.c_int, dword)(0x00101000, 0, pid)
    if not handle:
        return None
    try:
        if _windows("kernel32", "WaitForSingleObject", dword, void, dword)(handle, 0) == 0:
            return None
        times = (ctypes.c_uint64 * 4)()
        pointers = [ctypes.byref(times, 8 * n) for n in range(4)]
        if not _windows("kernel32", "GetProcessTimes", ctypes.c_int, void, *[void] * 4)(handle, *pointers):
            return None
        return (times[0] - 116444736000000000) / 1e7
    finally:
        close(handle)


def same_process(pid: int, started: float) -> bool:
    now = process_started(pid)
    return now is not None and abs(now - started) < 2


def wrote_file(pid: int, path: Path) -> bool:
    """Whether the process that left its number in a lock file still runs.

    A younger process with the same number did not write the file.
    """
    try:
        written = Path(path).stat().st_mtime
    except OSError:
        return pid_alive(pid)
    started = process_started(pid)
    return started is not None and started <= written + 2


def launcher_in_front() -> bool:
    """Windows gives the foreground to a new game only if its launcher has it.

    Without the foreground the original game does not receive the mouse.
    An unknown state counts as in front and starts the game as usual.
    """
    if os.name != "nt":
        return True
    window = _windows("user32", "GetForegroundWindow", ctypes.c_void_p)()
    owner = ctypes.c_uint32()
    if not window or not _windows("user32", "GetWindowThreadProcessId", ctypes.c_uint32, ctypes.c_void_p,
                                  ctypes.c_void_p)(window, ctypes.byref(owner)):
        return True
    return owner.value == os.getpid()


def window_of(pid: int, title: str) -> int | None:
    """The visible main window of another launcher of the same user."""
    if os.name != "nt":
        return None
    void = ctypes.c_void_p
    owner_of = _windows("user32", "GetWindowThreadProcessId", ctypes.c_uint32, void, void)
    visible = _windows("user32", "IsWindowVisible", ctypes.c_int, void)
    text_of = _windows("user32", "GetWindowTextW", ctypes.c_int, void, ctypes.c_wchar_p, ctypes.c_int)
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_int, void, void)
    def each(window, _):
        owner = ctypes.c_uint32()
        owner_of(window, ctypes.byref(owner))
        if owner.value == pid and visible(window):
            text = ctypes.create_unicode_buffer(len(title) + 2)
            text_of(window, text, len(text))
            if text.value == title:
                found.append(window)
        return 1

    _windows("user32", "EnumWindows", ctypes.c_int, void, void)(each, None)
    return found[0] if found else None


def raise_window(window: int) -> None:
    """Works only while this program has the foreground, for example after a click."""
    void = ctypes.c_void_p
    if _windows("user32", "IsIconic", ctypes.c_int, void)(window):
        _windows("user32", "ShowWindow", ctypes.c_int, void, ctypes.c_int)(window, 9)
    _windows("user32", "SetForegroundWindow", ctypes.c_int, void)(window)


def allow_foreground(pid: int) -> None:
    """Let the given process bring its window to the front. Harmless if denied."""
    if os.name == "nt":
        _windows("user32", "AllowSetForegroundWindow", ctypes.c_int, ctypes.c_uint32)(pid)


def unlink_name(path: Path) -> None:
    """Remove one name of a file. Read-only hard links elsewhere stay read-only.

    All names of a file share the read-only flag. Clearing it here would make
    the archives of other play folders writable too.
    """
    path = Path(path)
    if os.name != "nt" or path.lstat().st_mode & 0o200:
        path.unlink()
        return
    void, dword = ctypes.c_void_p, ctypes.c_uint32
    # DELETE access, all sharing, existing file, never through a link.
    handle = _windows("kernel32", "CreateFileW", void, ctypes.c_wchar_p, dword, dword, void, dword, dword, void)(
        str(path), 0x10000, 7, None, 3, 0x00200000, None)
    if handle in (None, void(-1).value):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # Delete, POSIX semantics and ignore the read-only flag (Windows 10 1809).
        flags = dword(0x13)
        if not _windows("kernel32", "SetFileInformationByHandle", ctypes.c_int, void, ctypes.c_int, void, dword)(
                handle, 21, ctypes.byref(flags), 4):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        _windows("kernel32", "CloseHandle", ctypes.c_int, void)(handle)


def require_installation(clash_dir: Path) -> None:
    try:
        gog.require_original(Path(clash_dir) / BASE_EXE_NAME, patch_clash95_hd.EXPECTED_SHA256)
    except gog.InstallationError as exc:
        raise LauncherError(str(exc)) from exc


def check_environment(
    clash_dir: Path = DEFAULT_CLASH_DIR,
    candidates_root: Path = DEFAULT_CANDIDATES_ROOT,
    expected_sha: str | None = None,
    snapshot_rows: list[dict[str, str]] | None = None,
) -> EnvironmentReport:
    expected = expected_sha or patch_clash95_hd.EXPECTED_SHA256
    base = Path(clash_dir) / BASE_EXE_NAME
    if base.is_file():
        actual = sha256_bytes(base.read_bytes())
        base_check = CheckResult(
            "base_exe",
            actual == expected,
            {"path": str(base), "sha256": actual, "expected_sha256": expected},
        )
    else:
        base_check = CheckResult(
            "base_exe",
            False,
            {"path": str(base), "error": "base game executable not found"},
        )

    try:
        gog.check_data(Path(clash_dir))
    except gog.InstallationError as exc:
        installation = CheckResult("gog_installation", False, {"error": str(exc)})
    else:
        installation = CheckResult("gog_installation", True, {"game_id": gog.GAME_ID})

    wrapper = Path(clash_dir) / WRAPPER_DLL_NAME
    wrapper_check = CheckResult(
        "wrapper_dll", wrapper.is_file(), {"path": str(wrapper)}
    )

    anchor = _existing_ancestor(Path(candidates_root))
    if anchor is None:
        root_check = CheckResult(
            "candidates_root",
            False,
            {"path": str(candidates_root), "error": "no existing ancestor"},
        )
    else:
        try:
            usage = shutil.disk_usage(anchor)
            root_check = CheckResult(
                "candidates_root",
                usage.free >= MIN_FREE_BYTES,
                {"path": str(candidates_root), "free_bytes": usage.free},
            )
        except OSError as exc:
            root_check = CheckResult(
                "candidates_root",
                False,
                {"path": str(candidates_root), "error": str(exc)},
            )

    running = find_running_clash(snapshot_rows=snapshot_rows)
    running_check = CheckResult(
        "running_processes", not running, {"matches": running}
    )
    return EnvironmentReport(base_check, installation, wrapper_check, root_check, running_check)


def plan_candidate(
    stage: str | None = None,
    resolution: str = "800x600",
    scaling_mode: str = ini_mod.DEFAULT_SCALING_MODE,
    clash_dir: Path = DEFAULT_CLASH_DIR,
    candidates_root: Path = DEFAULT_CANDIDATES_ROOT,
    manifest: dict[str, Any] | None = None,
    expected_base_sha: str | None = None,
    allow_repo_candidates: bool = False,
    renderer: str = "classic",
) -> CandidatePlan:
    manifest = manifest if manifest is not None else presets.load_manifest()
    if renderer == "classic":
        selected_successor = (stage is not None and
            bool(manifest.get("profiles", {}).get("classic", {}).get("multires_recipe")) and
            is_multires_selection(renderer, resolution, stage))
        stage = presets.stable_stage(manifest) if stage is None else stage
        if type(stage) is not str or (stage not in patch_clash95_hd.STAGE_GROUPS and not selected_successor):
            raise LauncherError(f"Unknown patch stage: {stage}")
    try:
        display = presets.resolve_plan(renderer=renderer, resolution=resolution, stage=stage,
                                       scaling_mode=scaling_mode, manifest=manifest)
    except (DisplayPlanError, presets.ManifestError) as exc:
        raise LauncherError(f"{getattr(exc, 'code', 'invalid_manifest')}: {exc}") from exc
    stage = display.stage

    clash_dir = Path(clash_dir)
    candidates_root = Path(candidates_root)
    if is_under(candidates_root, clash_dir):
        raise FolderError(
            f"Cannot save HD builds inside the game directory. Choose a folder under {settings_mod.BUILD_ROOT}."
        )
    if is_under(candidates_root, REPO_ROOT) and not allow_repo_candidates:
        raise FolderError(
            f"Cannot save HD builds inside the repository. Choose a folder under {settings_mod.BUILD_ROOT}."
        )

    candidate_dir = candidates_root / resolution
    candidate_exe = candidate_dir / f"clash95_hd_{resolution}.exe"
    base_exe = clash_dir / BASE_EXE_NAME
    if _norm(candidate_exe) == _norm(base_exe):
        raise LauncherError("Refusing to target the base game executable.")
    return CandidatePlan(
        stage=stage,
        resolution=resolution,
        scaling_mode=scaling_mode,
        clash_dir=clash_dir,
        candidates_root=candidates_root,
        candidate_dir=candidate_dir,
        candidate_exe=candidate_exe,
        wrapper_source=clash_dir / WRAPPER_DLL_NAME,
        wrapper_target=candidate_dir / WRAPPER_DLL_NAME,
        dxcfg_target=candidate_dir / DXCFG_NAME,
        manifest_path=candidate_dir / MANIFEST_NAME,
        base_exe=base_exe,
        expected_base_sha=expected_base_sha or patch_clash95_hd.EXPECTED_SHA256,
        renderer=renderer,
    )


def assert_plan_paths(plan: CandidatePlan) -> None:
    for target in (
        plan.candidate_dir,
        plan.candidate_exe,
        plan.wrapper_target,
        plan.dxcfg_target,
        plan.manifest_path,
    ):
        if not is_under(target, plan.candidates_root):
            raise LauncherError(f"Refusing write outside candidates root: {target}")
        if is_under(target, plan.clash_dir):
            raise LauncherError(f"Refusing write inside the game directory: {target}")


def assert_unlinked_output(target: Path, label: str) -> None:
    if target.exists() and target.is_file() and target.stat().st_nlink != 1:
        raise LauncherError(f"{label} outputs must not use hard links: {target}")
    if any(path.is_symlink() or getattr(path, "is_junction", lambda: False)()
           for path in (target, *target.parents)):
        raise LauncherError(f"{label} outputs must not follow symbolic links: {target}")


def classify_candidate_bytes(
    data: bytes, patches: list[Any]
) -> dict[str, Any]:
    counts: dict[str, Any] = {"patched": 0, "original": 0, "unexpected": 0}
    failures: list[str] = []
    for patch in patches:
        actual = data[patch.offset : patch.offset + len(patch.new)]
        if actual == patch.new:
            counts["patched"] += 1
        elif actual == patch.old:
            counts["original"] += 1
            failures.append(
                f"0x{patch.offset:06X}: still original bytes ({patch.note})"
            )
        else:
            counts["unexpected"] += 1
            failures.append(
                f"0x{patch.offset:06X}: unexpected bytes ({patch.note})"
            )
    counts["failures"] = failures
    return counts


def read_candidate_manifest(plan: CandidatePlan) -> dict[str, Any] | None:
    try:
        manifest = json.loads(plan.manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return None
    return manifest if isinstance(manifest, dict) else None


def deployed_manifest(plan: CandidatePlan, label: str) -> dict[str, Any]:
    manifest = read_candidate_manifest(plan)
    if (not isinstance(manifest, dict) or manifest.get("schema") != MANIFEST_SCHEMA
            or manifest.get("stage") != plan.stage or manifest.get("resolution") != plan.resolution
            or manifest.get("scaling_mode") != plan.scaling_mode):
        raise LauncherError(f"{label} launch requires a matching deployed manifest.")
    return manifest


def _manifest_matches(plan: CandidatePlan, output_sha: str) -> bool:
    manifest = read_candidate_manifest(plan)
    if not manifest:
        return False
    return (
        manifest.get("schema") == MANIFEST_SCHEMA
        and manifest.get("stage") == plan.stage
        and manifest.get("resolution") == plan.resolution
        and manifest.get("output_sha256") == output_sha
    )


def _check_classic_candidate(plan: CandidatePlan, digest: str) -> None:
    if (plan.renderer == "classic" and plan.stage == patch_clash95_hd.DEFAULT_STAGE
            and plan.resolution == "800x600" and plan.expected_base_sha == presets.CLASSIC_INPUT
            and digest != presets.CLASSIC_CANDIDATE):
        raise LauncherError("The 800 × 600 executable differs from the checked build. Prepare it again.")


def ensure_candidate(
    plan: CandidatePlan, progress: Callable[[str], None] | None = None
) -> dict[str, Any]:
    say = progress or (lambda message: None)
    assert_plan_paths(plan)
    if plan.renderer != "classic":
        raise LauncherError("Use the matching renderer backend to prepare this profile.")
    display = display_for_plan(plan)
    if not plan.base_exe.is_file():
        raise LauncherError(f"Base game executable not found: {plan.base_exe}")
    data = plan.base_exe.read_bytes()
    base_sha = sha256_bytes(data)
    if base_sha != plan.expected_base_sha:
        raise LauncherError(
            "Base executable SHA-256 mismatch; refusing to patch.\n"
            f"Expected: {plan.expected_base_sha}\n"
            f"Actual:   {base_sha}\n"
            "The launcher has no override; restore an original clash95.exe."
        )
    say(f"Base SHA-256 verified: {base_sha[:16]}…")

    try:
        profile = patch_clash95_hd.parse_resolution(plan.resolution)
        patches = patch_clash95_hd.select_patches_for(plan.stage, profile)
    except patch_clash95_hd.ResolutionError as exc:
        raise LauncherError(str(exc)) from exc
    try:
        patch_clash95_hd.validate_input(data, patches)
    except SystemExit as exc:
        raise LauncherError(f"Base byte validation failed: {exc}") from exc
    patched = patch_clash95_hd.apply_patches(data, patches)
    output_sha = sha256_bytes(patched)
    _check_classic_candidate(plan, output_sha)

    reused = False
    if plan.candidate_exe.is_file() and _manifest_matches(plan, output_sha):
        if sha256_bytes(plan.candidate_exe.read_bytes()) == output_sha:
            reused = True
            say(f"Reusing existing candidate: {plan.candidate_exe}")
    if not reused:
        plan.candidate_dir.mkdir(parents=True, exist_ok=True)
        plan.candidate_exe.write_bytes(patched)
        say(f"Wrote candidate: {plan.candidate_exe}")

    disk = plan.candidate_exe.read_bytes()
    if sha256_bytes(disk) != output_sha:
        raise LauncherError(
            f"Candidate on disk does not match the expected output SHA: "
            f"{plan.candidate_exe}"
        )
    gate = classify_candidate_bytes(disk, patches)
    if gate["original"] or gate["unexpected"]:
        details = "\n".join(gate["failures"][:10])
        raise LauncherError(
            f"Byte-manifest gate failed for {plan.candidate_exe}:\n{details}"
        )
    say(
        f"Byte gate: {gate['patched']} patched, {gate['original']} original, "
        f"{gate['unexpected']} unexpected"
    )
    return {
        "reused": reused,
        "base_sha256": base_sha,
        "output_sha256": output_sha,
        "patch_count": len(patches),
        "byte_gate": gate,
        "profile": plan.renderer,
        "display_plan": display.to_dict(),
        "build_inputs": {"generated/scalar-patches.json": display.scalar_patch_sha256},
        "build_id": display.build_identity(base_sha, {"generated/scalar-patches.json": display.scalar_patch_sha256}),
    }


def deploy_runtime_files(
    plan: CandidatePlan,
    candidate_result: dict[str, Any] | None = None,
    progress: Callable[[str], None] | None = None,
    *,
    profile_manifest: tuple[str, Callable[[dict[str, Any]], bytes]] | None = None,
) -> dict[str, Any]:
    say = progress or (lambda message: None)
    assert_plan_paths(plan)
    result: dict[str, Any] = {"wrapper": "missing", "wrapper_dll_sha256": None}
    has_wrapper = plan.wrapper_source.is_file()
    if profile_manifest is not None:
        if not isinstance(candidate_result, dict):
            raise LauncherError("Prepare a verified candidate before deployment.")
        if not has_wrapper:
            return dict(result, manifest="not_written")
    plan.candidate_dir.mkdir(parents=True, exist_ok=True)
    if has_wrapper:
        shutil.copyfile(plan.wrapper_source, plan.wrapper_target)
        result["wrapper"] = "copied"
        result["wrapper_dll_sha256"] = sha256_bytes(
            plan.wrapper_target.read_bytes()
        )
        say(f"Copied wrapper {WRAPPER_DLL_NAME} next to the candidate.")
    else:
        say(
            f"Wrapper {WRAPPER_DLL_NAME} not found in {plan.clash_dir}; "
            "the launcher never ships or downloads DLLs."
        )

    plan.dxcfg_target.write_text(
        ini_mod.render_dxcfg(plan.scaling_mode), encoding="utf-8"
    )
    result["dxcfg"] = "written"

    manifest = {
        "schema": MANIFEST_SCHEMA,
        "generated_at": datetime.now(timezone.utc)
        .astimezone()
        .isoformat(timespec="seconds"),
        "launcher_version": LAUNCHER_VERSION,
        "stage": plan.stage,
        "resolution": plan.resolution,
        "scaling_mode": plan.scaling_mode,
        "base_sha256": (candidate_result or {}).get("base_sha256"),
        "output_sha256": (candidate_result or {}).get("output_sha256"),
        "patch_count": (candidate_result or {}).get("patch_count"),
        "wrapper_dll_sha256": result["wrapper_dll_sha256"],
    }
    if candidate_result is not None:
        manifest.update({key: candidate_result[key] for key in
                         ("profile", "display_plan", "build_id", "build_inputs") if key in candidate_result})
        if result["wrapper_dll_sha256"] and manifest.get("build_id"):
            manifest["deployment_id"] = deployment_identity(manifest["build_id"], result["wrapper_dll_sha256"],
                                                           sha256_bytes(plan.dxcfg_target.read_bytes()))
    if profile_manifest is None:
        plan.manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    else:
        # Bind the deployed files before writing the profile's final JSON format.
        warning, encode = profile_manifest
        manifest.update((key, value) for key, value in candidate_result.items() if key != "reused")
        manifest["artifact_sha256"] = {
            **candidate_result["artifact_sha256"],
            **{path.name: sha256_bytes(path.read_bytes()) for path in (plan.wrapper_target, plan.dxcfg_target)}}
        manifest["warning"] = warning
        plan.manifest_path.write_bytes(encode(manifest))
    result["manifest"] = "written"
    return result


def launch_game(
    plan: CandidatePlan,
    *,
    confirmed: bool,
    popen: Callable[..., Any] | None = None,
) -> Any:
    if confirmed is not True:
        raise PermissionError(
            "launch_game requires confirmed=True from an explicit user action "
            "(the GUI Play button or the CLI --launch --yes-launch double flag)."
        )
    assert_plan_paths(plan)
    if not plan.candidate_exe.is_file():
        raise LauncherError(f"Candidate not built yet: {plan.candidate_exe}")
    if not plan.wrapper_target.is_file():
        raise LauncherError(
            f"Wrapper {WRAPPER_DLL_NAME} is not deployed next to the candidate. "
            f"Copy your DirectDraw wrapper {WRAPPER_DLL_NAME} into "
            f"{plan.clash_dir} and retry; the launcher never ships DLLs."
        )
    require_installation(plan.clash_dir)
    argv = [str(plan.candidate_exe)]
    if plan.renderer == "classic" and plan.resolution == "800x600":
        _check_classic_candidate(plan, sha256_bytes(plan.candidate_exe.read_bytes()))
        if plan.stage == patch_clash95_hd.DEFAULT_STAGE:
            # Keep Classic byte-identical. Its native switch skips all movies.
            # HD builds skip only the intro inside the verified candidate.
            argv.append("-n")
    starter = popen if popen is not None else _start
    return starter(argv, cwd=str(plan.working_directory))


def _linux_tool(name: str) -> str | None:
    # Never look in the game or extraction directory for an executable.
    return shutil.which(name, path="/usr/local/bin:/usr/bin:/bin")


def open_build_folder(directory: Path) -> None:
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(directory))  # noqa: S606 - explicit Open folder action
        return
    opener = _linux_tool("xdg-open") if sys.platform == "linux" else None
    if not opener:
        raise LauncherError(f"Open this folder in your file manager: {directory}")
    subprocess.Popen([opener, str(directory)])


def _start(argv: list[str], cwd: str) -> subprocess.Popen:
    """Start the verified Windows executable after the user has chosen Play."""
    if sys.platform == "linux":
        wine = _linux_tool("wine")
        if not wine:
            raise LauncherError("To play on Linux, install Wine with 32-bit Windows support. "
                                "You can still use Create HD exe without Wine.")
        argv = [wine, str(Path(argv[0]).resolve()), *argv[1:]]
    packaged = os.name == "nt" and getattr(sys, "frozen", False) and getattr(sys, "_MEIPASS", None)
    if packaged:
        # The packaged launcher searches its own folder for 64-bit DLLs and a
        # child inherits that. The 32-bit game must only see its usual folders.
        search = _windows("kernel32", "SetDllDirectoryW", ctypes.c_int, ctypes.c_wchar_p)
        search(None)
    try:
        process = subprocess.Popen(argv, cwd=cwd)
    finally:
        if packaged:
            search(str(packaged))
    allow_foreground(process.pid)
    return process


def clean_candidate_dir(plan: CandidatePlan) -> list[str]:
    assert_plan_paths(plan)
    removed: list[str] = []
    if plan.candidate_dir.is_dir():
        for child in sorted(plan.candidate_dir.iterdir()):
            removed.append(str(child))
        shutil.rmtree(plan.candidate_dir)
    return removed
