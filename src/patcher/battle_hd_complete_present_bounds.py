"""Install the physical 1080p battle above the clipped Complete HD adventure-map presenter."""

import struct
from . import battle_hd_complete_facilities_list as previous
from . import hd_multires_complete_present_bounds as facilities

composition = previous.previous
pe = previous.pe
RESOLUTION = previous.RESOLUTION
RESOLUTIONS = previous.RESOLUTIONS
BASE_SHA256 = previous.BASE_SHA256
STAGE = facilities.STAGE.removesuffix("-validation") + "-tactical-nativepresent-validation"
REVISION = "complete_hd_facilities_bounded_present_tactical_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_present_bounds.py"
PARENT_SHA256 = "88f661ea30bee4019c6b2a1d10166ac1395e53c7841793cf3b0d3bd9c0062bf0"
PARENT_PROBE = "e755316e75e856eedb7c81d030b1cb7f4544c83a213482dd38b9cf506feea667"
CANDIDATE_SHA256 = "cdacb1c2dc78b07d157be1331eb41402c046ff2aac82a2bbcc1c57a4dcadc304"


def source_hashes():
    root = composition.tactical.framed.previous.tactical.edge.ROOT
    return (
        previous.source_hashes()
        | facilities.source_hashes()
        | {SOURCE: pe._sha((root / SOURCE).read_bytes())}
    )


def issue(original, donor, parent, ancestry):
    inputs = source_hashes()
    pe._identity(parent, PARENT_SHA256, "Complete HD with the clipped map presenter")
    pe._require(
        ancestry["stage"] == facilities.STAGE
        and ancestry["recipe_revision"] == facilities.REVISION
        and ancestry["candidate_sha256"] == PARENT_SHA256
        and ancestry["probe_sha256"] == PARENT_PROBE
        and ancestry["predecessor_candidate_sha256"] == previous.PARENT_SHA256
        and ancestry["predecessor_probe_sha256"] == previous.PARENT_PROBE
        and ancestry["resolution"] == RESOLUTION,
        "Complete HD clipped map presenter ownership differs",
    )
    image, edits, allocation, observers = composition.assemble_tactical(original, donor, parent, ancestry)
    pe._identity(image, CANDIDATE_SHA256, "tactical Complete HD with clipped castle return")
    view = pe.inspect_pe(parent)
    present = ancestry["present_bounds"]
    calls = facilities.CALLS
    pe._require(
        tuple(present["guarded_calls"]) == calls
        and present["highlow_fields_added"] == 3
        and present["code_bytes"] == 197
        and present["new_state_bytes"] == 0,
        "clipped native map presenter differs",
    )
    for va in calls:
        at = view.file_offset(va - view.image_base, 5)
        expected = b"\xe8" + struct.pack("<i", present["guard_va"] - va - 5)
        pe._require(
            image[at : at + 5] == parent[at : at + 5] == expected,
            "native map copy no longer uses the clip guard",
        )
    list_meta = ancestry["predecessor"]
    controls = list_meta["predecessor"]
    primary = controls["predecessor"]["castle_primary"]
    castle_hooks = {}
    for layer in (primary, controls["peasants"], list_meta["peasants_list"]):
        for row in layer["patch_records"]:
            if view.headers_size <= row["offset"] < len(original):
                castle_hooks[row["va"]] = bytes.fromhex(row["new_hex"])
    pe._require(
        len(castle_hooks) == 22 and not set(castle_hooks).intersection(calls),
        "castle hooks and map presenter calls must retain independent native sites",
    )
    for va, expected in castle_hooks.items():
        at = view.file_offset(va - view.image_base, len(expected))
        pe._require(
            parent[at : at + len(expected)] == image[at : at + len(expected)] == expected,
            "existing castle hook changed",
        )
    result = composition.make_receipt(
        original,
        image,
        edits,
        allocation,
        observers,
        primary["state_va"],
        list(castle_hooks),
        ancestry,
        stage=STAGE,
        revision=REVISION,
        inputs=inputs,
    )
    result[1]["guarded_map_presentation_calls"] = list(calls)
    pe._require(inputs == source_hashes(), "tactical clipped map presenter source closure changed")
    return result


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "1080p Complete HD tactical with clipped castle return required")
    inputs = source_hashes()
    donor, _, _ = composition.tactical.framed.build_candidate(original, resolution)
    parent, ancestry, probe = facilities.build_candidate(original, resolution, profile="completehd")
    pe._identity(probe.encode(), PARENT_PROBE, "clipped castle-return parent probe")
    result = issue(original, donor, parent, ancestry)
    pe._require(result[1]["source_hashes"] == inputs, "complete source closure changed during construction")
    return result
