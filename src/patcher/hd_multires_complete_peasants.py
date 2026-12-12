"""Center the Peasants dialog's original DirectDraw controls and quantities."""
from __future__ import annotations

import struct

from . import framed_modal_canvas as canvas
from . import hd_multires_complete_primary as primary

pe, clip = primary.pe, primary.clip
PROFILE = primary.PROFILE
RESOLUTIONS = primary.RESOLUTIONS
SOURCE = "src/patcher/hd_multires_complete_peasants.py"
REVISION = "hd_multires_complete_peasants_v1"
STAGE = primary.STAGE.removesuffix("-validation") + "-peasants-validation"
GROUP = "owned-peasants-primary-controls"
TABLE = 0x514840
ORIGINS = ((174,173), (174,206), (459,270), (459,323), (513,331),
           (513,365), (513,247), (513,281), (42,426), (505,426))
TEXT_CALLS = (0x42A7EA, 0x42A8FD, 0x42A97D, 0x42AAE1, 0x42AB3C,
              0x42B204, 0x42B22C, 0x42B292, 0x42B321)
RECT_CALLS = (0x42A79B, 0x42A8DB, 0x42A95B, 0x42AAAD, 0x42AB0E, 0x42B25E, 0x42B2EE)
ENTER, EXIT, BADGE = 0x42B1B6, 0x42B393, 0x42A862
SPELLS = ((0x42A760, 0x42B3E6, "dc4bf237110cdc641d8fc10c984e4503414b6e9709ca13416ce4388926b403cb"),
          (TABLE, TABLE+534, "41911c4db556ec99596f154b6b6f6204799a7354fc7f02bb7f709580136dcbc9"))


def stage(profile=PROFILE):
    primary.stage(profile)
    return STAGE


def source_hashes(profile=PROFILE):
    return dict(sorted((primary.source_hashes(profile) | {SOURCE: pe._sha(primary.issuer._read(SOURCE))}).items()))


def _emit(base, owner, width, height):
    dx, dy = (width-640)//2, (height-480)//2
    active = owner["modal_entry_vas"]["is_active"]
    state = owner["state_va"]
    a = clip._Assembler(base)

    def transfer(op, target, purpose):
        a.emit(op)
        pos = len(a.code)
        a.relocations.append(clip.Relocation(pos, "rel32", target, purpose))
        a.u32(target - base - pos - 4)

    def field(name):
        a.absolute(state + canvas.STATE[name], "owned castle " + name)

    def cmp_global(address, expected):
        a.emit("813d")
        a.absolute(address, "peasants descriptor coordinate")
        a.u32(expected)

    def admission(name):
        a.label(name)
        a.emit("9c60833d")
        field("fault")
        a.emit("00")
        a.branch("0f85", name + ".native")
        transfer("e8", active, "validate the current owned castle canvas and thread")
        a.emit("85c0")
        a.branch("0f84", name + ".native")

    def finish(name, destination):
        a.label(name + ".native")
        a.emit("619d")
        transfer("e9", destination, "original " + name + " implementation")

    for name, old_offset, new_offset, target in (
            ("enter", (0,0), (dx,dy), 0x40BAE0), ("leave", (dx,dy), (0,0), 0x436AF0)):
        admission(name)
        # Validate the entire 10-row writable native descriptor table and its
        # sentinel before changing any coordinate. Native draw, hover and hit
        # dispatch all refer to these same rows through the modal's lifetime.
        cmp_global(TABLE + len(ORIGINS)*53, 0xffffffff)
        a.branch("0f85", name + ".native")
        for i, origin in enumerate(ORIGINS):
            for axis, value in enumerate(origin):
                cmp_global(TABLE + i*53 + axis*4, value + old_offset[axis])
                a.branch("0f85", name + ".native")
        for i, origin in enumerate(ORIGINS):
            for axis, value in enumerate(origin):
                a.emit("c705")
                a.absolute(TABLE+i*53+axis*4, "native peasants control origin")
                a.u32(value+new_offset[axis])
        finish(name, target)

    def layer(name):
        admission(name)
        cmp_global(TABLE, ORIGINS[0][0]+dx)
        a.branch("0f85", name+".native")
        a.emit("813d")
        a.absolute(0x511230, "current renderer")
        a.absolute(canvas.PRIMARY, "native primary renderer")
        a.branch("0f85", name+".native")

    def add_stack(offset, value):
        a.emit("814424" + bytes([offset]).hex())
        a.u32(value)

    layer("quantity")
    # Native cdecl arguments are (left, right, y, alignment, format, ...).
    for at, amount in ((40,dx), (44,dx), (48,dy)):
        add_stack(at, amount)
    finish("quantity", 0x40C150)
    layer("restore")
    a.emit("a1")
    field("native")
    a.emit("3b44241c")  # Saved EAX is the owned 640x480 background source.
    a.branch("0f85", "restore.native")
    a.emit("837c241400")  # Saved EDX == 0 selects the primary destination.
    a.branch("0f85", "restore.native")
    # Keep the native source rectangle. Only the last two stack arguments
    # address the destination in the physical DirectDraw primary.
    add_stack(48, dx)
    add_stack(52, dy)
    finish("restore", 0x4024E0)
    layer("badge")
    # Replay the two displaced MOVs via saved EBX/ECX. No flags are changed.
    a.emit("c7442410")
    a.u32(383+dx)
    a.emit("c7442418")
    a.u32(19+dy)
    a.branch("e9", "badge.done")
    a.label("badge.native")
    a.emit("c7442410")
    a.u32(383)
    a.emit("c7442418")
    a.u32(19)
    a.label("badge.done")
    a.emit("619d")
    transfer("e9", BADGE+10, "original native status sprite call")
    raw = a.finish()
    return clip.AdapterBundle(base, raw, {k:base+i for k,i in a.labels.items()},
                              tuple(a.relocations), width, height)


