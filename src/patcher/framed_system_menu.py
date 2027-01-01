"""Center the map menus and their controls without moving the backing surface."""

from pathlib import Path
import struct
from types import SimpleNamespace

from . import battle_hd_complete_menu_backing as backing, complete_center_menu as top
from . import complete_center_slots as slots, complete_center_save_cursor as cursor
from . import complete_center_pages as pages, complete_center_backdrop as bg
from . import complete_center_window_places as places, menu_start
from . import framed_custom as maps, pe_extension as pe

SOURCE = "src/patcher/framed_system_menu.py"
PINS = (
    (menu_start, "3a125e62d110ad38f918ef73b5583aa656d9a8467bea511aefbef2fbf401c85c"),
    (places, "680547c325077981213417e55ab34a5adeaac1a74a599e21199b03f073753327"),
    (backing, "67d2a71740984c9bf891166ccbf212de0bafde39a130cf17541746965dcca075"),
    (top, "d9f82ea7fd8c210550c10436fde2526a2cb63cf5190aa7843b43122439f6eecb"),
    (slots, "10e0a79803fa6c5e9317bf7942805eb0e3f6e0632202b12e84795162d5653537"),
    (cursor, "c7beffdde4ee769af026510445ca91a2d653e0989160b9b54a599ebcf3168fbc"),
    (pages, "fee419118ff7c09f2e6c0ec1ee99e1aa076ba636a5f2a359ef7f3b0896a20c4d"),
)
RESOURCE_CALL, RESTORE_RESOURCE, PENDING_SLOT = 0x40EC5C, 0x404A40, 0x511B64
ENCOUNTER_CALLS = (("show_encounter", 0x41C94D, pages.HIDE), ("close_encounter", 0x41CFE5, pages.SHOW))
ENCOUNTER_SIZE = (0x41C969, 0x41C993)
ENCOUNTER_SITES = {*ENCOUNTER_SIZE, *(site for _, site, _ in ENCOUNTER_CALLS)}


def sources():
    result = {SOURCE: pe._sha(Path(__file__).read_bytes())}
    for module, digest in PINS:
        path = Path(module.__file__)
        pe._identity(path.read_bytes(), digest, path.name)
        result["src/patcher/" + path.name] = digest
    return result


def _options(dx, dy):
    # The in-game sprite starts seven pixels above the center. Startup uses
    # a different background. Each slider uses an inclusive horizontal range.
    for va, op, old, delta in ((0x4514D9, "bb", 132, dx), (0x4514DE, "b9", 82, dy + 7)):
        yield va, maps._literal(op, old), maps._literal(op, old + delta), "center Options artwork"
    buttons = ((181, 233), (181, 265), (181, 297), (181, 329), (412, 243), (412, 217))
    for i, (x, y) in enumerate(buttons):
        yield (0x519410 + 53 * i, struct.pack("<II", x, y), struct.pack("<II", x + dx, y + dy + 7),
               "move Options artwork and hit rectangle together")
    for base, x, top_y, shift in ((0x518600, 323, 140, dy), (0x519380, 325, 127, dy + 7)):
        for i in range(3):
            y = top_y + 26 * i
            yield (base + 36 * i, struct.pack("<3I", x, x + 150, y),
                   struct.pack("<3I", x + dx, x + dx + 150, y + shift), "center Options slider")


def _top_bar(start, shift):
    # Map capture, dropdown and restore share physical coordinates on both
    # sides. The other helpers still use local menu sprites as their source.
    layout = SimpleNamespace(CODE=start, LIMIT=start + 256, SHIFT=shift)
    layout.coordinate_edits = maps._at(top.coordinate_edits, **vars(layout))
    rows = {va: (old, new, purpose) for va, old, new, purpose in layout.coordinate_edits()}
    at = start + backing.CODE - top.CODE
    for va, old, new, purpose in maps._at(backing.coordinate_edits, menu=layout, CODE=at)():
        if va != at:
            pe._require(rows[va][1] == old, "unexpected menu backing copy")
            old = rows[va][0]
        rows[va] = old, new, purpose
    code = rows.pop(start)[1]
    more = rows.pop(at)[1]
    pe._require(len(code) <= at - start, "menu copy adapters overlap")
    return code.ljust(at - start, b"\0") + more, [(va, *row) for va, row in rows.items()]


