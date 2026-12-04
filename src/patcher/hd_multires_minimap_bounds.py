"""Strict vertical intersection for the repaired map minimap's backing blit."""
from __future__ import annotations

import struct

from . import hd_multires_repairs as predecessor
from . import hd_multires_minimap_relocation as minimap
from . import pe_extension as pe

REVISION = "hd_multires_minimap_bounds_v1"
SOURCE = "src/patcher/hd_multires_minimap_bounds.py"
GROUP = "minimap-backing-vertical-intersection"
# reports/hd-multires-partial-tile-repairs-cpu-20261204.json
PARENT_SHA256 = {
    "classic/1024x768": "2f54f500f69e58fde5432f5c79bccc47164de84120dfa90ff4d2f15a1015a961",
    "classic/1280x720": "2f1123caa9bd97806dcdec6a8590b74027ee459e8d1d9df93c7473eb10fa18f4",
    "classic/1280x960": "88b59115dfd31e2d0d6a045f1a6fbf0f18ee923ef117cf54e015350b022b3f90",
    "classic/1366x768": "f7799cf675214549595d27ec027470bb96952f0efdf7ffcef994b78d8fba0a3a",
    "classic/1920x1080": "c5b7a727cc4f0cf85d01718ca80705d2020ad742d6d1f91231d8b2a50093cc8e",
    "classic/2560x1440": "dcc95316f34b2a1b7aed4d4392dda6492783a63a889330e17d826a5288e01c22",
    "classic/3440x1440": "d84054917a4ffef23aa7f2ffcb0ab0c5a254855f700fa4df735a21c32fc694f5",
    "classic/3840x2160": "18971b44052c1b6a162aed521e6dbc2daaf81c88be19823d30f8b61bb1964769",
    "framed/1024x768": "363c1c15f850cdf2f8e520a8efb13b3f115c9adba7b0d99bdc9fabcdc8c4d7ad",
    "framed/1280x720": "5d508ddc2fe1edd28374174b6ed8a31bc4d000ac0c60bef07bae7bbb6f98ed99",
    "framed/1280x960": "07c7a1e64144259d80da46acf9ef9b814ff6b0878451da6797ee2d0deb3278c8",
    "framed/1366x768": "285064faa10fe147c4c6df534e113971f8b12e10ee17a095b9c884435ff3d2f2",
    "framed/1920x1080": "ee9f892b25256015f0b7fed160f6b9340053b2715eef884eedc915f608ef3d18",
    "framed/2560x1440": "9382d1ea6e36a6e92770b4ef5ab33e1e8a20d55d29cec4a75f59b64e9bd821ba",
    "framed/3440x1440": "0c7edf27736c40648191ee05cfa52a8215c786973c51992c0b2149a9d565ce74",
    "framed/3840x2160": "8e27213adbc2dba3e388be8490e531135c6fc7d16dbd568de9de43a703da960c",
    "completehd/1024x768": "c8533975844f95d83a84c3c26ce59a6bca815eb8b0c752e1208b7c3e997b1f91",
    "completehd/1280x720": "651e43d8029868672875122a3e01e38ef468af41c7f92297653a44922846f43e",
    "completehd/1280x960": "91e41f8e1f02f528e364ba5fe15e1589cff0098f42c01bff00280b7f7acdf28c",
    "completehd/1366x768": "d39c293acc3d84924244c538f1e55bbb4f9bdf603df4ca39c7b05f2611ff7afa",
    "completehd/1920x1080": "667c5eae3c8a740bc08d41f80aeaf255f742b3fa93d7445ec30280ac595e9823",
    "completehd/2560x1440": "116548f9bb2371d0d31a5b228bba59ed098e7e464439a9e51407b8e3e7bb2a1a",
    "completehd/3440x1440": "328c897c32e5b6345973df0591b9d2ab63715181eef8a08867bf056fd60393f8",
    "completehd/3840x2160": "fea087587b48d42e7718c6748470905043ea15c047fa1b651f317b540bdfdc48",
    "modalwidgets/1024x768": "b9c62497b50d5b3cffdda32a0a68ac7233ba938c1ae3c648261d88a7c6ff24e4",
    "modalwidgets/1280x720": "31869705c5b167fa99a8a1d8021d1c10215afcc41ead0c38cc119f908ddb47a8",
    "modalwidgets/1280x960": "6ba5a3654c7c77f1cbaaca057cea33cdf33d08bbc94c57e41b5d9eda9a7edeb2",
    "modalwidgets/1366x768": "a47f1238efd8f5d44c43abb981c5e2b47951d030465c9eaa82e48f4d40c90ec0",
    "modalwidgets/1920x1080": "74c416da278d4635f1e6a04dcc879418ee181dbca26d4765e3aa6654b1121383",
    "modalwidgets/2560x1440": "c6783f8ba07e5e4ba37837960a4d649d047678cd0dbc34001933fc0a6be9c376",
    "modalwidgets/3440x1440": "9ece6458a12c17e951acd503c33fb3bc590f09cc1b6f0f3332bfcf6fb177221c",
    "modalwidgets/3840x2160": "afaf022c773df0b5d069c7204abe0856004360a93bd1d0e0e39cd99e28856b81",
}

