#!/usr/bin/env python3
"""Classify unmatched historical xG fixtures conservatively; never auto-join candidates."""
from __future__ import annotations
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from import_understat_xg import norm_team
from audit_xg_match_identity import triage_unmatched

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "data/matches/openfootball_2018_2025.jsonl"
XG = ROOT / "data/matches/understat_xg_2018_2026.jsonl"
OUT = ROOT / "data/matches/understat_xg_unmatched_audit.json"

def load(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

def fixture_key(row):
    return (row.get("league"), str(row.get("date", ""))[:10], norm_team(row.get("home_team")), norm_team(row.get("away_team")))

def main():
    if not RESULTS.exists() or not XG.exists():
        raise SystemExit("Required results or xG JSONL archive missing")
    results, xrows = load(RESULTS), load(XG)
    xmap = defaultdict(list)
    x_by_league_teams = defaultdict(list)
    for x in xrows:
        k = fixture_key(x)
        xmap[k].append(x)
        x_by_league_teams[(k[0], k[2], k[3])].append(x)
    dup_xg_keys = [k for k, rows in xmap.items() if len(rows) > 1]
    result_keys = defaultdict(list)
    for r in results: result_keys[fixture_key(r)].append(r)
    dup_result_keys = [k for k, rows in result_keys.items() if len(rows) > 1]
    exact = 0
    unmatched = []
    for r in results:
        k = fixture_key(r)
        candidates = xmap.get(k, [])
        if len(candidates) == 1:
            exact += 1
            continue
        if len(candidates) > 1:
            unmatched.append({"result": r, "class": "ambiguous_exact_key", "candidates": candidates})
        else:
            unmatched.append({"result": r, "class": "unclassified", "candidates": []})
    classified = []
    counts = defaultdict(int)
    for item in unmatched:
        r = item["result"]; k = fixture_key(r)
        same_teams = x_by_league_teams.get((k[0], k[2], k[3]), [])
        date_candidates = []
        try: rd = date.fromisoformat(k[1])
        except ValueError: rd = None
        if rd:
            for x in same_teams:
                try: xd = date.fromisoformat(str(x.get("date", ""))[:10])
                except ValueError: continue
                offset = (xd-rd).days
                if offset in (-1, 1):
                    date_candidates.append({"league": x.get("league"), "date": str(x.get("date", ""))[:10], "home_team": x.get("home_team"), "away_team": x.get("away_team"), "date_offset_days": offset})
        same_date = []
        for x in xrows:
            if x.get("league") != k[0] or str(x.get("date", ""))[:10] != k[1]: continue
            xk = fixture_key(x)
            if xk[2:] != k[2:] and (xk[2] == k[2] or xk[3] == k[3]):
                same_date.append({"league": x.get("league"), "date": str(x.get("date", ""))[:10], "home_team": x.get("home_team"), "away_team": x.get("away_team")})
        if len(date_candidates) == 1:
            category = "unique_date_offset_candidate"
        elif len(date_candidates) > 1:
            category = "ambiguous_date_offset_candidates"
        elif same_date:
            category = "same_date_team_name_candidate"
        else:
            category = "unresolved"
        counts[category] += 1
        classified.append({"result_match_id": r.get("match_id"), "league": r.get("league"), "date": k[1], "home_team": r.get("home_team"), "away_team": r.get("away_team"), "category": category, "date_offset_candidates": date_candidates, "same_date_team_name_candidates": same_date})
    report = {"status": "AUDIT_ONLY_NO_AUTO_JOIN", "warning": "Candidates are diagnostic only. No candidate is joined to results or used by backtests.", "results_dataset": RESULTS.name, "xg_dataset": XG.name, "result_rows": len(results), "xg_rows": len(xrows), "exact_unique_matches": exact, "unmatched_result_rows": len(unmatched), "duplicate_xg_keys": len(dup_xg_keys), "duplicate_result_keys": len(dup_result_keys), "unmatched_class_counts": dict(sorted(counts.items())), "unmatched_candidates": classified}
    # An additional conservative score/source-identity triage stays separate
    # from exact-join coverage and NEVER feeds prediction or backtest features.
    triage = triage_unmatched(results, xrows)
    triage_path = OUT.parent / "understat_xg_identity_triage.json"
    triage_path.write_text(json.dumps(triage, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "unmatched_candidates"}, ensure_ascii=False, indent=2))
    if dup_xg_keys or dup_result_keys: raise SystemExit("Duplicate fixture keys detected; inspect report before using matching data")

if __name__ == "__main__": main()
