#!/usr/bin/env python3
"""Deep structural audit of imported historical match results.

This is a data-quality report, not a claim that the source is complete or that
the prediction model is calibrated. Findings are written even when warnings exist.
"""
from __future__ import annotations
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches/openfootball_2018_2025.jsonl"
MANIFEST = ROOT / "data/matches/import_manifest.json"
OUT = ROOT / "data/matches/quality_audit.json"

def season_start(season: str) -> int:
    return int(season.split("-")[0])

def main() -> int:
    if not DATA.exists() or not MANIFEST.exists():
        raise SystemExit("Required imported data or manifest is missing")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    rows = [json.loads(s) for s in DATA.read_text(encoding="utf-8").splitlines() if s.strip()]
    required = {"match_id","date","season","league","home_team","away_team","home_goals","away_goals","result","source_url"}
    errors, warnings = [], []
    missing_fields = []
    invalid_dates, season_date_mismatches, documented_covid_extension_dates, score_outliers = [], [], [], []
    duplicate_ids, duplicate_fixtures, self_fixtures = [], [], []
    seen_ids, seen_fixtures = set(), set()
    counts = Counter()
    season_counts = Counter()
    teams = defaultdict(set)
    goals = []
    for i, r in enumerate(rows, 1):
        absent = sorted(required - r.keys())
        if absent:
            missing_fields.append({"line": i, "fields": absent})
            continue
        mid = r["match_id"]
        if mid in seen_ids:
            duplicate_ids.append({"line": i, "match_id": mid})
        seen_ids.add(mid)
        fixture_key = (r["league"], r["date"], r["home_team"].casefold(), r["away_team"].casefold())
        if fixture_key in seen_fixtures:
            duplicate_fixtures.append({"line": i, "fixture": list(fixture_key)})
        seen_fixtures.add(fixture_key)
        if r["home_team"].strip().casefold() == r["away_team"].strip().casefold():
            self_fixtures.append({"line": i, "match_id": mid})
        try:
            dt = datetime.strptime(r["date"], "%Y-%m-%d")
            start = season_start(r["season"])
            # European season should usually run July through the following June.
            in_standard_window = (dt.year == start and dt.month >= 7 or dt.year == start + 1 and dt.month <= 6)
            # COVID-19 extended the 2019-20 season beyond June. Most leagues
            # completed in July; Serie A's final fixtures were played on
            # 2020-08-01 and 2020-08-02. Preserve these documented fixtures
            # while keeping other out-of-window dates visible for review.
            covid_extension = (
                r["season"] == "2019-20"
                and dt.year == 2020
                and (
                    dt.month == 7
                    or (
                        r["league"] == "italy_serie_a"
                        and dt.strftime("%Y-%m-%d") in {"2020-08-01", "2020-08-02"}
                    )
                )
            )
            if covid_extension:
                documented_covid_extension_dates.append({"line": i, "date": r["date"], "season": r["season"]})
            elif not in_standard_window:
                season_date_mismatches.append({
                    "line": i, "date": r["date"], "season": r["season"],
                    "league": r["league"], "match_id": r["match_id"],
                    "home_team": r["home_team"], "away_team": r["away_team"],
                    "score": [r["home_goals"], r["away_goals"]],
                    "source": r.get("source"), "source_url": r.get("source_url")
                })
        except Exception:
            invalid_dates.append({"line": i, "date": r.get("date")})
        for k in ("home_goals", "away_goals"):
            v = r[k]
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                errors.append({"line": i, "field": k, "value": v})
        if isinstance(r["home_goals"], int) and isinstance(r["away_goals"], int):
            goals.append(r["home_goals"] + r["away_goals"])
            if r["home_goals"] > 10 or r["away_goals"] > 10:
                score_outliers.append({"line": i, "match_id": mid, "score": [r["home_goals"], r["away_goals"]]})
            expected = "H" if r["home_goals"] > r["away_goals"] else "A" if r["home_goals"] < r["away_goals"] else "D"
            if r["result"] != expected:
                errors.append({"line": i, "field": "result", "value": r["result"], "expected": expected})
        counts[r["league"]] += 1
        season_counts[(r["season"], r["league"])] += 1
        teams[r["league"]].update([r["home_team"].strip(), r["away_team"].strip()])
    if len(rows) != manifest.get("records_imported"):
        errors.append({"field": "records_imported", "manifest": manifest.get("records_imported"), "actual": len(rows)})
    if len(seen_ids) != len(rows):
        warnings.append("Duplicate match_id values detected")
    if missing_fields: errors.append({"missing_required_fields_count": len(missing_fields)})
    if invalid_dates: errors.append({"invalid_dates_count": len(invalid_dates)})
    if duplicate_fixtures: warnings.append("Potential duplicate fixtures found")
    if self_fixtures: errors.append({"same_home_away_team_count": len(self_fixtures)})
    if season_date_mismatches: warnings.append("Some match dates fall outside July-June season window; inspect cup/rescheduled/source labels")
    if score_outliers: warnings.append("Scores above 10 goals for one side require source review")
    per_season = {f"{s}|{l}": n for (s,l), n in sorted(season_counts.items())}
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_records": len(rows),
        "unique_match_ids": len(seen_ids),
        "unique_teams": len({t for league_teams in teams.values() for t in league_teams}),
        "league_count": len(counts),
        "season_count": len({r.get("season") for r in rows}),
        "records_by_league": dict(sorted(counts.items())),
        "records_by_season_and_league": per_season,
        "unique_team_names_by_league": {k: len(v) for k,v in sorted(teams.items())},
        "total_goals": {"min": min(goals) if goals else None, "max": max(goals) if goals else None, "mean": round(sum(goals)/len(goals), 4) if goals else None},
        "duplicate_match_ids": duplicate_ids[:100],
        "duplicate_fixture_count": len(duplicate_fixtures),
        "duplicate_fixtures_sample": duplicate_fixtures[:100],
        "invalid_dates": invalid_dates[:100],
        "season_date_mismatch_count": len(season_date_mismatches),
        "season_date_mismatch_sample": season_date_mismatches[:100],
        "documented_covid_extension_count": len(documented_covid_extension_dates),
        "documented_covid_extension_sample": documented_covid_extension_dates[:100],
        "same_home_away_team": self_fixtures[:100],
        "score_outlier_count": len(score_outliers),
        "score_outlier_sample": score_outliers[:100],
        "missing_fields_sample": missing_fields[:100],
        "errors": errors,
        "warnings": warnings,
        "status": "PASS_WITH_WARNINGS" if warnings and not errors else "PASS" if not errors else "FAIL",
        "interpretation": "Structural audit only; it does not prove source completeness, odds availability, pre-match feature validity, or prediction calibration."
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status","dataset_records","unique_match_ids","unique_teams","league_count","season_count","records_by_league","duplicate_fixture_count","season_date_mismatch_count","documented_covid_extension_count","score_outlier_count","errors","warnings")}, ensure_ascii=False, indent=2))
    return 1 if errors else 0

if __name__ == "__main__":
    raise SystemExit(main())
