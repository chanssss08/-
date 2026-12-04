"""Leakage-conscious probability metrics for frozen match predictions."""
from __future__ import annotations
import math
from typing import Any

CLASSES = ("H", "D", "A")

def run_backtest(records: list[dict[str, Any]]) -> dict:
    errors = []
    seen = set()
    evaluated = []
    for i, row in enumerate(records):
        if not isinstance(row, dict):
            errors.append(f"row_{i}:not_object")
            continue
        mid, actual, probs = row.get("match_id"), row.get("actual"), row.get("probabilities")
        if not isinstance(mid, str) or not mid.strip() or mid in seen:
            errors.append(f"row_{i}:missing_or_duplicate_match_id")
            continue
        seen.add(mid)
        if actual not in CLASSES or not isinstance(probs, dict) or set(probs) != set(CLASSES):
            errors.append(f"row_{i}:invalid_outcome_or_probability_schema")
            continue
        vals = [probs[k] for k in CLASSES]
        if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) or not 0 <= v <= 1 for v in vals):
            errors.append(f"row_{i}:invalid_probability_value")
            continue
        if abs(sum(vals) - 1.0) > 1e-6:
            errors.append(f"row_{i}:probabilities_do_not_sum_to_one")
            continue
        evaluated.append((actual, {k: float(probs[k]) for k in CLASSES}))
    n = len(evaluated)
    if not n:
        return {"status": "BLOCKED_NO_VALID_PREDICTIONS", "samples": 0, "errors": errors,
                "accuracy": None, "log_loss": None, "brier_score": None}
    eps = 1e-15
    hits = 0
    logloss = 0.0
    brier = 0.0
    for actual, probs in evaluated:
        predicted = max(CLASSES, key=lambda k: probs[k])
        hits += predicted == actual
        logloss -= math.log(max(eps, min(1.0, probs[actual])))
        brier += sum((probs[k] - (1.0 if k == actual else 0.0)) ** 2 for k in CLASSES)
    return {"status": "EXPLORATORY_METRICS_ONLY", "samples": n, "errors": errors,
            "accuracy": round(hits / n, 6), "log_loss": round(logloss / n, 6),
            "brier_score": round(brier / n, 6),
            "limitations": ["metrics do not prove calibration, profitability or production readiness",
                            "predictions must be frozen before kickoff and evaluated on an untouched chronological holdout"]}