def _install(original, image, meta):
    view = pe.inspect_pe(image)
    before = pe.inspect_pe(original)
    pe._require(meta["stage"] == primary.STAGE and meta["profile"] == PROFILE and
                meta["recipe_revision"] == primary.REVISION and pe._sha(image) == meta["candidate_sha256"],
                "reconstructed castle-primary predecessor required")
    repaired = meta["predecessor"]["predecessor"]
    owner = repaired["predecessor"]["predecessor"]["predecessor"]["base_candidate"]
    pe._require(owner["state_va"] == meta["castle_primary"]["state_va"] and owner["modal_state_offsets"] == canvas.STATE,
                "primary owner differs")
    for start, end, digest in SPELLS:
        for data, layout in ((original,before),(image,view)):
            at = layout.file_offset(start - layout.image_base, end-start)
            pe._require(pe._sha(data[at:at+end-start]) == digest, "peasants native ABI or descriptor span differs")
    for i, origin in enumerate(ORIGINS):
        at = view.file_offset(TABLE+i*53-view.image_base, 8)
        pe._require(struct.unpack_from("<ii",image,at) == origin, "native peasants control position differs")
    bundle = _emit(view.image_base+view.image_size, owner, *map(int, meta["resolution"].split("x")))
    sites = [(s, 0x40C150, "quantity") for s in TEXT_CALLS] + [(s, 0x4024E0, "restore") for s in RECT_CALLS]
    sites += [(ENTER,0x40BAE0,"enter"),(EXIT,0x436AF0,"leave"),(BADGE,None,"badge")]
    hooks = []
    for va, target, name in sites:
        old = bytes.fromhex("b913000000bb7f010000") if target is None else b"\xe8"+struct.pack("<i",target-va-5)
        entry = bundle.entries[name]
        opcode = b"\xe9" if target is None else b"\xe8"
        new = opcode + struct.pack("<i",entry-va-5) + bytes([0x90])*(len(old)-5)
        at = view.file_offset(va-view.image_base,len(old))
        pe._require(image[at:at+len(old)] == old, "peasants hook old bytes differ")
        hooks.append(pe.HookPatch(at, va-view.image_base, va, old, new, name,
                                  (pe.CodeRelocation(1,"rel32",entry,name),)))
    output, changes, added = primary.tail._append(image,bundle,hooks,())
    return output, dict(group=GROUP, stage=STAGE, input_sha256=pe._sha(image), output_sha256=pe._sha(output),
        code_sha256=pe._sha(bundle.code), entry_vas={name:bundle.entries[name] for name in ("enter","leave","quantity","restore","badge")},
        code_bytes=len(bundle.code), highlow_fields_added=added, new_state_bytes=0,
        descriptor_origins=ORIGINS, text_sites=TEXT_CALLS, rectangle_sites=RECT_CALLS, badge_site=BADGE,
        patch_records=[dict(edit.metadata(), group=GROUP, stage=STAGE) for edit in changes])


def build_candidate(original, resolution, *, profile=PROFILE):
    sources = source_hashes(profile)
    image, parent, inherited = primary.build_candidate(original,resolution,profile=profile)
    pe._require(pe._sha(inherited.encode()) == parent["probe_sha256"], "parent probe differs")
    output, controls = _install(original,image,parent)
    view = pe.inspect_pe(output)
    repairs = primary.repairs
    patches = repairs.records.byte_records(original,output,view)
    pe._require(repairs.records.apply_records(original,patches,expected_base_sha256=repairs.ORIGINAL_SHA256,
                                              view=view) == output, "final original-to-image replay differs")
    meta = {k:parent[k] for k in ("profile","resolution","base_sha256","original_sha256",
        "bounded_small_world_integrated","small_world_input_enabled","bounded_world","expanded_battle_installed")}
    meta.update(schema=REVISION, stage=STAGE, recipe_revision=REVISION, candidate_sha256=pe._sha(output),
        candidate_bytes=len(output), source_hashes=sources, predecessor=parent, predecessor_candidate_sha256=parent["candidate_sha256"],
        predecessor_probe_sha256=parent["probe_sha256"], peasants=controls, patch_records=patches, validation_stage_only=True,
        launcher_registered=False, runtime_verified=False, runtime_executed=False, manual_input_proof=False,
        installation_ready=False, promotion_ready=False)
    probe, contract = repairs.parent.render_probe(output,meta,repairs._inherited_reads(view,parent["probe_contract"]))
    old, suffix = contract["acceptance_marker"], " revision=" + repairs.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old)==1, "final probe revision marker differs")
    new = old.removesuffix(suffix)+" revision="+REVISION
    probe = probe.replace(old,new)
    meta.update(probe_contract=dict(contract,acceptance_marker=new),probe_sha256=pe._sha(probe.encode()))
    pe._require(source_hashes()==sources, "peasants source changed during construction")
    return output, meta, probe