UPPER_TEST_RVA = 0xD59D
BOTTOM_TEST_RVA = 0xD5D2
HELPER_RVA = minimap.CAVE_RVA + len(minimap.clip.MINIMAP_CLIP_CAVE) - 17
UPPER_OLD = bytes.fromhex("01ee0fb7ea39f50f8f1d010000")
BOTTOM_OLD = bytes.fromhex("7e0f")
# BP is the backing's top. SI is its exclusive bottom. DX/CX contain the
# inclusive dirty top/bottom. Return carry set exactly for vertical overlap.
VERTICAL_CLIP = bytes.fromhex(
    "6639cd"   # cmp bp,cx
    "770b"     # bottom < backing top: return with carry clear
    "6639ea"   # cmp dx,bp
    "7303"     # top already inside/after backing: keep it
    "6689ea"   # mov dx,bp
    "6639f2"   # cmp dx,si
    "c3")      # first outside row and later have carry clear


def stage(profile):
    return predecessor.stage(profile).removesuffix("-validation") + "-minimap-bounds-validation"


def _edit(image, selected_stage):
    view = pe.inspect_pe(image)
    _, relocations = pe._old_relocations(image, view)
    # Native setup leaves EBP=top and ESI=height. ADD forms the exclusive
    # bottom. The existing native early return pops the caller's saved state.
    gate = b"\x01\xee\xe8" + struct.pack("<i", HELPER_RVA - (UPPER_TEST_RVA + 7))
    gate += b"\x0f\x83" + UPPER_OLD[-4:]
    changes = ((HELPER_RVA, bytes(len(VERTICAL_CLIP)), VERTICAL_CLIP, "clip the top and reject disjoint vertical spans"),
               (UPPER_TEST_RVA, UPPER_OLD, gate, "reject the first row below the backing and all later rows"),
               (BOTTOM_TEST_RVA, BOTTOM_OLD, b"\x7c\x0f", "cap an inclusive bottom at the final backing row"))
    out, records = bytearray(image), []
    for rva, old, new, purpose in changes:
        offset = view.file_offset(rva, len(old))
        pe._require(len(new) == len(old) and image[offset:offset+len(old)] == old, "minimap bounds old bytes differ")
        pe._require(any(s.characteristics & 0x20000000 and s.rva <= rva and rva+len(old) <= s.rva+s.raw_size
                        for s in view.sections), "minimap bounds edit is outside executable code")
        pe._require(not any(f < rva+len(old) and rva < f+4 for f in relocations),
                    "minimap bounds edit would overwrite a relocation")
        out[offset:offset+len(old)] = new
        edit = pe.ByteEdit(offset, rva, view.image_base+rva, old, new, purpose)
        records.append(dict(edit.metadata(), group=GROUP, stage=selected_stage, rationale=purpose))
    return bytes(out), records


