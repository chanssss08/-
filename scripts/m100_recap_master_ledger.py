"""Deduplicate recovered football recaps across worksheet and JCZQ numbering.

Research-only: missing forecasts are never inferred from results, conflicting
records are blocked, and this ledger cannot authorize official accuracy claims.
"""
from __future__ import annotations
import argparse, json, re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE_CANDIDATES = (ROOT / "data/matches/jczq_2026_10_25_reconciliation.json", ROOT / "data/matches/recap_sources/recap_verified_available_38_matches.json", ROOT / "data/matches/recap_sources/additional_44_recaps.json")
DEFAULT_SOURCES = tuple(p for p in DEFAULT_SOURCE_CANDIDATES if p.exists())
DEFAULT_OUTPUT = ROOT / "data/matches/m100_recap_master_ledger.json"
SCORE_RE = re.compile(r"^\s*(\d{1,2})\s*[-:–—]\s*(\d{1,2})\s*$")
OU_RE = re.compile(r"^\s*([大小])\s*(\d+(?:\.\d+)?)\s*$")
ALIASES = {"皇马":"皇家马德里","皇家马德里":"皇家马德里","曼联":"曼彻斯特联","曼彻斯特联":"曼彻斯特联","rb莱比锡":"莱比锡","莱比锡红牛":"莱比锡","莱比锡":"莱比锡","洛杉矶fc":"洛杉矶fc","lafc":"洛杉矶fc","洛杉矶银河":"洛杉矶银河","ac米兰":"ac米兰","acmilan":"ac米兰","阿尔克马尔":"阿尔克马尔","az阿尔克马尔":"阿尔克马尔"}

def clean(v): return v.strip() if isinstance(v,str) and v.strip() else None

def read_rows(path):
    obj=json.loads(path.read_text(encoding="utf-8"))
    rows=obj if isinstance(obj,list) else next((obj[k] for k in ("rows","fixtures","cases","newly_identified_fixtures") if isinstance(obj,dict) and isinstance(obj.get(k),list)),None)
    if rows is None or any(not isinstance(r,dict) for r in rows): raise ValueError(f"{path}: unsupported rows")
    return rows

def row_date(r):
    for k in ("jc_date","date","kickoff_date","fixture_date"):
        v=clean(r.get(k))
        if v and re.match(r"^\d{4}-\d{2}-\d{2}",v): return v[:10]
    for k in ("batch","date_batch"):
        v=clean(r.get(k))
        if not v: continue
        m=re.search(r"(?<!\d)(20\d{2}-\d{2}-\d{2})(?!\d)",v)
        if m: return m.group(1)
        m=re.search(r"(?<!\d)(\d{1,2})-(\d{1,2})(?!\d)",v)
        if m:
            mo,day=map(int,m.groups())
            if 1<=mo<=12 and 1<=day<=31: return f"2026-{mo:02d}-{day:02d}"
    return None

def split_fixture(v):
    if not v:return None,None
    p=re.split(r"\s+(?:vs\.?|v\.?)\s+|\s*[—–－]\s*",v,maxsplit=1,flags=re.I)
    return (clean(p[0]),clean(p[1])) if len(p)==2 else (None,None)

def team(r,side):
    for k in (("home","home_team","home_name") if side=="home" else ("away","away_team","away_name")):
        if clean(r.get(k)):return clean(r[k])
    h,a=split_fixture(clean(r.get("fixture")));return h if side=="home" else a

def norm_team(v):
    if not v:return None
    k=re.sub(r"[\s._'’()（）\-]+","",v).casefold()
    return ALIASES.get(k,k)

def fixture_identity(r):
    d,h,a=row_date(r),norm_team(team(r,"home")),norm_team(team(r,"away"))
    return (d,h,a) if d and h and a and h!=a else None

def score_pair(r):
    for k in ("final_90min_score","final_score","actual_score","score","final"):
        v=r.get(k)
        if isinstance(v,str):
            m=SCORE_RE.fullmatch(v)
            if m:return int(m.group(1)),int(m.group(2))
        if isinstance(v,dict):
            h,a=v.get("home"),v.get("away")
            if type(h) is int and type(a) is int and h>=0 and a>=0:return h,a
    h,a=r.get("actual_home_goals",r.get("home_goals")),r.get("away_goals")
    return (h,a) if type(h) is int and type(a) is int and h>=0 and a>=0 else None

def result_code(s): return None if s is None else "H" if s[0]>s[1] else "A" if s[0]<s[1] else "D"

