#!/usr/bin/env python3
"""Inspect indexed partial cells from one retained hd_multires_v1 framed map-idle run.

The retained frame describes its pixels. A separate original-backed IA-32 exercise
runs the installed cell, native Tile, clipped fill and memory-surface writer in
controlled fog and outside-world cases. Supply the supported normal.res to
exercise the native Tile sprite decoder on an opaque terrain tile as well.
No game process or output file is created.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import hd_multires_hidden_session as hidden
import hd_multires_qualification as qualification
import matrix_release_evidence as release
import matrix_soak_lanes as soak
from hd_layout_asset_composition import decode_sprite, resource_member
from src.patcher import hd_multires_minimap_relocation as repair
from src.patcher import partial_tile_clip as clip
from src.patcher.framed_viewport import FramedViewport
from test_hd_multires_installed_cpu import Machine


def require(condition, message):
    if not condition:
        raise ValueError(message)


def framed_layout(identity):
    require(identity["recipe_revision"] == "hd_multires_v1"
            and identity["profile"] in ("framed", "completehd", "modalwidgets"),
            "expected an authenticated framed-family hd_multires_v1 cell")
    return FramedViewport(*map(int, identity["resolution"].split("x")))


def inspect_frame(raw, view):
    layout = view.layout
    require(len(raw) == layout.width * layout.height, "incomplete indexed canvas")
    # Idle logs omit the actual minimap scale. Skip cells intersecting either
    # supported backing (2x or 4x) instead of attributing HUD pixels to terrain.
    max_map_width = min(layout.terrain.width, 4 * view.map_width + 14)
    max_map_height = min(layout.terrain.height, 4 * view.map_height + 14)
    minimap = layout.minimap_box(max_map_width, max_map_height)
    cells = []
    for cell in view.cells(partial_only=True):
        rect = cell.rect
        pixels = b"".join(raw[y * layout.width + rect.left:y * layout.width + rect.right + 1]
                          for y in range(rect.top, rect.bottom + 1))
        overlays = [name for name, box in (("possible_minimap", minimap), ("action_bar", layout.action_bar))
                    if rect.intersection(box) is not None]
        cells.append(dict(screen_cell=[cell.column, cell.row], world_cell=[cell.world_x, cell.world_y],
                          in_world=cell.in_world, rect=list(rect.as_tuple()), pixels=rect.area,
                          palette_indices=len(set(pixels)), index_one_pixels=pixels.count(1),
                          excluded_controls=overlays))
    return cells


@dataclass(frozen=True)
class TerrainTexture:
    header: bytes
    stream: bytes
    pixels: bytes


NORMAL_SHA = "cfee4443248ac36e2d19184f436dede9054d0761e50246677716d86b0bfe0f2e"
TERRAIN_SHA = "ba5438f6728189ba4a17e117a31b13ee5e11440c9367fb15951d2d1dd6796705"


def read_texture(path):
    normal = qualification.read_file(qualification.plain_path(path), 32 * 1024 * 1024)
    require(qualification.sha(normal) == NORMAL_SHA, "unsupported normal.res")
    member = resource_member(normal, "BACKGR3.S32")
    require(qualification.sha(member) == TERRAIN_SHA, "unsupported terrain sprite member")
    start, end = struct.unpack_from("<II", member)
    sprite = decode_sprite(member, 0)
    require((sprite.width, sprite.height) == (64, 64) and None not in sprite.pixels,
            "expected opaque 64x64 terrain zero")
    return TerrainTexture(member[start:start+10], member[start+10:end], bytes(sprite.pixels))


class PixelMachine(Machine):
    """Execute the installed PE with controlled game state and a bounded iterator allocator."""

    PLANE = 0x31001000
    TABLE, DESCRIPTOR, STREAM, ITERATORS = 0x32000000, 0x32001000, 0x32002000, 0x32004000

    def observe(self, cpu, pc, size, user):
        if pc == self.STOP:
            self.returned = True
            cpu.emu_stop()
        elif pc - self.delta in (0x461C00, 0x461C70):
            arg = self.reg("EAX")
            if pc - self.delta == 0x461C00:
                require(arg in (12, 24), "unexpected sprite iterator size")
                ptr = self.next_iterator
                self.next_iterator += 32
                require(self.next_iterator <= self.ITERATORS + 4096, "iterator arena exhausted")
                self.live[ptr] = arg
                self.return_model(ptr)
            else:
                require(arg in self.live, "unexpected sprite iterator release")
                del self.live[arg]
                self.return_model(0)
        elif pc in self.watched:
            self.visited.add(self.watched[pc])
            if self.watched[pc] == "sprite":
                require(self.reg("EAX") == self.SURFACE and self.reg("EDX") == self.DESCRIPTOR,
                        "native decoder received the wrong surface or sprite")

    def observe_write(self, cpu, access, address, size, value, user):
        if self.STACK <= address and address + size <= self.STACK + self.STACK_SIZE:
            return
        if size == 4 and address in (self.SURFACE + 0xB8, clip.RENDER_DEVICE_GLOBAL + self.delta):
            return
        if any(start <= address and address + size <= start + length for start, length in self.live.items()):
            return
        first = address - self.PLANE
        y, x = divmod(first, self.width)
        if not (self.rectangle.top <= y <= self.rectangle.bottom
                and self.rectangle.left <= x and x + size - 1 <= self.rectangle.right):
            raise ValueError(f"unowned write {address:#x} size={size} at {self.reg('EIP'):#x}")

    def prepare_surface(self, texture=None):
        self.plane_size = self.width * self.height
        self.cpu.mem_map(self.PLANE, (self.plane_size + 4095) // 4096 * 4096)
        self.watched = {clip.NATIVE_TARGETS[name] + self.delta: name for name in ("tile", "fill", "sprite", "minimap")}
        for name in ("fill", "sprite"):
            self.watched[self.entries[name] + self.delta] = "clipped_" + name
        self.watched[0x405EC0 + self.delta] = "sprite_lookup"
        self.texture = texture
        self.live = {}
        if texture:
            self.cpu.mem_map(self.TABLE, 0x5000)
            self.put(self.TABLE, self.DESCRIPTOR)
            self.cpu.mem_write(self.DESCRIPTOR, texture.header + struct.pack("<III", self.STREAM, 10+len(texture.stream), 0))
            self.cpu.mem_write(self.STREAM, texture.stream)
            self.glob(0x5202C0, self.TABLE)
            self.glob(0x522B38, 0, 2)
            self.glob(0x51D4B8, 0x50EF24 + self.delta)
            self.glob(0x512360, -1)
            self.glob(0x511B58, -1)
            # No units/buildings in the 100x100 occupancy table.
            self.cpu.mem_write(self.GD + 556374, b"\xff" * 20000)

    def check_cell(self, layout, column, row, *, in_world, textured=False):
        self.rectangle = layout.cell_rect(column, row)
        self.seed(world=(100, 100) if in_world else layout.full_tiles)
        # Visibility for player zero is a bitset indexed by column then row.
        self.cpu.mem_write(self.GD + 140081, bytes(1300))
        if textured:
            self.put(self.GD + 140081 + 13*column + row//8, 1 << (row%8), 1)
            self.put(self.GD + 140016, 2, 1)
            self.cpu.mem_write(self.GD + 1400*column + 14*row, struct.pack("<3H", 0, 0xFFFF, 0xFFFF))
        self.next_iterator = self.ITERATORS
        self.live.clear()
        self.put(self.SURFACE + 4, self.PLANE)
        sentinel = b"\xA7" * self.plane_size
        self.cpu.mem_write(self.PLANE, sentinel)
        expected = bytearray(sentinel)
        rect = self.rectangle
        for y in range(rect.top, rect.bottom + 1):
            start = y * self.width + rect.left
            src = (y - rect.top) * 64
            expected[start:start + rect.width] = (self.texture.pixels[src:src+rect.width] if textured
                                                   else b"\x01" * rect.width)
        sp = self.STACK + 0xC000
        registers = dict(EAX=column, EBX=row, ECX=0x11223344, EDX=0x33445566, ESI=0,
                         EDI=0x778899AA, EBP=0x778899BB, ESP=sp, EFLAGS=0x202)
        self.put(sp, self.STOP)
        for name, value in registers.items():
            self.cpu.reg_write(self.regs[name], value)
        self.returned, self.visited = False, set()
        self.cpu.emu_start(self.entries["cell"] + self.delta, self.STOP + 1, count=200000)
        require(self.returned and self.reg("ESP") == sp + 4, "cell did not return with its native stack contract")
        require(self.reg("EAX") == (1 if in_world else 2), "unexpected cell result")
        require(all(self.reg(name) == registers[name] for name in ("EBX", "ECX", "EDX", "ESI", "EDI", "EBP")),
                "cell changed caller registers")
        require(self.word(self.SURFACE + 0xB8) == clip.MEMORY_VTABLE + self.delta
                and self.word(clip.RENDER_DEVICE_GLOBAL + self.delta) == 0x12345000,
                "cell did not restore rendering state")
        callbacks = {"clipped_sprite", "sprite", "sprite_lookup", "minimap"} if textured else {"clipped_fill", "fill", "minimap"}
        if in_world:
            callbacks.add("tile")
        require(self.visited == callbacks and not self.live, "native path or iterator release differs: " + str(self.visited))
        require(self.cpu.mem_read(self.PLANE, self.plane_size) == expected, "native pixels differ from clipped oracle")
        return dict(screen_cell=[column, row], rect=list(rect.as_tuple()), inside_world=in_world,
                    compared_cell_pixels=rect.area, native_entries=sorted(self.visited))


def shape_examples(layout):
    """One cell per nonempty partial shape, including the shared corner just once."""
    examples = {}
    for cell in layout.world_view(100, 100).cells(partial_only=True):
        shape = cell.rect.width, cell.rect.height
        examples.setdefault(shape, (cell.column, cell.row))
    return tuple(examples.values())


def run_cpu(image, metadata, layout, texture=None):
    examples = shape_examples(layout)
    runs = []
    for delta in (0, 0x30000) if examples else ():
        machine = PixelMachine(image, metadata, delta=delta)
        machine.prepare_surface(texture)
        for col, row in examples:
            for case in (("fog", "outside", "terrain") if texture else ("fog", "outside")):
                inside = case != "outside"
                try:
                    result = machine.check_cell(layout, col, row, in_world=inside, textured=case == "terrain")
                    result["passed"] = True
                except (ValueError, machine.u.UcError) as err:
                    result = dict(screen_cell=[col, row], inside_world=inside, passed=False,
                                  instruction_pointer=machine.reg("EIP"), error=str(err),
                                  native_entries=sorted(machine.visited))
                runs.append(dict(rebase_delta=delta, case=case, **result))
    return runs


def inspect(session_path, texture=None):
    session_path = qualification.plain_path(session_path)
    require(session_path.name == "session-report.json", "select a completed hidden session report")
    run = session_path.parent
    session_raw = qualification.read_file(session_path, soak.MAX_SESSION_BYTES)
    session = qualification.policy.parse_evidence_json(session_raw, "hidden map-idle session")
    bundle = qualification.plain_path(Path(session["bundle"]))
    bundle_raw = qualification.read_file(bundle, 2 * 1024 * 1024)
    require(qualification.sha(bundle_raw) == session["bundle_sha256"], "session's candidate bundle hash differs")
    context = qualification.authenticate_bundle(bundle)
    identity = context["identity"]
    layout = framed_layout(identity)
    image = qualification._reference(context["artifacts"]["executable"], bundle.parent,
                                     qualification.MAX_BYTES["executable"])[1]
    meta_raw = qualification._reference(context["artifacts"]["metadata"], bundle.parent,
                                        qualification.MAX_BYTES["metadata"])[1]
    metadata = qualification.policy.parse_evidence_json(meta_raw, "authenticated partial-cell metadata")
    duration = session["duration_sec"]
    schedule = [step for lane in soak.SCHEDULE.values() for step in lane
                if step[1:] == ("map-idle", duration)]
    require(len(schedule) == 1, "expected a supported map-idle duration")
    require(session.get("route_extra") is None, "geometry observation needs ordinary map-idle, without a route extra")
    tier, route, seconds = schedule[0]
    report_ref = dict(path=str(session_path), sha256=qualification.sha(session_raw))
    log_path = run / "cdb.log"
    log_ref = dict(path=str(log_path), sha256=session["retained_log"]["sha256"])
    step = dict(tier=tier, route=route, duration_sec=seconds, session_report=report_ref, cdb_log=log_ref)
    producer = qualification.read_file(ROOT / soak.PRODUCER, 4 * 1024 * 1024)
    grade = soak._step(step, schedule[0], run, identity, release._reference_bytes, qualification.sha(producer),
                       metadata["probe_contract"]["acceptance_marker"], ROOT)
    require(not grade["notes"] and all(grade[k] for k in ("completed", "clean", "render")),
            "retained hidden map route did not replay: " + str(grade["notes"]))
    _, log_raw = release._reference_bytes(log_ref, run, "partial-cell map observations", maximum=soak.MAX_LOG_BYTES)
    log = log_raw.decode("latin-1").replace("\r\n", "\n")
    targets = hidden.TARGET.findall(log)
    require(len(targets) == 1, "expected one bound map target")
    ready = hidden.map_ready(log, identity, dict(pid=int(targets[0][0], 16)))
    require(not ready["failures"] and ready["playgame"] and ready["surface"], "map entry/readiness disagrees")
    start = ready["surface"]["route_start"]
    rows = soak.soak_log.parse_soak_log(log_raw)
    end = rows["RouteEnds"][0]
    camera = start["ScrollX"], start["ScrollY"]
    require(camera == (end["ScrollX"], end["ScrollY"]) == ready["playgame"]["scroll"],
            "map-idle entry and endpoints do not share the same camera")
    view = layout.world_view(*ready["playgame"]["map"], *camera)
    final = session["frames"][-1]
    require(final["path"].startswith("map-frame-"), "expected a retained map frame")
    frame_ref = dict(path=str(run / final["path"]), sha256=final["sha256"])
    _, pixels = release._reference_bytes(frame_ref, run, "partial-cell final frame", maximum=layout.surface.area)
    measured = inspect_frame(pixels, view)
    inherited = run_cpu(image, metadata, layout, texture)
    stage = identity["stage"].removesuffix("-validation") + "-minimap-reloc-validation"
    repaired, repair_record = repair.repair_authenticated(image, metadata, stage=stage)
    exercised = run_cpu(repaired, metadata, layout, texture)
    require(qualification.read_file(session_path, soak.MAX_SESSION_BYTES) == session_raw,
            "session report changed during partial-cell inspection")
    return dict(schema="hd_multires_partial_tile_pixels_v1", identity=identity,
                session_report=report_ref, cdb_log=log_ref, retained_frame=frame_ref,
                map_dimensions=list(ready["playgame"]["map"]), idle_camera=list(camera),
                partial_remainders=list(layout.partial_pixels), retained_partial_cells=measured,
                predecessor_cpu_cases=inherited,
                minimap_relocation_cpu=dict(stage=stage, candidate_sha256=repair_record["candidate_sha256"],
                                            cases=exercised, passed=bool(exercised) and all(c["passed"] for c in exercised)),
                cpu_texture_source=(dict(normal_sha256=NORMAL_SHA, member="GFX/BACKGR3.S32",
                                         member_sha256=TERRAIN_SHA, index=0) if texture else None),
                geometry_lane_accepted=False, promotion_ready=False,
                limits="The retained frame belongs to the v1 predecessor. Its indexed values cannot identify "
                       "their native writer. CPU cases use controlled game and sprite-table state, disabled "
                       "minimap and sentinel pixels at two image bases. A supplied terrain resource adds a "
                       "native sprite path with modeled iterator allocation.")


def compact(result):
    """Keep retained artifact hashes, numeric observations and scoped CPU results."""
    cells = result["retained_partial_cells"]
    unoccluded = [cell for cell in cells if not cell["excluded_controls"]]
    return dict(schema="hd_multires_partial_tile_observation_v1", cell=result["identity"]["cell_id"],
        predecessor_sha256=result["identity"]["candidate_sha256"],
        predecessor_source_closure_sha256=result["identity"]["source_closure_sha256"],
        minimap_only_sha256=result["minimap_relocation_cpu"]["candidate_sha256"],
        session_id=Path(result["session_report"]["path"]).parent.name,
        session_sha256=result["session_report"]["sha256"], cdb_log_sha256=result["cdb_log"]["sha256"],
        frame=Path(result["retained_frame"]["path"]).name, frame_sha256=result["retained_frame"]["sha256"],
        map_dimensions=result["map_dimensions"], idle_camera=result["idle_camera"],
        partial_remainders=result["partial_remainders"], partial_cells=len(cells),
        unoccluded_cells=len(unoccluded), unoccluded_pixels=sum(c["pixels"] for c in unoccluded),
        unoccluded_index_one_pixels=sum(c["index_one_pixels"] for c in unoccluded),
        texture=result["cpu_texture_source"],
        before=summarize(result["predecessor_cpu_cases"]), minimap_only=summarize(result["minimap_relocation_cpu"]["cases"]),
        command="python -B tools/check_hd_multires_partial_tile_pixels.py --session-report <session-report.json> "
                "--terrain-resource <normal.res> --compact",
        limits=result["limits"], geometry_lane_accepted=False)


def summarize(runs):
    results = []
    for delta in sorted({row["rebase_delta"] for row in runs}):
        subset = [row for row in runs if row["rebase_delta"] == delta]
        results.append(dict(image_base=0x400000+delta,
            passed_by_case={case: sum(row["passed"] for row in subset if row["case"] == case)
                            for case in sorted({r["case"] for r in subset})},
            cases=len(subset), failure_pcs=sorted({row["instruction_pointer"] for row in subset if not row["passed"]})))
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-report", type=Path, required=True)
    parser.add_argument("--terrain-resource", type=Path, help="supported user-supplied normal.res")
    parser.add_argument("--compact", action="store_true", help="emit numeric observations and source hashes")
    args = parser.parse_args(argv)
    try:
        result = inspect(args.session_report, read_texture(args.terrain_resource) if args.terrain_resource else None)
        print(json.dumps(compact(result) if args.compact else result, indent=2))
        if result["minimap_relocation_cpu"]["cases"] and not result["minimap_relocation_cpu"]["passed"]:
            return 1
    except (OSError, ValueError, TypeError, KeyError, ImportError) as exc:
        print(f"Partial-cell diagnostic failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
