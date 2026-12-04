#!/usr/bin/env python3
"""Season coverage audit for OpenFootball result imports.

Uses the observed number of teams and a double round-robin expectation as a
diagnostic, not as an unconditional truth. Known interrupted/shortened seasons
must be interpreted against the league's actual format and source coverage.
"""
import json
from collections import defaultdict, Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches/openfootball_2018_2025.jsonl"
OUT = ROOT / "data/matches/season_coverage_audit.json"

def main():
    if not DATA.exists():
        raise SystemExit("Missing imported JSONL dataset")
    groups = defaultdict(list)
    with DATA.open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            r = json.loads(line)
            groups[(r["league"], r["season"])].append((line_no, r))
    rows, warnings = [], []
    for (league, season), games in sorted(groups.items()):
        teams = set()
        home_count, away_count = Counter(), Counter()
        dates = []
        fixtures = set()
        duplicate_pairs = []
        for line_no, r in games:
            h, a = r["home_team"].strip(), r["away_team"].strip()
            teams.update((h, a))
            home_count[h] += 1
            away_count[a] += 1
            dates.append(r["date"])
            key = (r["date"], h.casefold(), a.casefold())
            if key in fixtures:
                duplicate_pairs.append({"line": line_no, "date": r["date"], "home": h, "away": a})
            fixtures.add(key)
        n = len(teams)
        expected_double_round_robin = n * (n - 1) if n >= 2 else None
        # Ligue 1 2019-20 was terminated early because of COVID-19; 279 completed
        # fixtures are the observed season, not a missing-data defect.
        interrupted_ligue1_2019 = league == "france_ligue_1" and season == "2019-20"
        if interrupted_ligue1_2019:
            expected_double_round_robin = 279
        team_appearance_counts = {t: home_count[t] + away_count[t] for t in teams}
        # Do not apply full-season per-team expectations to the COVID-shortened season.
        expected_team_games = None if interrupted_ligue1_2019 else (2 * (n - 1) if n >= 2 else None)
        teams_with_unusual_games = [
            {"team": t, "home": home_count[t], "away": away_count[t],
             "total": team_appearance_counts[t], "expected_total_if_full_round_robin": expected_team_games}
            for t in sorted(teams)
            if expected_team_games is not None and team_appearance_counts[t] != expected_team_games
        ]
        full_round_robin_count_match = len(games) == expected_double_round_robin
        # Exact season-boundary dates may be placeholders in imported feeds.
        # Flag them for review but never rewrite dates automatically.
        boundary_date_suspects = []
        first_date = min(dates) if dates else None
        last_date = max(dates) if dates else None
        if first_date and first_date.endswith("-07-01"):
            boundary_date_suspects.append({"date": first_date, "reason": "first date is exact July 1 season boundary"})
        if last_date and last_date.endswith("-06-30"):
            boundary_date_suspects.append({"date": last_date, "reason": "last date is exact June 30 season boundary"})
        # Include the exact source rows behind a warning so it can be investigated
        # without manually searching a 12k-row JSONL file.
        boundary_date_records = [
            {
                "line": line_no, "date": r["date"], "match_id": r.get("match_id"),
                "home_team": r.get("home_team"), "away_team": r.get("away_team"),
                "score": [r.get("home_goals"), r.get("away_goals")],
                "source_url": r.get("source_url"),
            }
            for line_no, r in games
            if r.get("date") in {x["date"] for x in boundary_date_suspects}
        ]
        item = {
            "league": league, "season": season, "matches_imported": len(games),
            "distinct_teams": n, "expected_matches_if_full_double_round_robin": expected_double_round_robin,
            "match_count_matches_round_robin_expectation": full_round_robin_count_match,
            "first_date": first_date, "last_date": last_date,
            "boundary_date_suspects": boundary_date_suspects,
            "boundary_date_records": boundary_date_records,
            "teams_with_unusual_match_counts": teams_with_unusual_games,
            "duplicate_fixture_count": len(duplicate_pairs),
            "duplicate_fixture_sample": duplicate_pairs[:20],
            "season_exception": "COVID-19 early termination; 279 played matches expected" if interrupted_ligue1_2019 else None,
            "interpretation": "COVID-shortened season; expected count reflects completed fixtures only." if interrupted_ligue1_2019 else "Count comparison is diagnostic only; interrupted seasons, format changes, and source omissions can alter expectations."
        }
        rows.append(item)
        if not full_round_robin_count_match:
            warnings.append({"league": league, "season": season, "matches_imported": len(games),
                             "teams": n, "round_robin_expectation": expected_double_round_robin})
        if teams_with_unusual_games:
            warnings.append({"league": league, "season": season, "teams_with_unusual_match_counts": len(teams_with_unusual_games)})
        if boundary_date_suspects:
            warnings.append({"league": league, "season": season, "boundary_date_suspects": boundary_date_suspects})
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "season_groups_checked": len(rows),
        "warning_count": len(warnings),
        "warnings": warnings,
        "seasons": rows,
        "status": "REVIEW_REQUIRED" if warnings else "PASS",
        "limitations": [
            "A round-robin count mismatch does not by itself prove missing data.",
            "The audit does not fetch the source independently or verify all fixtures against official league records.",
            "Shortened/cancelled seasons and changing formats require league-specific expectations.",
            "France Ligue 1 2019-20 is explicitly treated as a COVID-shortened season with 279 completed fixtures."
        ]
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "season_groups_checked": report["season_groups_checked"],
                      "warning_count": report["warning_count"], "warnings": warnings}, ensure_ascii=False, indent=2))
    # Warnings are reported but do not fail CI; reviewers must investigate context.
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
