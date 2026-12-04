#!/usr/bin/env python3
"""Compare baseline predictions and assess one-vs-rest probability calibration."""
from __future__ import annotations
import json
import math
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches"
BASE = DATA / "score_only_baseline_backtest.json"
TEAM = DATA / "team_poisson_backtest.json"
OUT = DATA / "baseline_comparison_calibration.json"
CLASSES = ("H", "D", "A")
BINS = 10

def mean(xs):
    return sum(xs) / len(xs) if xs else None

def validate_predictions(predictions):
    """Fail closed on malformed class probabilities before computing calibration."""
    for index, prediction in enumerate(predictions):
        actual = prediction.get("actual")
        if actual not in CLASSES:
            raise ValueError(f"prediction[{index}] has invalid actual class: {actual!r}")
        probabilities = prediction.get("probabilities")
        if not isinstance(probabilities, dict) or any(cls not in probabilities for cls in CLASSES):
            raise ValueError(f"prediction[{index}] must contain H, D and A probabilities")
        values = [probabilities[cls] for cls in CLASSES]
        if any(not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0 or value > 1 for value in values):
            raise ValueError(f"prediction[{index}] contains a non-finite or out-of-range probability")
        if abs(sum(values) - 1.0) > 1e-5:
            raise ValueError(f"prediction[{index}] probabilities must sum to 1 (got {sum(values)})")
        if not prediction.get("match_id"):
            raise ValueError(f"prediction[{index}] is missing match_id")


def validate_backtest_report(report, label):
    """Reject duplicate IDs and invalid scored outcomes before pairing metrics."""
    predictions = report.get("predictions")
    if not isinstance(predictions, list) or not predictions:
        raise ValueError(f"{label} report must contain a non-empty predictions list")
    seen = set()
    for index, prediction in enumerate(predictions):
        match_id = prediction.get("match_id")
        if not isinstance(match_id, str) or not match_id.strip():
            raise ValueError(f"{label} prediction[{index}] has missing/invalid match_id")
        if match_id in seen:
            raise ValueError(f"{label} report has duplicate match_id: {match_id}")
        seen.add(match_id)
        for field in ("date", "season", "league", "actual"):
            if not prediction.get(field):
                raise ValueError(f"{label} prediction[{index}] missing {field}")
        for field in ("log_loss",):
            value = prediction.get(field)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0:
                raise ValueError(f"{label} prediction[{index}] has invalid {field}")
        value = prediction.get("brier", prediction.get("brier_score"))
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value < 0 or value > 2:
            raise ValueError(f"{label} prediction[{index}] has invalid Brier score")
    validate_predictions(predictions)
    for index, prediction in enumerate(predictions):
        probabilities = prediction["probabilities"]
        actual = prediction["actual"]
        expected_log_loss = -math.log(max(1e-15, probabilities[actual]))
        expected_brier = sum((probabilities[cls] - (1.0 if cls == actual else 0.0)) ** 2 for cls in CLASSES)
        reported_brier = prediction.get("brier", prediction.get("brier_score"))
        if abs(prediction["log_loss"] - expected_log_loss) > 1e-5:
            raise ValueError(f"{label} prediction[{index}] log_loss does not match probabilities and actual result")
        if abs(reported_brier - expected_brier) > 1e-5:
            raise ValueError(f"{label} prediction[{index}] Brier score does not match probabilities and actual result")
    return predictions

