"""Install the physical 1080p battle above the Complete HD Peasants destination-list repair."""

from . import battle_hd_complete_facilities as previous
from . import hd_multires_complete_peasants_list as facilities

pe = previous.pe
RESOLUTION = previous.RESOLUTION
RESOLUTIONS = previous.RESOLUTIONS
BASE_SHA256 = previous.BASE_SHA256
STAGE = facilities.STAGE.removesuffix("-validation") + "-tactical-nativepresent-validation"
REVISION = "complete_hd_facilities_list_tactical_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_facilities_list.py"
PARENT_SHA256 = previous.tactical.install.FACILITY_LIST_PARENT_SHA256
PARENT_PROBE = "df7ffed8587aa99cb1eea4ab9c3db3c8ca7fb98ecead2d7dde45483fb1e072a2"
CANDIDATE_SHA256 = "1a163630af44e4b5dba685b9faf8084f6f9bc55e3f7f821eefe2cd06fd55a912"


def source_hashes():
    root = previous.tactical.framed.previous.tactical.edge.ROOT
    return (
        previous.source_hashes()
        | facilities.source_hashes()
        | {SOURCE: pe._sha((root / SOURCE).read_bytes())}
    )


def issue(original, donor, parent, ancestry):
    inputs = source_hashes()
    pe._identity(parent, PARENT_SHA256, "Complete HD with the repaired destination list")
    pe._require(
        ancestry["stage"] == facilities.STAGE
        and ancestry["recipe_revision"] == facilities.REVISION
        and ancestry["resolution"] == RESOLUTION
        and ancestry["candidate_sha256"] == PARENT_SHA256
        and ancestry["probe_sha256"] == PARENT_PROBE
        and ancestry["predecessor_candidate_sha256"] == previous.tactical.install.FACILITY_PARENT_SHA256,
        "Complete HD destination-list ownership differs",
    )
    image, edits, allocation, observers = previous.assemble_tactical(original, donor, parent, ancestry)
    pe._identity(image, CANDIDATE_SHA256, "Complete HD tactical and corrected destination list")

    controls = ancestry["predecessor"]
    primary = controls["predecessor"]["castle_primary"]
    view = pe.inspect_pe(parent)
    hooks = {}
    chained = []
    for layer in (primary, controls["peasants"], ancestry["peasants_list"]):
        for row in layer["patch_records"]:
            at = row["offset"]
            if not view.headers_size <= at < len(original):
                continue
            va = row["va"]
            expected = bytes.fromhex(row["new_hex"])
            pe._require(
                expected and view.file_offset(va - view.image_base, len(expected)) == at,
                "native castle hook offset differs",
            )
            if va in hooks:
                pe._require(hooks[va][1] == bytes.fromhex(row["old_hex"]), "castle leave predecessor differs")
                chained.append(va)
            hooks[va] = (at, expected)
    pe._require(
        len(hooks) == 22 and chained == [facilities.controls.EXIT],
        "expected the 22 already-issued castle hook sites and one chained leave",
    )
    for at, expected in hooks.values():
        pe._require(
            image[at : at + len(expected)] == parent[at : at + len(expected)] == expected,
            "tactical installation changed a facility hook",
        )
    result = previous.make_receipt(
        original,
        image,
        edits,
        allocation,
        observers,
        primary["state_va"],
        list(hooks),
        ancestry,
        stage=STAGE,
        revision=REVISION,
        inputs=inputs,
    )
    pe._require(inputs == source_hashes(), "combined source closure changed")
    return result


def build_candidate(original, resolution):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._require(resolution == RESOLUTION, "1080p Complete HD tactical and destination list required")
    inputs = source_hashes()
    donor, _, _ = previous.tactical.framed.build_candidate(original, resolution)
    parent, ancestry, probe = facilities.build_candidate(original, resolution, profile="completehd")
    pe._identity(probe.encode(), PARENT_PROBE, "complete facility destination-list probe")
    result = issue(original, donor, parent, ancestry)
    pe._require(result[1]["source_hashes"] == inputs, "combined source closure changed during construction")
    return result
