#!/usr/bin/env python3
"""Evaluate frozen result-only baselines on the previously uninspected 2025-26 season."""
from __future__ import annotations
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

try:
    from .date_batches import iter_date_batches
except ImportError:  # Running this file directly as a script.
    from date_batches import iter_date_batches

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches/openfootball_2018_2025.jsonl"
OUT = ROOT / "data/matches/independent_holdout_2025_26.json"
HOLDOUT_SEASON = "2025-26"
CLASSES = ("H", "D", "A")
MIN_PRIOR_LEAGUE_MATCHES = 100
SHRINKAGE = 8.0
MAX_GOALS = 10
ALPHA = 1.0


def poisson_probs(lam: float, cap: int = MAX_GOALS) -> list[float]:
    lam = max(0.05, min(6.0, lam))
    vals = [math.exp(-lam)]
    for k in range(1, cap + 1):
        vals.append(vals[-1] * lam / k)
    return vals


def score_probs(home_lam: float, away_lam: float) -> dict[str, float]:
    hp, ap = poisson_probs(home_lam), poisson_probs(away_lam)
    out = {"H": 0.0, "D": 0.0, "A": 0.0}
    for h, ph in enumerate(hp):
        for a, pa in enumerate(ap):
            out["H" if h > a else "A" if h < a else "D"] += ph * pa
    total = sum(out.values())
    return {k: v / total for k, v in out.items()}


def metrics(predictions):
    if not predictions:
        return {"matches": 0, "log_loss": None, "brier_score": None}
    n = len(predictions)
    return {
        "matches": n,
        "log_loss": round(sum(p["log_loss"] for p in predictions) / n, 6),
        "brier_score": round(sum(p["brier_score"] for p in predictions) / n, 6),
    }


