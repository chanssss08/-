"""Archive byte-exact original earliest-frozen M100 forecasts for research replay."""
from __future__ import annotations
import argparse, hashlib, json, re, sys, zipfile, zlib
from io import BytesIO
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.extract_espn_outcome import LEAGUES
from scripts.m100_durable_espn_postmatch_bytes import decode_blob, digest, encoded_blob
from scripts.m100_first_confirmed_outcome_ledger import _registry_owners
from scripts.m100_prediction_archive import audit as audit_frozen

SCHEMA = 1
STATUS = "M100_ORIGINAL_FROZEN_FORECAST_BYTES_RETAINED_RESEARCH_ONLY"
HEX = re.compile(r"[a-f0-9]{64}\Z")
LABEL = re.compile(r"m100-[a-f0-9]{32}\Z")
LIMITS = {"index":5_000_000,"manifest":100_000,"input":2_000_000,
          "prediction":1_000_000,"source_code":5_000_000}


def sha_obj(value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def path_for(root,kind,sha):
    if kind not in LIMITS or not isinstance(sha,str) or not HEX.fullmatch(sha):
        raise ValueError("invalid_frozen_content_address")
    return Path(root)/kind/(sha+".gz.b64")


def empty_index():
    return {"schema_version":SCHEMA,"status":STATUS,"runs":[],"cases":[],
            "production_ready":False,"original_model_inputs_persisted":False,
            "model_commit_identity_authenticated":False,"external_timestamp_verified":False,
            "publisher_identity_authenticated":False,"official_m100_accuracy_authorized":False}


def policy(index):
    if (not isinstance(index,dict) or index.get("schema_version")!=SCHEMA
        or index.get("status")!=STATUS or index.get("production_ready") is not False
        or type(index.get("original_model_inputs_persisted")) is not bool
        or index.get("model_commit_identity_authenticated") is not False
        or index.get("external_timestamp_verified") is not False
        or index.get("publisher_identity_authenticated") is not False
        or index.get("official_m100_accuracy_authorized") is not False
        or not isinstance(index.get("runs"),list) or not isinstance(index.get("cases"),list)):
        raise ValueError("invalid_frozen_archive_policy")


def zip_check(raw,manifest):
    expected=manifest.get("source_sha256")
    if not isinstance(expected,dict) or not expected:
        raise ValueError("missing_source_code_hash_inventory")
    with zipfile.ZipFile(BytesIO(raw)) as z:
        if z.testzip() is not None or set(z.namelist())!=set(expected):
            raise ValueError("source_code_zip_inventory_invalid")
        for name,h in expected.items():
            if not isinstance(h,str) or not HEX.fullmatch(h) or digest(z.read(name))!=h:
                raise ValueError("source_code_zip_member_hash_mismatch:"+name)


def decode_frozen_blob(root,kind,sha):
    try:
        return decode_blob(path_for(root,kind,sha),limit=LIMITS[kind],expected=sha)
    except (ValueError, OSError, zlib.error) as exc:
        raise ValueError("invalid_archived_frozen_payload:"+kind) from exc


def load_index(frozen_root,rid,run,archive_root):
    p=Path(frozen_root)/rid/"frozen_research_index.json"
    if not p.is_file() or p.is_symlink():
        raise ValueError("missing_original_frozen_run_index:"+rid)
    raw=p.read_bytes()
    if digest(raw)!=run["sha"]:
        raise ValueError("original_frozen_index_sha_mismatch:"+rid)
    d=json.loads(raw)
    if str(d.get("github_run_id"))!=rid or d.get("production_ready") is not False or not isinstance(d.get("fixtures"),list):
        raise ValueError("original_frozen_index_identity_invalid:"+rid)
    return raw,d


def get_bundle(mid,rid,run,freeze_root,index_doc):
    fixtures=[x for x in index_doc["fixtures"] if isinstance(x,dict)
              and x.get("match_id")==mid and x.get("status")=="FROZEN_UNAUTHENTICATED_RESEARCH_ONLY"]
    if len(fixtures)!=1: raise ValueError("original_frozen_fixture_not_unique:"+mid)
    fixture=fixtures[0]; label=fixture.get("research_archive")
    if not isinstance(label,str) or not LABEL.fullmatch(label): raise ValueError("invalid_freeze_archive_label:"+mid)
    folder=Path(freeze_root)/rid/"freezes"/label
    files={k:(folder/name).read_bytes() for k,name in (
        ("manifest","manifest.json"),("input","input.json"),
        ("prediction","prediction.json"),("source_code","source_code.zip"))}
    if any(len(files[k])>LIMITS[k] for k in files): raise ValueError("frozen_bundle_size_limit:"+mid)
    m=json.loads(files["manifest"]); inp=json.loads(files["input"]); pred=json.loads(files["prediction"])
    if (digest(files["manifest"])!=fixture.get("manifest_sha256")
        or m.get("match_id")!=mid or m.get("kickoff_utc")!=fixture.get("espn_kickoff_utc")
        or m.get("schema_version")!=2 or m.get("production_ready") is not False
        or m.get("source_code_archived") is not True or pred.get("production_ready") is not False):
        raise ValueError("original_frozen_manifest_identity_invalid:"+mid)
    fs=m.get("file_sha256",{})
    if any(fs.get(name)!=digest(files[k]) for k,name in (
        ("input","input.json"),("prediction","prediction.json"),("source_code","source_code.zip"))):
        raise ValueError("original_frozen_bundle_hash_mismatch:"+mid)
    zip_check(files["source_code"],m)
    audited=audit_frozen(folder)
    if audited.get("issues"): raise ValueError("original_frozen_bundle_audit_failed:"+mid)
    target=inp.get("target",{}); notes=inp.get("research_source_notes",{})
    league=mid.split(":")[1] if mid.startswith("espn:") and len(mid.split(":"))==3 else ""
    if (league not in LEAGUES or target.get("match_id")!=mid or notes.get("fixture_id")!=mid
        or target.get("competition")!=LEAGUES[league]
        or target.get("kickoff_utc")!=fixture.get("espn_kickoff_utc")
        or notes.get("production_ready") is not False):
        raise ValueError("frozen_input_fixture_identity_invalid:"+mid)
    record={"match_id":mid,"earliest_frozen_run":rid,"registered_index_sha256":run["sha"],
        "original_frozen_archive_id":label,"kickoff_utc":fixture["espn_kickoff_utc"],
        "original_frozen_manifest_sha256":digest(files["manifest"]),
        "original_frozen_input_sha256":digest(files["input"]),
        "original_frozen_prediction_sha256":digest(files["prediction"]),
        "original_frozen_source_code_zip_sha256":digest(files["source_code"]),
        "model_version":m.get("model_version"),"model_commit_sha_declared":m.get("model_commit_sha"),
        "source_bundle_format":m.get("source_bundle_format"),
        "publisher_identity_authenticated":False,"external_timestamp_verified":False,
        "production_ready":False}
    record["record_sha256"]=sha_obj(record)
    return record,files


def check(registry,index,root):
    policy(index); run_info,owners=_registry_owners(registry)
    byrun={}; bycase={}
    if [x.get("run_id") for x in index["runs"]] != sorted([x.get("run_id") for x in index["runs"]], key=int):
        raise ValueError("archived_frozen_run_rows_not_sorted")
    for row in index["runs"]:
        rid=row.get("run_id")
        if not isinstance(rid,str) or rid in byrun or rid not in run_info: raise ValueError("unknown_or_duplicate_archived_freeze_run")
        if (row.get("registered_index_sha256")!=run_info[rid]["sha"]
            or row.get("original_index_sha256")!=run_info[rid]["sha"]
            or row.get("production_ready") is not False or row.get("external_timestamp_verified") is not False
            or sha_obj({k:v for k,v in row.items() if k!="record_sha256"})!=row.get("record_sha256")):
            raise ValueError("archived_freeze_run_binding_invalid")
        raw=decode_frozen_blob(root,"index",row["original_index_sha256"])
        doc=json.loads(raw)
        if str(doc.get("github_run_id"))!=rid or doc.get("production_ready") is not False: raise ValueError("archived_original_index_invalid")
        byrun[rid]=row
    if [x.get("match_id") for x in index["cases"]] != sorted([x.get("match_id") for x in index["cases"]]):
        raise ValueError("archived_frozen_case_rows_not_sorted")
    for row in index["cases"]:
        mid=row.get("match_id")
        if not isinstance(mid,str) or mid in bycase or mid not in owners: raise ValueError("unknown_or_duplicate_archived_freeze_case")
        rid=owners[mid]
        if (row.get("earliest_frozen_run")!=rid or row.get("registered_index_sha256")!=run_info[rid]["sha"]
            or row.get("publisher_identity_authenticated") is not False
            or row.get("external_timestamp_verified") is not False or row.get("production_ready") is not False
            or sha_obj({k:v for k,v in row.items() if k!="record_sha256"})!=row.get("record_sha256")):
            raise ValueError("archived_freeze_case_binding_invalid:"+mid)
        if rid not in byrun: raise ValueError("missing_archived_frozen_run_index:"+rid)
        rawidx=decode_frozen_blob(root,"index",byrun[rid]["original_index_sha256"])
        idx=json.loads(rawidx)
        fs=[x for x in idx.get("fixtures",[]) if isinstance(x,dict) and x.get("match_id")==mid
            and x.get("status")=="FROZEN_UNAUTHENTICATED_RESEARCH_ONLY"]
        if len(fs)!=1 or fs[0].get("research_archive")!=row.get("original_frozen_archive_id"):
            raise ValueError("archived_freeze_index_case_mismatch:"+mid)
        raw={}
        for kind,field in (("manifest","original_frozen_manifest_sha256"),("input","original_frozen_input_sha256"),
                           ("prediction","original_frozen_prediction_sha256"),("source_code","original_frozen_source_code_zip_sha256")):
            raw[kind]=decode_frozen_blob(root,kind,row[field])
        m=json.loads(raw["manifest"]); inp=json.loads(raw["input"]); pred=json.loads(raw["prediction"])
        league=mid.split(":")[1] if mid.startswith("espn:") and len(mid.split(":"))==3 else ""
        if (digest(raw["manifest"])!=fs[0].get("manifest_sha256") or m.get("match_id")!=mid
            or m.get("kickoff_utc")!=row.get("kickoff_utc") or m.get("schema_version")!=2
            or m.get("source_code_archived") is not True or m.get("production_ready") is not False
            or m.get("model_version")!=row.get("model_version")
            or m.get("model_commit_sha")!=row.get("model_commit_sha_declared")
            or m.get("source_bundle_format")!=row.get("source_bundle_format")
            or m.get("file_sha256",{}).get("input.json")!=digest(raw["input"])
            or m.get("file_sha256",{}).get("prediction.json")!=digest(raw["prediction"])
            or m.get("file_sha256",{}).get("source_code.zip")!=digest(raw["source_code"])
            or pred.get("production_ready") is not False):
            raise ValueError("archived_freeze_bundle_manifest_mismatch:"+mid)
        target=inp.get("target",{}); notes=inp.get("research_source_notes",{})
        if target.get("match_id")!=mid or notes.get("fixture_id")!=mid or target.get("kickoff_utc")!=row.get("kickoff_utc") or notes.get("production_ready") is not False:
            raise ValueError("archived_freeze_input_identity_mismatch:"+mid)
        zip_check(raw["source_code"],m); bycase[mid]=row
    # New registry entries must never erase historical exact bytes. An old
    # 34-case archive can legitimately be a PARTIAL 50-case current archive.
    # Require that every archived earliest-owner run contains ALL of its
    # uniquely first-owned cases; no half-restored run is accepted.
    saved_owners={owners[mid] for mid in bycase}
    if set(byrun)!=saved_owners:
        raise ValueError("archived_owner_run_and_case_set_mismatch")
    for rid in byrun:
        wanted={mid for mid,owner in owners.items() if owner==rid}
        saved={mid for mid in bycase if owners[mid]==rid}
        if saved!=wanted:
            raise ValueError("partial_original_owner_run_cases_not_restorable")
    complete=set(bycase)==set(owners) and saved_owners==set(owners.values())
    if index.get("original_model_inputs_persisted") is not bool(bycase):
        raise ValueError("frozen_archive_saved_bytes_presence_flag_disagrees")
    counts={k:set() for k in ("index","manifest","input","prediction","source_code")}
    for x in byrun.values(): counts["index"].add(x["original_index_sha256"])
    for x in bycase.values():
        counts["manifest"].add(x["original_frozen_manifest_sha256"]); counts["input"].add(x["original_frozen_input_sha256"])
        counts["prediction"].add(x["original_frozen_prediction_sha256"]); counts["source_code"].add(x["original_frozen_source_code_zip_sha256"])
    return {"status":(
            "VALID_ORIGINAL_FROZEN_FORECAST_BYTES_RETAINED_RESEARCH_ONLY" if complete
            else "PARTIAL_ORIGINAL_FROZEN_FORECAST_BYTES_VERIFIED_NEEDS_NEW_RUNS"),
        "registered_distinct_fixtures":len(owners),"durably_archived_earliest_frozen_forecasts":len(bycase),
        "original_registered_run_indexes":len(byrun),"complete_for_all_first_frozen_forecasts":complete,
        "archived_original_owner_run_sets_complete":True,
        "missing_earliest_owner_run_ids":sorted(set(owners.values())-set(byrun),key=int),
        "missing_earliest_frozen_forecasts":len(owners)-len(bycase),
        "unique_content_addressed_file_counts":{k:len(v) for k,v in counts.items()},
        "publisher_identity_authenticated":False,"external_freeze_clock_verified":False,"production_ready":False}


def ingest(registry,existing,*,frozen_root,archive_root):
    policy(existing); run_info,owners=_registry_owners(registry)
    if existing["cases"]:
        report=check(registry,existing,archive_root)
        if report["complete_for_all_first_frozen_forecasts"]: return existing,{**report,"new_records":0,"new_files":0}
        raise ValueError("existing_frozen_archive_is_not_complete")
    cases=[]; runs=[]; staged={}
    index_docs={}
    for rid in sorted({owners[x] for x in owners},key=int):
        raw,doc=load_index(frozen_root,rid,run_info[rid],archive_root); index_docs[rid]=doc
        staged[path_for(archive_root,"index",digest(raw))]=encoded_blob(raw)
        row={"run_id":rid,"registered_index_sha256":run_info[rid]["sha"],
             "original_index_sha256":digest(raw),"external_timestamp_verified":False,"production_ready":False}
        row["record_sha256"]=sha_obj(row); runs.append(row)
    for mid in sorted(owners):
        rid=owners[mid]; record,files=get_bundle(mid,rid,run_info[rid],frozen_root,index_docs[rid]); cases.append(record)
        for kind,raw in files.items():
            sha=digest(raw); p=path_for(archive_root,kind,sha); data=encoded_blob(raw)
            if p.exists():
                if decode_frozen_blob(archive_root,kind,sha)!=raw: raise ValueError("preexisting_frozen_payload_conflict")
            else: staged[p]=data
    for p,data in sorted(staged.items(),key=lambda x:str(x[0])):
        p.parent.mkdir(parents=True,exist_ok=True)
        if p.exists():
            if p.read_bytes()!=data: raise ValueError("refusing_to_overwrite_content_addressed_frozen_payload")
        else:
            with p.open("xb") as f: f.write(data)
    saved={**existing,"runs":runs,"cases":cases,"original_model_inputs_persisted":True}
    report=check(registry,saved,archive_root)
    if report["complete_for_all_first_frozen_forecasts"] is not True: raise ValueError("frozen_forecast_archive_incomplete")
    return saved,{**report,"new_records":len(cases),"new_files":len(staged),"production_ready":False}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--registry",type=Path,required=True)
    p.add_argument("--existing",type=Path,required=True); p.add_argument("--frozen-root",type=Path)
    p.add_argument("--archive-root",type=Path,required=True); p.add_argument("--output",type=Path,required=True)
    p.add_argument("--audit-output",type=Path,required=True); p.add_argument("--verify-only",action="store_true")
    a=p.parse_args(argv)
    if (a.output.exists() and not a.verify_only) or a.audit_output.exists():
        print("refusing_to_overwrite_frozen_forecast_archive_report",file=sys.stderr); return 2
    try:
        registry=json.loads(a.registry.read_bytes()); existing=json.loads(a.existing.read_bytes()) if a.existing.is_file() else empty_index()
        if a.verify_only:
            if a.output!=a.existing: raise ValueError("verify_only_output_must_match_existing")
            report=check(registry,existing,a.archive_root)
        else:
            if a.frozen_root is None: raise ValueError("missing_original_frozen_artifact_root")
            saved,report=ingest(registry,existing,frozen_root=a.frozen_root,archive_root=a.archive_root)
            a.output.write_text(json.dumps(saved,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
        a.audit_output.write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
        print(json.dumps(report,ensure_ascii=False))
        # Byte-perfect OLD owner runs remain usable for restore(), but a
        # verify-only release acceptance must not pass a partial NEW registry.
        return 0 if (not a.verify_only or
                     report["complete_for_all_first_frozen_forecasts"]) else 1
    except (OSError,ValueError,TypeError,KeyError,OverflowError,AssertionError,zipfile.BadZipFile) as exc:
        print("DURABLE_FROZEN_FORECAST_ARCHIVE_BLOCKED: "+str(exc)[:300],file=sys.stderr); return 2


if __name__=="__main__":
    raise SystemExit(main())
