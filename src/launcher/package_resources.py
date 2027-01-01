"""Fixed source resources for the standalone launcher; no game data is bundled.

The inventory digest is embedded as compiled build metadata. Raw Python files
retain their exact bytes and paths because candidate constructors authenticate
their own source. A frozen launcher imports those verified files directly,
instead of substituting PyInstaller bytecode paths for canonical source paths.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import hashlib
import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import json
from pathlib import Path, PurePosixPath
import re
import sys


SCHEMA = "clash_hd_launcher_resources_v1"
INVENTORY_NAME = "launcher-source-inventory.json"
# Reviewed application closure, never a directory glob or a checkout snapshot.
SOURCE_FILES = (
    "patch_clash95_hd.py",
    "src/display_plan.py",
    "src/launcher/__init__.py",
    "src/launcher/bootstrap.py",
    "src/launcher/classic.py",
    "src/launcher/completehd.py",
    "src/launcher/core.py",
    "src/launcher/framed.py",
    "src/launcher/gog.py",
    "src/launcher/gui.py",
    "src/launcher/launcher_art.py",
    "src/launcher/ini.py",
    "src/launcher/large_world.py",
    "src/launcher/large_world_assets.py",
    "src/launcher/skirmish_sessions.py",
    "src/launcher/xl_collection.py",
    "src/launcher/xl_game.py",
    "src/launcher/xl_runs.py",
    "src/launcher/xl_sessions.py",
    "src/launcher/xl_standard.py",
    "src/launcher/modalwidgets.py",
    "src/launcher/probe_digests.py",
    "src/launcher/probe_text.py",
    "src/launcher/multires.py",
    "src/launcher/package_resources.py",
    "src/launcher/presentation.py",
    "src/launcher/presets.py",
    "src/launcher/run.py",
    "src/launcher/settings.py",
    "src/patcher/battle_hd_core.py",
    "src/patcher/battle_hd_edge_controls.py",
    "src/patcher/battle_hd_edge_input.py",
    "src/patcher/battle_hd_framed.py",
    "src/patcher/battle_hd_1080.py",
    "src/patcher/battle_hd_1080_core.py",
    "src/patcher/battle_hd_1080_hud.py",
    "src/patcher/battle_hd_complete.py",
    "src/patcher/battle_hd_complete_install.py",
    "src/patcher/battle_hd_complete_rebase.py",
    "src/patcher/battle_hd_complete_v2.py",
    "src/patcher/battle_hd_complete_facilities.py",
    "src/patcher/battle_hd_complete_facilities_list.py",
    "src/patcher/battle_hd_complete_present_bounds.py",
    "src/patcher/battle_hd_complete_mouse.py",
    "src/patcher/battle_hd_complete_castle_panel.py",
    "src/patcher/battle_hd_complete_castle_entry.py",
    "src/patcher/battle_hd_complete_natural_exit.py",
    "src/patcher/battle_hd_complete_startup_slots.py",
    "src/patcher/battle_hd_complete_castle_load_rows.py",
    "src/patcher/battle_hd_complete_castle_overlays.py",
    "src/patcher/battle_hd_complete_save_return.py",
    "src/patcher/battle_hd_complete_center.py",
    "src/patcher/battle_hd_complete_army.py",
    "src/patcher/battle_hd_complete_polish.py",
    "src/patcher/battle_hd_complete_cursor.py",
    "src/patcher/battle_hd_complete_ai_present.py",
    "src/patcher/complete_center_ai_present.py",
    "src/patcher/battle_hd_complete_turn.py",
    "src/patcher/complete_center_turn.py",
    "src/patcher/battle_hd_complete_slot_cursor.py",
    "src/patcher/complete_center_save_cursor.py",
    "src/patcher/battle_hd_complete_camera.py",
    "src/patcher/complete_center_camera.py",
    "src/patcher/battle_hd_complete_map_pointer.py",
    "src/patcher/complete_center_map_pointer.py",
    "src/patcher/battle_hd_complete_south.py",
    "src/patcher/complete_center_south.py",
    "src/patcher/battle_hd_complete_focus.py",
    "src/patcher/complete_center_map_focus.py",
    "src/patcher/complete_single_footer.py",
    "src/patcher/battle_hd_complete_group_preview.py",
    "src/patcher/complete_center_group_preview.py",
    "src/patcher/battle_hd_complete_lead_info.py",
    "src/patcher/complete_center_lead_info.py",
    "src/patcher/battle_hd_complete_map_batch.py",
    "src/patcher/complete_center_map_batch.py",
    "src/patcher/battle_hd_complete_map_caption.py",
    "src/patcher/complete_center_mission.py",
    "src/patcher/battle_hd_complete_menu_backing.py",
    "src/patcher/battle_hd_complete_briefing_footer.py",
    "src/patcher/battle_hd_complete_walk_batch.py",
    "src/patcher/battle_hd_complete_entry_footer.py",
    "src/patcher/complete_center_castle_build.py",
    "src/patcher/complete_center_unit_table.py",
    "src/patcher/complete_center_rail.py",
    "src/patcher/complete_center_window.py",
    "src/patcher/complete_center_choice.py",
    "src/patcher/complete_center_notices.py",
    "src/patcher/complete_center_map_views.py",
    "src/patcher/complete_center_pages.py",
    "src/patcher/complete_center_lightning.py",
    "src/patcher/complete_center_window_places.py",
    "src/patcher/complete_center_map_menu.py",
    "src/patcher/complete_center_keep_return.py",
    "src/patcher/complete_center_castle_click.py",
    "src/patcher/complete_center_trim.py",
    "src/patcher/complete_center_backdrop.py",
    "src/patcher/complete_center_controls.py",
    "src/patcher/battle_hd_complete_castle_build.py",
    "src/patcher/battle_hd_complete_unit_table.py",
    "src/patcher/battle_hd_complete_window.py",
    "src/patcher/battle_hd_complete_choice.py",
    "src/patcher/battle_hd_complete_wasd.py",
    "src/patcher/battle_hd_complete_end_turn.py",
    "src/patcher/battle_hd_complete_autoscout.py",
    "src/patcher/autoscout_native.py",
    "src/patcher/map_wasd.py",
    "src/patcher/battle_hd_complete_notices.py",
    "src/patcher/complete_map_shortcuts.py",
    "src/patcher/complete_map_tabs.py",
    "src/patcher/battle_hd_complete_shortcuts.py",
    "src/patcher/battle_hd_complete_tabs.py",
    "src/patcher/battle_hd_complete_solo.py",
    "src/patcher/solo_turns.py",
    "src/patcher/battle_hd_complete_campaign.py",
    "src/patcher/campaign_label.py",
    "src/patcher/battle_hd_complete_pages.py",
    "src/patcher/battle_hd_complete_lightning.py",
    "src/patcher/battle_hd_complete_map_menu.py",
    "src/patcher/battle_hd_complete_keep_return.py",
    "src/patcher/battle_hd_complete_castle_click.py",
    "src/patcher/battle_hd_complete_trim.py",
    "src/patcher/battle_hd_complete_backdrop.py",
    "src/patcher/battle_hd_complete_controls.py",
    "src/patcher/complete_center_context.py",
    "src/patcher/complete_center_cursor_restore.py",
    "src/patcher/complete_center_options.py",
    "src/patcher/complete_center_dialogs.py",
    "src/patcher/complete_center_castle_menu.py",
    "src/patcher/complete_center_court.py",
    "src/patcher/complete_center_barracks.py",
    "src/patcher/complete_center_building_info.py",
    "src/patcher/complete_center_recruit.py",
    "src/patcher/complete_center_battle_info.py",
    "src/patcher/complete_center_field.py",
    "src/patcher/complete_center_footer.py",
    "src/patcher/complete_center_lead.py",
    "src/patcher/complete_center_menu.py",
    "src/patcher/complete_center_slots.py",
    "src/patcher/complete_center_story.py",
    "src/patcher/ordinary_castle_entry_matrix.py",
    "src/patcher/framed_battle_viewport.py",
    "src/patcher/battle_hd_hud.py",
    "src/patcher/battle_hd_layout.py",
    "src/patcher/battle_hd_section.py",
    "src/patcher/classic_all_presets_candidate.py",
    "src/patcher/classic_menu_candidate.py",
    "src/patcher/complete_hd_all_presets_candidate.py",
    "src/patcher/complete_hd_candidate.py",
    "src/patcher/four_sided_frame.py",
    "src/patcher/framed_all_presets_candidate.py",
    "src/patcher/framed_army_composition.py",
    "src/patcher/framed_army_draw.py",
    "src/patcher/framed_army_input.py",
    "src/patcher/framed_army_viewport.py",
    "src/patcher/framed_bounded_input.py",
    "src/patcher/framed_bounded_paint.py",
    "src/patcher/framed_camera.py",
    "src/patcher/framed_backdrop.py",
    "src/patcher/framed_map_commands.py",
    "src/patcher/framed_map_edges.py",
    "src/patcher/framed_system_menu.py",
    "src/patcher/menu_start.py",
    "src/patcher/framed_tactical.py",
    "src/patcher/framed_custom.py",
    "src/patcher/framed_solo.py",
    "src/patcher/framed_pages.py",
    "src/patcher/framed_shortcuts.py",
    "src/patcher/map_shortcuts.py",
    "src/patcher/framed_tabs.py",
    "src/patcher/framed_notices.py",
    "src/patcher/map_tabs.py",
    "src/patcher/map_end_turn.py",
    "src/patcher/map_autoscout.py",
    "src/patcher/map_shift_bar.py",
    "src/patcher/castle_tables.py",
    "src/patcher/framed_full_paint.py",
    "src/patcher/framed_input.py",
    "src/patcher/framed_minimap.py",
    "src/patcher/framed_modal_canvas.py",
    "src/patcher/framed_modal_primary.py",
    "src/patcher/framed_modal_primary_text.py",
    "src/patcher/framed_modal_slots.py",
    "src/patcher/framed_modal_widget_bounds.py",
    "src/patcher/framed_presentation.py",
    "src/patcher/framed_recipe.py",
    "src/patcher/framed_viewport.py",
    "src/patcher/hd_multires_candidate.py",
    "src/patcher/hd_multires_bounded.py",
    "src/patcher/hd_multires_classic_bounded.py",
    "src/patcher/hd_multires_issuer.py",
    "src/patcher/hd_multires_complete_slots.py",
    "src/patcher/hd_multires_complete_primary.py",
    "src/patcher/hd_multires_complete_peasants.py",
    "src/patcher/hd_multires_complete_peasants_list.py",
    "src/patcher/hd_multires_complete_present_bounds.py",
    "src/patcher/hd_multires_mouse_poll.py",
    "src/patcher/native_present_bounds.py",
    "src/patcher/hd_multires_minimap_relocation.py",
    "src/patcher/hd_multires_repairs.py",
    "src/patcher/hd_multires_minimap_bounds.py",
    "src/patcher/hd_multires_modal_widgets_return.py",
    "src/patcher/hd_multires_modal_widgets_v2.py",
    "src/patcher/hd_multires_return_frame.py",
    "src/patcher/initial_map_paint.py",
    "src/patcher/modal_widgets_all_presets_candidate.py",
    "src/patcher/owned_modal_all_presets_emit.py",
    "src/patcher/partial_tile_clip.py",
    "src/patcher/partial_tile_hooks.py",
    "src/patcher/patch_clash95_hd.py",
    "src/patcher/pe_army_extension.py",
    "src/patcher/pe_extension.py",
    "src/patcher/pe_modal_extension.py",
    "src/patcher/pe_modal_primary_extension.py",
    "src/patcher/pe_modal_primary_text_extension.py",
    "src/patcher/pe_modal_slots_extension.py",
    "src/patcher/retail_combat.py",
    "src/patcher/retail_economy.py",
    "src/patcher/retail_fixes.py",
    "src/patcher/retail_fixes_solo.py",
    "src/patcher/retail_main_menu.py",
    "src/patcher/retail_shortcuts.py",
    "src/patcher/retail_tabs.py",
    "src/patcher/complete_main_menu.py",
    "src/patcher/retail_routes.py",
    "src/patcher/retail_save.py",
    "src/world200/__init__.py",
    "src/world200/candidate.py",
    "src/world200/consumer_audit.py",
    "src/world200/generator.py",
    "src/world200/landscape.py",
    "src/world200/landscape_v4.py",
    "src/world200/live_slots.py",
    "src/world200/model.py",
    "src/world200/native_audit.py",
    "src/world200/native_costs.py",
    "src/world200/native_draw.py",
    "src/world200/native_end.py",
    "src/world200/native_memory.py",
    "src/world200/native_neighbors.py",
    "src/world200/native_planes.py",
    "src/world200/native_routes.py",
    "src/world200/native_start.py",
    "src/world200/patch_plan.py",
    "src/world200/persistence.py",
    "src/world200/publication.py",
    "src/world200/xl_candidate.py",
    "src/world200/xl_dialogs.py",
    "src/world200/xl_end.py",
    "src/world200/xl_files.py",
    "src/world200/xl_flow.py",
    "src/world200/xl_generator.py",
    "src/world200/xl_layout.py",
    "src/world200/xl_notice.py",
    "src/world200/xl_pairs.py",
    "src/world200/xl_picker.py",
    "src/world200/xl_slots.py",
    "src/world200/xl_start.py",
    "tools/build_framed_army_candidate.py",
    "tools/build_framed_candidate.py",
    "tools/build_framed_modal_candidate.py",
    "tools/build_framed_modal_primary_candidate.py",
    "tools/build_framed_modal_primary_text_candidate.py",
    "tools/build_framed_modal_slots_candidate.py",
    "tools/build_framed_modal_widgets_candidate.py",
    "tools/build_partial_tile_candidate.py",
    "tools/modal_primary_text_context.py",
    "tools/modal_widgets_context.py",
    "tools/partial_tile_trace_probe.py",
    "tools/process_hygiene_guard.py",
    "tools/run_framed_offline_tests.py",
)
DATA_FILES = ("src/launcher/resolutions.json", "src/launcher/resolution_evidence.json", "dxcfg_windowed.ini")
RESOURCE_FILES = SOURCE_FILES + DATA_FILES
_SHA = re.compile(r"[0-9a-f]{64}\Z")
MAX_SOURCE_BYTES = 4 * 1024 * 1024
MAX_INVENTORY_BYTES = 128 * 1024


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _plain_file(root: Path, relative: str) -> Path:
    pure = PurePosixPath(relative)
    if pure.is_absolute() or pure.as_posix() != relative or any(part in ("", ".", "..") for part in pure.parts):
        raise ValueError("Invalid bundled resource path: " + relative)
    path = root.joinpath(*pure.parts)
    for part in (path, *path.parents):
        if part == root:
            break
        if part.is_symlink() or getattr(part.lstat(), "st_file_attributes", 0) & 0x400:
            raise ValueError("Bundled resource aliases are forbidden: " + relative)
    if path.resolve() != path or not path.is_file() or path.stat().st_size > MAX_SOURCE_BYTES:
        raise ValueError("Bundled resource is missing, oversized or noncanonical: " + relative)
    return path


def _read(root: Path, relative: str) -> bytes:
    path = _plain_file(root, relative)
    with path.open("rb") as stream:
        data = stream.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES:
        raise ValueError("Bundled resource exceeds its read bound: " + relative)
    return data


def inventory_bytes(root: Path) -> bytes:
    """Build metadata from only the fixed public-source allowlist."""
    root = Path(root).resolve()
    resources = {relative: sha256(_read(root, relative)) for relative in RESOURCE_FILES}
    return (json.dumps({"schema": SCHEMA, "files": resources}, sort_keys=True, indent=2) + "\n").encode("utf-8")


def verify_resources(root: Path, expected_inventory_sha256: str) -> dict[str, str]:
    """Reject absent, changed or substituted resource inventories and source."""
    root = Path(root).resolve()
    if type(expected_inventory_sha256) is not str or not _SHA.fullmatch(expected_inventory_sha256):
        raise ValueError("Standalone launcher has no embedded resource identity.")
    raw = _read(root, INVENTORY_NAME)
    if len(raw) > MAX_INVENTORY_BYTES or sha256(raw) != expected_inventory_sha256:
        raise ValueError("Standalone launcher resource inventory differs from the build.")

    def unique(pairs):
        result = {}
        for name, value in pairs:
            if name in result:
                raise ValueError("Duplicate bundled resource key: " + name)
            result[name] = value
        return result

    declared = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if (type(declared) is not dict or set(declared) != {"schema", "files"}
            or declared["schema"] != SCHEMA or type(declared["files"]) is not dict
            or set(declared["files"]) != set(RESOURCE_FILES)):
        raise ValueError("Standalone launcher resource allowlist differs from the build.")
    for relative, expected in declared["files"].items():
        if type(expected) is not str or not _SHA.fullmatch(expected) or sha256(_read(root, relative)) != expected:
            raise ValueError("Standalone launcher source preflight failed: " + relative)
    return declared["files"]


# In the packaged 1080p recipe, later stages repeatedly ask this one ancestor
# to discover the same source list. Its private constructor still runs. Scope
# only the list of inputs to a single build, never the bytes or their validity.
_ROWS = "src/patcher/battle_hd_complete_castle_load_rows.py"
# The earlier steps ask this one in the same way.
_SHARED = (_ROWS, "src/patcher/battle_hd_complete_present_bounds.py")
_source_lists = ContextVar("launcher_source_lists", default=None)


@contextmanager
def checking_1080_sources():
    """Rediscover each list through its original provider before returning."""
    lists = {}
    token = _source_lists.set(lists)
    try:
        import probe_text
        with _checkout_lists(), probe_text.quick():
            yield
            for resolve, entries in tuple(lists.items()):
                if tuple(resolve().items()) != entries:
                    raise ValueError("Bundled 1080p source list changed during construction.")
    finally:
        _source_lists.reset(token)
        lists.clear()


class _CurrentFiles:
    """A checkout has no build inventory. A list must match the files as they are."""

    def __init__(self, root: Path):
        self.root = root

    def get(self, name: str) -> str:
        return sha256(_read(self.root, name))


@contextmanager
def _checkout_lists():
    """Share the source lists in a checkout exactly like the packaged launcher."""
    replaced = []
    try:
        if not getattr(sys, "frozen", False) and not any(isinstance(finder, _BundledSources) for finder in sys.meta_path):
            import bootstrap
            root = bootstrap.ensure_repo_paths()
            for relative in _SHARED:
                module = importlib.import_module(relative.removesuffix(".py").replace("/", "."))
                if not hasattr(module.source_hashes, "__wrapped__"):
                    replaced.append((module, module.source_hashes))
                    module.source_hashes = _checked_source_list(root, _CurrentFiles(root), module.source_hashes)
        yield
    finally:
        for module, original in replaced:
            module.source_hashes = original


def _checked_source_list(root, inventory, resolve):
    @wraps(resolve)
    def source_hashes():
        lists = _source_lists.get()
        if lists is None:
            return resolve()
        if resolve not in lists:
            sources = resolve()
            if (type(sources) is not dict or not sources
                    or any(name not in SOURCE_FILES or inventory.get(name) != digest
                           for name, digest in sources.items())):
                raise ValueError("1080p ancestor sources differ from the packaged inventory.")
            lists[resolve] = tuple(sources.items())

        # Re-open every file on every request. _read also rejects aliases,
        # reparse points, missing files and oversized or growing inputs.
        current = {}
        for name, expected in lists[resolve]:
            digest = sha256(_read(root, name))
            if digest != expected:
                raise ValueError("Bundled 1080p source changed during construction: " + name)
            current[name] = digest
        return current

    return source_hashes


class _RawSourceLoader(importlib.abc.Loader):
    def __init__(self, root: Path, relative: str, files: dict[str, str]):
        self.root, self.relative, self.digest = root, relative, files[relative]
        self.inventory = dict(files) if relative in _SHARED else None

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        source = _read(self.root, self.relative)
        if sha256(source) != self.digest:
            raise ImportError("Bundled source changed before import: " + self.relative)
        # Do not consume or create pyc files: source bytes and __file__ are part
        # of the candidate constructors' original authentication contract.
        exec(compile(source, str(self.root / self.relative), "exec", dont_inherit=True), module.__dict__)
        if self.relative in _SHARED:
            module.source_hashes = _checked_source_list(self.root, self.inventory, module.source_hashes)


class _BundledSources(importlib.abc.MetaPathFinder):
    def __init__(self, root: Path, files: dict[str, str]):
        self.root, self.files = root, files
        self.modules = {}
        for path in SOURCE_FILES:
            module = path.removesuffix(".py").replace("/", ".")
            if module.endswith(".__init__"):
                module = module.removesuffix(".__init__")
            self.modules[module] = path
            if path.startswith(("tools/", "src/launcher/")) and not path.endswith("/__init__.py"):
                self.modules[Path(path).stem] = path

    def find_spec(self, fullname, path=None, target=None):
        relative = self.modules.get(fullname)
        if relative is not None:
            package = relative.endswith("/__init__.py")
            return importlib.util.spec_from_file_location(fullname, self.root / relative,
                loader=_RawSourceLoader(self.root, relative, self.files),
                submodule_search_locations=[str((self.root / relative).parent)] if package else None)
        if fullname in ("src", "src.patcher", "tools"):
            spec = importlib.machinery.ModuleSpec(fullname, loader=None, is_package=True)
            spec.submodule_search_locations = [str(self.root / fullname.replace(".", "/"))]
            return spec
        if fullname.startswith(("src.", "tools.")):
            raise ModuleNotFoundError("Application module is outside the bundled source allowlist: " + fullname)
        return None


def install_source_importer(root: Path, verified_files: dict[str, str]) -> None:
    root = Path(root).resolve()
    if set(verified_files) != set(RESOURCE_FILES):
        raise ValueError("Only the complete verified resource closure can be imported.")
    for finder in sys.meta_path:
        if isinstance(finder, _BundledSources):
            if finder.root != root or finder.files != verified_files:
                raise ValueError("A different bundled source context is already active.")
            return
    sys.meta_path.insert(0, _BundledSources(root, dict(verified_files)))
