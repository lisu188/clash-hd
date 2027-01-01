"""Launcher decoration. The player's verified title picture stays in memory."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
import struct
import sys
import tkinter as tk
from tkinter import font, ttk

# One PCX member of the supported GOG archive. Pin the slice again after
# installation verification, before decoding. Never unpack files on disk.
_TITLE = (3_609_745, 235_075, "c822111336fa7c41dc211cd4c748113e457f30a835fe70d3105e8dc4d37c6d61")
SERIF = "Georgia" if sys.platform == "win32" else "Liberation Serif"
INK, PANEL, PAPER, GOLD = "#12171b", "#21282d", "#f2e7cb", "#e7bf73"
GOOD, BAD = "#aad39d", "#ffae91"


def title(folder: Path) -> tuple[bytes, tuple[bytes, ...]] | None:
    position, length, digest = _TITLE
    try:
        with (folder / "DATA" / "GFX3.RES").open("rb") as stream:
            stream.seek(position)
            data = stream.read(length)
        if len(data) == length and hashlib.sha256(data).hexdigest() == digest:
            return _decode(data)
    except (OSError, ValueError):
        pass
    return None


def _decode(data):
    """Only the fixed, single-plane 640 × 480 indexed title is supported."""
    if (len(data) < 897 or data[:4] != b"\x0a\x05\x01\x08"
            or struct.unpack_from("<4H", data, 4) != (0, 0, 639, 479)
            or struct.unpack_from("<BH", data, 65) != (1, 640) or data[-769] != 12):
        raise ValueError("Unexpected title format")
    pixels = bytearray()
    runs = iter(data[128:-769])
    for code in runs:
        if code < 192:
            pixels.append(code)
        else:
            count, index = code & 63, next(runs, None)
            if not count or index is None:
                raise ValueError("Incomplete title run")
            pixels.extend(bytes((index,)) * count)
        if len(pixels) > 640 * 480:
            raise ValueError("Title exceeds its display area")
    if len(pixels) != 640 * 480:
        raise ValueError("Incomplete title")
    return bytes(pixels), tuple(data[i:i+3] for i in range(len(data) - 768, len(data), 3))


def _picture(master, source, width, height):
    # Nearest-neighbour sampling keeps the game's original palette. Build
    # only the visible rows, with no image library or temporary files.
    pixels, colors = source
    columns = [640*x // width for x in range(width)]
    rows = []
    previous = -1
    for y in range(height):
        row = 640 * (640*y // width)
        if row != previous:
            line = b"".join(colors[pixels[row + x]] for x in columns)
            previous = row
        rows.append(line)
    header = f"P6\n{width} {height}\n255\n".encode("ascii")
    return tk.PhotoImage(master=master, format="PPM", data=header + b"".join(rows))


def fit_screen(root, saved):
    """Keep the footer reachable after a DPI change or monitor removal."""
    native = float(root.tk.call("tk", "scaling")) * .75
    # Leave space for the title bar and desktop panel in screen pixels.
    width = root.winfo_screenwidth() - round(24 * native)
    height = root.winfo_screenheight() - round(84 * native)
    scale = min(native, max(.8, min(width / 730, height / 590)))
    if scale < native:
        root.tk.call("tk", "scaling", scale / .75)
    w, h = round(730 * scale), round(590 * scale)
    minimum = round(710 * scale)
    root.minsize(minimum, h)
    match = re.fullmatch(r"(\d{1,5})x(\d{1,5})\+(\d{1,5})\+(\d{1,5})", saved) if isinstance(saved, str) else None
    if match:
        sw, sh, x, y = map(int, match.groups())
        if minimum <= sw <= width - x and h <= sh <= height - y:
            root.geometry(saved)
            return scale
    x = max(0, (root.winfo_screenwidth() - w) // 2)
    y = max(0, (height - h) // 2)
    root.geometry(f"{w}x{h}+{x}+{y}")
    return scale


def center_dialog(top):
    """Align the skirmish and confirmation windows with the launcher."""
    top.update_idletasks()
    root = top.master
    x = root.winfo_x() + (root.winfo_width() - top.winfo_reqwidth()) // 2
    y = root.winfo_y() + (root.winfo_height() - top.winfo_reqheight()) // 2
    top.geometry(f"+{max(0, x)}+{max(0, y)}")


def theme(root, px):
    style = ttk.Style(root)
    style.theme_use("clam")
    root.configure(background=INK)
    for name in ("TkDefaultFont", "TkTextFont"):
        font.nametofont(name).configure(family="Segoe UI" if sys.platform == "win32" else "Liberation Sans", size=9)
    style.configure(".", background=INK, foreground=PAPER, troughcolor=INK, fieldbackground=PANEL,
                    bordercolor="#6c5735", darkcolor="#0b1014", lightcolor="#453f32",
                    selectbackground="#664128", selectforeground="#fff0d0", arrowcolor=GOLD)
    style.configure("TNotebook.Tab", padding=(px(10), px(4)), background=PANEL)
    style.map("TNotebook.Tab", background=[("selected", "#594229"), ("active", "#3c3630")],
              foreground=[("selected", "#fff2bc")])
    style.configure("TLabelframe.Label", foreground=GOLD, font=(SERIF, 10, "bold"))
    style.configure("Heading.TLabel", foreground=GOLD, font=(SERIF, 11, "bold"))
    style.configure("Saves.Treeview", rowheight=px(21), background=PANEL)
    style.configure("Treeview.Heading", foreground=GOLD, background="#343536")
    style.map("Treeview.Heading", background=[("active", "#554b38")])
    style.configure("TRadiobutton", indicatorbackground=PANEL)
    style.map("TRadiobutton", indicatorbackground=[("selected", GOLD)])
    style.map("TCheckbutton", background=[("disabled", INK), ("active", PANEL)],
              foreground=[("disabled", "#aaa291"), ("active", PAPER)],
              indicatorbackground=[("disabled", PANEL), ("selected", GOLD)])
    style.map("Treeview", background=[("selected", "#68442d")], foreground=[("selected", PAPER)])
    for name in ("TCombobox", "TEntry", "TRadiobutton"):
        style.map(name, fieldbackground=[("readonly", PANEL), ("disabled", INK)],
                  foreground=[("disabled", "#999183"), ("readonly", PAPER)],
                  background=[("active", "#453f32")])
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", PAPER)
    root.option_add("*TCombobox*Listbox.selectBackground", "#674527")
    root.option_add("*TCombobox*Listbox.selectForeground", "#fff2bc")
    for name, normal, hover, pressed, size in (
            ("TButton", "#303639", "#464849", "#23292b", 0),
            ("Menu.TButton", "#353432", "#554b38", "#2d2822", 11),
            ("Play.TButton", "#872e22", "#a53b28", "#601d19", 14)):
        style.configure(name, padding=(px(6), px(3)), background=normal, foreground=PAPER)
        if size:
            style.configure(name, font=(SERIF, size, "bold"), borderwidth=px(2),
                            foreground="#fff0bb", lightcolor="#bc9458", bordercolor="#d3a758")
        style.map(name, background=[("disabled", "#25292b"), ("pressed", pressed), ("active", hover)],
                  foreground=[("disabled", "#918977"), ("active", "#fff5d5")],
                  bordercolor=[("focus", "#fff1b5"), ("disabled", "#605743")])
    return style


def frame(canvas, box, fill=""):
    """Brass inlay with a black keyline and four inset rivets."""
    l, t, r, b = box
    for i, color in enumerate(("#0c0b09", "#cfab66", "#7d542d", "#3b281c", "#b28c52")):
        canvas.create_rectangle(l+i, t+i, r-i, b-i, outline=color, fill=fill if i == 0 else "")
    for x in (l+9, r-9):
        for y in (t+9, b-9):
            canvas.create_oval(x-3, y-3, x+3, y+3, fill="#876038", outline="#100f0f")
            canvas.create_line(x-1, y-1, x+1, y-1, fill="#ffe2a0")


def _horizon(c, w, h):
    """Original, resource-free evening skyline for the folder chooser."""
    for i in range(96):
        mix = min(1.0, i / 69)
        color = "#%02x%02x%02x" % tuple(round(a + (b-a)*mix) for a, b in
                                          ((15, 173), (27, 105), (44, 60)))
        c.create_rectangle(0, i*h//96, w, (i+1)*h//96, outline="", fill=color)
    for i in range(53):
        x, y = (i*37 % 101)*w//101, ((i*97+11) % 103)*h//286
        c.create_line(x, y, x+2, y, fill="#c6b598")
    for j, shade in enumerate(("#684c43", "#403840", "#262837")):
        ridge = [(i*w/36, h*(.51+.068*j-.13*((i*13+i*i*7+5*j) % 19)/19)) for i in range(37)]
        c.create_polygon(0, h, *[z for p in ridge for z in p], w, h, fill=shade)
    for x, y, radius in ((.04, .36, .03), (.10, .28, .035), (.168, .39, .027),
                         (.80, .41, .02), (.86, .32, .03), (.94, .24, .04)):
        x, y, r = round(x*w), round(y*h), max(1, round(radius*min(w, h*4/3)))
        c.create_rectangle(x-r, y, x+r, h, fill=INK, outline="")
        c.create_polygon(x-r-5, y, x, y-r*2, x+r+5, y, fill=INK)
        c.create_rectangle(x, y-r*2-12, x+1, y-r*2+4, fill=INK, outline="")
        c.create_polygon(x, y-r*2-12, x+17, y-r*2-7, x, y-r*2-4, fill="#882f20")
        for a in (-r//2, r//2):
            for level in range(y+r//3, int(h*.5), r):
                c.create_rectangle(x+a, level, x+a+2, level+6, fill=GOLD, outline="")
    horizon = round(h*.54)
    tooth = max(6, w // 56)
    c.create_rectangle(0, horizon, w, h, fill=INK, outline="")
    for left in range(0, w, 2*tooth):
        c.create_rectangle(left, horizon-tooth, left+tooth, horizon, fill=INK, outline="")


def decorate(c, px, setup):
    w, h = c.winfo_width(), c.winfo_height()
    if w < 32 or h < 32:
        return
    c.delete("all")
    x = w // 2
    if c.source is None:
        _horizon(c, w, h)
        for offset, color in ((3, "#0b1115"), (0, "#ffe4a0")):
            c.create_text(x, h*.22+px(offset), text="CLASH HD", fill=color, font=(SERIF, 34, "bold"))
        c.create_text(x, h*.315, text="GOG  •  WINDOWS EDITION", fill=PAPER, font=(SERIF, 10))
        for sign in (-1, 1):
            y = int(h*.315)
            c.create_line(x+sign*px(101), y, x+sign*px(148), y, fill="#bc8d4c")
            end = x+sign*px(151)
            c.create_polygon(end-px(4), y, end, y-px(3), end+px(4), y, end, y+px(3), fill=GOLD)
    else:
        width = min(w-10, (h-10)*4//3, 2048)
        height = width*3//4
        if c.photo is None or c.photo.width() != width:
            c.photo = _picture(c, c.source, width, height)
        top = (h-height)//2
        c.create_image(x, top, anchor="n", image=c.photo)
        y = top + round(width*.126)
        for d, color in ((2, INK), (1, GOLD), (0, "#802b20")):
            a, b = px(35)+d, px(14)+d
            c.create_polygon(x-a, y-b, x+a, y-b, x+a-5, y+b, x, y+b+px(7),
                             x-a+5, y+b, fill=color)
        c.create_text(x, y, text="HD", font=(SERIF, 15, "bold"), fill="#ffe2a3")
        for sign in (-1, 1):
            c.create_oval(x+sign*px(25)-2, y-2, x+sign*px(25)+2, y+2, fill=GOLD, outline="#60211a")
    frame(c, (0, 0, w-1, h-1))
    if setup:
        y = round(h*.63)
        frame(c, (x-px(235), y-px(100), x+px(235), y+px(100)), INK)
        c.create_text(x, y-px(63), text="Find your game", tags="heading", fill=GOLD, font=(SERIF, 18, "bold"))
        c.create_text(x, y-px(19), justify="center", fill=PAPER, font="TkDefaultFont",
                      width=px(418), tags="instructions",
                      text="Select the Clash folder with clash95.exe and DATA.\n"
                           "We’ll remember it and keep your originals intact.")
    else:
        frame(c, (x-px(322), h-px(104), x+px(322), h-px(16)), INK)