def direction(r):
    for k in ("predicted_outcomes","previous_predicted_outcomes"):
        v=r.get(k)
        if isinstance(v,list):
            out=tuple(sorted({x for x in v if x in {"H","D","A"}}))
            if out:return out
    v=r.get("predicted_1x2")
    if v in {"H","D","A"}:return (v,)
    p=re.sub(r"\s+",""," ".join(str(r.get(k) or "") for k in ("pre_match_primary_direction","previous_primary_direction","earlier_prediction","prediction")))
    if not p or any(x in p for x in ("未正式定向","未明确","数据不足","不计正式")):return None
    if any(x in p for x in ("主队不败","主不败","主胜防平","平/主","主/平","主胜/平")):return ("D","H")
    if any(x in p for x in ("客队不败","客不败","客胜防平","平/客","客/平","客胜/平")):return ("A","D")
    if "主胜" in p:return ("H",)
    if "客胜" in p:return ("A",)
    if p in {"平","平局","平局优先","平局倾向"}:return ("D",)
    return None

def score_suggestions(r):
    for k in ("pre_match_score_suggestions","earlier_score_suggestions","previous_score_suggestions","score_suggestions"):
        v=r.get(k)
        if isinstance(v,list):
            out=tuple(sorted({s for s in v if isinstance(s,str) and SCORE_RE.fullmatch(s)}))
            if out:return out
    return None

def total_pick(r):
    for k in ("total_direction","previous_total_direction","over_under_prediction"):
        v=clean(r.get(k));m=OU_RE.fullmatch(v) if v else None
        if m:return ("OVER" if m.group(1)=="大" else "UNDER",float(m.group(2)))
    return None

def settle_half(total,line,side):
    return ("WIN" if total>line else "PUSH" if total==line else "LOSS") if side=="OVER" else ("WIN" if total<line else "PUSH" if total==line else "LOSS")

def settle_total(total,pick):
    if pick is None:return None
    side,line=pick
    if round(line*100)%50==25:
        low=int(line*2)/2;legs=(settle_half(total,low,side),settle_half(total,low+.5,side));w,l,p=legs.count("WIN"),legs.count("LOSS"),legs.count("PUSH")
        if w==2:return "WIN"
        if l==2:return "LOSS"
        if w==1 and p==1:return "HALF_WIN"
        if l==1 and p==1:return "HALF_LOSS"
        if p==2:return "PUSH"
        return "MIXED"
    return settle_half(total,line,side)

def candidate(r,source):
    d,s,t=direction(r),score_suggestions(r),total_pick(r)
    if d is None and s is None and t is None:return None
    return {"source":source,"direction_set":list(d) if d else None,"score_suggestions":list(s) if s else None,"total_pick":{"side":t[0],"line":t[1]} if t else None,"provenance":"RECOVERED_CHAT_RECAP_NOT_IMMUTABLE_PREMATCH_FREEZE"}

