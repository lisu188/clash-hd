"""Center the Peasants destination list, including its original row hit testing."""
from __future__ import annotations

import struct

from . import hd_multires_complete_peasants as controls

primary, pe, clip = controls.primary, controls.pe, controls.clip
PROFILE, RESOLUTIONS = controls.PROFILE, controls.RESOLUTIONS
SOURCE = "src/patcher/hd_multires_complete_peasants_list.py"
REVISION = "hd_multires_complete_peasants_list_v1"
STAGE = controls.STAGE.removesuffix("-validation") + "-list-validation"
GROUP = "owned-peasants-destination-list"
ORIGIN, ROW_COPY = 0x42B2AE, 0x436716
LIST_X, LIST_Y = 0x53242C, 0x532430
NATIVE_X, NATIVE_Y = 184, 279


def stage(profile=PROFILE):
    controls.stage(profile)
    return STAGE


def source_hashes(profile=PROFILE):
    sources = controls.source_hashes(profile) | {SOURCE: pe._sha(primary.issuer._read(SOURCE))}
    return dict(sorted(sources.items()))


def _emit(base, owner, previous_leave, width, height):
    dx, dy = (width - 640) // 2, (height - 480) // 2
    a = clip._Assembler(base)

    def transfer(opcode, destination, purpose):
        a.emit(opcode)
        offset = len(a.code)
        a.relocations.append(clip.Relocation(offset, "rel32", destination, purpose))
        a.u32(destination - base - offset - 4)

    def literal(address, value, opcode, purpose):
        a.emit(opcode)
        a.absolute(address, purpose)
        a.u32(value)

    def reject(name):
        a.branch("0f85", name + ".native")

    destinations = {"origin": 0x436610, "copy": 0x4024E0, "leave": previous_leave}
    for name, destination in destinations.items():
        a.label(name)
        a.emit("9c60")
        literal(owner["state_va"] + controls.canvas.STATE["fault"], 0, "813d", "modal owner fault")
        reject(name)
        transfer("e8", owner["modal_entry_vas"]["is_active"], "owned castle canvas and thread")
        a.emit("85c0")
        a.branch("0f84", name + ".native")
        literal(controls.TABLE, controls.ORIGINS[0][0] + dx, "813d", "Peasants live controls")
        reject(name)
        if name == "origin":
            # Preserve the input registers and flags, as in the two native MOVs.
            for offset, value in ((28, NATIVE_X), (20, NATIVE_Y)):
                a.emit("817c24" + bytes([offset]).hex())
                a.u32(value)
                reject(name)
            literal(LIST_X, NATIVE_X + dx, "c705", "native list and hit-test x")
            literal(LIST_Y, NATIVE_Y + dy, "c705", "native list and hit-test y")
            a.emit("619dc3")
        else:
            for address, value in ((LIST_X, NATIVE_X + dx), (LIST_Y, NATIVE_Y + dy)):
                literal(address, value, "813d", "shifted Peasants list origin")
                reject(name)
            if name == "leave":
                literal(LIST_X, NATIVE_X, "c705", "restore native list x")
                literal(LIST_Y, NATIVE_Y, "c705", "restore native list y")
            else:
                # The shared row painter uses the same physical origin for its
                # source and destination. Recover native640 *source* coordinates
                # for both corners, retaining its already centered destination.
                a.emit("a1")
                a.absolute(owner["state_va"] + controls.canvas.STATE["native"], "native background")
                a.emit("3b44241c")
                reject(name)
                a.emit("837c241400")
                reject(name)
                for offset, amount in ((16, dx), (24, dy), (40, dx), (44, dy)):
                    a.emit("816c24" + bytes([offset]).hex())
                    a.u32(amount)
        a.label(name + ".native")
        a.emit("619d")
        transfer("e9", destination, "continue native " + name)
    raw = a.finish()
    return clip.AdapterBundle(base, raw, {k: base + v for k, v in a.labels.items()},
                              tuple(a.relocations), width, height)


