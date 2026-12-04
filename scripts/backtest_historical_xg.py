#!/usr/bin/env python3
"""Leakage-safe paired comparison: goals-only team Poisson vs historical-xG Poisson.

Only prior completed fixtures contribute to team xG rates. Current-match xG is never
used as a predictor. Missing xG fixtures are excluded from BOTH paired comparisons.
This is a diagnostic experiment, not a production model promotion.
"""
from __future__ import annotations
import json, math, random
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
try:
    from .date_batches import iter_date_batches
    from .import_understat_xg import norm_team
except ImportError:
    from date_batches import iter_date_batches
    from import_understat_xg import norm_team

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "data/matches/openfootball_2018_2025.jsonl"
XG = ROOT / "data/matches/understat_xg_2018_2026.jsonl"
AUDIT = ROOT / "data/matches/xg_paired_backtest.json"
TEST_SEASONS = {"2022-23", "2023-24", "2024-25"}
HOLDOUT_SEASON = "2025-26"
CLASSES = ("H", "D", "A")
MIN_PRIOR = 100
SHRINK = 8.0

def pois(lam, cap=10):
    lam=max(.05,min(6.0,float(lam)))
    p=[math.exp(-lam)]
    for k in range(1,cap+1): p.append(p[-1]*lam/k)
    s=sum(p)
    return [v/s for v in p]

def outcome_probs(h,a):
    hp,ap=pois(h),pois(a)
    p={"H":0.0,"D":0.0,"A":0.0}
    for i,x in enumerate(hp):
        for j,y in enumerate(ap): p["H" if i>j else "A" if i<j else "D"]+=x*y
    z=sum(p.values())
    return {k:v/z for k,v in p.items()}

def fixture_identity(r):
    """Stable identity across seasons/leagues; match_id alone is not guaranteed globally unique."""
    return (str(r.get("season", "")), str(r.get("league", "")), str(r.get("date", ""))[:10],
            norm_team(r.get("home_team")), norm_team(r.get("away_team")))

def score(actual,p):
    return {"log_loss":-math.log(max(1e-15,p[actual])),
            "brier":sum((p[k]-(1.0 if k==actual else 0.0))**2 for k in CLASSES),
            "pick":max(CLASSES,key=lambda k:p[k])==actual}

