"""Reproduce the verified startup Load row repair on the natural castle return."""
from pathlib import Path

from . import battle_hd_complete_natural_exit as previous
from . import battle_hd_complete_startup_slots as rows

pe = previous.pe
BASE_SHA256 = previous.BASE_SHA256
RESOLUTION = previous.RESOLUTION
STAGE = previous.STAGE.removesuffix("-validation") + "-loadrows-validation"
REVISION = "complete_hd_tactical_natural_castle_load_rows_1080_v1"
SOURCE = "src/patcher/battle_hd_complete_castle_load_rows.py"
CANDIDATE_SHA256 = "70733362505f97013f50872bca70743acc39aba3afbadd7fb89529cd8efdf333"


def source_hashes():
    return previous.source_hashes() | rows.source_hashes() | {SOURCE: pe._sha(Path(__file__).read_bytes())}


def _install(original, parent, ancestry):
    pe._identity(original, BASE_SHA256, "retail executable")
    pe._identity(parent, previous.CANDIDATE_SHA256, "natural castle release predecessor")
    pe._require((ancestry.get("profile"),ancestry.get("resolution"),ancestry.get("stage"),
                 ancestry.get("recipe_revision"),ancestry.get("candidate_sha256"),ancestry.get("probe_sha256"))
                == ("completehd",RESOLUTION,previous.STAGE,previous.REVISION,
                    previous.CANDIDATE_SHA256,previous.PROBE_SHA256),
                "natural castle release identity differs")
    result, edits = bytearray(parent), []
    view = pe.inspect_pe(parent)
    _, relocations = pe._old_relocations(parent, view)
    protected = [*ancestry["stage_edits"]]
    guard = ancestry["castle_entry"]["guard"]
    for va, old, new, purpose in rows.coordinate_edits():
        rva = va-view.image_base
        at = view.file_offset(rva,len(old))
        end=va+len(old)
        pe._require(
            parent[at:at+len(old)] == old and len(old)==len(new)
            and all(end<=e["va"] or va>=e["va"]+len(bytes.fromhex(e["new_hex"])) for e in protected)
            and (end<=guard or va>=guard+previous.parent.native.GATE_BYTES)
            and all(rva+len(old)<=field or rva>=field+4 for field in relocations),
            f"startup row owner overlaps a preceding layer or differs at {va:#x}")
        edits.append(pe.ByteEdit(at,rva,va,old,new,purpose))
        result[at:at+len(old)]=new
    result = bytes(result)
    pe._identity(result, CANDIDATE_SHA256, "natural castle and centered startup slots")
    return result, edits


def issue(original, parent, ancestry, parent_probe):
    sources=source_hashes()
    pe._require(ancestry.get("source_hashes")==previous.source_hashes()
                and pe._sha(parent_probe.encode("ascii"))==previous.PROBE_SHA256,
                "authenticated natural castle release sources and probe required")
    image,edits=_install(original,parent,ancestry)
    view=pe.inspect_pe(image)
    generic=rows.parent.previous.mouse.repairs
    records=generic.records.byte_records(original,image,view)
    pe._require(generic.records.apply_records(original,records,expected_base_sha256=BASE_SHA256,view=view)==image,
                "Complete HD castle and Load row replay differs")
    for record in records:
        record.update(candidate_stage=STAGE,group=rows.GROUP,rationale=rows.RATIONALE)
    meta=dict(ancestry, stage=STAGE,recipe_revision=REVISION,schema="clash95_tactical_castle_load_rows_v1",
              candidate_sha256=pe._sha(image),candidate_bytes=len(image),source_hashes=sources,
              predecessor_candidate_sha256=previous.CANDIDATE_SHA256,predecessor_probe_sha256=previous.PROBE_SHA256,
              patch_records=records,stage_edits=[dict(e.metadata(),stage=STAGE,group=rows.GROUP) for e in edits],
              startup_slot_list=dict(origin=rows.ORIGIN,native_row_top=155,row_pitch=22,rows=10,
                                     native_source_preserved=True))
    reads=generic._inherited_reads(view,ancestry["probe_contract"])
    probe,contract=generic.parent.render_probe(image,meta,reads)
    old=contract["acceptance_marker"]
    suffix=" revision="+generic.parent.REVISION
    pe._require(old.endswith(suffix) and probe.count(old)==1,"combined probe marker differs")
    marker=old.removesuffix(suffix)+" revision="+REVISION
    probe=probe.replace(old,marker)
    meta.update(probe_contract=dict(contract,acceptance_marker=marker),probe_sha256=pe._sha(probe.encode("ascii")))
    pe._require(sources==source_hashes(),"castle or startup Load source changed while issuing")
    return image,meta,probe


def build_candidate(original,resolution):
    pe._identity(original,BASE_SHA256,"retail executable")
    pe._require(resolution==RESOLUTION,"natural castle and startup Load requires 1920x1080")
    return issue(original,*previous.build_candidate(original,resolution))