def main() -> int:
    if not DATA.exists():
        raise SystemExit("Missing imported historical results dataset")
    rows = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not any(row.get("season") == HOLDOUT_SEASON for row in rows):
        raise SystemExit(f"Independent holdout season {HOLDOUT_SEASON} is absent from the dataset")
    rows.sort(key=lambda r: (r["date"], r["league"], r["match_id"]))

    result_counts = defaultdict(Counter)
    result_totals = Counter()
    team_stats = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))
    league_goals = defaultdict(lambda: [0.0, 0])
    league_matches = Counter()
    score_only, team_poisson, skipped = [], [], 0

    for date, date_rows in iter_date_batches(rows):
        # Freeze all model state at the start of each date. No same-day outcomes leak.
        for row in date_rows:
            if row.get("season") != HOLDOUT_SEASON:
                continue
            league, home, away, actual = row["league"], row["home_team"], row["away_team"], row["result"]
            if result_totals[league] >= MIN_PRIOR_LEAGUE_MATCHES:
                denom = result_totals[league] + ALPHA * len(CLASSES)
                probs = {c: (result_counts[league][c] + ALPHA) / denom for c in CLASSES}
                score_only.append({
                    "match_id": row["match_id"], "date": date, "league": league, "actual": actual,
                    "probabilities": {c: round(probs[c], 12) for c in CLASSES},
                    "log_loss": -math.log(max(1e-15, probs[actual])),
                    "brier_score": sum((probs[c] - (1.0 if c == actual else 0.0)) ** 2 for c in CLASSES),
                })
            else:
                skipped += 1

            if league_matches[league] >= MIN_PRIOR_LEAGUE_MATCHES:
                league_goal_mean = max(0.2, league_goals[league][0] / max(1, league_goals[league][1]))
                def avg(team, venue, side, default):
                    total, count = team_stats[(league, team)][venue + "_" + side]
                    return (total + SHRINKAGE * default) / (count + SHRINKAGE)
                home_attack = avg(home, "home", "scored", league_goal_mean / 2)
                home_defence = avg(home, "home", "conceded", league_goal_mean / 2)
                away_attack = avg(away, "away", "scored", league_goal_mean / 2)
                away_defence = avg(away, "away", "conceded", league_goal_mean / 2)
                home_lam = max(0.15, min(4.5, (home_attack + away_defence) / 2))
                away_lam = max(0.15, min(4.5, (away_attack + home_defence) / 2))
                probs = score_probs(home_lam, away_lam)
                team_poisson.append({
                    "match_id": row["match_id"], "date": date, "league": league, "actual": actual,
                    "probabilities": {c: round(probs[c], 12) for c in CLASSES},
                    "log_loss": -math.log(max(1e-15, probs[actual])),
                    "brier_score": sum((probs[c] - (1.0 if c == actual else 0.0)) ** 2 for c in CLASSES),
                })

        # Only after every prediction for the date, apply all completed results.
        for row in date_rows:
            league, home, away = row["league"], row["home_team"], row["away_team"]
            hg, ag = row["home_goals"], row["away_goals"]
            result_counts[league][row["result"]] += 1
            result_totals[league] += 1
            team_stats[(league, home)]["home_scored"][0] += hg
            team_stats[(league, home)]["home_scored"][1] += 1
            team_stats[(league, home)]["home_conceded"][0] += ag
            team_stats[(league, home)]["home_conceded"][1] += 1
            team_stats[(league, away)]["away_scored"][0] += ag
            team_stats[(league, away)]["away_scored"][1] += 1
            team_stats[(league, away)]["away_conceded"][0] += hg
            team_stats[(league, away)]["away_conceded"][1] += 1
            league_goals[league][0] += hg + ag
            league_goals[league][1] += 2
            league_matches[league] += 1

    if not score_only or not team_poisson:
        raise SystemExit("Holdout predictions were not generated for both baselines")
    expected_matches = {
        "england_premier_league": 380,
        "france_ligue_1": 306,
        "germany_bundesliga": 306,
        "italy_serie_a": 380,
        "spain_la_liga": 380,
    }
    observed_matches = Counter(row["league"] for row in rows if row.get("season") == HOLDOUT_SEASON)
    coverage = {
        league: {
            "observed_matches": observed_matches.get(league, 0),
            "expected_matches": expected,
            "complete": observed_matches.get(league, 0) == expected,
        }
        for league, expected in expected_matches.items()
    }
    complete_coverage = all(item["complete"] for item in coverage.values())
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "INDEPENDENT_TEMPORAL_HOLDOUT_DIAGNOSTIC_NOT_PRODUCTION_VALIDATION" if complete_coverage else "PARTIAL_TEMPORAL_HOLDOUT_DIAGNOSTIC_COVERAGE_INCOMPLETE",
        "holdout_season": HOLDOUT_SEASON,
        "season_coverage": coverage,
        "season_coverage_complete": complete_coverage,
        "protocol": "Models use only completed matches dated before each holdout fixture; all fixtures on the same date are predicted before any result from that date updates state. No model tuning is performed by this script.",
        "score_only": metrics(score_only),
        "team_poisson": metrics(team_poisson),
        "score_only_by_league": {league: metrics([p for p in score_only if p["league"] == league]) for league in sorted({p["league"] for p in score_only})},
        "team_poisson_by_league": {league: metrics([p for p in team_poisson if p["league"] == league]) for league in sorted({p["league"] for p in team_poisson})},
        "score_only_predictions": score_only,
        "team_poisson_predictions": team_poisson,
        "skipped_before_minimum_history": skipped,
        "limitations": [
            "This is a retrospective rolling-origin evaluation export, not a genuinely pre-match frozen prediction log; do not represent it as proof predictions were archived before outcomes.",
            "This is a temporal holdout for the result-only baselines, not validation of the full M99 model.",
            "No historical odds, xG, lineups, injuries, or player availability are available in this dataset; betting ROI and closing-line value cannot be evaluated.",
            "Team-name variants are not automatically merged; inconsistent naming may fragment team histories.",
            "The holdout is independent only if its results are not used for model tuning or repeated selection."
        ],
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": report["status"], "holdout_season": HOLDOUT_SEASON,
                      "season_coverage_complete": report["season_coverage_complete"],
                      "season_coverage": report["season_coverage"],
                      "score_only": report["score_only"], "team_poisson": report["team_poisson"],
                      "leagues_score_only": len(report["score_only_by_league"]),
                      "leagues_team_poisson": len(report["team_poisson_by_league"])}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