def calibration(predictions):
    """Tie-aware equal-frequency reliability bins; never split identical probabilities."""
    validate_predictions(predictions)
    result = {}
    for cls in CLASSES:
        ordered = sorted(predictions, key=lambda p: (p["probabilities"][cls], p["match_id"]))
        target_size = max(1, (len(ordered) + BINS - 1) // BINS)
        groups = []
        start = 0
        while start < len(ordered):
            end = min(len(ordered), start + target_size)
            # Extend a bin across a tied probability boundary rather than splitting ties.
            while end < len(ordered) and ordered[end]["probabilities"][cls] == ordered[end - 1]["probabilities"][cls]:
                end += 1
            groups.append(ordered[start:end])
            start = end
        bins = []
        for index, group in enumerate(groups, 1):
            probs = [p["probabilities"][cls] for p in group]
            observed = [1.0 if p["actual"] == cls else 0.0 for p in group]
            bins.append({
                "bin": index,
                "predicted_probability_min": round(min(probs), 6),
                "predicted_probability_max": round(max(probs), 6),
                "count": len(group),
                "mean_predicted_probability": round(mean(probs), 6),
                "observed_frequency": round(mean(observed), 6)
            })
        total = sum(b["count"] for b in bins)
        ece = sum(b["count"] / total * abs(b["mean_predicted_probability"] - b["observed_frequency"]) for b in bins) if total else None
        result[cls] = {
            "binning": "equal-frequency target size with identical-probability ties kept together",
            "expected_calibration_error": round(ece, 6) if ece is not None else None,
            "bins": bins
        }
    return result

def main():
    for p in (BASE, TEAM):
        if not p.exists():
            raise SystemExit(f"Missing required report: {p}")
    base, team = json.loads(BASE.read_text(encoding="utf-8")), json.loads(TEAM.read_text(encoding="utf-8"))
    base_predictions = validate_backtest_report(base, "score-only")
    team_predictions = validate_backtest_report(team, "team-Poisson")
    bmap = {p["match_id"]: p for p in base_predictions}
    tmap = {p["match_id"]: p for p in team_predictions}
    ids = sorted(set(bmap) & set(tmap))
    if not ids:
        raise SystemExit("No overlapping prediction IDs")
    bp, tp = [bmap[i] for i in ids], [tmap[i] for i in ids]
    # Fail closed if the same match ID has inconsistent identity or outcome across reports.
    for match_id in ids:
        b, t = bmap[match_id], tmap[match_id]
        for field in ("date", "season", "league", "actual"):
            if b.get(field) != t.get(field):
                raise SystemExit(f"Prediction mismatch for {match_id}: field {field}")
    # Recompute metrics on identical intersection.
    def metrics(ps):
        return {"matches": len(ps),
                "log_loss": round(mean([p["log_loss"] for p in ps]), 6),
                "brier_score": round(mean([p.get("brier", p.get("brier_score")) for p in ps]), 6)}
    def paired_breakdown(field):
        result = {}
        for value in sorted({p[field] for p in bp}):
            bg = [p for p in bp if p[field] == value]
            tg = [p for p in tp if p[field] == value]
            result[value] = {
                "score_only": metrics(bg),
                "team_poisson": metrics(tg),
                "team_poisson_better_log_loss_share": round(sum(t["log_loss"] < b["log_loss"] for b, t in zip(bg, tg)) / len(bg), 6),
                "team_poisson_better_brier_share": round(sum(t.get("brier", t.get("brier_score")) < b.get("brier", b.get("brier_score")) for b, t in zip(bg, tg)) / len(bg), 6)
            }
        return result
    better_log = sum(t["log_loss"] < b["log_loss"] for b, t in zip(bp, tp))
    better_brier = sum(t.get("brier", t.get("brier_score")) < b.get("brier", b.get("brier_score")) for b, t in zip(bp, tp))
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "COMPARISON_AND_CALIBRATION_DIAGNOSTIC_NOT_PRODUCTION_VALIDATION",
        "comparison_scope": "Intersection of match IDs predicted by both models; metrics recomputed on identical matches.",
        "overlapping_matches": len(ids),
        "score_only": metrics(bp),
        "team_poisson": metrics(tp),
        "by_season": paired_breakdown("season"),
        "by_league": paired_breakdown("league"),
        "team_poisson_better_on_same_match": {
            "log_loss_count": better_log,
            "log_loss_share": round(better_log / len(ids), 6),
            "brier_count": better_brier,
            "brier_share": round(better_brier / len(ids), 6)
        },
        "score_only_calibration": calibration(bp),
        "team_poisson_calibration": calibration(tp),
        "limitations": [
            "Tie-aware equal-frequency reliability bins avoid empty fixed-width bins; bins remain descriptive and can be noisy at low counts.",
            "The evaluation seasons have already been used for model comparison; results are not a fresh untouched holdout.",
            "Match IDs are cross-checked for identical date, season, league, and actual result before comparison.",
            "No odds or betting-return evaluation is possible from the current results-only dataset."
        ]
    }
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status","overlapping_matches","score_only","team_poisson","team_poisson_better_on_same_match")}, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
