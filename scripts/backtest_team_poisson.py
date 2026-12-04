#!/usr/bin/env python3
"""Chronological team-strength Poisson backtest; result-only, no market features."""
from __future__ import annotations
import json, math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from date_batches import iter_date_batches

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches/openfootball_2018_2025.jsonl"
OUT = ROOT / "data/matches/team_poisson_backtest.json"
CLASSES = ("H", "D", "A")
TEST_SEASONS = {"2022-23", "2023-24", "2024-25"}
MIN_PRIOR_LEAGUE_MATCHES = 100
SHRINKAGE = 8.0
MAX_GOALS = 10

def poisson_probs(lam: float, cap: int = MAX_GOALS) -> list[float]:
    lam = max(0.05, min(6.0, lam))
    vals = [math.exp(-lam)]
    for k in range(1, cap + 1):
        vals.append(vals[-1] * lam / k)
    return vals

def score_probs(home_lam: float, away_lam: float) -> dict[str, float]:
    hp, ap = poisson_probs(home_lam), poisson_probs(away_lam)
    out = {"H": 0.0, "D": 0.0, "A": 0.0}
    mass = sum(hp) * sum(ap)
    for h, ph in enumerate(hp):
        for a, pa in enumerate(ap):
            key = "H" if h > a else "A" if h < a else "D"
            out[key] += ph * pa
    total = sum(out.values())
    return {k: v / total for k, v in out.items()}

def logloss(y, p):
    return -math.log(max(1e-15, p[y]))

def brier(y, p):
    return sum((p[c] - (1.0 if c == y else 0.0)) ** 2 for c in CLASSES)

def main():
    if not DATA.exists():
        raise SystemExit("Missing imported JSONL dataset")
    rows = [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows.sort(key=lambda r: (r["date"], r["league"], r["match_id"]))
    # Only past completed games update these counters; predictions precede update.
    stats = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))
    league_goals = defaultdict(lambda: [0.0, 0])
    league_matches = defaultdict(int)
    predictions = []
    skipped = 0
    # Batch fixtures by date: without kickoff timestamps, same-day results
    # must not influence predictions for other matches on that date.
    for date, date_rows in iter_date_batches(rows):
        for r in date_rows:
            league, home, away = r["league"], r["home_team"], r["away_team"]
            prior_n = league_matches[league]
            if r["season"] in TEST_SEASONS:
                if prior_n < MIN_PRIOR_LEAGUE_MATCHES:
                    skipped += 1
                else:
                    lg_avg = max(0.2, league_goals[league][0] / max(1, league_goals[league][1]))
                    def avg(team, venue, side, default):
                        s, n = stats[(league, team)][venue + "_" + side]
                        # Shrink small team samples to league average.
                        return (s + SHRINKAGE * default) / (n + SHRINKAGE)
                    # Goals scored/conceded by each team at home/away.
                    h_attack = avg(home, "home", "scored", lg_avg / 2)
                    h_defence = avg(home, "home", "conceded", lg_avg / 2)
                    a_attack = avg(away, "away", "scored", lg_avg / 2)
                    a_defence = avg(away, "away", "conceded", lg_avg / 2)
                    home_lam = max(0.15, min(4.5, (h_attack + a_defence) / 2))
                    away_lam = max(0.15, min(4.5, (a_attack + h_defence) / 2))
                    p = score_probs(home_lam, away_lam)
                    y = r["result"]
                    predictions.append({
                        "match_id": r["match_id"], "date": r["date"], "season": r["season"],
                        "league": league, "actual": y, "probabilities": p,
                        "predicted_home_goals": round(home_lam, 4),
                        "predicted_away_goals": round(away_lam, 4),
                        "log_loss": logloss(y, p), "brier": brier(y, p),
                        "prior_league_matches": prior_n
                    })
        # Update team and league history only after all predictions for this date.
        for r in date_rows:
            league, home, away = r["league"], r["home_team"], r["away_team"]
            hg, ag = r["home_goals"], r["away_goals"]
            stats[(league, home)]["home_scored"][0] += hg
            stats[(league, home)]["home_scored"][1] += 1
            stats[(league, home)]["home_conceded"][0] += ag
            stats[(league, home)]["home_conceded"][1] += 1
            stats[(league, away)]["away_scored"][0] += ag
            stats[(league, away)]["away_scored"][1] += 1
            stats[(league, away)]["away_conceded"][0] += hg
            stats[(league, away)]["away_conceded"][1] += 1
            league_goals[league][0] += hg + ag
            league_goals[league][1] += 2
            league_matches[league] += 1
    if not predictions:
        raise SystemExit("No eligible predictions")
    def aggregate(group):
        return {"matches": len(group),
                "log_loss": round(sum(x["log_loss"] for x in group) / len(group), 6),
                "brier_score": round(sum(x["brier"] for x in group) / len(group), 6)}
    by_season = {s: aggregate([p for p in predictions if p["season"] == s])
                 for s in sorted({p["season"] for p in predictions})}
    by_league_season = {}
    for league in sorted({p["league"] for p in predictions}):
        by_league_season[league] = {}
        for season in sorted({p["season"] for p in predictions if p["league"] == league}):
            by_league_season[league][season] = aggregate([p for p in predictions if p["league"] == league and p["season"] == season])
    n = len(predictions)
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "TEAM_POISSON_BASELINE_NOT_PRODUCTION_VALIDATED",
        "method": "Date-batched chronological Poisson score model using only prior-date home/away team goals scored and conceded, shrinkage to prior league goal rate, independent home/away goal counts.",
        "test_seasons": sorted(TEST_SEASONS),
        "evaluation_protocol": "Chronological historical replay; these seasons have already been inspected during model development and are NOT an untouched independent holdout.",
        "independent_holdout_status": "NOT_AVAILABLE", "minimum_prior_league_matches": MIN_PRIOR_LEAGUE_MATCHES,
        "team_sample_shrinkage": SHRINKAGE, "goal_probability_cap": MAX_GOALS,
        "matches_scored": n, "mean_log_loss": round(sum(p["log_loss"] for p in predictions)/n, 6),
        "mean_brier_score": round(sum(p["brier"] for p in predictions)/n, 6),
        "by_season": by_season, "by_league_and_season": by_league_season,
        "skipped_for_insufficient_prior": skipped,
        "limitations": [
            "No odds, xG, lineups, injuries, player data, or market movement. Same-day fixtures are predicted before any result from that date is applied.",
            "Uses simple attack/defence averages rather than fitted model parameters.",
            "Independent Poisson assumption may underfit score dependence and draw effects.",
            "The evaluation window must not be used for repeated tuning while still called an unbiased holdout."
        ],
        "predictions": predictions
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status","matches_scored","mean_log_loss","mean_brier_score","by_season","skipped_for_insufficient_prior")}, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
