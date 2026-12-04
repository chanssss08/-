#!/usr/bin/env python3
"""Leakage-safe chronological baseline using only prior league-level result frequencies.

This is a deliberately simple reference baseline, not the M99 production model.
It uses no odds/xG/lineups/injuries and must not be interpreted as betting advice.
"""
from __future__ import annotations
import json, math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from date_batches import iter_date_batches

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches/openfootball_2018_2025.jsonl"
OUT = ROOT / "data/matches/score_only_baseline_backtest.json"
CLASSES = ("H", "D", "A")
ALPHA = 1.0
MIN_PRIOR_MATCHES = 100
TEST_SEASONS = {"2022-23", "2023-24", "2024-25"}

def log_loss(y: str, p: dict[str, float]) -> float:
    return -math.log(max(1e-15, p[y]))

def brier(y: str, p: dict[str, float]) -> float:
    return sum((p[c] - (1.0 if c == y else 0.0)) ** 2 for c in CLASSES)

def main() -> int:
    if not DATA.exists():
        raise SystemExit("Missing imported JSONL dataset")
    rows = []
    with DATA.open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            row["_line"] = line_no
            rows.append(row)
    rows.sort(key=lambda r: (r["date"], r["league"], r["match_id"]))
    prior = defaultdict(Counter)
    prior_total = Counter()
    predictions = []
    skipped = Counter()
    # Batch by calendar date: no result from a same-day fixture can influence
    # another fixture's prediction, even if kickoff times are unavailable.
    for date, date_rows in iter_date_batches(rows):
        # Predict the whole date using only strictly earlier dates.
        for row in date_rows:
            league, y = row["league"], row["result"]
            if row["season"] in TEST_SEASONS:
                if prior_total[league] < MIN_PRIOR_MATCHES:
                    skipped["insufficient_prior_matches"] += 1
                else:
                    denom = prior_total[league] + ALPHA * len(CLASSES)
                    probs = {c: (prior[league][c] + ALPHA) / denom for c in CLASSES}
                    predictions.append({
                        "match_id": row["match_id"], "date": row["date"], "season": row["season"],
                        "league": league, "actual": y, "probabilities": probs,
                        "log_loss": log_loss(y, probs), "brier": brier(y, probs),
                        "prior_matches": prior_total[league],
                    })
        # Update priors only after every fixture on this date has been predicted.
        for row in date_rows:
            league, y = row["league"], row["result"]
            prior[league][y] += 1
            prior_total[league] += 1
    if not predictions:
        raise SystemExit("No eligible chronological test predictions generated")
    n = len(predictions)
    by_league = {}
    by_season = {}
    for group_key in sorted({(p["league"], p["season"]) for p in predictions}):
        group = [p for p in predictions if (p["league"], p["season"]) == group_key]
        by_league.setdefault(group_key[0], {})[group_key[1]] = {
            "matches": len(group),
            "log_loss": round(sum(x["log_loss"] for x in group) / len(group), 6),
            "brier_score": round(sum(x["brier"] for x in group) / len(group), 6),
        }
    for season in sorted({p["season"] for p in predictions}):
        group = [p for p in predictions if p["season"] == season]
        by_season[season] = {
            "matches": len(group),
            "log_loss": round(sum(x["log_loss"] for x in group) / len(group), 6),
            "brier_score": round(sum(x["brier"] for x in group) / len(group), 6),
        }
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "BASELINE_ONLY_NOT_PRODUCTION_VALIDATED",
        "method": "Chronological league-level H/D/A frequencies with Laplace smoothing; prediction made before updating with that match result.",
        "test_seasons": sorted(TEST_SEASONS),
        "evaluation_protocol": "Chronological historical replay; these seasons have already been inspected during model development and are NOT an untouched independent holdout.",
        "independent_holdout_status": "NOT_AVAILABLE",
        "minimum_prior_matches_per_league": MIN_PRIOR_MATCHES,
        "laplace_alpha": ALPHA,
        "matches_scored": n,
        "mean_log_loss": round(sum(x["log_loss"] for x in predictions) / n, 6),
        "mean_brier_score": round(sum(x["brier"] for x in predictions) / n, 6),
        "actual_class_distribution": {c: round(sum(x["actual"] == c for x in predictions) / n, 6) for c in CLASSES},
        "predicted_mean_probabilities": {c: round(sum(x["probabilities"][c] for x in predictions) / n, 6) for c in CLASSES},
        "by_season": by_season,
        "by_league_and_season": by_league,
        "skipped": dict(skipped),
        "limitations": [
            "Uses only historical league outcome frequencies; no team strength or pre-match features.",
            "No odds, xG, lineups, injury data, or return-on-investment calculations.",
            "Date-batched chronological ordering prevents same-day result leakage when kickoff times are unavailable; this does not establish calibrated production performance.",
            "The 2022-23 to 2024-25 seasons are an evaluation window; model choices should not be tuned on this window and then reported as unbiased."
        ],
        "predictions": predictions,
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status","test_seasons","matches_scored","mean_log_loss","mean_brier_score","actual_class_distribution","predicted_mean_probabilities","by_season","skipped")}, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
