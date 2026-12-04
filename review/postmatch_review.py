"""Post-match review metrics for M99.7.
This is an audit layer, not a probability model or a substitute for chronological OOS backtesting.
Input rows require archived pre-match predictions and independently verified final scores.
"""
from __future__ import annotations
from collections import Counter
from typing import Any, Iterable

VALID = {"H", "D", "A"}
SCORE_FIELDS = (
    "predicted_home_goals", "predicted_away_goals",
    "actual_home_goals", "actual_away_goals",
)


def outcome(home_goals: int, away_goals: int) -> str:
    return "H" if home_goals > away_goals else "A" if home_goals < away_goals else "D"


def total_goals_band(total: int) -> str:
    if total <= 1:
        return "0-1"
    if total <= 3:
        return "2-3"
    return "4+"


def _valid_score_row(row: Any) -> bool:
    return isinstance(row, dict) and all(
        isinstance(row.get(k), int) and not isinstance(row.get(k), bool) and row[k] >= 0
        for k in SCORE_FIELDS
    )


def review(rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Compare frozen pre-match predictions with verified results.

    New error metrics are descriptive diagnostics, not evidence that changing weights
    will improve future performance. Score error is reported only for rows with all
    four integer score fields; missing or malformed scores are not imputed.
    """
    rows = list(rows)
    labelled = [r for r in rows if isinstance(r, dict)
                and r.get("predicted_1x2") in VALID and r.get("actual_1x2") in VALID]
    direction_hits = sum(r["predicted_1x2"] == r["actual_1x2"] for r in labelled)

    score_rows = [r for r in rows if _valid_score_row(r)]
    exact_score_hits = sum(
        (r["predicted_home_goals"], r["predicted_away_goals"]) ==
        (r["actual_home_goals"], r["actual_away_goals"]) for r in score_rows
    )
    total_rows = [r for r in score_rows if r.get("predicted_total_band") in {"0-1", "2-3", "4+"}]
    total_hits = sum(
        r["predicted_total_band"] == total_goals_band(r["actual_home_goals"] + r["actual_away_goals"])
        for r in total_rows
    )
    actual_bands = Counter(
        total_goals_band(r["actual_home_goals"] + r["actual_away_goals"]) for r in score_rows
    )
    predicted_bands = Counter(r.get("predicted_total_band") for r in total_rows)

    n_score = len(score_rows)
    home_abs_errors = [abs(r["predicted_home_goals"] - r["actual_home_goals"]) for r in score_rows]
    away_abs_errors = [abs(r["predicted_away_goals"] - r["actual_away_goals"]) for r in score_rows]
    total_abs_errors = [
        abs((r["predicted_home_goals"] + r["predicted_away_goals"]) -
            (r["actual_home_goals"] + r["actual_away_goals"])) for r in score_rows
    ]
    goal_diff_abs_errors = [
        abs((r["predicted_home_goals"] - r["predicted_away_goals"]) -
            (r["actual_home_goals"] - r["actual_away_goals"])) for r in score_rows
    ]
    signed_total_errors = [
        (r["predicted_home_goals"] + r["predicted_away_goals"]) -
        (r["actual_home_goals"] + r["actual_away_goals"]) for r in score_rows
    ]

    return {
        "type": "postmatch_audit_not_oos_backtest",
        "matches_submitted": len(rows),
        "direction_evaluable": len(labelled),
        "direction_hits": direction_hits,
        "direction_accuracy": round(direction_hits / len(labelled), 4) if labelled else None,
        "exact_score_evaluable": n_score,
        "exact_score_hits": exact_score_hits,
        "home_goals_mae": round(sum(home_abs_errors) / n_score, 4) if n_score else None,
        "away_goals_mae": round(sum(away_abs_errors) / n_score, 4) if n_score else None,
        "total_goals_mae": round(sum(total_abs_errors) / n_score, 4) if n_score else None,
        "goal_difference_mae": round(sum(goal_diff_abs_errors) / n_score, 4) if n_score else None,
        "mean_signed_total_goals_error": round(sum(signed_total_errors) / n_score, 4) if n_score else None,
        "total_band_evaluable": len(total_rows),
        "total_band_hits": total_hits,
        "total_band_accuracy": round(total_hits / len(total_rows), 4) if total_rows else None,
        "actual_total_bands": dict(actual_bands),
        "predicted_total_bands": dict(predicted_bands),
        "limitations": [
            "A match is eligible only when archived pre-match predictions and verified final scores are available.",
            "Score MAE and signed error are descriptive diagnostics; they do not establish causal error sources.",
            "Do not infer probability calibration, ROI, or production readiness from direction accuracy.",
            "Do not tune weights on a single small round; reserve chronological out-of-sample data."
        ]
    }
