#!/usr/bin/env python3
"""Tkinter GUI for the Clash95 HD launcher.

All widget code lives here; the patch/deploy/launch logic is in ``core``.
The game starts only from the Play button handler, which is the explicit
user action that passes ``confirmed=True`` to ``core.launch_game``.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from queue import Empty, SimpleQueue
import sys
from time import localtime, monotonic, sleep, strftime
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import launcher_art as art

import core
import bootstrap
import framed
import classic
import completehd
import modalwidgets
import ini as ini_mod
import presentation
import presets
import settings as settings_mod
from src.display_plan import (BATTLE_COMPLETE_END_TURN_REVISION, BATTLE_COMPLETE_WASD_REVISIONS,
                              BATTLE_COMPLETE_NOTICES_REVISION, RETAIL_FIXES_REVISIONS, MAP_SHORTCUTS_REVISIONS,
                              AUTOSCOUT_REVISION, autoscout_stage, framed_presets,
                              is_battle_selection, is_retail_fixes_stage,
                              notices_preset_stage, retail_fixes_stage, shortcuts_preset_stage, tabs_preset_stage)


STATUS_BADGES = {
    "stable": ("Stable", art.GOOD),
    "validated": ("Validated", "#afd3e8"),
    "experimental": ("Experimental", art.GOLD),
}
EXPERIMENTAL_WARNING = (
    "This HD build is experimental. You may see display issues or crashes. "
    "The launcher creates a separate copy and keeps your original game files intact. Continue?"
)
WRAPPER_HELP = (
    "No DirectDraw wrapper (ddraw.dll) was found in the game directory.\n\n"
    "The launcher never ships or downloads DLLs. Install your preferred "
    "DirectDraw wrapper (for example dgVoodoo2 or a dxcfg-based wrapper) "
    "into your game folder so the launcher can copy it next to the patched "
    "candidate, then press Refresh."
)


TITLE = "Clash HD Launcher"
DISPLAY_MODES = {"windowed": "Windowed", "borderless": "Windowed fullscreen"}
PROFILE_NAMES = {"classic": "Classic", "framed": "Framed + minimap", "completehd": "Complete HD (experimental)",
                 "modalwidgets": "Modal widgets HD (experimental)"}
TAB_NAMES = ("Main settings", "Launcher settings", "Information", "Diagnostics")


class SkirmishDialog:
    """Keep skirmish choices separate from the normal HD profile and size."""

    COLUMNS = (("name", "Name", 150), ("day", "Day", 45), ("saved", "Saved", 125),
               ("seed", "Map seed", 90), ("layout", "Layout", 70))

    def __init__(self, app, games=()):
        self.app, self.result, self.games = app, None, {}
        top = self.window = tk.Toplevel(app.root)
        top.withdraw()
        top.title("200 × 200 skirmish")
        top.transient(app.root)
        top.resizable(False, False)
        top.bind("<Escape>", lambda _event: top.destroy())
        gap = app._px(10)
        width = sum(app._px(size) for _, _, size in self.COLUMNS)
        body = ttk.Frame(top, padding=gap * 2)
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        ttk.Label(body, text="200 × 200 tiles   ·   Complete HD 1920 × 1080",
                  style="Heading.TLabel").grid(row=0, column=0, columnspan=3, sticky="w")
        ttk.Label(body, text="Experimental skirmish    •    You vs. one computer opponent").grid(
            row=1, column=0, columnspan=3, sticky="w", pady=(gap // 2, gap))
        self.mode = tk.StringVar(top, "new")
        self.seed = tk.StringVar(top)
        self.new_radio = ttk.Radiobutton(body, text="New map", value="new", variable=self.mode)
        self.new_radio.grid(row=2, column=0, padx=(0, gap), sticky="w")
        ttk.Label(body, text="Map seed").grid(row=2, column=1, padx=(0, gap), sticky="e")
        self.seed_entry = ttk.Entry(body, textvariable=self.seed, width=15)
        self.seed_entry.grid(row=2, column=2, sticky="e")
        ttk.Label(body, text="Leave the seed blank for a random map. The same seed gives the same map again.",
                  wraplength=width).grid(row=3, column=0, columnspan=3, sticky="w", pady=(gap // 2, gap))
        self.resume_radio = ttk.Radiobutton(body, text="Resume a saved game", value="resume", variable=self.mode)
        self.resume_radio.grid(row=4, column=0, columnspan=2, sticky="w", pady=(0, gap // 2))
        self.browse = ttk.Button(body, text="Other file…", command=self._browse)
        self.browse.grid(row=4, column=2, sticky="e", pady=(0, gap // 2))
        holder = ttk.Frame(body)
        holder.grid(row=5, column=0, columnspan=3, sticky="ew")
        self.list = ttk.Treeview(holder, columns=[key for key, _, _ in self.COLUMNS], show="headings",
                                 height=6, selectmode="browse", style="Saves.Treeview")
        for key, text, size in self.COLUMNS:
            self.list.heading(key, text=text, anchor="w")
            self.list.column(key, width=app._px(size), anchor="w", stretch=key == "name")
        self.list.tag_configure("unusable", foreground="#8c959f")
        scroll = ttk.Scrollbar(holder, command=self.list.yview)
        self.list.configure(yscrollcommand=scroll.set)
        self.list.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.about = ttk.Label(body, wraplength=width)
        self.about.grid(row=6, column=0, columnspan=3, sticky="w", pady=(gap // 2, 0))
        ttk.Separator(body).grid(row=7, column=0, columnspan=3, sticky="ew", pady=gap)
        ttk.Label(body, text="Save inside the game as usual. When the game ends, its saves appear in this list. "
                  "They are separate from campaign saves.", wraplength=width).grid(
            row=8, column=0, columnspan=3, sticky="w", pady=(0, gap))
        actions = ttk.Frame(body)
        actions.grid(row=9, column=0, columnspan=3, sticky="e")
        ttk.Button(actions, text="Cancel", command=top.destroy).pack(side="left")
        self.prepare = ttk.Button(actions, text="Prepare only", command=lambda: self._choose(False))
        self.prepare.pack(side="left", padx=gap)
        self.play = ttk.Button(actions, text="Play", style="Play.TButton", command=lambda: self._choose(True))
        self.play.pack(side="left")
        for game in games:
            self._add(game, "end")
        self.mode.trace_add("write", self._sync)
        self.list.bind("<<TreeviewSelect>>", self._select)
        self.list.bind("<Double-1>", lambda event: self._choose(True) if self.list.identify_row(event.y) else None)
        # A returning player usually wants the latest game.
        self.mode.set("resume" if any(not game.problem for game in games) else "new")
        art.center_dialog(top)

    def _add(self, game, position):
        date = strftime("%Y-%m-%d %H:%M", localtime(game.saved)) if game.saved else ""
        row = self.list.insert("", position, values=(game.name, "" if game.day is None else game.day, date,
                               "" if game.seed is None else game.seed, game.layout or "Unusable"),
                               tags=("unusable",) if game.problem else ())
        self.games[row] = game
        return row

    def _game(self):
        return next((self.games[row] for row in self.list.selection()), None)

    def _select(self, _event=None):
        game = self._game()
        if game is not None and self.mode.get() != "resume":
            self.mode.set("resume")
        self._describe()

    def _sync(self, *_):
        new = self.mode.get() == "new"
        self.seed_entry.configure(state="normal" if new else "disabled")
        if new:
            self.list.selection_set(())
        elif self._game() is None:
            usable = [row for row in self.list.get_children() if not self.games[row].problem]
            if usable:
                self.list.selection_set(usable[0])
                self.list.see(usable[0])
        self._describe()

    def _describe(self):
        game = self._game()
        if game is not None:
            text = game.problem or f"File: {game.path.name}"
        elif self.games:
            text = "Choose a line to resume that game."
        else:
            text = "There are no saved 200 × 200 games yet."
        self.about.configure(text=text)

    def _browse(self):
        import large_world
        path = filedialog.askopenfilename(parent=self.window, title="Resume a 200 × 200 skirmish",
                    initialdir=str(large_world.save_folder()), filetypes=[("Clash HD saves", "*.chdsav")])
        if path:
            path = Path(path)
            row = next((row for row, game in self.games.items() if game.path == path), None)
            row = row or self._add(large_world.saved_game(path), 0)
            self.list.selection_set(row)
            self.list.see(row)
            self._select()

    def _choose(self, play):
        import large_world
        resume, game = self.mode.get() == "resume", self._game()
        try:
            if resume and game is None:
                raise ValueError("Choose a saved game in the list first, or start a new map.")
            if resume and game.problem:
                raise ValueError(game.problem)
            seed = self.seed.get().strip()
            request = large_world.request(
                clash_dir=Path(self.app.settings["clash_dir"]),
                candidates_root=Path(self.app.settings["candidates_root"]),
                scaling_mode=self.app.scaling_var.get(),
                seed=large_world.parse_seed(seed) if not resume and seed else None,
                resume_save=game.path if resume else None)
        except (ValueError, OSError) as exc:
            messagebox.showerror("Check the skirmish settings", str(exc), parent=self.window)
            return
        self.result = request, play
        self.window.destroy()

    def show(self):
        self.window.deiconify()
        self.window.grab_set()
        (self.list if self.mode.get() == "resume" else self.seed_entry).focus_set()
        self.app.root.wait_window(self.window)
        return self.result


def ask_choice(root, title: str, text: str, buttons) -> str:
    """Ask with named buttons, visible above other programs. Closing the window means the last one."""
    if root.state() == "iconic":
        root.deiconify()
    scale = float(root.tk.call("tk", "scaling")) / (96 / 72)
    gap, answer = round(10 * scale), [buttons[-1][0]]
    top = tk.Toplevel(root)
    top.withdraw()
    top.title(title)
    top.resizable(False, False)
    body = ttk.Frame(top, padding=gap * 2)
    body.pack(fill="both", expand=True)
    ttk.Label(body, text=text, wraplength=round(360 * scale), justify="left").pack(anchor="w", pady=(0, gap * 2))
    row = ttk.Frame(body)
    row.pack(anchor="e")

    def choose(key):
        answer[0] = key
        top.destroy()

    for key, label in buttons:
        button = ttk.Button(row, text=label, command=lambda key=key: choose(key))
        button.pack(side="left", padx=(gap, 0))
        button.bind("<Return>", lambda _event, key=key: choose(key))
        if key == buttons[0][0]:
            button.focus_set()
    top.bind("<Escape>", lambda _event: top.destroy())
    art.center_dialog(top)
    top.attributes("-topmost", True)
    top.deiconify()
    top.grab_set()
    root.wait_window(top)
    return answer[0]


class LauncherApp:
    # Asked once per launcher start, whichever experimental build comes first.
    experimental_warned = False
    _first_run = False

    def __init__(self, root: tk.Tk, initial_profile: str | None = None, *, initial_stage: str | None = None,
                 initial_resolution: str | None = None, initial_display_mode: str | None = None) -> None:
        self.settings, has_folder = settings_mod.load_with_folder()
        self._first_run = not has_folder
        if self._first_run and initial_profile is None:
            found = core.gog.find_installation(
                Path(self.settings["clash_dir"]), core.patch_clash95_hd.EXPECTED_SHA256)
            if found:
                self.settings["clash_dir"] = str(found)
        self.manifest = presets.load_manifest()
        self.automatic = initial_profile is None
        self.explicit_stage = initial_stage
        if self.automatic:
            size = initial_resolution or presets.hd_resolution(self.settings, self.manifest)
            initial_profile, _ = presets.hd_recipe(size)
        else:
            if initial_profile not in PROFILE_NAMES:
                raise core.LauncherError("Unknown launcher profile.")
            size = initial_resolution or settings_mod.resolution_for_profile(self.settings, initial_profile)
        if (self.automatic or initial_profile != "classic") and getattr(sys, "frozen", False) and not bootstrap.bundled_sources_verified():
            raise core.LauncherError("HD requires verified bundled sources.")
        self.root = root
        self.options = presets.hd_options(self.manifest) if self.automatic else presets.load_options(self.manifest, initial_profile)
        self.environment: core.EnvironmentReport | None = None

        self._busy = False
        self._close_requested = False
        self._plan_valid = False
        self.ui_scale = art.fit_screen(root, self.settings.get("window_geometry"))
        root.title(TITLE)
        if sys.platform == "win32" and getattr(sys, "frozen", False):
            try:
                root.iconbitmap(default=sys.executable)
            except tk.TclError:
                pass  # The title and controls still work if Tk cannot load the shell icon.
        self.style = art.theme(root, self._px)
        keys = tuple(option.key for option in self.options)
        allow_custom = self.manifest["custom_allowed"] and (self.automatic or initial_profile in ("classic", "framed"))
        custom = size not in keys
        if custom and not allow_custom:
            if initial_resolution is not None:
                raise core.LauncherError("The requested resolution is unavailable for this build.")
            size = presets.default_key(self.manifest, initial_profile)
            custom = False
        self.profile_var = tk.StringVar(value=initial_profile)
        self.resolution_var = tk.StringVar(value="custom" if custom else size)
        self.display_mode_var = tk.StringVar(value=DISPLAY_MODES[initial_display_mode or self.settings["display_mode"]])
        self._monitor_id = self.settings["monitor"]
        self._preview_monitor = None
        self._preview_timer = None
        self._build_widgets()
        for combo in (self.resolution_combo, self.home_size):
            combo.configure(values=keys + (("custom",) if allow_custom else ()))
        if custom:
            width, _, height = size.partition("x")
            self.custom_width_var.set(width)
            self.custom_height_var.set(height)
        for variable in (self.resolution_var, self.custom_width_var, self.custom_height_var, self.scaling_var):
            variable.trace_add("write", self.refresh_display_plan)
        self.display_mode_var.trace_add("write", self._display_mode_changed)
        self.root.bind("<Configure>", self._launcher_moved, add=True)
        self.root.bind("<Destroy>", self._cancel_preview, add=True)
        self._display_mode_changed()
        self.refresh_display_plan()
        self.refresh_environment()

    def _px(self, value: int) -> int:
        return round(value * self.ui_scale)

    def _draw_banner(self, event=None):
        art.decorate(self.banner, self._px, self._setup)

    def _show_home(self, folder):
        """Show the menu only for the chosen, verified installation."""
        self._setup = folder is None
        if folder != self._art_folder:
            self._art_folder = folder
            self.banner.photo = None
            self.banner.source = art.title(folder) if folder else None
        if self._setup:
            for widget in (self.play_button, self.skirmish_button, self.home_size, self.home_label):
                widget.place_forget()
            self.choose_game_button.place(relx=.5, rely=.63, y=self._px(44), anchor="center",
                                          width=self._px(265), height=self._px(48))
        else:
            self.choose_game_button.place_forget()
            for widget, x, y, w, h in (
                    (self.home_label, -299, -80, 168, 21), (self.home_size, -299, -51, 168, 32),
                    (self.skirmish_button, -109, -60, 211, 51), (self.play_button, 121, -60, 178, 51)):
                widget.place(relx=.5, rely=1, anchor="w", x=self._px(x), y=self._px(y),
                             width=self._px(w), height=self._px(h))
        self._draw_banner()

    def show_settings(self, show=True):
        if show:
            self.banner.grid_remove()
            self.details.grid()
            if self._borderless():
                self._refresh_monitors()
        else:
            self.details.grid_remove()
            self.banner.grid()
        self.settings_button.configure(text="Back to menu" if show else "Settings")

    def _pick_size(self, event):
        if self.resolution_var.get() == "custom":
            self.show_settings()
            self.notebook.select(self.tabs["Main settings"])
            self.width_input.focus_set()

    def _build_widgets(self) -> None:
        pad = self._px(8)
        self.shell = ttk.Frame(self.root, padding=pad)
        self.shell.pack(fill="both", expand=True)
        self.shell.columnconfigure(0, weight=1)
        self.shell.rowconfigure(0, weight=1)
        self._setup, self._art_folder = True, None
        self.banner = tk.Canvas(self.shell, background=art.INK, highlightthickness=0, takefocus=0)
        self.banner.photo = self.banner.source = None
        self.banner.grid(row=0, column=0, sticky="nsew")
        self.banner.bind("<Configure>", self._draw_banner)
        self.choose_game_button = ttk.Button(self.banner, text="Choose game folder…",
                                             command=self.on_choose_game, style="Play.TButton")
        self.play_button = ttk.Button(self.banner, text="Play", command=self.on_play, style="Play.TButton")
        self.skirmish_button = ttk.Button(self.banner, text="200 × 200 skirmish…",
                                          command=self.on_skirmish, style="Menu.TButton")
        self.home_label = ttk.Label(self.banner, text="RESOLUTION", foreground=art.GOLD)
        self.home_size = ttk.Combobox(self.banner, textvariable=self.resolution_var, state="readonly")
        self.home_size.bind("<<ComboboxSelected>>", self._pick_size)

        self.details = ttk.Frame(self.shell)
        self.details.grid(row=0, column=0, sticky="nsew")
        self.details.columnconfigure(0, weight=1)
        self.details.rowconfigure(1, weight=1)
        actions = ttk.Frame(self.details)
        actions.grid(row=0, column=0, sticky="ew", pady=(pad, 2*pad))
        actions.columnconfigure(0, weight=1)
        self.selection_heading = ttk.Label(actions, style="Heading.TLabel")
        self.selection_heading.grid(row=0, column=0, sticky="w", padx=(self._px(5), pad))
        self.folder_button = ttk.Button(actions, text="Open folder", command=self.on_open_folder, width=14)
        self.folder_button.grid(row=0, column=1, padx=(0, pad))
        self.prepare_button = ttk.Button(actions, text="Create HD exe", command=self.on_prepare, width=16)
        self.prepare_button.grid(row=0, column=2)
        self.notebook = ttk.Notebook(self.details)
        self.notebook.grid(row=1, column=0, sticky="nsew")
        self.tabs = {}
        for name in TAB_NAMES:
            tab = ttk.Frame(self.notebook, padding=pad)
            self.notebook.add(tab, text=name)
            self.tabs[name] = tab
        self.notebook.enable_traversal()
        self._build_main_tab()
        self._build_settings_tab()
        self._build_information_tab()
        self._build_diagnostics_tab()

        footer = ttk.Frame(self.shell)
        footer.grid(row=1, column=0, sticky="ew", pady=(pad, 0))
        footer.columnconfigure(0, weight=1)
        self.status_label = ttk.Label(footer, text="Checking installation...", wraplength=self._px(435))
        self.status_label.grid(row=0, column=0, sticky="w")
        self.activity = ttk.Frame(footer)
        self.activity.grid(row=0, column=1, padx=pad)
        self.activity_bar = ttk.Progressbar(self.activity, mode="indeterminate", length=self._px(100))
        self.activity_bar.grid(row=0, column=0, padx=(0, pad))
        self.elapsed_label = ttk.Label(self.activity, width=14)
        self.elapsed_label.grid(row=0, column=1)
        self.activity.grid_remove()
        self.settings_button = ttk.Button(footer, width=14, command=lambda: self.show_settings(
            not self.details.winfo_ismapped()))
        self.settings_button.grid(row=0, column=2, padx=(0, pad))
        ttk.Button(footer, text="Exit", command=self.on_close, width=9).grid(row=0, column=3)
        self.show_settings(False)
        self.root.bind("<Escape>", lambda _event: self.show_settings(False))

    def _build_main_tab(self) -> None:
        tab, gap = self.tabs["Main settings"], self._px(10)
        tab.columnconfigure(0, weight=1, uniform="main")
        tab.columnconfigure(1, weight=1, uniform="main")
        tab.rowconfigure(0, weight=1)
        tab.rowconfigure(1, weight=1)

        graphics = ttk.LabelFrame(tab, text="Display", padding=gap)
        graphics.grid(row=0, column=0, sticky="nsew", padx=(0, gap))
        graphics.columnconfigure(1, weight=1)
        self.resolution_combo = ttk.Combobox(graphics, textvariable=self.resolution_var, state="readonly", width=18)
        ttk.Label(graphics, text="Resolution").grid(row=0, column=0, sticky="w")
        self.resolution_combo.grid(row=0, column=1, sticky="ew", pady=self._px(3))
        ttk.Label(graphics, text="Display mode").grid(row=2, column=0, sticky="w", padx=(0, gap))
        self.display_mode_combo = ttk.Combobox(graphics, textvariable=self.display_mode_var, state="readonly",
                                               width=18, values=tuple(DISPLAY_MODES.values()))
        self.display_mode_combo.grid(row=2, column=1, sticky="ew", pady=self._px(3))
        self.monitor_label = ttk.Label(graphics, text="Monitor")
        self.monitor_label.grid(row=3, column=0, sticky="w")
        self.monitor_combo = ttk.Combobox(graphics, state="readonly", width=18, postcommand=self._refresh_monitors)
        self.monitor_combo.grid(row=3, column=1, sticky="ew", pady=self._px(3))
        self.monitor_combo.bind("<<ComboboxSelected>>", self._monitor_changed)
        self.mode_note = ttk.Label(graphics, foreground=art.GOLD)
        self.mode_note.grid(row=5, column=0, columnspan=2, sticky="w")
        scaling = self.settings.get("scaling_mode")
        if scaling not in ini_mod.VERIFIED_SCALING_MODES:
            scaling = ini_mod.DEFAULT_SCALING_MODE
        self.scaling_var = tk.StringVar(value=scaling)
        ttk.Label(graphics, text="Scaling").grid(row=4, column=0, sticky="w")
        if len(ini_mod.VERIFIED_SCALING_MODES) == 1:
            self.scale_preview = ttk.Label(graphics, text=scaling.capitalize())
            self.scale_preview.grid(row=4, column=1, sticky="w", pady=self._px(3))
        else:
            self.scaling_combo = ttk.Combobox(graphics, textvariable=self.scaling_var,
                                             values=tuple(sorted(ini_mod.VERIFIED_SCALING_MODES)), state="readonly", width=18)
            self.scaling_combo.grid(row=4, column=1, sticky="ew", pady=self._px(3))
        self.custom_row = ttk.Frame(graphics)
        self.custom_row.grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Label(self.custom_row, text="Custom size", width=12).pack(side="left")
        self.custom_width_var = tk.StringVar()
        self.custom_height_var = tk.StringVar()
        self.width_input = ttk.Entry(self.custom_row, textvariable=self.custom_width_var, width=7)
        self.width_input.pack(side="left")
        ttk.Label(self.custom_row, text=" × ").pack(side="left")
        ttk.Entry(self.custom_row, textvariable=self.custom_height_var, width=7).pack(side="left")
        self.custom_row.grid_remove()

        components = ttk.LabelFrame(tab, text="Included features", padding=gap)
        components.grid(row=0, column=1, sticky="nsew")
        self.component_list = ttk.Label(components, wraplength=self._px(295), justify="left")
        self.component_list.pack(anchor="w")
        if self.automatic:
            self.retail_fixes_var = tk.BooleanVar(value=False)
            self.autoscout_var = tk.BooleanVar(value=False)
            self.retail_toggle = ttk.Checkbutton(
                graphics, text="Gameplay and save fixes (1080p)",
                variable=self.retail_fixes_var, command=lambda: self._choose_option(self.autoscout_var))
            self.retail_toggle.grid(row=6, column=0, columnspan=2, sticky="w", pady=(self._px(5), 0))
            self.autoscout_toggle = ttk.Checkbutton(
                graphics, text="Shift bar and Autoscout (1080p)",
                variable=self.autoscout_var, command=lambda: self._choose_option(self.retail_fixes_var))
            self.autoscout_toggle.grid(row=7, column=0, columnspan=2, sticky="w")

        view = ttk.LabelFrame(tab, text="Adventure map", padding=gap)
        view.grid(row=1, column=0, sticky="nsew", padx=(0, gap), pady=(gap, 0))
        self.viewport_label = ttk.Label(view, wraplength=self._px(295))
        self.viewport_label.pack(anchor="w")
        self.display_hint = ttk.Label(view, wraplength=self._px(292))
        self.display_hint.pack(anchor="w", pady=(gap, 0))
        validation = ttk.LabelFrame(tab, text="Build status", padding=gap)
        validation.grid(row=1, column=1, sticky="nsew", pady=(gap, 0))
        self.profile_badge = ttk.Label(validation, style="Heading.TLabel")
        self.profile_badge.pack(anchor="w")
        self.validation_label = ttk.Label(validation, wraplength=self._px(295))
        self.validation_label.pack(anchor="w", pady=self._px(3))
        ttk.Button(validation, text="View diagnostics", command=lambda: self.notebook.select(self.tabs["Diagnostics"])).pack(anchor="w")

    def _build_settings_tab(self) -> None:
        tab, gap = self.tabs["Launcher settings"], self._px(8)
        folders = ttk.LabelFrame(tab, text="Local installation", padding=gap)
        folders.pack(fill="x")
        folders.columnconfigure(1, weight=1)
        self.game_dir_var = tk.StringVar(value=self.settings["clash_dir"])
        self.candidates_dir_var = tk.StringVar(value=self.settings["candidates_root"])
        for row, (label, variable) in enumerate((("Game folder:", self.game_dir_var), ("Candidates:", self.candidates_dir_var))):
            ttk.Label(folders, text=label).grid(row=row, column=0, sticky="w", padx=(0, gap), pady=gap)
            ttk.Entry(folders, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=gap)
            ttk.Button(folders, text="Browse...", command=lambda v=variable: self._browse_folder(v)).grid(
                row=row, column=2, padx=(gap, 0), pady=gap)
        self.apply_button = ttk.Button(folders, text="Apply folders", command=self.on_apply_folders)
        self.apply_button.grid(row=2, column=2, sticky="e")
        ttk.Label(tab, text="Clash HD leaves clash95.exe unchanged. Keep your HD copies outside the game and launcher folders.",
                  wraplength=self._px(650)).pack(anchor="w", pady=gap)
        ttk.Label(tab, text="The launcher remembers your resolution and scaling. Each build has its own output folder.",
                  wraplength=self._px(650)).pack(anchor="w", pady=gap)
        cleanup = ttk.LabelFrame(tab, text="Selected candidate", padding=gap)
        cleanup.pack(fill="x", pady=gap)
        ttk.Label(cleanup, text="Clean removes the generated files for the current build and resolution.", wraplength=self._px(650)).pack(anchor="w")
        self.clean_button = ttk.Button(cleanup, text="Clean candidate...", command=self.on_clean)
        self.clean_button.pack(anchor="w", pady=(gap, 0))

    def _build_information_tab(self) -> None:
        tab, gap = self.tabs["Information"], self._px(8)
        ttk.Label(tab, text=f"Clash95 HD {core.LAUNCHER_VERSION}", style="Heading.TLabel").pack(anchor="w", pady=(0, gap))
        ttk.Label(tab, text="Release candidate for the GOG Windows edition of Clash.", wraplength=self._px(650)).pack(anchor="w")
        self.profile_label = ttk.Label(tab, wraplength=self._px(650))
        self.profile_label.pack(anchor="w", pady=gap)
        ttk.Label(tab, text="Choose Play to prepare and start Clash HD. Create HD exe prepares and checks the HD copy without starting it.",
                  wraplength=self._px(650)).pack(anchor="w", pady=gap)
        ttk.Label(tab, text="Keep your original GOG installation and graphics wrapper. The launcher creates a separate HD copy. Include the version and resolution with bug reports.",
                  wraplength=self._px(650)).pack(anchor="w", pady=gap)
        ttk.Separator(tab).pack(fill="x", pady=gap)
        ttk.Label(tab, text="The title art comes from your installed copy of Clash. It is read into memory only.",
                  wraplength=self._px(650)).pack(anchor="w", pady=gap)

    def _build_diagnostics_tab(self) -> None:
        tab, gap = self.tabs["Diagnostics"], self._px(8)
        env_frame = ttk.LabelFrame(tab, text="Installation checks", padding=gap)
        env_frame.pack(fill="x")
        env_frame.columnconfigure(1, weight=1)
        self.env_labels = {}
        for row, (key, title) in enumerate((("base_exe", "GOG Clash"), ("wrapper_dll", "DirectDraw wrapper"),
                                          ("candidates_root", "Candidates folder"), ("running_processes", "Running game processes"))):
            ttk.Label(env_frame, text=title+":", width=23).grid(row=row, column=0, sticky="nw", pady=2)
            label = ttk.Label(env_frame, text="Checking...", wraplength=self._px(435))
            label.grid(row=row, column=1, sticky="w", pady=2)
            self.env_labels[key] = label
        ttk.Button(env_frame, text="Refresh", command=self.refresh_environment).grid(row=4, column=1, sticky="e")
        self.display_label = ttk.Label(tab, wraplength=self._px(650))
        self.display_label.pack(fill="x", pady=gap)
        log_frame = ttk.LabelFrame(tab, text="Activity log", padding=self._px(4))
        log_frame.pack(fill="both", expand=True)
        self.log_text = tk.Text(log_frame, height=5, state="disabled", wrap="word", font="TkTextFont",
                                background=art.PANEL, foreground=art.PAPER, borderwidth=0, highlightthickness=0)
        scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log_text.pack(fill="both", expand=True)

    def _browse_folder(self, variable) -> None:
        folder = filedialog.askdirectory(parent=self.root, initialdir=variable.get(), mustexist=True)
        if folder:
            variable.set(folder)

    def on_choose_game(self) -> None:
        """Fix a missing installation without applying unrelated edits or starting the game."""
        if self._busy:
            return
        initial = Path(self.settings["clash_dir"])
        selected = filedialog.askdirectory(parent=self.root, mustexist=True,
                                           initialdir=str(initial) if initial.is_dir() else None,
                                           title="Choose the GOG Clash folder containing clash95.exe")
        if not selected:
            return
        folder = Path(selected)
        if folder.name.casefold() == "data":
            folder = folder.parent
        if self._apply_folders(str(folder), self.settings["candidates_root"]):
            self.game_dir_var.set(str(folder))

    def on_apply_folders(self) -> None:
        self._apply_folders(self.game_dir_var.get().strip(), self.candidates_dir_var.get().strip())

    def _apply_folders(self, game: str, candidates: str) -> bool:
        try:
            if not game or not candidates:
                raise core.LauncherError("Both folder paths are required.")
            core.require_installation(Path(game))
            self._selected_plan(clash_dir=Path(game), candidates_root=Path(candidates))
            updated = dict(self.settings, clash_dir=game, candidates_root=candidates)
            settings_mod.save_settings(updated)
            self.settings = updated
            self._first_run = False
            self.refresh_display_plan()
            self.refresh_environment()
            self.log("Updated local folder settings.")
            return True
        except (core.LauncherError, presets.ManifestError, OSError) as exc:
            message = str(exc)
            if isinstance(exc.__cause__, core.gog.InstallationError):
                self.log(message)
                if not (Path(game) / core.BASE_EXE_NAME).is_file():
                    message = ("Choose the folder where you installed Clash from GOG.\n"
                               "It should contain clash95.exe and the DATA folder.")
                elif "SHA-256" in message:
                    message = ("This copy of clash95.exe does not match the supported GOG version.\n"
                               "Choose the original folder or repair the game in GOG Galaxy.")
            messagebox.showerror("Clash HD Launcher", message)
            return False

    def _set_action_state(self) -> None:
        valid = self._plan_valid and not getattr(self, "_busy", False)
        environment = getattr(self, "environment", None)
        ready = not self._first_run and (environment is None or environment.ready_to_patch)
        wrapper = environment is None or environment.wrapper_dll.passed
        self.play_button.configure(state="normal" if valid and ready and wrapper else "disabled")
        if hasattr(self, "prepare_button"):
            self.prepare_button.configure(state="normal" if valid and ready else "disabled")
        if hasattr(self, "choose_game_button"):
            self.choose_game_button.configure(state="disabled" if self._busy else "normal")
        if hasattr(self, "skirmish_button"):
            self.skirmish_button.configure(state="normal" if ready and not self._busy else "disabled")

    # -- helpers ----------------------------------------------------------

    def log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")
        self.root.update_idletasks()

    def refresh_environment(self) -> None:
        self.environment = core.check_environment(
            clash_dir=Path(self.settings["clash_dir"]), candidates_root=Path(self.settings["candidates_root"]))
        report = self.environment.to_dict()
        texts = {
            "base_exe": (
                ("Game and data verified" if report["gog_installation"]["passed"]
                 else report["gog_installation"]["error"])
                if report["base_exe"]["passed"]
                else report["base_exe"].get("error", "SHA-256 mismatch — refusing to patch")
            ),
            "wrapper_dll": (
                "found in the selected game directory"
                if report["wrapper_dll"]["passed"]
                else "missing (needed before Play)"
            ),
            "candidates_root": (
                "sufficient free space"
                if report["candidates_root"]["passed"]
                else report["candidates_root"].get("error", "low disk space")
            ),
            "running_processes": (
                "none"
                if report["running_processes"]["passed"]
                else ", ".join(sorted({str(row.get("image_name")) for row in report["running_processes"]["matches"]}))
            ),
        }
        for key, label in self.env_labels.items():
            ok = report[key]["passed"] and (key != "base_exe" or report["gog_installation"]["passed"])
            label.configure(
                text=("✓ " if ok else "✗ ") + texts[key],
                foreground=art.GOOD if ok else art.BAD,
            )
        if hasattr(self, "status_label"):
            missing = not (self.environment.base_exe.passed and self.environment.gog_installation.passed)
            selecting = missing or self._first_run
            self._show_home(None if selecting else Path(self.settings["clash_dir"]))
            for widget in (self.folder_button, self.prepare_button):
                if selecting:
                    widget.grid_remove()
                else:
                    widget.grid()
            if missing and self._first_run:
                status = "Requires the Windows version of Clash from GOG."
            elif missing:
                status = "Game missing or unrecognized. Choose the installed GOG folder."
            elif self._first_run:
                status = "GOG Clash found. Confirm the game folder to continue."
            elif not self.environment.candidates_root.passed:
                status = "Candidate folder check failed. See Diagnostics."
            elif core.running_games(self.environment.running_processes):
                status = "Clash is running: " + ", ".join(core.running_games(self.environment.running_processes)) + "."
            elif not self.environment.wrapper_dll.passed:
                status = "Missing ddraw.dll. Repair the GOG installation to enable Play."
            else:
                status = "Game verified. Play prepares HD and starts the game."
            self.status_label.configure(text=status)
            self._set_action_state()

    def _current_resolution_key(self) -> str:
        selected = self.resolution_var.get()
        if selected != "custom":
            return selected
        width_text = self.custom_width_var.get().strip()
        height_text = self.custom_height_var.get().strip()
        if not all(value.isascii() and value.isdigit() and len(value) <= 4 for value in (width_text, height_text)):
            raise core.LauncherError(
                "Custom resolution needs numeric width and height."
            )
        width, height = int(width_text), int(height_text)
        errors = presets.validate_custom_resolution(width, height, self.manifest)
        if errors:
            raise core.LauncherError(" ".join(errors))
        return f"{width}x{height}"

    def _borderless(self):
        return hasattr(self, "display_mode_var") and self.display_mode_var.get() == DISPLAY_MODES["borderless"]

    def _display_mode_changed(self, *_):
        if self._borderless():
            self.monitor_label.grid()
            self.monitor_combo.grid()
            self.mode_note.grid()
            self._refresh_monitors()
        else:
            self._cancel_preview()
            self.monitor_label.grid_remove()
            self.monitor_combo.grid_remove()
            self.mode_note.grid_remove()
            self._preview_monitor = None
            self._show_scaling()

    def _launcher_moved(self, event):
        if event.widget is self.root and self._borderless() and not self._busy:
            self._cancel_preview()
            self._preview_timer = self.root.after(180, self._refresh_preview)

    def _cancel_preview(self, event=None):
        if self._preview_timer is not None and (event is None or event.widget is self.root):
            self.root.after_cancel(self._preview_timer)
            self._preview_timer = None

    @staticmethod
    def _monitor_description(monitor, displays):
        """Distinguish generic or matching model names using the current Windows layout."""
        name = monitor.name
        if name in ("Display", "Generic PnP Monitor", "Generic Non-PnP Monitor"):
            name = ""
        if name and sum(m.name == name for m in displays) == 1:
            return name
        primary = next((m for m in displays if m.primary), None)
        if monitor.primary:
            position = "Primary"
        elif primary and monitor.bounds[2] <= primary.left:
            position = "Left"
        elif primary and monitor.left >= primary.bounds[2]:
            position = "Right"
        elif primary and monitor.bounds[3] <= primary.top:
            position = "Above"
        elif primary and monitor.top >= primary.bounds[3]:
            position = "Below"
        else:
            return name or "Display"
        return f"{position} · {name}" if name else position

    def _refresh_monitors(self):
        try:
            displays = core.monitors()
        except (core.LauncherError, OSError):
            displays = []
        choices = {"auto": "Automatic"}
        for index, monitor in enumerate(displays, 1):
            if monitor.identity and sum(m.identity == monitor.identity for m in displays) == 1:
                name = self._monitor_description(monitor, displays)
                choices[monitor.identity] = f"{index} · {monitor.size} · {name}"
        # A missing preference has its own entry so choosing Automatic is an explicit reset.
        choices.setdefault(self._monitor_id, "Unavailable · Automatic")
        self._monitor_keys = tuple(choices)
        self.monitor_combo.configure(values=tuple(choices.values()))
        self.monitor_combo.current(self._monitor_keys.index(self._monitor_id))
        self._refresh_preview()

    def _monitor_changed(self, _event):
        self._monitor_id = self._monitor_keys[self.monitor_combo.current()]
        self._refresh_preview()

    def _refresh_preview(self):
        self._cancel_preview()
        if not self._borderless() or self._busy:
            return
        try:
            self._preview_monitor = core.select_monitor(self._monitor_id, self.root.winfo_id()).monitor
        except (core.LauncherError, presentation.DisplayError, OSError):
            self._preview_monitor = None
        self._show_scaling()

    def _show_scaling(self):
        if not hasattr(self, "scale_preview"):
            return
        text = self.scaling_var.get().capitalize()
        note = "Experimental"
        monitor = self._preview_monitor
        if self._borderless() and monitor is None:
            text += " · " + ("Check display" if sys.platform == "win32" else "Windows only")
        elif monitor is not None:
            text += f" · {monitor.size}"
            try:
                size = self._current_resolution_key()
                picture = monitor.picture(size)
                text += f" · {(picture[2] - picture[0]) // presets.parse_resolution_key(size)[0]}×"
                note += " · No margins" if picture == monitor.bounds else " · Centered with black margins"
            except presentation.DisplayError:
                text += " · No fit"
                note += " · Check size before Play"
            except (core.LauncherError, presets.ManifestError):
                pass  # The resolution fields already explain incomplete custom input.
        self.scale_preview.configure(text=text)
        self.mode_note.configure(text=note)

    def _backend(self, profile=None):
        return {"classic": classic, "framed": framed, "completehd": completehd,
                "modalwidgets": modalwidgets}[profile or self.profile_var.get()]

    def _show_features(self, plan, display, info):
        renderer = plan.renderer
        battle = is_battle_selection(renderer, plan.resolution, plan.stage)
        if renderer == "classic":
            features = ["Classic adventure map", "Centered main menu", "Right-aligned minimap"]
        else:
            features = ["Framed adventure map", "Minimap viewport outline"]
        castle = plan.stage in framed.CUSTOM_RECIPES or plan.stage in framed_presets()
        shortcuts = (plan.stage in (framed.CUSTOM_STAGE, framed.TABS_CUSTOM_STAGE, framed.SHORTCUTS_CUSTOM_STAGE,
                                    notices_preset_stage(), tabs_preset_stage(), shortcuts_preset_stage())
                     or display.recipe_revision in MAP_SHORTCUTS_REVISIONS)
        if castle or shortcuts or display.recipe_revision in (
                BATTLE_COMPLETE_END_TURN_REVISION, BATTLE_COMPLETE_NOTICES_REVISION, *RETAIL_FIXES_REVISIONS):
            features[0] = "WASD or arrows to pan · E to end turn"
        elif display.recipe_revision in BATTLE_COMPLETE_WASD_REVISIONS:
            features[0] = "Scroll map with WASD or arrows"
        if shortcuts:
            features[1] = "Tab next army · Space center · N next building"
        if renderer in ("completehd", "modalwidgets") or castle:
            features.append("B build · F5 save menu · F9 load menu" if shortcuts else "Army portraits and unit controls")
            features.append("Centered castle and Barracks" if castle else "Centered menu and castle screens")
        if battle:
            features.append("Expanded tactical battles")
            if renderer == "completehd":
                features.append("Centered battle controls")
        elif castle:
            features.append("Shaded map behind the castle")
        elif renderer in ("completehd", "modalwidgets"):
            features.append("Centered battle screen")
        if castle:
            features.append("Centered Save, Load and Options")
        elif renderer == "modalwidgets":
            features.append("Barracks and dialog adjustments")

        self.component_list.configure(text="\n".join("•   " + feature for feature in features))
        title = "Clash HD" if self.automatic else PROFILE_NAMES[renderer].removesuffix(" (experimental)")
        size = plan.resolution.replace('x', ' × ')
        self.selection_heading.configure(text=f"{title}   ·   {size}")
        menu_label = size if self.resolution_var.get() == "custom" else "RESOLUTION"
        badge, color = STATUS_BADGES[info["status"]]
        self.profile_badge.configure(text=badge, foreground=color)
        if self.automatic:
            hint = "HD features adjust automatically to your resolution."
            if plan.resolution == presets.HD_DEFAULT:
                hint = "The map opens centered on your saved position, within the map edges."
            elif renderer == "classic":
                hint = "800 × 600 uses the original map layout."
            elif castle:
                hint = "Battles open over the shaded map."
        else:
            hint = "This session uses your command-line selection."
        if display.recipe_revision in RETAIL_FIXES_REVISIONS:
            menu_label = "1080p · Fixes on"
            hint = "Experimental gameplay and save fixes are enabled for this session."
        elif display.recipe_revision == AUTOSCOUT_REVISION:
            menu_label = "1080p · Autoscout"
            hint = "Select an army, hold Shift and click the compass. Scouting starts next turn."
        self.home_label.configure(text=menu_label)
        self.display_hint.configure(text=hint)
        self.profile_label.configure(text=f"{title} at {plan.resolution.replace('x', ' × ')}   ·   {badge}")
        left, top, right, bottom = display.terrain
        self.viewport_label.configure(text=f"{right-left+1} x {bottom-top+1} pixels\n"
            f"{display.full_tiles[0]} x {display.full_tiles[1]} full tiles\n"
            f"{display.coverage_tiles[0]} x {display.coverage_tiles[1]} including edges")
        if display.bounded_world_renderer:
            note = "Smaller maps fit within the frame."
        else:
            note = f"Minimum map size is {display.full_tiles[0]} × {display.full_tiles[1]} tiles."
        if info["status"] == "experimental":
            note += " " + info["status_reason"]
        self.validation_label.configure(text=note)
        if not display.map_geometry_available:
            self.viewport_label.configure(text="Map dimensions unavailable for this build.")
            self.validation_label.configure(text="Only the build selection has been checked.")

    def _choose_option(self, other) -> None:
        # These are separate experimental builds. Neither choice is saved.
        other.set(False)
        self.refresh_display_plan()

    def refresh_display_plan(self, *_args) -> None:
        if not hasattr(self, "display_label"):
            return
        self._show_scaling()
        if hasattr(self, "retail_toggle"):
            self.retail_toggle.configure(state="disabled")
            self.autoscout_toggle.configure(state="disabled")
        if hasattr(self, "custom_row"):
            if self.resolution_var.get() == "custom":
                self.custom_row.grid()
            else:
                self.custom_row.grid_remove()
        try:
            plan = self._selected_plan()
            renderer = plan.renderer
            if hasattr(self, "retail_toggle") and plan.resolution == "1920x1080":
                self.retail_toggle.configure(state="normal")
                self.autoscout_toggle.configure(state="normal")
            display = core.display_for_plan(plan)
            info = presets.resolution_info(plan.resolution, renderer=renderer, stage=plan.stage, manifest=self.manifest)
            left, top, right, bottom = display.terrain
            detail = (f"Terrain {right-left+1}x{bottom-top+1} pixels. Full tiles "
                      f"{display.full_tiles[0]}x{display.full_tiles[1]}. Tile coverage "
                      f"{display.coverage_tiles[0]}x{display.coverage_tiles[1]}. "
                      f"Current full renderer needs a world of at least {display.full_tiles[0]}x{display.full_tiles[1]} tiles.")
            if getattr(display, "bounded_world_renderer", False):
                detail = (f"Terrain {right-left+1}x{bottom-top+1} pixels. Tile coverage "
                          f"{display.coverage_tiles[0]}x{display.coverage_tiles[1]} tiles. "
                          "This experimental recipe supports maps smaller than the selected view.")
            if not display.map_geometry_available:
                detail = "Diagnostic stage: expanded map geometry is not established by this patch selection."
            if is_battle_selection(renderer, plan.resolution, plan.stage):
                columns = 20 if plan.resolution == "1920x1080" else 17
                detail = f"Battles show up to {columns} columns and seven rows."
            self.display_label.configure(text=f"Next launch: {renderer} {plan.resolution} [{info['status']}]. " + detail)
            self._plan_valid = True
            if hasattr(self, "viewport_label"):
                self._show_features(plan, display, info)
            self._set_action_state()
        except (core.LauncherError, presets.ManifestError, core.DisplayPlanError) as exc:
            self._plan_valid = False
            self.display_label.configure(text=f"Next launch unavailable: {exc}")
            if hasattr(self, "viewport_label"):
                folder_error = isinstance(exc, core.FolderError)
                self.home_label.configure(text="Check folder" if folder_error else "Check size")
                self.selection_heading.configure(text="Check the output folder" if folder_error else "Check the selected size")
                self.component_list.configure(text="")
                self.profile_label.configure(text="Open Launcher settings to change the output folder." if folder_error
                                             else "Choose a valid resolution to see the included features.")
                self.display_hint.configure(text="Check the folder in Launcher settings." if folder_error
                                            else "Select a preset or enter a valid custom size.")
                self.viewport_label.configure(text="No valid viewport selected.")
                self.profile_badge.configure(text="Unavailable", foreground=art.BAD)
                self.validation_label.configure(text=str(exc))
            self._set_action_state()

    def _selected_plan(self, *, clash_dir=None, candidates_root=None) -> core.CandidatePlan:
        resolution = self._current_resolution_key()
        if self.automatic:
            renderer, stage = presets.hd_recipe(resolution)
            if resolution == "1920x1080" and hasattr(self, "retail_fixes_var") and self.retail_fixes_var.get():
                stage = retail_fixes_stage()
            elif resolution == "1920x1080" and hasattr(self, "autoscout_var") and self.autoscout_var.get():
                stage = autoscout_stage()
            self.profile_var.set(renderer)
        else:
            stage = self.explicit_stage
        return self._backend().plan_candidate(
            resolution=resolution,
            stage=stage,
            scaling_mode=self.scaling_var.get(),
            manifest=self.manifest,
            clash_dir=clash_dir or Path(self.settings["clash_dir"]),
            candidates_root=candidates_root or Path(self.settings["candidates_root"]),
        )

    def _selected_option(self) -> presets.ResolutionOption | None:
        for option in self.options:
            if option.key == self.resolution_var.get():
                return option
        return None

    # -- actions ----------------------------------------------------------

    def _with_progress(self, operation, *, show=False):
        """Run candidate work off the Tk thread while keeping its progress on the Tk thread.

        With ``show`` the first line of every message also names the current step in the window.
        """
        messages = SimpleQueue()
        finished = tk.BooleanVar(master=self.root)
        self.root.tk.call("tk", "busy", "hold", self.root)
        try:
            started = monotonic()
            self.elapsed_label.configure(text="Elapsed 0:00")
            self.activity.grid()
            self.activity_bar.start()
            with ThreadPoolExecutor(max_workers=1) as pool:
                work = pool.submit(operation, messages.put)

                def poll():
                    # Check completion first so all messages produced before the
                    # worker returned are drained before the final status.
                    complete = work.done()
                    while True:
                        try:
                            message = messages.get_nowait()
                        except Empty:
                            break
                        self.log(message)
                        if show:
                            self.status_label.configure(text=message.partition("\n")[0])
                    if complete:
                        finished.set(True)
                    else:
                        minutes, seconds = divmod(int(monotonic() - started), 60)
                        self.elapsed_label.configure(text=f"Elapsed {minutes}:{seconds:02d}")
                        self.root.after(80, poll)

                self.root.after(0, poll)
                self.root.wait_variable(finished)
                return work.result()
        finally:
            self.activity_bar.stop()
            self.activity.grid_remove()
            self.root.tk.call("tk", "busy", "forget", self.root)

    def _prepare_deployment(self, plan, *, for_play):
        backend = self._backend(plan.renderer)
        self.status_label.configure(text=f"Preparing Clash HD at {plan.resolution}…")

        def prepare(progress):
            core.require_installation(plan.clash_dir)
            with completehd.preparation(plan):
                candidate = backend.ensure_candidate(plan, progress=progress)
                deployment = backend.deploy_runtime_files(plan, candidate, progress=progress)
                if for_play and deployment["wrapper"] == "copied" and backend is not core:
                    progress("Verifying the prepared game before launch…")
                    backend.verify_launch(plan)
            return deployment

        return self._with_progress(prepare)

    def _finish_action(self):
        self._busy = False
        if self._close_requested:
            self.on_close()
        else:
            self.refresh_display_plan()

    def _accept_experimental(self, warning: str) -> bool:
        if not self.experimental_warned:
            if not messagebox.askokcancel("Experimental build", warning):
                self.log("Cancelled the experimental build.")
                return False
            self.experimental_warned = True
        return True

    def _may_continue(self, exe: Path | None, *, play: bool) -> bool:
        """Name a running game and offer to look again.

        Only a running copy of the same file stands in the way, because its
        files cannot be replaced. Any other game leaves the choice to the player.
        """
        while True:
            busy = exe is not None and core.in_use(exe)
            games = core.running_games(self.environment.running_processes) if play else []
            if busy:
                text, more = f"{exe.name} is still running. Close this game, then choose Check again.", ()
            elif games:
                text = ("Clash is already running: " + ", ".join(games) + ".\n\nClose it and choose Check again. "
                        "Two games at the same time share the mouse and the sound.")
                more = (("go", "Start anyway"),)
            else:
                return True
            answer = ask_choice(self.root, "Clash is already running", text,
                                (("again", "Check again"), *more, ("cancel", "Cancel")))
            if answer != "again":
                return answer == "go"
            self.refresh_environment()

    def _ready_to_start(self) -> bool:
        """Start only from the front. Windows then lets the game window come to the front too.

        A preparation takes seconds or minutes, and the player may use another
        program meanwhile. A game that opens behind it would not get the mouse.
        """
        return core.launcher_in_front() or ask_choice(
            self.root, "Clash HD is ready", "The game is ready. Start it now?",
            (("go", "Start the game"), ("cancel", "Cancel"))) == "go"

    def _display_notice(self, message):
        self.log(message)
        if not self._close_requested:
            messagebox.showinfo("Windowed fullscreen", message, parent=self.root)

    def _play_monitor(self):
        if not self._borderless():
            return None
        selected = core.select_monitor(self._monitor_id, self.root.winfo_id())
        if selected.temporary:
            self._display_notice(selected.notice)
        return selected.monitor

    def _fit_for_play(self, plan, monitor):
        """Resolve this Play action without altering the controls saved on exit."""
        offer = presentation.check_fit(
            monitor, plan.resolution, manifest=self.manifest,
            profile=None if self.automatic else plan.renderer,
            stage=None if self.automatic else self.explicit_stage,
            required=("The ‘Shift bar and Autoscout’ option" if plan.stage == autoscout_stage() else
                      "The ‘Gameplay and save fixes’ option"
                      if is_retail_fixes_stage(plan.stage) else ""))
        if offer is None:
            return plan
        message = (f"{plan.resolution} cannot fit on {monitor.name} ({monitor.size}) at integer scale.\n\n"
                   + offer.describe(plan.renderer))
        if ask_choice(self.root, "Choose a resolution", message,
                      (("once", "Use once"), ("cancel", "Cancel"))) != "once":
            return None
        return self._backend(offer.profile).plan_candidate(
            resolution=offer.resolution, stage=offer.stage, scaling_mode=plan.scaling_mode,
            manifest=self.manifest, clash_dir=plan.clash_dir, candidates_root=plan.candidates_root)

    def _check_before_start(self, monitor, resolution):
        if monitor is None:
            return None
        return core.recheck_monitor(monitor, resolution, self._display_notice, self.root.winfo_id())

    def on_prepare(self) -> None:
        if self._first_run or getattr(self, "_busy", False):
            return
        self._busy = True
        self._set_action_state()
        try:
            self.refresh_environment()
            if not self.environment.ready_to_patch:
                raise core.LauncherError("Check the GOG installation and candidate folder in Diagnostics before preparing HD.")
            plan = self._selected_plan()
            if not self._may_continue(plan.candidate_exe, play=False):
                return
            info = presets.resolution_info(plan.resolution, renderer=plan.renderer, stage=plan.stage, manifest=self.manifest)
            if info["status"] == "experimental" and not self._accept_experimental(EXPERIMENTAL_WARNING):
                return
            deployment = self._prepare_deployment(plan, for_play=False)
            if self._close_requested:
                return
            status = "HD executable prepared. No game was launched."
            if deployment["wrapper"] != "copied":
                status += " Add a DirectDraw wrapper before Play."
            self.log(status)
            self.status_label.configure(text=status)
        except (core.LauncherError, presets.ManifestError, OSError) as exc:
            self.log(f"ERROR: {exc}")
            if not self._close_requested:
                self.status_label.configure(text="Preparation failed. See Diagnostics.")
                messagebox.showerror("Clash HD Launcher", str(exc))
        finally:
            self._finish_action()

    def collect_earlier(self) -> None:
        """Keep the saves of games that ended while no launcher was watching."""
        import large_world
        root = Path(self.settings["candidates_root"])
        if self._busy or self._first_run or not (root / "world200" / "sessions").is_dir():
            return
        self._busy = True
        self._set_action_state()
        try:
            found = self._with_progress(lambda log: large_world.collect_earlier(root, progress=log))
            if found.sentence():
                self.status_label.configure(text=found.sentence())
        except (ValueError, OSError) as exc:
            self.log(f"Earlier 200 × 200 games were not checked. {exc}")
        finally:
            self._finish_action()

    def on_skirmish(self) -> None:
        if self._first_run or self._busy:
            return
        import large_world
        self.collect_earlier()
        if self._close_requested:
            return
        games = ()
        self._busy = True
        try:
            games = self._with_progress(lambda log: large_world.saved_games())
        except (ValueError, OSError) as exc:
            # A new map is still possible.
            self.log(f"ERROR: {exc}")
            messagebox.showerror("200 × 200 skirmish", f"The saved games cannot be listed. {exc}")
        finally:
            self._finish_action()
        if self._close_requested:
            return
        selection = SkirmishDialog(self, games).show()
        if not selection:
            return
        request, play = selection
        self._busy = True
        self._set_action_state()
        try:
            self.refresh_environment()
            monitor = self._play_monitor() if play else None
            if monitor is not None:
                presentation.check_fit(monitor, large_world.RESOLUTION, required="World200")
            if play and not (self._accept_experimental(large_world.WARNING + " Continue?")
                             and self._may_continue(None, play=True)):
                return
            self.status_label.configure(text=f"Preparing 200 × 200 skirmish, seed {request.seed}…")
            session = self._with_progress(lambda log: large_world.prepare(request, play=play, progress=log), show=True)
            self.log(f"World200 seed {request.seed}   SHA-256 {session.candidate_sha256}")
            self.log(str(session.plan.candidate_exe))
            if not play:
                self.status_label.configure(text=f"Prepared seed {request.seed}. No game was launched.")
                return
            if self._close_requested or not self._ready_to_start():
                session.finish()
                self.status_label.configure(text="The game was not started.")
                return
            try:
                monitor = self._check_before_start(monitor, large_world.RESOLUTION)
            except (core.LauncherError, presentation.DisplayError, OSError):
                session.finish()
                raise
            session.started()
            process = core.launch_game(session.plan, confirmed=True)
            self.status_label.configure(text=f"Playing seed {request.seed}. Your saves are kept when the game ends.")
            self.log(f"Playing 200 × 200 skirmish, PID {process.pid}.")

            def finish(log):
                code = core.wait_for_game(process, monitor, large_world.RESOLUTION, log)
                log(f"Game exited with code {code}. Checking completed HD saves…")
                kept = session.collect()
                if session.finish():
                    log("Removed the finished play folder.")
                return code, kept

            code, kept = self._with_progress(finish, show=monitor is not None)
            for line in kept.lines():
                self.log(line)
            text = large_world.farewell(code, kept)
            self.status_label.configure(text=text)
            if (kept.recovered or kept.problems) and not self._close_requested:
                messagebox.showwarning("200 × 200 skirmish", "\n\n".join((text, *kept.lines())))
        except (ValueError, core.LauncherError, ImportError, OSError) as exc:
            self.log(f"ERROR: {exc}")
            if not self._close_requested:
                self.status_label.configure(text="Skirmish error. See Diagnostics.")
                messagebox.showerror("200 × 200 skirmish", str(exc))
        finally:
            self._finish_action()

    def on_play(self) -> None:
        if self._first_run or getattr(self, "_busy", False):
            return
        self._busy = True
        self.play_button.configure(state="disabled")
        if hasattr(self, "prepare_button"):
            self.prepare_button.configure(state="disabled")
        try:
            self._play_sequence()
        except (core.LauncherError, presets.ManifestError, presentation.DisplayError, OSError) as exc:
            self.log(f"ERROR: {exc}")
            if not self._close_requested:
                self.status_label.configure(text="Could not start Clash HD. See Diagnostics.")
                messagebox.showerror("Clash95 HD Launcher", str(exc))
        finally:
            self._finish_action()

    def _play_sequence(self) -> None:
        self.refresh_environment()
        assert self.environment is not None
        if not self.environment.base_exe.passed:
            raise core.LauncherError(
                "The base game executable is missing or does not match the "
                "expected SHA-256. The launcher refuses to patch unknown "
                "builds and offers no override.\n"
                f"Expected: {core.patch_clash95_hd.EXPECTED_SHA256}"
            )

        monitor = self._play_monitor()
        option = self._selected_option()
        is_experimental = self.profile_var.get() != "classic" or option is None or option.is_experimental
        # A cached menu label can outlive a resource change or a stage override.
        plan = None
        if monitor is not None:
            plan = self._fit_for_play(self._selected_plan(), monitor)
            if plan is None:
                self.status_label.configure(text="The game was not started.")
                return
            is_experimental = True
        elif not is_experimental:
            plan = self._selected_plan()
            info = presets.resolution_info(plan.resolution, renderer=plan.renderer, stage=plan.stage,
                                           scaling_mode=plan.scaling_mode, manifest=self.manifest)
            is_experimental = info["status"] == "experimental"
        if is_experimental and not self.experimental_warned:
            warning = EXPERIMENTAL_WARNING
            if not self.automatic and self.profile_var.get() != "classic":
                warning = self._backend().WARNING + " Continue?"
            if monitor is not None:
                warning = ("Windowed fullscreen is experimental. The launcher stays open in the background "
                           "and confines the mouse while the game is active.\n\n" + warning)
            if not self._accept_experimental(warning):
                return
        if plan is None:
            plan = self._selected_plan()
        if not self._may_continue(plan.candidate_exe, play=True):
            self.log("Cancelled because a game is running.")
            return
        self.log(f"Stage: {plan.stage}")
        self.log(f"Resolution: {plan.resolution}  Scaling: {plan.scaling_mode}")
        deploy = self._prepare_deployment(plan, for_play=True)
        if self._close_requested:
            return
        if deploy["wrapper"] != "copied":
            self.status_label.configure(text="DirectDraw wrapper missing. See Diagnostics.")
            messagebox.showwarning("DirectDraw wrapper missing", WRAPPER_HELP)
            self.log("Launch blocked: ddraw.dll is missing from the game folder.")
            return

        if not self._ready_to_start():
            self.status_label.configure(text="The game was not started.")
            return
        monitor = self._check_before_start(monitor, plan.resolution)
        if monitor is not None:
            self._save_settings()
        process = core.launch_game(plan, confirmed=True)
        self.log(f"Launched PID {process.pid}: {plan.candidate_exe}")
        if monitor is None:
            self.status_label.configure(text=f"Started Clash HD at {plan.resolution}.")
            self._save_settings()
            return
        self.status_label.configure(text=f"Playing {plan.resolution} in windowed fullscreen. Close to hide the launcher.")
        code = self._with_progress(lambda log: core.wait_for_game(process, monitor, plan.resolution, log), show=True)
        self.log(f"Game exited with code {code}.")
        self.status_label.configure(text="Game ended." if not code else f"Game exited with code {code}. See Diagnostics.")

    def on_open_folder(self) -> None:
        try:
            plan = self._selected_plan()
            core.open_build_folder(plan.candidate_dir)
        except (core.LauncherError, OSError) as exc:
            messagebox.showerror("Clash HD Launcher", str(exc), parent=self.root)

    def on_clean(self) -> None:
        if self._busy:
            return
        try:
            plan = self._selected_plan()
        except core.LauncherError as exc:
            messagebox.showerror("Clash95 HD Launcher", str(exc))
            return
        if not messagebox.askokcancel(
            "Clean candidates",
            f"Delete the launcher-owned folder {plan.candidate_dir}?",
        ):
            return
        removed = core.clean_candidate_dir(plan)
        self.log(f"Removed {len(removed)} candidate file(s).")

    def _save_settings(self) -> None:
        try:
            resolution = self._current_resolution_key()
        except core.LauncherError:
            resolution = None
        if resolution is not None:
            if self.automatic:
                self.settings["hd_resolution"] = resolution
            else:
                profile = self.profile_var.get()
                settings_mod.remember_selection(self.settings, profile, resolution,
                    battle=is_battle_selection(profile, resolution, self.explicit_stage))
        self.settings["scaling_mode"] = self.scaling_var.get()
        if hasattr(self, "display_mode_var"):
            self.settings["display_mode"] = "borderless" if self._borderless() else "windowed"
            self.settings["monitor"] = self._monitor_id
        try:
            self.settings["window_geometry"] = self.root.geometry()
        except tk.TclError:
            pass
        settings_mod.save_settings(self.settings)

    def on_close(self) -> None:
        if self._busy:
            # Keep the instance lock until the worker has finished its writes.
            self._close_requested = True
            self.root.withdraw()
            return
        if not self._first_run:
            self._save_settings()
        settings_mod.release_lock()
        self.root.destroy()


def tell_already_open() -> None:
    """The shortcut has no console, so a second start needs a window to say why it ends."""
    owner, window = settings_mod.lock_owner(), None
    for _ in range(10):
        # The first launcher may still be starting after a double click.
        window = core.window_of(owner, TITLE)
        if window:
            break
        sleep(0.2)
    root = tk.Tk()
    root.withdraw()
    try:
        messagebox.showinfo("Clash HD is already open", "Clash HD is already open. Click OK to see its window." if window else
            "Clash HD is already open, but its window is hidden.\n\n"
            "The launcher stays running during windowed fullscreen, a 200 × 200 game or file preparation. "
            "Your saves are kept when the game ends. Then the launcher closes by itself and you can start it again.",
            parent=root)
        if window:
            core.raise_window(window)
    finally:
        root.destroy()


def start_gui(initial_profile: str | None = None, *, initial_stage: str | None = None,
              initial_resolution: str | None = None, initial_display_mode: str | None = None) -> int:
    lock = settings_mod.lock_path()
    if not settings_mod.acquire_lock(pid_alive=lambda pid: core.wrote_file(pid, lock)):
        print("Another Clash95 HD launcher instance is already running.")
        tell_already_open()
        return 1
    try:
        root = tk.Tk()
        app = LauncherApp(root, initial_profile=initial_profile, initial_stage=initial_stage,
                          initial_resolution=initial_resolution, initial_display_mode=initial_display_mode)
        root.protocol("WM_DELETE_WINDOW", app.on_close)
        root.after(200, app.collect_earlier)
        root.mainloop()
    finally:
        settings_mod.release_lock()
    return 0


def widget_selftest() -> str:
    """Construct a hidden window and exercise progress delivery without building a candidate."""
    root = tk.Tk()
    root.withdraw()
    try:
        app = LauncherApp(root)
        app.log("selftest: widgets constructed")
        def verify_worker(progress):
            progress("selftest: background work finished")

        app._with_progress(verify_worker)
        if "selftest: background work finished" not in app.log_text.get("1.0", "end"):
            raise core.LauncherError("Launcher worker progress did not reach the window.")
    finally:
        root.destroy()
    return "ok"
