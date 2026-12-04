"""Replay archived frozen M100 forecasts under a network-denied audit hook."""
from __future__ import annotations
import argparse, hashlib, json, os, stat, subprocess, sys, tempfile, zipfile
from io import BytesIO
from pathlib import Path, PurePosixPath

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_durable_frozen_forecast_archive import (
    LIMITS, check as check_archive, decode_frozen_blob, path_for,
)


def canonical_sha(value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _extract_source(raw, expected, dest):
    dest=Path(dest).resolve()
    dest.mkdir(parents=True,exist_ok=True)
    try:
        with zipfile.ZipFile(BytesIO(raw),"r") as z:
            if z.testzip() is not None or set(z.namelist())!=set(expected):
                raise ValueError("source_bundle_inventory_mismatch")
            for info in z.infolist():
                name=info.filename
                rel=PurePosixPath(name)
                mode=(info.external_attr>>16)&0o170000
                if (rel.is_absolute() or not rel.parts or ".." in rel.parts
                    or "\\" in name or info.is_dir() or mode==stat.S_IFLNK):
                    raise ValueError("unsafe_source_bundle_member")
                member=z.read(info)
                if hashlib.sha256(member).hexdigest()!=expected[name]:
                    raise ValueError("source_bundle_member_sha_mismatch:"+name)
                target=(dest.joinpath(*rel.parts)).resolve()
                if not target.is_relative_to(dest):
                    raise ValueError("source_bundle_path_escape")
                target.parent.mkdir(parents=True,exist_ok=True)
                with target.open("xb") as fp:
                    fp.write(member)
    except (OSError,zipfile.BadZipFile,RuntimeError) as exc:
        raise ValueError("invalid_frozen_source_bundle") from exc
    if not (dest/"analyze_m100.py").is_file():
        raise ValueError("original_replay_entrypoint_missing")
    return dest


_GUARDED_RUN = r"""
import os, runpy, sys
from pathlib import Path
src=Path(sys.argv[1]).resolve()
work=Path(sys.argv[2]).resolve()
input_path=Path(sys.argv[3]).resolve()
output_path=Path(sys.argv[4]).resolve()
def guard(event,args):
    if event.startswith("socket.") or event in {
        "subprocess.Popen","os.system","os.exec","os.spawn","ctypes.dlopen",
        "socket.getaddrinfo","socket.gethostbyname","socket.gethostbyaddr"}:
        raise PermissionError("network/process access denied during frozen forecast replay")
    if event=="open" and args:
        path=args[0]
        mode=args[1] if len(args)>1 else None
        flags=args[2] if len(args)>2 and isinstance(args[2],int) else 0
        writing=(isinstance(mode,str) and any(ch in mode for ch in "wax+")) or bool(flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        if writing and isinstance(path,(str,bytes,os.PathLike)):
            target=Path(os.fsdecode(path))
            if not target.is_absolute(): target=Path.cwd()/target
            if not target.resolve().is_relative_to(work):
                raise PermissionError("write outside temporary replay directory denied")
sys.addaudithook(guard)
sys.path.insert(0,str(src))
sys.argv=[str(src/"analyze_m100.py"),"--input",str(input_path),"--output",str(output_path)]
runpy.run_path(str(src/"analyze_m100.py"),run_name="__main__")
"""


def replay_cohort(registry,index,archive_root,*,timeout_seconds=30,max_cases=None):
    cohort=check_archive(registry,index,archive_root)
    if not cohort.get("complete_for_all_first_frozen_forecasts"):
        raise ValueError("cannot_replay_incomplete_frozen_archive")
    cases=index["cases"]
    if max_cases is not None:
        if type(max_cases) is not int or max_cases<1:
            raise ValueError("invalid_replay_case_limit")
        cases=cases[:max_cases]
    outcomes=[]
    with tempfile.TemporaryDirectory(prefix="m100-frozen-replay-") as temp:
        work=Path(temp).resolve()
        source_dirs={}
        for case in cases:
            mid=case["match_id"]
            result={"match_id":mid,"source_code_sha256":case["original_frozen_source_code_zip_sha256"],
                    "original_prediction_sha256":case["original_frozen_prediction_sha256"],
                    "status":"ERROR","replay_prediction_canonical_sha256":None,"error":None}
            try:
                raw_input=decode_frozen_blob(archive_root,"input",case["original_frozen_input_sha256"])
                raw_pred=decode_frozen_blob(archive_root,"prediction",case["original_frozen_prediction_sha256"])
                raw_manifest=decode_frozen_blob(archive_root,"manifest",case["original_frozen_manifest_sha256"])
                manifest=json.loads(raw_manifest)
                source_sha=case["original_frozen_source_code_zip_sha256"]
                if source_sha not in source_dirs:
                    raw_source=decode_frozen_blob(archive_root,"source_code",source_sha)
                    src_dir=work/"source"/source_sha
                    source_dirs[source_sha]=_extract_source(raw_source,manifest["source_sha256"],src_dir)
                src_dir=source_dirs[source_sha]
                case_dir=work/"cases"/hashlib.sha256(mid.encode()).hexdigest()
                case_dir.mkdir(parents=True,exist_ok=False)
                input_path=case_dir/"input.json"; output_path=case_dir/"replay.json"
                input_path.write_bytes(raw_input)
                guard_path=case_dir/"run_guard.py"
                guard_path.write_text(_GUARDED_RUN,encoding="utf-8")
                env={"PATH":os.environ.get("PATH",""),"LANG":"C.UTF-8"}
                cmd=[sys.executable,"-I","-B","-c",_GUARDED_RUN,str(src_dir),str(work),str(input_path),str(output_path)]
                proc=subprocess.run(cmd,cwd=src_dir,env=env,timeout=timeout_seconds,
                                    capture_output=True,text=True,encoding="utf-8",errors="replace")
                if proc.returncode!=0:
                    raise ValueError("replay_process_failed:"+str(proc.returncode)+":"+proc.stderr[-500:])
                if not output_path.is_file() or output_path.stat().st_size>2_000_000:
                    raise ValueError("replay_output_missing_or_oversized")
                original=json.loads(raw_pred)
                replayed=json.loads(output_path.read_bytes())
                original_sha=canonical_sha(original); replay_sha=canonical_sha(replayed)
                result["original_prediction_canonical_sha256"]=original_sha
                result["replay_prediction_canonical_sha256"]=replay_sha
                result["status"]="MATCH" if original_sha==replay_sha else "MISMATCH"
                if result["status"]=="MISMATCH":
                    result["error"]="replayed prediction differs from immutable original prediction"
            except (OSError,ValueError,TypeError,KeyError,OverflowError,AssertionError,zipfile.BadZipFile,subprocess.TimeoutExpired) as exc:
                result["error"]=str(exc)[:700]
            outcomes.append(result)
    matched=sum(x["status"]=="MATCH" for x in outcomes)
    mismatched=sum(x["status"]=="MISMATCH" for x in outcomes)
    errors=sum(x["status"]=="ERROR" for x in outcomes)
    full=len(outcomes)==cohort["registered_distinct_fixtures"]
    return {"status":"FROZEN_FORECAST_REPLAY_ALL_MATCH" if matched==len(outcomes) and full else "FROZEN_FORECAST_REPLAY_DIAGNOSTIC",
            "registered_distinct_fixtures":cohort["registered_distinct_fixtures"],
            "replayed_cases":len(outcomes),"matched":matched,"mismatched":mismatched,"errors":errors,
            "complete_cohort_replayed":full,"all_original_predictions_reproduced":matched==len(outcomes) and full,
            "network_and_child_process_access_denied_in_replay":True,
            "official_m100_accuracy_authorized":False,"production_ready":False,"cases":outcomes}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--registry",type=Path,required=True)
    p.add_argument("--index",type=Path,required=True)
    p.add_argument("--archive-root",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--timeout-seconds",type=int,default=30)
    a=p.parse_args(argv)
    if a.output.exists():
        print("refusing_to_overwrite_frozen_replay_report",file=sys.stderr);return 2
    try:
        registry=json.loads(a.registry.read_bytes());index=json.loads(a.index.read_bytes())
        report=replay_cohort(registry,index,a.archive_root,timeout_seconds=a.timeout_seconds)
        a.output.write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")
        print(json.dumps({k:v for k,v in report.items() if k!="cases"},ensure_ascii=False))
        return 0 if report["all_original_predictions_reproduced"] else 2
    except (OSError,ValueError,TypeError,KeyError,OverflowError,AssertionError,zipfile.BadZipFile) as exc:
        print("FROZEN_FORECAST_REPLAY_BLOCKED: "+str(exc)[:300],file=sys.stderr);return 2


if __name__=="__main__":
    raise SystemExit(main())