def emit_controls(start, layout):
    dx, dy = (layout.width - 640) // 2, (layout.height - 480) // 2
    # The menu's visible pixels span [32,599) of the native width.
    code, rows = _top_bar(start, (layout.width - 567) // 2 - 32)
    startup = SimpleNamespace(ORIGIN=(dx, dy), _code=lambda: maps._code(dx, dy),
                              _branch=maps._branch, _literal=maps._literal,
                              PADDING=maps.PADDING, CURSOR=maps.CURSOR, RESTORE=maps.RESTORE)
    rows.extend(maps._at(slots.coordinate_edits, startup=startup)())
    rows.extend(_options(dx, dy))
    # One native origin drives both rosters, the choice buttons and hit tests.
    for va, old, size in zip(ENCOUNTER_SIZE, (640, 480), (layout.width, layout.height)):
        rows.append((va, maps._literal("b8", old), maps._literal("b8", size),
                     "center Lead troops / Auto artwork and mouse bounds"))
    at = start + len(code)
    *redirects, tail = maps._at(cursor.coordinate_edits, CODE=at, LIMIT=at + cursor.LIMIT - cursor.CODE)()
    pe._require(tail[0] == at and tail[1] == bytes(len(tail[2])), "unexpected Save return adapter")
    rows.extend(redirects)
    return code + tail[2], rows


def emit_pages(start, g):
    """Use one screen origin for films, menu surfaces, text and input."""
    left, top = g.window[:2]
    size = dict(W=g.width, H=g.height)
    shift = dict(DX=left, DY=top)
    frames = dict(KEEP=(left + 200, top + 100), HARBOUR=(left + 100, top + 100),
                  FILM_FRAME=(left + 80, top + 80), FILM=(left + 100, top + 100))
    code = bytearray()
    labels = {}
    steps = maps._at(places.steps, CODE=start, LIMIT=start + 512, **shift, **frames)
    for name, at, body in steps():
        pe._require(at == start + len(code), "window step address differs")
        labels[name] = at
        code.extend(body)
    call = maps._at(places._call, STEP=labels)
    rows = [*menu_start.STARTUP,
            (0x519A00, struct.pack("<4i", 0, 0, 640, 480), struct.pack("<4i", *g.window),
             "Center full-screen films selected after startup at their original size.")]
    for emit in (places.windows, places.films):
        for purpose, edits in maps._at(emit, _call=call, **shift, **size, **frames)():
            rows.extend((*row, purpose) for row in edits)

    # Map construction replaces the 640x480 menu picture. Keep its pointer
    # in the private RW section and put it back before drawing the next page.
    # The Framed menu already handles its own shaded cursor in emit_shade.
    page_labels = {}
    for name, make, _ in pages.PARTS:
        if name != "shaded":
            page_labels[name] = start + len(code)
            code.extend(maps._at(make, SMALL=g.menu_picture, **size, **shift)(page_labels[name]))
    page = maps._at(pages.page_edits, STEP=pages.STEP | page_labels, steps=lambda: (),
                    POINTER=maps.PADDING, COPY=maps._code(left, top)[1], **size, **shift)
    for group, edits in page():
        if group != "window-pointer":
            rows.extend(edits)
    pe._require(len(code) <= 512, "page adapters exceed reserved space")
    return bytes(code), rows


def emit_shade(a, g):
    a.label("show_menu")
    a.save()
    # The caller saved its renderer in ECX, and its selected callback at
    # [ESP+8]. The call, flags and registers have since pushed 40 bytes.
    a.ref("8d85", bg.MAP_OWNER)
    a.emit("39c1")
    a.branch("0f85", "menu_done")
    a.emit("8b542430")
    for callback in bg.ACTIONS:
        a.ref("8d85", callback)
        a.emit("39c2")
        a.branch("0f84", "menu_valid")
    a.branch("e9", "menu_done")
    a.label("menu_valid")
    a.branch("e8", "valid_map")
    a.emit("85c0")
    a.branch("0f84", "menu_done")
    a.branch("e8", "shade_map")
    a.label("menu_done")
    a.emit("619d 837c240c00 c3")  # replay CMP [caller ESP+8],0

    # Lead troops / Auto draws directly to the primary surface. The original
    # routine saved its renderer at ESP+0xe4 before switching to the dialog.
    # The call, flags and registers add 40 bytes. Keep the pointer hidden.
    a.label("show_encounter")
    a.native(pages.HIDE)
    a.save()
    a.ref("8d85", bg.MAP_OWNER)
    a.emit("398424 0c010000")
    a.branch("0f85", "encounter_done")
    a.branch("e8", "valid_map")
    a.emit("85c0")
    a.branch("0f84", "encounter_done")
    a.ref("8985", g.encounter)
    a.branch("e8", "shade_map")
    a.label("encounter_done")
    a.emit("619dc3")

    # Native dismissal only restores the prompt rectangle. Republish the
    # whole current map once, after its renderer is back and before SHOW.
    a.label("close_encounter")
    a.save()
    a.ref("8d85", bg.MAP_OWNER)
    a.ref("3985", bg.RENDERER)
    a.branch("0f85", "release_encounter")
    a.branch("e8", "valid_map")
    a.emit("85c0")
    a.branch("0f84", "release_encounter")
    a.ref("3b85", g.encounter)
    a.branch("0f85", "release_encounter")
    a.emit("8b5004")
    a.ref("3b95", g.buffer)
    a.branch("0f85", "release_encounter")
    a.native(bg.PUBLISH)
    a.label("release_encounter")
    a.store(g.encounter, 0)
    a.emit("619d")
    a.native(pages.SHOW, 0xE9)

    a.label("valid_map")
    a.check(g.active, 0, "invalid_map")
    a.check(g.phase, 0, "invalid_map")
    a.check(0x532048, 0, "invalid_map")
    a.label("valid_surface")
    a.ref("8b85", bg.MAP)
    a.emit("85c0")
    a.branch("0f84", "invalid_map")
    dimensions = g.width | (g.height << 16)
    a.emit("8138")
    a.u32(dimensions)
    a.branch("0f85", "invalid_map")
    a.emit("83780400")
    a.branch("0f84", "invalid_map")
    a.ref("8d95", bg.MEMORY_VTABLE)
    a.emit("3990 b8000000")
    a.branch("0f85", "invalid_map")
    a.ref("81bd", bg.PRIMARY)
    a.u32(dimensions)
    a.branch("0f85", "invalid_map")
    a.check(bg.PRIMARY + 0xD4, 8, "invalid_map")
    a.emit("c3")
    a.label("invalid_map")
    a.emit("31c0c3")

    a.label("shade_map")
    a.store(g.active, 2)
    a.snapshot()
    a.ref("8db5", g.source)
    a.branch("e8", "translate")
    a.ref("8db5", g.shaded)
    a.ref("8bbd", g.buffer)
    a.copy(g.pixels)
    a.ref("8b85", g.header)
    a.branch("e8", "menu_publish")
    a.emit("fc")
    a.restore()
    a.store(g.ready, 0)
    a.store(g.active, 0)
    a.emit("c3")
    a.label("menu_publish")
    a.code.extend(pages.show_shaded(a.address("menu_publish")))


def emit_return(a, g):
    # The resource handoff restores the real renderer after the callback.
    # A successful Load schedules another map and must not repaint the old one.
    a.label("resume_map")
    a.native(RESTORE_RESOURCE)
    a.save()
    a.check(g.phase, 0, "return_done")
    a.check(g.active, 0, "return_done")
    a.ref("8d85", bg.MAP_OWNER)
    a.ref("3985", bg.RENDERER)
    a.branch("0f85", "return_done")
    a.emit("8b542430")
    for callback in bg.ACTIONS:
        a.ref("8d85", callback)
        a.emit("39c2")
        a.branch("0f84", "return_load" if callback == bg.ACTIONS[1] else "return_paint")
    a.branch("e9", "return_done")
    a.label("return_load")
    a.check(PENDING_SLOT, 255, "return_done")  # sign-extended -1, cancelled Load
    a.label("return_paint")
    a.ref("8b85", pages.VISIBLE)
    a.emit("50")
    a.ref("8d85", pages.MOUSE)
    a.native(pages.HIDE)
    a.emit("b801000000")
    a.native(maps.controls.REPAINT)
    a.check(0x526EF4, 0, "return_caption")
    a.branch("e9", "return_cursor")
    a.label("return_caption")
    a.native(maps.controls.CONTINUE)
    a.label("return_cursor")
    a.emit("59 85c9")
    a.branch("0f84", "return_done")
    a.ref("8d85", pages.MOUSE)
    a.native(pages.SHOW)
    a.label("return_done")
    a.emit("619dc3")