def main():
    if not RESULTS.exists() or not XG.exists(): raise SystemExit("Required result or xG archive missing")
    results=[json.loads(x) for x in RESULTS.read_text(encoding="utf-8").splitlines() if x.strip()]
    xrows=[json.loads(x) for x in XG.read_text(encoding="utf-8").splitlines() if x.strip()]
    def key(r): return (r.get("league"),str(r.get("date",""))[:10],norm_team(r.get("home_team")),norm_team(r.get("away_team")) )
    # Exact normalized fixture keys only; duplicate xG keys are fatal, never silently overwritten.
    xmap={}
    for x in xrows:
        k=key(x)
        if k in xmap: raise SystemExit("Duplicate xG fixture key: "+repr(k))
        xmap[k]=x
    matched={}
    result_ids=set()
    for r in results:
        identity=fixture_identity(r)
        if identity in result_ids:
            raise SystemExit("Duplicate result fixture identity: "+repr(identity))
        result_ids.add(identity)
        x=xmap.get(key(r))
        if x is not None:
            try:
                hx=float(x["home_xg"]); ax=float(x["away_xg"])
            except (KeyError,TypeError,ValueError): continue
            if math.isfinite(hx) and math.isfinite(ax) and 0<=hx<=8 and 0<=ax<=8:
                matched[fixture_identity(r)]=(hx,ax)
    rows=sorted(results,key=lambda r:(r["date"],r["league"],r["match_id"]))
    stats=defaultdict(lambda:defaultdict(lambda:[0.0,0]))
    league_goals=defaultdict(lambda:[0.0,0])
    league_xg=defaultdict(lambda:[0.0,0])
    league_n=defaultdict(int)
    preds={"goals_only":[],"historical_xg":[]}
    paired_eligible=0
    for date,batch in iter_date_batches(rows):
        for r in batch:
            season=r.get("season")
            if str(season) not in TEST_SEASONS and str(season)!=HOLDOUT_SEASON: continue
            lg,home,away=r["league"],r["home_team"],r["away_team"]
            if league_n[lg] < MIN_PRIOR or fixture_identity(r) not in matched: continue
            avg_goals=max(.2,league_goals[lg][0]/max(1,league_goals[lg][1]))
            avg_xg=max(.2,league_xg[lg][0]/max(1,league_xg[lg][1])) if league_xg[lg][1] else avg_goals
            def rate(team,venue,side,default):
                s,n=stats[(lg,team)][venue+"_"+side]
                return (s+SHRINK*default)/(n+SHRINK)
            # League averages are per-team rates, so use them directly as shrinkage priors.
            gh=max(.15,min(4.5,(rate(home,"home","gf",avg_goals)+rate(away,"away","ga",avg_goals))/2))
            ga=max(.15,min(4.5,(rate(away,"away","gf",avg_goals)+rate(home,"home","ga",avg_goals))/2))
            # xG estimates use only previous matches’ sourced xG.
            xh=max(.15,min(4.5,(rate(home,"home","xgf",avg_xg)+rate(away,"away","xga",avg_xg))/2))
            xa=max(.15,min(4.5,(rate(away,"away","xgf",avg_xg)+rate(home,"home","xga",avg_xg))/2))
            # Blend strength estimate 50/50, fixed a priori; no tuning on test outcomes.
            mh,ma=(gh+xh)/2,(ga+xa)/2
            actual=r["result"]
            pg=outcome_probs(gh,ga); px=outcome_probs(mh,ma)
            sg,sx=score(actual,pg),score(actual,px)
            common={"match_id":r["match_id"],"date":date,"season":str(season),"league":lg,"actual":actual}
            preds["goals_only"].append({**common,"probabilities":pg,**sg})
            preds["historical_xg"].append({**common,"probabilities":px,**sx})
            paired_eligible+=1
        # Update only after all predictions for a date; all xG values are prior-match features.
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
                xh,xa=xv
                stats[(lg,home)]["home_xgf"][0]+=xh; stats[(lg,home)]["home_xgf"][1]+=1
                stats[(lg,home)]["home_xga"][0]+=xa; stats[(lg,home)]["home_xga"][1]+=1
                stats[(lg,away)]["away_xgf"][0]+=xa; stats[(lg,away)]["away_xgf"][1]+=1
                stats[(lg,away)]["away_xga"][0]+=xh; stats[(lg,away)]["away_xga"][1]+=1
                league_xg[lg][0]+=xh+xa; league_xg[lg][1]+=2
    def summary(items):
        n=len(items)
        return {"matches":n,"log_loss":round(sum(x["log_loss"] for x in items)/n,6) if n else None,
                "brier_score":round(sum(x["brier"] for x in items)/n,6) if n else None,
                "direction_accuracy":round(sum(x["pick"] for x in items)/n,6) if n else None}
    groups={}
    for season in sorted(TEST_SEASONS|{HOLDOUT_SEASON}):
        a=[x for x in preds["goals_only"] if x["season"]==season]
        b=[x for x in preds["historical_xg"] if x["season"]==season]
        groups[season]={"goals_only":summary(a),"historical_xg":summary(b),
            "delta_goals_minus_xg":{"log_loss":round(summary(a)["log_loss"]-summary(b)["log_loss"],6) if a and b else None,
             "brier_score":round(summary(a)["brier_score"]-summary(b)["brier_score"],6) if a and b else None}}
    def paired_bootstrap(seasons, replicates=2000, seed=20261015):
        g={(x["season"],x["league"],x["date"],x["match_id"]):x for x in preds["goals_only"] if x["season"] in seasons}
        x={(x["season"],x["league"],x["date"],x["match_id"]):x for x in preds["historical_xg"] if x["season"] in seasons}
        pairs=[]
        for mid in sorted(set(g)&set(x)):
            a,b=g[mid],x[mid]
            if a["date"]!=b["date"] or a["actual"]!=b["actual"]: raise SystemExit("Paired prediction mismatch: "+str(mid))
            pairs.append((a["date"],a["log_loss"]-b["log_loss"],a["brier"]-b["brier"]))
        clusters=defaultdict(list)
        for date,dl,db in pairs: clusters[date].append((dl,db))
        dates=sorted(clusters)
        if not dates: return {"matches":0,"dates":0,"replicates":0}
        obs=[sum(p[i] for p in pairs)/len(pairs) for i in (1,2)]
        rng=random.Random(seed); boot=[[],[]]
        for _ in range(replicates):
            vals=[[],[]]
            for date in (rng.choice(dates) for _ in dates):
                for dl,db in clusters[date]: vals[0].append(dl); vals[1].append(db)
            for i in (0,1): boot[i].append(sum(vals[i])/len(vals[i]))
        def ci(v):
            v=sorted(v); return [round(v[int((len(v)-1)*0.025)],6),round(v[int((len(v)-1)*0.975)],6)]
        return {"matches":len(pairs),"dates":len(dates),"replicates":replicates,"seed":seed,
          "delta_definition":"goals_only minus historical_xg; positive favors historical_xg",
          "observed_delta":{"log_loss":round(obs[0],6),"brier_score":round(obs[1],6)},
          "confidence_interval_95":{"log_loss":ci(boot[0]),"brier_score":ci(boot[1])}}
    league_groups={}
    for league in sorted({x["league"] for x in preds["goals_only"]}):
        a=[x for x in preds["goals_only"] if x["league"]==league]
        b=[x for x in preds["historical_xg"] if x["league"]==league]
        sa,sb=summary(a),summary(b)
        league_groups[league]={"matches":len(a),"goals_only":sa,"historical_xg":sb,
          "delta_goals_minus_xg":{"log_loss":round(sa["log_loss"]-sb["log_loss"],6) if sa["log_loss"] is not None and sb["log_loss"] is not None else None,
          "brier_score":round(sa["brier_score"]-sb["brier_score"],6) if sa["brier_score"] is not None and sb["brier_score"] is not None else None}}
    uncertainty={"all_test_seasons":paired_bootstrap(TEST_SEASONS),
      "independent_holdout_2025_26":paired_bootstrap({HOLDOUT_SEASON})}
    report={"generated_at_utc":datetime.now(timezone.utc).isoformat(),
      "status":"DIAGNOSTIC_ONLY_NOT_PRODUCTION_VALIDATION",
      "protocol":"exact fixture join; paired xG-covered fixtures only; chronological date batches; prior-match xG only; fixed 50/50 blend; no same-day leakage",
      "xg_archive_records":len(xrows),"result_records":len(results),"matched_result_rows_with_valid_xg":len(matched),
      "test_seasons":sorted(TEST_SEASONS),"independent_holdout_season":HOLDOUT_SEASON,
      "paired_predictions":paired_eligible,"by_season":groups,"by_league":league_groups,"paired_uncertainty":uncertainty,
      "overall":{"goals_only":summary(preds["goals_only"]),"historical_xg":summary(preds["historical_xg"])},
      "caveats":["Coverage uses exact normalized team strings and may be lower than the importer alias audit.",
       "The fixed blend is an experiment, not tuned or promoted.","No betting ROI or closing-line value is measured."]}
    AUDIT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({k:report[k] for k in ("status","matched_result_rows_with_valid_xg","paired_predictions","by_season","overall","paired_uncertainty")},ensure_ascii=False,indent=2))
    if paired_eligible==0: raise SystemExit("No paired predictions; inspect xG schema and fixture join")
if __name__=="__main__": main()