def _finish(original, image, parent, previous_probe):
    repairs = primary.repairs
    pe._require(pe._sha(original) == repairs.ORIGINAL_SHA256 and
                parent["stage"] == controls.STAGE and parent["recipe_revision"] == controls.REVISION and
                pe._sha(image) == parent["candidate_sha256"] and pe._sha(previous_probe.encode()) == parent["probe_sha256"],
                "reconstructed Peasants predecessor required")
    sources = source_hashes()
    pe._require(parent["source_hashes"] == controls.source_hashes(), "Peasants predecessor source differs")
    view = pe.inspect_pe(image)
    previous_leave = parent["peasants"]["entry_vas"]["leave"]
    primary_meta = parent["predecessor"]
    repaired = primary_meta["predecessor"]["predecessor"]
    owner = repaired["predecessor"]["predecessor"]["predecessor"]["base_candidate"]
    pe._require(owner["state_va"] == primary_meta["castle_primary"]["state_va"] and
                owner["modal_state_offsets"] == controls.canvas.STATE, "castle canvas state differs")
    for data in (original, image):
        layout = pe.inspect_pe(data)
        at = layout.file_offset(0x436610 - layout.image_base, 0x50F)
        pe._require(pe._sha(data[at:at + 0x50F]) == "d7d666eda102ae9022bccfb14f29412cb6c2cef73d556041dea65070eac9a8d2",
                    "shared native list renderer or hit tester differs")
    bundle = _emit(view.image_base + view.image_size, owner, previous_leave,
                   *map(int, parent["resolution"].split("x")))
    hooks = []
    for name, va, native in (("origin", ORIGIN, 0x436610), ("copy", ROW_COPY, 0x4024E0),
                             ("leave", controls.EXIT, previous_leave)):
        target = bundle.entries[name]
        at = view.file_offset(va - view.image_base, 5)
        old = b"\xe8" + struct.pack("<i", native - va - 5)
        new = b"\xe8" + struct.pack("<i", target - va - 5)
        pe._require(image[at:at + 5] == old, "native list call differs")
        hooks.append(pe.HookPatch(at, va - view.image_base, va, old, new, name,
                                  (pe.CodeRelocation(1, "rel32", target, name),)))
    output, changes, added = primary.tail._append(image, bundle, hooks, ())
    final = pe.inspect_pe(output)
    patches = repairs.records.byte_records(original, output, final)
    pe._require(repairs.records.apply_records(original, patches, expected_base_sha256=repairs.ORIGINAL_SHA256,
                                              view=final) == output, "final original-to-image replay differs")
    layer = dict(group=GROUP, stage=STAGE, input_sha256=pe._sha(image), output_sha256=pe._sha(output),
                 highlow_fields_added=added, new_state_bytes=0, code_bytes=len(bundle.code),
                 code_sha256=pe._sha(bundle.code), entry_vas={k: bundle.entries[k] for k in ("origin", "copy", "leave")},
                 patch_records=[dict(edit.metadata(), group=GROUP, stage=STAGE) for edit in changes],
                 rationale="Keep list rows, row sprites, text and hit testing together while using native background pixels.")
    meta = {k: parent[k] for k in ("profile", "resolution", "base_sha256", "original_sha256",
        "bounded_small_world_integrated", "small_world_input_enabled", "bounded_world", "expanded_battle_installed")}
    meta.update(schema=REVISION, stage=STAGE, recipe_revision=REVISION, candidate_sha256=pe._sha(output),
                candidate_bytes=len(output), source_hashes=sources, predecessor=parent,
                predecessor_candidate_sha256=parent["candidate_sha256"], predecessor_probe_sha256=parent["probe_sha256"],
                peasants_list=layer, patch_records=patches, validation_stage_only=True, launcher_registered=False,
                runtime_executed=False, runtime_verified=False, manual_input_proof=False,
                installation_ready=False, promotion_ready=False)
    probe, contract = repairs.parent.render_probe(output, meta, repairs._inherited_reads(final, parent["probe_contract"]))
    old, suffix = contract["acceptance_marker"], " revision=" + repairs.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old) == 1, "final probe revision marker differs")
    marker = old.removesuffix(suffix) + " revision=" + REVISION
    probe = probe.replace(old, marker)
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode()))
    pe._require(source_hashes() == sources, "Peasants list sources changed during construction")
    return output, meta, probe


def build_candidate(original, resolution, *, profile=PROFILE):
    stage(profile)
    return _finish(original, *controls.build_candidate(original, resolution, profile=profile))