def repair_authenticated(image: bytes, metadata: dict, *, stage: str):
    """Apply the independent follow-up to an exact hd_multires_repairs_v1 predecessor."""
    pe._require(type(image) is bytes and type(metadata) is dict, "candidate bytes and metadata required")
    profile, resolution = metadata.get("profile"), metadata.get("resolution")
    digest = pe._sha(image)
    pe._require(PARENT_SHA256.get(f"{profile}/{resolution}") == digest == metadata.get("candidate_sha256")
                and metadata.get("schema") == "clash95_hd_multires_repairs_v1"
                and metadata.get("stage") == predecessor.stage(profile)
                and metadata.get("recipe_revision") == predecessor.REVISION
                and metadata.get("base_sha256") == predecessor.ORIGINAL_SHA256
                and metadata.get("original_sha256") == predecessor.ORIGINAL_SHA256, "exact repaired v1 parent required")
    pe._require(type(stage) is str and stage != metadata["stage"] and stage.endswith("-validation")
                and stage.startswith(predecessor.parent.STABLE_STAGE + f"-{profile}-"), "distinct validation stage required")
    output, changes = _edit(image, stage)
    return output, dict(group=GROUP, stage=stage, predecessor_stage=metadata["stage"],
                        predecessor_sha256=digest, candidate_sha256=pe._sha(output), patch_records=changes,
                        validation_stage_only=True, runtime_verified=False, promotion_ready=False)


def build_candidate(original: bytes, resolution: str, *, profile: str):
    """Rebuild the authenticated parent and emit a separate validation-stage image and probe."""
    own_sha = pe._sha(predecessor.parent._source(SOURCE))
    parent, inherited, parent_probe = predecessor.build_candidate(original, resolution, profile=profile)
    pe._require(pe._sha(parent_probe.encode()) == inherited["probe_sha256"], "parent probe differs")
    selected_stage = stage(profile)
    image, bounds = repair_authenticated(parent, inherited, stage=selected_stage)
    source_hashes = dict(sorted((inherited["source_hashes"] | {SOURCE: own_sha}).items()))
    view = pe.inspect_pe(image)
    records = predecessor.records.byte_records(original, image, view)
    pe._require(predecessor.records.apply_records(original, records, expected_base_sha256=predecessor.ORIGINAL_SHA256,
                                                  view=view) == image, "minimap bounds records do not replay")
    meta = {key: inherited[key] for key in ("profile", "resolution", "base_sha256", "original_sha256",
        "bounded_small_world_integrated", "small_world_input_enabled", "bounded_world", "expanded_battle_installed")}
    meta.update(schema="clash95_hd_multires_minimap_bounds_v1", recipe_revision=REVISION, stage=selected_stage,
                candidate_sha256=pe._sha(image), candidate_bytes=len(image), source_hashes=source_hashes,
                predecessor=inherited, predecessor_candidate_sha256=inherited["candidate_sha256"],
                predecessor_probe_sha256=inherited["probe_sha256"], minimap_intersection=bounds,
                patch_records=records, validation_stage_only=True, launcher_registered=False, runtime_verified=False,
                runtime_executed=False, manual_input_proof=False, installation_ready=False, promotion_ready=False)
    reads = predecessor._inherited_reads(view, inherited["probe_contract"])
    probe, contract = predecessor.parent.render_probe(image, meta, reads)
    previous_marker = contract["acceptance_marker"]
    previous_revision = " revision=" + predecessor.parent.REVISION
    pe._require(previous_marker.endswith(previous_revision) and probe.count(previous_marker) == 1,
                "unexpected probe revision marker")
    marker = previous_marker.removesuffix(previous_revision) + " revision=" + REVISION
    probe = probe.replace(previous_marker, marker)
    meta.update(probe_contract=dict(contract, acceptance_marker=marker), probe_sha256=pe._sha(probe.encode()))
    pe._require(predecessor.source_hashes(profile) | {SOURCE: pe._sha(predecessor.parent._source(SOURCE))} == source_hashes,
                "minimap bounds sources changed during construction")
    return image, meta, probe
