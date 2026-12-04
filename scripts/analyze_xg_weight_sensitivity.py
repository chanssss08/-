#!/usr/bin/env python3
"""Predeclared historical-xG weight sensitivity analysis; diagnostic only."""
from __future__ import annotations
import json, math
from collections import defaultdict
from pathlib import Path
from datetime import datetime, timezone
try:
    from .date_batches import iter_date_batches
    from .import_understat_xg import norm_team
    from .backtest_historical_xg import outcome_probs, score, fixture_identity, TEST_SEASONS, HOLDOUT_SEASON, MIN_PRIOR, SHRINK
except ImportError:
    from date_batches import iter_date_batches
    from import_understat_xg import norm_team
    from backtest_historical_xg import outcome_probs, score, fixture_identity, TEST_SEASONS, HOLDOUT_SEASON, MIN_PRIOR, SHRINK

ROOT=Path(__file__).resolve().parents[1]
RESULTS=ROOT/"data/matches/openfootball_2018_2025.jsonl"
XG=ROOT/"data/matches/understat_xg_2018_2026.jsonl"
OUT=ROOT/"data/matches/xg_weight_sensitivity.json"
WEIGHTS=(0.0,0.25,0.5,0.75,1.0)

def summarize(items):
    n=len(items)
    if not n: return {"matches":0,"log_loss":None,"brier_score":None,"direction_accuracy":None}
    return {"matches":n,"log_loss":round(sum(x["log_loss"] for x in items)/n,6),
            "brier_score":round(sum(x["brier"] for x in items)/n,6),
            "direction_accuracy":round(sum(x["pick"] for x in items)/n,6)}

def main():
    if not RESULTS.exists() or not XG.exists(): raise SystemExit("Required results/xG archive missing")
    results=[json.loads(s) for s in RESULTS.read_text(encoding="utf-8").splitlines() if s.strip()]
    xrows=[json.loads(s) for s in XG.read_text(encoding="utf-8").splitlines() if s.strip()]
    def key(r): return (r.get("league"),str(r.get("date",""))[:10],norm_team(r.get("home_team")),norm_team(r.get("away_team")))
    xmap={}
    for x in xrows:
        k=key(x)
        if k in xmap: raise SystemExit("Duplicate xG fixture key: "+repr(k))
        xmap[k]=x
    matched={}
    seen=set()
    for r in results:
        ident=fixture_identity(r)
        if ident in seen: raise SystemExit("Duplicate result fixture identity: "+repr(ident))
        seen.add(ident)
        x=xmap.get(key(r))
        if x is None: continue
        try: hx,ax=float(x["home_xg"]),float(x["away_xg"])
        except (KeyError,TypeError,ValueError): continue
        if math.isfinite(hx) and math.isfinite(ax) and 0<=hx<=8 and 0<=ax<=8: matched[ident]=(hx,ax)
    rows=sorted(results,key=lambda r:(r["date"],r["league"],r["match_id"]))
    stats=defaultdict(lambda:defaultdict(lambda:[0.0,0]))
    league_goals=defaultdict(lambda:[0.0,0]); league_xg=defaultdict(lambda:[0.0,0]); league_n=defaultdict(int)
    predictions={w:[] for w in WEIGHTS}
    for date,batch in iter_date_batches(rows):
        for r in batch:
            season=str(r.get("season"))
            if season not in TEST_SEASONS and season!=HOLDOUT_SEASON: continue
            lg,home,away=r["league"],r["home_team"],r["away_team"]
            if league_n[lg]<MIN_PRIOR or fixture_identity(r) not in matched: continue
            avg_goals=max(.2,league_goals[lg][0]/max(1,league_goals[lg][1]))
            avg_xg=max(.2,league_xg[lg][0]/max(1,league_xg[lg][1])) if league_xg[lg][1] else avg_goals
            def rate(team,venue,side,default):
                total,n=stats[(lg,team)][venue+"_"+side]
                return (total+SHRINK*default)/(n+SHRINK)
            gh=max(.15,min(4.5,(rate(home,"home","gf",avg_goals)+rate(away,"away","ga",avg_goals))/2))
            ga=max(.15,min(4.5,(rate(away,"away","gf",avg_goals)+rate(home,"home","ga",avg_goals))/2))
            xh=max(.15,min(4.5,(rate(home,"home","xgf",avg_xg)+rate(away,"away","xga",avg_xg))/2))
            xa=max(.15,min(4.5,(rate(away,"away","xgf",avg_xg)+rate(home,"home","xga",avg_xg))/2))
            actual=r["result"]
            for w in WEIGHTS:
                ph=gh*(1-w)+xh*w; pa=ga*(1-w)+xa*w
                p=outcome_probs(ph,pa)
                predictions[w].append({"season":season,"league":lg,"date":date,**score(actual,p)})
        # Update only after all predictions for this date.
        for r in batch:
            lg,home,away=r["league"],r["home_team"],r["away_team"]
            hg,ag=float(r["home_goals"]),float(r["away_goals"])
            stats[(lg,home)]["home_gf"][0]+=hg; stats[(lg,home)]["home_gf"][1]+=1
            stats[(lg,home)]["home_ga"][0]+=ag; stats[(lg,home)]["home_ga"][1]+=1
            stats[(lg,away)]["away_gf"][0]+=ag; stats[(lg,away)]["away_gf"][1]+=1
            stats[(lg,away)]["away_ga"][0]+=hg; stats[(lg,away)]["away_ga"][1]+=1
            league_goals[lg][0]+=hg+ag; league_goals[lg][1]+=2; league_n[lg]+=1
            xv=matched.get(fixture_identity(r))
            if xv:
                hx,ax=xv
                stats[(lg,home)]["home_xgf"][0]+=hx; stats[(lg,home)]["home_xgf"][1]+=1
                stats[(lg,home)]["home_xga"][0]+=ax; stats[(lg,home)]["home_xga"][1]+=1
                stats[(lg,away)]["away_xgf"][0]+=ax; stats[(lg,away)]["away_xgf"][1]+=1
                stats[(lg,away)]["away_xga"][0]+=hx; stats[(lg,away)]["away_xga"][1]+=1
                league_xg[lg][0]+=hx+ax; league_xg[lg][1]+=2
    common={str(w):summarize(predictions[w]) for w in WEIGHTS}
    holdout={str(w):summarize([p for p in predictions[w] if p["season"]==HOLDOUT_SEASON]) for w in WEIGHTS}
    by_league={}
    for lg in sorted({p["league"] for p in predictions[0.0]}):
        by_league[lg]={str(w):summarize([p for p in predictions[w] if p["league"]==lg]) for w in WEIGHTS}
    report={"generated_at_utc":datetime.now(timezone.utc).isoformat(),"status":"DIAGNOSTIC_ONLY_NOT_PRODUCTION_VALIDATION",
      "protocol":"weights predeclared as 0, .25, .5, .75, 1; same paired xG-covered fixtures; chronological date batches; no same-day leakage; 2025-26 independent holdout",
      "result_records":len(results),"xg_archive_records":len(xrows),"valid_xg_matches":len(matched),
      "weights":list(WEIGHTS),"all_test_seasons":common,"independent_holdout_2025_26":holdout,"by_league":by_league,
      "selection_warning":"Do not select a production weight from the test seasons; holdout is for confirmation only."}
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    json.loads(OUT.read_text(encoding="utf-8"))
    print(json.dumps({"output":str(OUT),"status":report["status"],"all_test_seasons":common,"holdout":holdout},ensure_ascii=False))

if __name__=="__main__": main()