def build_ledger(paths):
    grouped={};source_counts={};unidentifiable=[]
    for path in paths:
        rows=read_rows(path);source_counts[path.name]=len(rows)
        for i,r in enumerate(rows):
            key=fixture_identity(r)
            if key is None:unidentifiable.append({"source":path.name,"row":i,"reason":"missing_date_or_team_identity"});continue
            e=grouped.setdefault(key,{"fixture_key":{"date":key[0],"home":key[1],"away":key[2]},"display":{"home":team(r,"home"),"away":team(r,"away")},"source_rows":[],"scores_seen":[],"prediction_candidates":[]})
            s=score_pair(r)
            if s is not None:e["scores_seen"].append({"score":f"{s[0]}-{s[1]}","source":path.name,"row":i})
            c=candidate(r,path.name)
            if c:e["prediction_candidates"].append(c)
            e["source_rows"].append({"source":path.name,"row":i,"worksheet_number":r.get("number") or r.get("jc_number"),"jc_number":r.get("jc_number"),"older_worksheet_number":r.get("older_worksheet_number"),"league":r.get("league"),"score_status":r.get("score_status")})
    out=[];counts=Counter()
    for key,e in sorted(grouped.items()):
        us=sorted({x["score"] for x in e["scores_seen"]})
        if len(us)>1:rs,actual_score,actual="BLOCKED_CONFLICTING_RESULTS",None,None
        elif len(us)==1:rs,actual_score= "RESULT_RECORDED_SOURCE_NOT_IMMUTABLE",us[0];actual=result_code(tuple(map(int,actual_score.split("-"))))
        else:rs,actual_score,actual="RESULT_NOT_RECOVERED",None,None
        cs=e["prediction_candidates"];ds={tuple(c["direction_set"]) for c in cs if c["direction_set"]};ss={tuple(c["score_suggestions"]) for c in cs if c["score_suggestions"]};ts={(c["total_pick"]["side"],c["total_pick"]["line"]) for c in cs if c["total_pick"]}
        conflicts=(["direction_candidates_disagree"] if len(ds)>1 else [])+(["score_suggestions_disagree"] if len(ss)>1 else [])+(["total_candidates_disagree"] if len(ts)>1 else [])
        d=list(next(iter(ds))) if len(ds)==1 else None;sug=list(next(iter(ss))) if len(ss)==1 else None;t=next(iter(ts)) if len(ts)==1 else None
        ps="BLOCKED_CONFLICTING_RECOVERED_PREDICTIONS" if conflicts else "RECOVERED_CHAT_PREDICTION_NOT_IMMUTABLE_FREEZE" if d or sug or t else "NOT_EVALUABLE_MISSING_RECOVERED_PREDICTION"
        dh=sh=settlement=None
        if rs=="RESULT_RECORDED_SOURCE_NOT_IMMUTABLE" and not conflicts:
            if d and actual:dh=actual in d
            if sug and actual_score:sh=actual_score in sug
            if t and actual_score:
                h,a=map(int,actual_score.split("-"));settlement=settle_total(h+a,t)
        status="NOT_EVALUABLE"
        if rs=="BLOCKED_CONFLICTING_RESULTS":status=rs
        elif conflicts:status="BLOCKED_CONFLICTING_PREDICTIONS"
        elif rs=="RESULT_RECORDED_SOURCE_NOT_IMMUTABLE" and dh is not None:status="RESEARCH_DIRECTION_SCORED_NOT_OFFICIAL"
        elif rs=="RESULT_RECORDED_SOURCE_NOT_IMMUTABLE":status="RESULT_PRESENT_PREDICTION_MISSING_OR_PARTIAL"
        counts[status]+=1;counts[rs]+=1;counts[ps]+=1
        out.append({**e["fixture_key"],"home_display":e["display"]["home"],"away_display":e["display"]["away"],"source_rows":e["source_rows"],"sources_count":len(e["source_rows"]),"result_status":rs,"actual_score":actual_score,"actual_1x2":actual,"prediction_status":ps,"prediction_candidates":cs,"recovered_direction_set":d,"recovered_score_suggestions":sug,"recovered_total_pick":{"side":t[0],"line":t[1]} if t else None,"direction_hit_research_only":dh,"score_covered_research_only":sh,"total_settlement_research_only":settlement,"evaluation_status":status,"prediction_conflicts":conflicts})
    return {"schema_version":1,"status":"M100_RECAP_MASTER_LEDGER_RESEARCH_ONLY","generated_at_utc":datetime.now(timezone.utc).isoformat(),"source_row_counts":source_counts,"source_rows_total":sum(source_counts.values()),"unique_fixture_count":len(out),"duplicate_rows_collapsed":sum(source_counts.values())-len(out)-len(unidentifiable),"unidentifiable_rows":unidentifiable,"evaluation_counts":dict(counts),"fixtures_with_recovered_prediction":sum(bool(x["prediction_candidates"]) for x in out),"fixtures_without_recovered_prediction":sum(not x["prediction_candidates"] for x in out),"conflicting_result_fixtures":sum(x["result_status"]=="BLOCKED_CONFLICTING_RESULTS" for x in out),"conflicting_prediction_fixtures":sum(bool(x["prediction_conflicts"]) for x in out),"official_accuracy_authorized":False,"immutable_prematch_forecast_archive_verified":False,"production_ready":False,"limitations":["Recovered chat recaps are not immutable pre-match forecasts.","Missing forecasts remain NOT_EVALUABLE; predictions are never inferred from final scores.","Conflicting scores or predictions are blocked rather than overwritten.","Identity uses date plus normalized home/away teams; ambiguous fuzzy matches are prohibited.","This ledger cannot authorize official M100 accuracy claims or production release."],"fixtures":out}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--sources",nargs="*",type=Path,default=list(DEFAULT_SOURCES));p.add_argument("--output",type=Path,default=DEFAULT_OUTPUT);a=p.parse_args(argv)
    r=build_ledger(a.sources);a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    keys=("status","source_row_counts","source_rows_total","unique_fixture_count","duplicate_rows_collapsed","fixtures_with_recovered_prediction","fixtures_without_recovered_prediction","conflicting_result_fixtures","conflicting_prediction_fixtures","official_accuracy_authorized","production_ready")
    print(json.dumps({k:r[k] for k in keys},ensure_ascii=False,indent=2));return 0
if __name__=="__main__":raise SystemExit(main())
