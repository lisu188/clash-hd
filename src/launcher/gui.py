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
from tkinter import filedialog, font as tkfont, messagebox, ttk

import core
import bootstrap
import framed
import classic
import completehd
import modalwidgets
import ini as ini_mod
import presets
import settings as settings_mod
from src.display_plan import castle_preset_stage, is_battle_selection, retail_fixes_stage


STATUS_BADGES = {
    "stable": ("Stable", "#1a7f37"),
    "validated": ("Validated", "#0969da"),
    "experimental": ("Experimental", "#9a6700"),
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
        self.play = ttk.Button(actions, text="Play", command=lambda: self._choose(True))
        self.play.pack(side="left")
        for game in games:
            self._add(game, "end")
        self.mode.trace_add("write", self._sync)
        self.list.bind("<<TreeviewSelect>>", self._select)
        self.list.bind("<Double-1>", lambda event: self._choose(True) if self.list.identify_row(event.y) else None)
        # A returning player usually wants the latest game.
        self.mode.set("resume" if any(not game.problem for game in games) else "new")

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
    top.update_idletasks()
    top.geometry(f"+{root.winfo_rootx() + gap * 6}+{root.winfo_rooty() + gap * 6}")
    top.attributes("-topmost", True)
    top.deiconify()
    top.grab_set()
    root.wait_window(top)
    return answer[0]


class LauncherApp:
    # Asked once per launcher start, whichever experimental build comes first.
    experimental_warned = False

    def __init__(self, root: tk.Tk, initial_profile: str | None = None, *, initial_stage: str | None = None,
                 initial_resolution: str | None = None) -> None:
        self.settings = settings_mod.load_settings()
        if initial_profile is None and not settings_mod.settings_path().exists():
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
        self.ui_scale = float(root.tk.call("tk", "scaling")) / (96 / 72)
        root.title(TITLE)
        if sys.platform == "win32" and getattr(sys, "frozen", False):
            try:
                root.iconbitmap(default=sys.executable)
            except tk.TclError:
                pass  # The title and controls still work if Tk cannot load the shell icon.
        self._configure_style()
        root.geometry(f"{self._px(730)}x{self._px(590)}")
        root.minsize(self._px(710), self._px(590))
        if self.settings.get("window_geometry"):
            try:
                root.geometry(self.settings["window_geometry"])
            except tk.TclError:
                pass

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
        self._build_widgets()
        self.resolution_combo.configure(values=keys + (("custom",) if allow_custom else ()))
        if custom:
            width, _, height = size.partition("x")
            self.custom_width_var.set(width)
            self.custom_height_var.set(height)
        for variable in (self.resolution_var, self.custom_width_var, self.custom_height_var, self.scaling_var):
            variable.trace_add("write", self.refresh_display_plan)
        self.refresh_display_plan()
        self.refresh_environment()

    def _px(self, value: int) -> int:
        return round(value * self.ui_scale)

    def _configure_style(self) -> None:
        self.style = ttk.Style(self.root)
        if sys.platform != "win32":
            self.style.theme_use("clam")
        tkfont.nametofont("TkDefaultFont").configure(size=9)
        tkfont.nametofont("TkTextFont").configure(size=9)
        self.style.configure("TFrame", background="#efefed")
        self.style.configure("TLabel", background="#efefed")
        self.style.configure("TLabelframe", background="#efefed")
        self.style.configure("TLabelframe.Label", background="#efefed")
        self.style.configure("TNotebook", background="#efefed")
        self.style.configure("TNotebook.Tab", padding=(self._px(10), self._px(4)))
        self.style.configure("TButton", padding=(self._px(6), self._px(3)))
        family = tkfont.nametofont("TkDefaultFont").actual("family")
        self.style.configure("Play.TButton", font=(family, 9, "bold"))
        self.style.configure("Heading.TLabel", font=(family, 10, "bold"))
        self.style.configure("Saves.Treeview", rowheight=self._px(21))
        self.root.configure(background="#efefed")

    def _draw_banner(self, event=None) -> None:
        canvas = self.banner
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 20 or height < 20:
            return
        canvas.delete("all")
        for y in range(height):
            t = y / max(1, height - 1)
            color = "#%02x%02x%02x" % (int(12 + 9 * t), int(43 + 27 * t), int(48 + 29 * t))
            canvas.create_line(0, y, width, y, fill=color)
        for x in range(-height, width, self._px(36)):
            canvas.create_line(x, height, x + height, 0, fill="#21565b")
            canvas.create_line(x + self._px(4), height, x + height + self._px(4), 0, fill="#19474c")
        for inset, color in ((1, "#4b3613"), (2, "#dfc478"), (4, "#8b6e35"), (6, "#dfc478"), (7, "#192c29")):
            d = self._px(inset)
            canvas.create_rectangle(d, d, width - d - 1, height - d - 1, outline=color)
        for x, y, sx, sy in ((10, 10, 1, 1), (width/self.ui_scale-10, 10, -1, 1),
                              (10, height/self.ui_scale-10, 1, -1),
                              (width/self.ui_scale-10, height/self.ui_scale-10, -1, -1)):
            points = [(x + sx*dx, y + sy*dy) for dx, dy in ((0, 0), (23, 0), (16, 6), (9, 6), (6, 9), (6, 16), (0, 23))]
            canvas.create_polygon(*(self._px(v) for point in points for v in point), fill="#a08442", outline="#e8ce88")
        family = "Times New Roman" if sys.platform == "win32" else "Liberation Serif"
        title = (family, 40, "bold")
        x, y = self._px(35), height // 2 - self._px(6)
        canvas.create_text(x+self._px(2), y+self._px(3), text="CLASH HD", font=title, fill="#101b1b", anchor="w")
        canvas.create_text(x-self._px(1), y-self._px(1), text="CLASH HD", font=title, fill="#f6e8b7", anchor="w")
        canvas.create_text(x, y, text="CLASH HD", font=title, fill="#d3b56a", anchor="w")
        canvas.create_text(x+self._px(2), height-self._px(20), text="HIGH-DEFINITION MOD FOR CLASH95",
                           font=(family, 9), fill="#e2d4a1", anchor="w")
        canvas.create_text(width-self._px(25), height//2, text="HD LAUNCHER",
                           font="TkDefaultFont", fill="#d6c58b", anchor="e")

    def _build_widgets(self) -> None:
        pad = self._px(8)
        self.shell = ttk.Frame(self.root, padding=pad)
        self.shell.pack(fill="both", expand=True)
        self.shell.columnconfigure(0, weight=1)
        self.shell.rowconfigure(2, weight=1)
        self.banner = tk.Canvas(self.shell, height=self._px(94), highlightthickness=0, takefocus=0)
        self.banner.grid(row=0, column=0, sticky="ew", pady=(0, pad))
        self.banner.bind("<Configure>", self._draw_banner)

        actions = ttk.Frame(self.shell)
        actions.grid(row=1, column=0, sticky="ew", pady=(0, pad))
        actions.columnconfigure(0, weight=1)
        self.selection_heading = ttk.Label(actions, style="Heading.TLabel")
        self.selection_heading.grid(row=0, column=0, sticky="w", padx=(self._px(5), pad))
        self.folder_button = ttk.Button(actions, text="Open folder", command=self.on_open_folder, width=14)
        self.folder_button.grid(row=0, column=1, padx=(0, pad))
        self.prepare_button = ttk.Button(actions, text="Create HD exe", command=self.on_prepare, width=16)
        self.prepare_button.grid(row=0, column=2, padx=(0, pad))
        self.play_button = ttk.Button(actions, text="Play", command=self.on_play, width=16, style="Play.TButton")
        self.play_button.grid(row=0, column=3)
        self.choose_game_button = ttk.Button(actions, text="Choose game folder…",
                                             command=self.on_choose_game)
        self.choose_game_button.grid(row=0, column=1, columnspan=2, sticky="ew", padx=(0, pad))
        self.choose_game_button.grid_remove()

        self.notebook = ttk.Notebook(self.shell)
        self.notebook.grid(row=2, column=0, sticky="nsew")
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
        footer.grid(row=3, column=0, sticky="ew", pady=(pad, 0))
        footer.columnconfigure(0, weight=1)
        self.status_label = ttk.Label(footer, text="Checking installation...", wraplength=self._px(540))
        self.status_label.grid(row=0, column=0, sticky="w")
        self.activity = ttk.Frame(footer)
        self.activity.grid(row=0, column=1, padx=pad)
        self.activity_bar = ttk.Progressbar(self.activity, mode="indeterminate", length=self._px(100))
        self.activity_bar.grid(row=0, column=0, padx=(0, pad))
        self.elapsed_label = ttk.Label(self.activity, width=14)
        self.elapsed_label.grid(row=0, column=1)
        self.activity.grid_remove()
        ttk.Button(footer, text="Exit", command=self.on_close, width=14).grid(row=0, column=2, sticky="e")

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
        ttk.Label(graphics, text="Resolution", width=12).grid(row=0, column=0, sticky="w")
        self.resolution_combo.grid(row=0, column=1, sticky="ew", pady=self._px(3))
        scaling = self.settings.get("scaling_mode")
        if scaling not in ini_mod.VERIFIED_SCALING_MODES:
            scaling = ini_mod.DEFAULT_SCALING_MODE
        self.scaling_var = tk.StringVar(value=scaling)
        ttk.Label(graphics, text="Scaling", width=12).grid(row=2, column=0, sticky="w")
        if len(ini_mod.VERIFIED_SCALING_MODES) == 1:
            ttk.Label(graphics, text=scaling.capitalize()).grid(row=2, column=1, sticky="w", pady=self._px(3))
        else:
            self.scaling_combo = ttk.Combobox(graphics, textvariable=self.scaling_var,
                                             values=tuple(sorted(ini_mod.VERIFIED_SCALING_MODES)), state="readonly", width=18)
            self.scaling_combo.grid(row=2, column=1, sticky="ew", pady=self._px(3))
        self.custom_row = ttk.Frame(graphics)
        self.custom_row.grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Label(self.custom_row, text="Custom size", width=12).pack(side="left")
        self.custom_width_var = tk.StringVar()
        self.custom_height_var = tk.StringVar()
        ttk.Entry(self.custom_row, textvariable=self.custom_width_var, width=7).pack(side="left")
        ttk.Label(self.custom_row, text=" × ").pack(side="left")
        ttk.Entry(self.custom_row, textvariable=self.custom_height_var, width=7).pack(side="left")
        self.custom_row.grid_remove()
        self.display_hint = ttk.Label(graphics, wraplength=self._px(292))
        self.display_hint.grid(row=3, column=0, columnspan=2, sticky="w", pady=(gap, 0))

        components = ttk.LabelFrame(tab, text="Included features", padding=gap)
        components.grid(row=0, column=1, sticky="nsew")
        self.component_list = ttk.Label(components, wraplength=self._px(295), justify="left")
        self.component_list.pack(anchor="w")
        if self.automatic:
            self.retail_fixes_var = tk.BooleanVar(value=False)
            self.retail_toggle = ttk.Checkbutton(
                graphics, text="Gameplay and save fixes (1080p)",
                variable=self.retail_fixes_var, command=self.refresh_display_plan)
            self.retail_toggle.grid(row=4, column=0, columnspan=2, sticky="w", pady=(self._px(5), 0))

        view = ttk.LabelFrame(tab, text="Adventure map", padding=gap)
        view.grid(row=1, column=0, sticky="nsew", padx=(0, gap), pady=(gap, 0))
        self.viewport_label = ttk.Label(view, wraplength=self._px(295))
        self.viewport_label.pack(anchor="w")
        self.skirmish_button = ttk.Button(view, text="200 × 200 skirmish…", command=self.on_skirmish)
        self.skirmish_button.pack(anchor="w", pady=(self._px(5), 0))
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
        ttk.Label(tab, text="The original clash95.exe is never overwritten. Generated candidates must live outside the game folder and the repository.",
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
        ttk.Label(tab, text="Create HD exe prepares and verifies a local candidate without starting the game. Play is the only game-launch button.",
                  wraplength=self._px(650)).pack(anchor="w", pady=gap)
        ttk.Label(tab, text="Keep your original GOG installation and graphics wrapper. The launcher creates a separate HD copy. Include the version and resolution with bug reports.",
                  wraplength=self._px(650)).pack(anchor="w", pady=gap)
        ttk.Separator(tab).pack(fill="x", pady=gap)
        ttk.Label(tab, text="The independent Clash HD project takes layout inspiration from the Heroes III HD Mod launcher. No Heroes artwork is bundled.",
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
        self.log_text = tk.Text(log_frame, height=5, state="disabled", wrap="word", font="TkTextFont", borderwidth=1, relief="sunken")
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
        selected = filedialog.askdirectory(parent=self.root, mustexist=True,
                                           title="Choose the GOG Clash folder containing clash95.exe")
        if not selected:
            return
        folder = Path(selected)
        if folder.name.casefold() == "data":
            folder = folder.parent
        try:
            core.require_installation(folder)
        except core.LauncherError:
            messagebox.showerror("Choose the GOG Clash folder",
                                 "Select the folder containing the original clash95.exe and DATA. "
                                 "If any game files are missing or changed, repair your copy through GOG.",
                                 parent=self.root)
            return
        if self._apply_folders(str(folder), self.settings["candidates_root"]):
            self.game_dir_var.set(str(folder))

    def on_apply_folders(self) -> None:
        self._apply_folders(self.game_dir_var.get().strip(), self.candidates_dir_var.get().strip())

    def _apply_folders(self, game: str, candidates: str) -> bool:
        try:
            if not game or not candidates:
                raise core.LauncherError("Both folder paths are required.")
            self._selected_plan(clash_dir=Path(game), candidates_root=Path(candidates))
            updated = dict(self.settings, clash_dir=game, candidates_root=candidates)
            settings_mod.save_settings(updated)
            self.settings = updated
            self.refresh_display_plan()
            self.refresh_environment()
            self.log("Updated local folder settings.")
            return True
        except (core.LauncherError, presets.ManifestError, OSError) as exc:
            messagebox.showerror("Clash HD Launcher", str(exc))
            return False

    def _set_action_state(self) -> None:
        valid = self._plan_valid and not getattr(self, "_busy", False)
        environment = getattr(self, "environment", None)
        ready = environment is None or environment.ready_to_patch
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
                foreground="#1a7f37" if ok else "#cf222e",
            )
        if hasattr(self, "status_label"):
            missing = not (self.environment.base_exe.passed and self.environment.gog_installation.passed)
            if missing:
                self.folder_button.grid_remove()
                self.prepare_button.grid_remove()
                self.choose_game_button.grid()
            else:
                self.choose_game_button.grid_remove()
                self.folder_button.grid()
                self.prepare_button.grid()
            if missing:
                status = "Game missing or unrecognized. Choose the GOG folder containing clash95.exe."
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

    def _backend(self):
        return {"classic": classic, "framed": framed, "completehd": completehd, "modalwidgets": modalwidgets}[self.profile_var.get()]

    def _show_features(self, plan, display, info):
        renderer = plan.renderer
        battle = is_battle_selection(renderer, plan.resolution, plan.stage)
        if renderer == "classic":
            features = ["Classic adventure map", "Centered main menu", "Right-aligned minimap"]
        else:
            features = ["Framed adventure map", "Minimap viewport outline"]
        castle = plan.stage in (framed.CUSTOM_STAGE, castle_preset_stage())
        if renderer in ("completehd", "modalwidgets") or castle:
            features.append("Army portraits and unit controls")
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
        self.selection_heading.configure(text=f"{title}   ·   {plan.resolution.replace('x', ' × ')}")
        badge, color = STATUS_BADGES[info["status"]]
        self.profile_badge.configure(text=badge, foreground=color)
        if self.automatic:
            hint = "HD features adjust automatically to your resolution."
            if plan.resolution == presets.HD_DEFAULT:
                hint = "The map opens centered on your saved position, within the map edges."
            elif renderer == "classic":
                hint = "800 × 600 uses the original map layout."
            elif renderer == "framed" and not battle:
                hint = "Custom sizes use a framed map and the original battle screen."
        else:
            hint = "This session uses your command-line selection."
        if plan.stage == retail_fixes_stage():
            hint = "Experimental gameplay and save fixes are enabled for this session."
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

    def refresh_display_plan(self, *_args) -> None:
        if not hasattr(self, "display_label"):
            return
        if hasattr(self, "retail_toggle"):
            self.retail_toggle.configure(state="disabled")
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
                self.selection_heading.configure(text="Check the output folder" if folder_error else "Check the selected size")
                self.component_list.configure(text="")
                self.profile_label.configure(text="Open Launcher settings to change the output folder." if folder_error
                                             else "Choose a valid resolution to see the included features.")
                self.display_hint.configure(text="Check the folder in Launcher settings." if folder_error
                                            else "Select a preset or enter a valid custom size.")
                self.viewport_label.configure(text="No valid viewport selected.")
                self.profile_badge.configure(text="Unavailable", foreground="#cf222e")
                self.validation_label.configure(text=str(exc))
            self._set_action_state()

    def _selected_plan(self, *, clash_dir=None, candidates_root=None) -> core.CandidatePlan:
        resolution = self._current_resolution_key()
        if self.automatic:
            renderer, stage = presets.hd_recipe(resolution)
            if resolution == "1920x1080" and hasattr(self, "retail_fixes_var") and self.retail_fixes_var.get():
                stage = retail_fixes_stage()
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
        backend = self._backend()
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

    def on_prepare(self) -> None:
        if getattr(self, "_busy", False):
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
        if self._busy or not (root / "world200" / "sessions").is_dir():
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
        if self._busy:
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
            if play and not (self._accept_experimental(large_world.WARNING + " Continue?")
                             and self._may_continue(None, play=True)):
                return
            self.status_label.configure(text=f"Preparing 200 × 200 skirmish, seed {request.seed}…")
            session = self._with_progress(lambda log: large_world.prepare(request, play=play, progress=log), show=True)
            self.log(f"World200 seed {request.seed}   SHA-256 {session.candidate_sha256}")
            self.log(str(session.plan.candidate_exe))
            if self._close_requested:
                return
            if not play:
                self.status_label.configure(text=f"Prepared seed {request.seed}. No game was launched.")
                return
            if not self._ready_to_start():
                session.finish()
                self.status_label.configure(text="The game was not started.")
                return
            session.started()
            process = core.launch_game(session.plan, confirmed=True)
            self.status_label.configure(text=f"Playing seed {request.seed}. Your saves are kept when the game ends.")
            self.log(f"Playing 200 × 200 skirmish, PID {process.pid}.")

            def finish(log):
                code = process.wait()
                log(f"Game exited with code {code}. Checking completed HD saves…")
                kept = session.collect()
                if session.finish():
                    log("Removed the finished play folder.")
                return code, kept

            code, kept = self._with_progress(finish)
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
        if getattr(self, "_busy", False):
            return
        self._busy = True
        self.play_button.configure(state="disabled")
        if hasattr(self, "prepare_button"):
            self.prepare_button.configure(state="disabled")
        try:
            self._play_sequence()
        except (core.LauncherError, presets.ManifestError, OSError) as exc:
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

        option = self._selected_option()
        is_experimental = self.profile_var.get() != "classic" or option is None or option.is_experimental
        # A cached menu label can outlive a resource change or a stage override.
        plan = None
        if not is_experimental:
            plan = self._selected_plan()
            info = presets.resolution_info(plan.resolution, renderer=plan.renderer, stage=plan.stage,
                                           scaling_mode=plan.scaling_mode, manifest=self.manifest)
            is_experimental = info["status"] == "experimental"
        if is_experimental and not self.experimental_warned:
            warning = EXPERIMENTAL_WARNING
            if not self.automatic and self.profile_var.get() != "classic":
                warning = self._backend().WARNING + " Continue?"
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
        process = core.launch_game(plan, confirmed=True)
        self.status_label.configure(text=f"Started Clash HD at {plan.resolution}.")
        self.log(f"Launched PID {process.pid}: {plan.candidate_exe}")
        self._save_settings()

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
            "The window hides when you close it during a 200 × 200 game or while files are being prepared. "
            "Your saves are kept when the game ends. Then the launcher closes by itself and you can start it again.",
            parent=root)
        if window:
            core.raise_window(window)
    finally:
        root.destroy()


def start_gui(initial_profile: str | None = None, *, initial_stage: str | None = None,
              initial_resolution: str | None = None) -> int:
    lock = settings_mod.lock_path()
    if not settings_mod.acquire_lock(pid_alive=lambda pid: core.wrote_file(pid, lock)):
        print("Another Clash95 HD launcher instance is already running.")
        tell_already_open()
        return 1
    try:
        root = tk.Tk()
        app = LauncherApp(root, initial_profile=initial_profile, initial_stage=initial_stage,
                          initial_resolution=initial_resolution)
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
