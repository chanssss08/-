"""Chronological, same-fixture draw recalibration RESEARCH ONLY.

Input case schema exactly {match_id, competition, date, actual, model}.
'calendar prior' means ordered match dates, NOT verified historical data
publication. Never train using evaluation outcomes or claim live calibration.
The fitted offset is *not* applied to the production M100 engine.
"""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from m100_draw_challenger import SIDES, reweight_draw_probabilities

# Fixed before fitting. The neutral member is always an explicit comparator.
OFFSETS = tuple(round(i / 10, 1) for i in range(-8, 9))
MIN_FIT = 60
MIN_EVAL = 60
MIN_FIT_DRAWS = 8
MIN_FIT_NON_DRAWS = 8
MIN_FIT_LOG_LOSS_IMPROVEMENT = 0.002


def _day(value):
    if type(value) is not str:
        raise ValueError("canonical_date_required")
    try:
        d = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("canonical_date_required") from exc
    if d.isoformat() != value:
        raise ValueError("canonical_date_required")
    return d


def _clean(cases):
    if not isinstance(cases, list) or not cases:
        raise ValueError("nonempty_prematch_probability_cases_required")
    cleaned, seen, competitions = [], set(), set()
    for row in cases:
        if not isinstance(row, dict) or set(row) != {"match_id", "competition", "date", "actual", "model"}:
            raise ValueError("exact_review_case_schema_required")
        mid, competition = row["match_id"], row["competition"]
        if (type(mid) is not str or not mid.strip() or mid in seen or
                type(competition) is not str or not competition.strip()):
            raise ValueError("invalid_or_duplicate_fixture_identity")
        seen.add(mid)
        competitions.add(competition)
        _day(row["date"])
        if row["actual"] not in SIDES or type(row["actual"]) is not str:
            raise ValueError("invalid_actual_outcome")
        p = reweight_draw_probabilities(row["model"], 0.0)
        cleaned.append({"match_id": mid, "competition": competition, "date": row["date"],
                        "actual": row["actual"], "model": p})
    if len(competitions) != 1:
        raise ValueError("mixed_competitions_block_draw_fit")
    cleaned.sort(key=lambda c: (c["date"], c["match_id"]))
    return cleaned, next(iter(competitions))


def _log_loss(p, actual):
    return -math.log(max(p[actual], 1e-15))


def _metrics(cases, offset):
    total = len(cases)
    log, brier, draw_brier = [], [], []
    actual_draws = predicted_draws = correct_draws = hits = 0
    p_draw_sum = 0.0
    for row in cases:
        p = reweight_draw_probabilities(row["model"], offset)
        actual = row["actual"]
        top = max(SIDES, key=lambda k: p[k])
        hits += top == actual
        actual_draws += actual == "D"
        predicted_draws += top == "D"
        correct_draws += top == "D" and actual == "D"
        p_draw_sum += p["D"]
        log.append(_log_loss(p, actual))
        brier.append(math.fsum((p[k] - (k == actual)) ** 2 for k in SIDES))
        draw_brier.append((p["D"] - (actual == "D")) ** 2)
    return {"cases": total, "log_loss": round(math.fsum(log) / total, 8),
            "multiclass_brier": round(math.fsum(brier) / total, 8),
            "draw_binary_brier": round(math.fsum(draw_brier) / total, 8),
            "top_choice_accuracy": round(hits / total, 8),
            "mean_draw_probability": round(p_draw_sum / total, 8),
            "actual_draw_fraction": round(actual_draws / total, 8),
            "selected_draw_count": predicted_draws, "actual_draw_count": actual_draws,
            "correct_draw_count": correct_draws,
            "draw_choice_precision": (round(correct_draws / predicted_draws, 8)
                                      if predicted_draws else None),
            "draw_choice_recall": (round(correct_draws / actual_draws, 8)
                                   if actual_draws else None)}


