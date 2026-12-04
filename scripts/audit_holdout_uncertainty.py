#!/usr/bin/env python3
"""Paired date-cluster bootstrap uncertainty for frozen result-only holdout baselines.

This is post-hoc uncertainty reporting only. It does not tune or recalibrate either
model and does not validate the full M99 engine.
"""
from __future__ import annotations

import json
import math
import random
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches"
HOLDOUT = DATA / "independent_holdout_2025_26.json"
OUT = DATA / "holdout_paired_uncertainty.json"
BOOTSTRAP_REPLICATES = 2000
SEED = 20261013


def _validate(rows, label):
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{label} predictions must be a non-empty list")
    seen = set()
    cleaned = []
    for i, row in enumerate(rows):
        mid, date, actual = row.get("match_id"), row.get("date"), row.get("actual")
        if not isinstance(mid, str) or not mid or mid in seen:
            raise ValueError(f"{label} prediction[{i}] has missing or duplicate match_id")
        if not isinstance(date, str) or not date or actual not in {"H", "D", "A"}:
            raise ValueError(f"{label} prediction[{i}] has invalid date or actual")
        seen.add(mid)
        vals = {}
        for field in ("log_loss", "brier_score"):
            value = row.get(field)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0:
                raise ValueError(f"{label} prediction[{i}] has invalid {field}")
            vals[field] = float(value)
        cleaned.append({"match_id": mid, "date": date, "actual": actual, **vals})
    return {r["match_id"]: r for r in cleaned}


def _quantile(values, q):
    ordered = sorted(values)
    if not ordered:
        return None
    pos = (len(ordered) - 1) * q
    low = math.floor(pos)
    high = math.ceil(pos)
    if low == high:
        return ordered[low]
    return ordered[low] * (high - pos) + ordered[high] * (pos - low)


def paired_bootstrap(holdout_report, replicates=BOOTSTRAP_REPLICATES, seed=SEED):
    score = _validate(holdout_report.get("score_only_predictions"), "score-only")
    poisson = _validate(holdout_report.get("team_poisson_predictions"), "team-Poisson")
    common = sorted(set(score) & set(poisson))
    if not common:
        raise ValueError("No common holdout match IDs")
    rows = []
    for mid in common:
        a, b = score[mid], poisson[mid]
        if a["date"] != b["date"] or a["actual"] != b["actual"]:
            raise ValueError(f"Holdout mismatch for {mid}: date or actual differs")
        rows.append({
            "match_id": mid, "date": a["date"],
            "log_loss_delta": a["log_loss"] - b["log_loss"],
            "brier_delta": a["brier_score"] - b["brier_score"],
            "poisson_log_loss_win": b["log_loss"] < a["log_loss"],
            "poisson_brier_win": b["brier_score"] < a["brier_score"],
        })
    dates = defaultdict(list)
    for row in rows:
        dates[row["date"]].append(row)
    date_keys = sorted(dates)
    if len(date_keys) < 2:
        raise ValueError("At least two distinct dates are required for cluster bootstrap")

    def mean_delta(sampled_dates, field):
        values = [r[field] for date in sampled_dates for r in dates[date]]
        return sum(values) / len(values)

    observed_log = sum(r["log_loss_delta"] for r in rows) / len(rows)
    observed_brier = sum(r["brier_delta"] for r in rows) / len(rows)
    rng = random.Random(seed)
    log_draws, brier_draws = [], []
    for _ in range(replicates):
        sample = [date_keys[rng.randrange(len(date_keys))] for _ in date_keys]
        log_draws.append(mean_delta(sample, "log_loss_delta"))
        brier_draws.append(mean_delta(sample, "brier_delta"))

    return {
        "status": "POST_HOC_PAIRED_UNCERTAINTY_DIAGNOSTIC_NOT_FULL_M99_VALIDATION",
        "matches_compared": len(rows),
        "distinct_match_dates": len(date_keys),
        "bootstrap": {
            "method": "paired calendar-date cluster bootstrap; sample dates with replacement and retain all matches on each sampled date",
            "replicates": replicates,
            "seed": seed,
            "interval": "percentile 95%",
        },
        "delta_definition": "score-only loss minus team-Poisson loss; positive values favor team-Poisson",
        "log_loss": {
            "score_only_minus_team_poisson": round(observed_log, 8),
            "ci95_low": round(_quantile(log_draws, 0.025), 8),
            "ci95_high": round(_quantile(log_draws, 0.975), 8),
            "team_poisson_lower_loss_match_share": round(sum(r["poisson_log_loss_win"] for r in rows) / len(rows), 6),
        },
        "brier_score": {
            "score_only_minus_team_poisson": round(observed_brier, 8),
            "ci95_low": round(_quantile(brier_draws, 0.025), 8),
            "ci95_high": round(_quantile(brier_draws, 0.975), 8),
            "team_poisson_lower_loss_match_share": round(sum(r["poisson_brier_win"] for r in rows) / len(rows), 6),
        },
        "limitations": [
            "This interval quantifies paired uncertainty for these result-only baselines on the existing 2025-26 holdout; it does not validate the full M99 engine.",
            "This is a post-hoc descriptive analysis, not a new untouched holdout and not a basis for tuning model parameters.",
            "It evaluates probability loss only, not betting ROI, closing-line value, or staking performance.",
        ],
    }


def main():
    if not HOLDOUT.exists():
        raise SystemExit(f"Missing holdout report: {HOLDOUT}")
    report = json.loads(HOLDOUT.read_text(encoding="utf-8"))
    output = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "holdout_season": report.get("holdout_season"),
        **paired_bootstrap(report),
    }
    OUT.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: output[k] for k in ("status", "holdout_season", "matches_compared", "distinct_match_dates", "bootstrap", "log_loss", "brier_score")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