def evaluate_draw_challenger(cases, *, calibration_start, evaluation_start, evaluation_end):
    start, split, end = map(_day, (calibration_start, evaluation_start, evaluation_end))
    if not start < split <= end:
        raise ValueError("chronologically_disjoint_fit_eval_dates_required")
    cleaned, competition = _clean(cases)
    if any(not start <= _day(row["date"]) <= end for row in cleaned):
        raise ValueError("out_of_scope_fixture_must_not_be_silently_dropped")
    fitting = [r for r in cleaned if r["date"] < evaluation_start]
    testing = [r for r in cleaned if r["date"] >= evaluation_start]
    fit_draws = sum(r["actual"] == "D" for r in fitting)
    if (len(fitting) < MIN_FIT or len(testing) < MIN_EVAL or
            fit_draws < MIN_FIT_DRAWS or
            len(fitting) - fit_draws < MIN_FIT_NON_DRAWS):
        raise ValueError("insufficient_fit_eval_or_draw_class_coverage")
    trials = [{"log_odds_shift": offset, "fit_log_loss": _metrics(fitting, offset)["log_loss"]}
              for offset in OFFSETS]
    best = min(trials, key=lambda t: (t["fit_log_loss"], abs(t["log_odds_shift"])))
    neutral_loss = next(t["fit_log_loss"] for t in trials if t["log_odds_shift"] == 0)
    selected = (best["log_odds_shift"] if
                neutral_loss - best["fit_log_loss"] >= MIN_FIT_LOG_LOSS_IMPROVEMENT else 0.0)
    baseline = _metrics(testing, 0.0)
    candidate = _metrics(testing, selected)
    fit_digest = hashlib.sha256(json.dumps(fitting, sort_keys=True, separators=(",", ":"),
                                            allow_nan=False).encode("utf-8")).hexdigest()
    # Holdout labels cannot select the parameter or bypass cross-market checks.
    return {"status": "CHRONOLOGICAL_DRAW_RESEARCH_CHALLENGER_ONLY",
            "competition": competition, "calibration_start": calibration_start,
            "evaluation_start": evaluation_start, "evaluation_end": evaluation_end,
            "fit_cases": len(fitting), "evaluation_cases": len(testing),
            "fit_actual_draws": fit_draws, "fit_sha256": fit_digest,
            "predeclared_log_odds_shift_grid": list(OFFSETS),
            "fit_trials": trials, "selected_log_odds_shift": selected,
            "fit_neutral_log_loss": neutral_loss,
            "fit_log_loss_improvement_floor": MIN_FIT_LOG_LOSS_IMPROVEMENT,
            "evaluation_baseline": baseline, "evaluation_challenger": candidate,
            "evaluation_delta_challenger_minus_baseline": {
                key: round(candidate[key] - baseline[key], 8) for key in
                ("log_loss", "multiclass_brier", "draw_binary_brier", "top_choice_accuracy")},
            "score_matrix_application_available": True,
            "score_totals_and_handicap_unvalidated": True,
            "calendar_prior_only_not_source_timestamp_attested": True,
            "untouched_forward_holdout_verified": False,
            "source_identity_authenticated": False,
            "weights_modified": False, "model_promoted": False,
            "betting_recommendations_authorized": False, "production_ready": False,
            "note": ("This fits a draw odds multiplier only on earlier-calendar cases. "
                     "Retrospective availability and performance are unverified; all "
                     "markets require same-score-matrix OOS tests before any promotion.")}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "output", "calibration-start", "evaluation-start", "evaluation-end"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    try:
        raw = Path(args.input).read_bytes()
        payload = json.loads(raw)
        result = evaluate_draw_challenger(payload["cases"],
            calibration_start=args.calibration_start,
            evaluation_start=args.evaluation_start,
            evaluation_end=args.evaluation_end)
        result["input_sha256"] = hashlib.sha256(raw).hexdigest()
        with Path(args.output).open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, indent=2, allow_nan=False)
        print(json.dumps({"fit_cases": result["fit_cases"],
                          "evaluation_cases": result["evaluation_cases"],
                          "selected_log_odds_shift": result["selected_log_odds_shift"],
                          "production_ready": False}))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
