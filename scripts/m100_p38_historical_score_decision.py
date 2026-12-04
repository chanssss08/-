"""P3.8 source-pinned V8 historical score re-audit, NOT a new Python match replay.

Compute descriptive tradeoffs from the frozen P3.3 aggregate report. Do not
fit coefficients or promote a model from already-inspected historical results.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATH = "data/matches/m100_p33_v8_3657_tail_bias_reconciliation_20261117.json"
SOURCE_BLOB_SHA = "8144e27a38569a94e7e72401038a19098b78df85"
SOURCE_STATUS = "P33_EXISTING_P23_V8_3657_CASE_TAIL_BIAS_RECONCILED_NOT_PYTHON_REPLAY"
CANDIDATES = ("baseline", "goals_only", "goals_xg_blend_50")
EVENTS = ("over_2_5", "btts_yes", "total_4plus", "total_5plus", "total_6plus", "total_8plus")
PERIODS = {"2024_25": 1673, "2025_26": 1693, "2026_27_partial": 291}
LEAGUES = ("england_premier_league", "spain_la_liga", "germany_bundesliga", "italy_serie_a", "france_ligue_1")
METRICS = ("accuracy", "one_x_two_brier", "one_x_two_logloss")
EVENT_METRICS = ("actual_rate", "mean_prediction", "brier")
TOLERANCE = 1.2e-7  # 8-decimal published means, aggregated with weights


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _count(n):
    return type(n) is int and n >= 0


def _num(v, low=0.0, high=float("inf")):
    return type(v) in (float, int) and math.isfinite(v) and low <= v <= high


def _group(group, *, expected=None):
    _require(isinstance(group, dict) and _count(group.get("n")) and group["n"] > 0,
             "p38_bad_or_missing_group_denominator")
    n = group["n"]
    if expected is not None:
        _require(n == expected, "p38_group_denominator_drift")
    models = group.get("by_model")
    _require(isinstance(models, dict) and set(models) == set(CANDIDATES),
             "p38_missing_fixed_candidate")
    original_labels = None
    for model_name in CANDIDATES:
        model = models[model_name]
        _require(isinstance(model, dict), "p38_bad_model_metrics")
        for metric in METRICS:
            max_value = 1 if metric == "accuracy" else 2 if metric == "one_x_two_brier" else float("inf")
            _require(_num(model.get(metric), 0, max_value), "p38_invalid_1x2_metric")
        events = model.get("events")
        _require(isinstance(events, dict) and set(events) == set(EVENTS),
                 "p38_missing_goal_tail_event")
        labels = {}
        for event in EVENTS:
            item = events[event]
            _require(isinstance(item, dict) and item.get("n") == n and
                     type(item.get("n")) is int and _count(item.get("actual_positives")) and
                     item["actual_positives"] <= n,
                     "p38_event_sample_or_actual_count_invalid")
            pos = item["actual_positives"]
            labels[event] = pos
            _require(_num(item.get("actual_rate"), 0, 1) and
                     abs(item["actual_rate"] - pos / n) <= TOLERANCE and
                     _num(item.get("mean_prediction"), 0, 1) and
                     _num(item.get("brier"), 0, 1) and
                     item.get("rare_fewer_than_50_positives") is (pos < 50),
                     "p38_event_frequency_or_brier_invalid")
            _require(_num(item.get("prediction_minus_actual_pp"), -100, 100) and
                     abs(item["prediction_minus_actual_pp"] -
                         100 * (item["mean_prediction"] - pos / n)) <= .0002,
                     "p38_event_calibration_bias_mismatch")
        if original_labels is None:
            original_labels = labels
        else:
            _require(labels == original_labels, "p38_candidate_actual_labels_mismatch")
        for measure in ("actual_positives", "mean_prediction"):
            _require(all(events[EVENTS[i]][measure] >= events[EVENTS[i + 1]][measure] - 1e-8
                         for i in (2, 3, 4)) and
                     events["over_2_5"][measure] >= events["total_4plus"][measure] - 1e-8,
                     "p38_goal_tail_monotonicity_violated")
    return n


def _reconcile(parent, groups):
    n = parent["n"]
    _require(sum(g["n"] for g in groups) == n, "p38_historical_cohort_not_exhaustive")
    for model in CANDIDATES:
        own = parent["by_model"][model]
        for metric in METRICS:
            expected = math.fsum(g["n"] * g["by_model"][model][metric] for g in groups) / n
            _require(abs(own[metric] - expected) < TOLERANCE,
                     "p38_1x2_weighted_score_drift")
        for event in EVENTS:
            local = own["events"][event]
            _require(sum(g["by_model"][model]["events"][event]["actual_positives"] for g in groups)
                     == local["actual_positives"], "p38_goal_event_labels_do_not_reconcile")
            for metric in EVENT_METRICS:
                expected = math.fsum(g["n"] * g["by_model"][model]["events"][event][metric]
                                     for g in groups) / n
                _require(abs(local[metric] - expected) < TOLERANCE,
                         "p38_goal_event_weighted_score_drift")


def audit_existing_v8(payload):
    """Strict retrospective recheck; deliberately never returns production-ready."""
    _require(isinstance(payload, dict) and payload.get("status") == SOURCE_STATUS and
             payload.get("original_understat_jsonl_rows") == 14635 and
             type(payload.get("original_understat_jsonl_rows")) is int and
             payload.get("matched_past_fixtures") == 3657 and
             type(payload.get("matched_past_fixtures")) is int and
             payload.get("original_fixtures") == 3854 and
             payload.get("excluded") == 197 and
             payload.get("candidate_models") == list(CANDIDATES) and
             payload.get("analyzed_events") == list(EVENTS),
             "p38_wrong_archive_source_or_cohort")
    for k, required in (
        ("facts_from_previous_executed_v8_replay_not_new_python_run", True),
        ("original_45_gzip_bodies_revalidated_by_this_stage", False),
        ("original_3657_case_python_run_executed_by_this_stage", False),
        ("historical_xg_available_before_original_kickoff_proven", False),
        ("no_same_case_new_model_weights_learned", True),
        ("no_automatic_correction_factor_or_betting_conclusions", True),
        ("production_ready", False),
        ("selection_recommendation", "NO_CALL"),
    ):
        _require(payload.get(k) is required if type(required) is bool else payload.get(k) == required,
                 "p38_source_replay_or_production_claim_inconsistent")
    pool = payload.get("pooled")
    _group(pool, expected=3657)
    periods, leagues = payload.get("by_period"), payload.get("by_league")
    _require(isinstance(periods, dict) and set(periods) == set(PERIODS) and
             isinstance(leagues, dict) and set(leagues) == set(LEAGUES),
             "p38_missing_declared_period_or_league")
    for period, count in PERIODS.items():
        _group(periods[period], expected=count)
    for league in LEAGUES:
        _group(leagues[league])
    _reconcile(pool, list(periods.values()))
    _reconcile(pool, list(leagues.values()))
    result = {}
    for model in CANDIDATES:
        card = pool["by_model"][model]
        result[model] = {
            "one_x_two_accuracy": card["accuracy"],
            "one_x_two_brier": card["one_x_two_brier"],
            "one_x_two_logloss": card["one_x_two_logloss"],
            "over_2_5_brier": card["events"]["over_2_5"]["brier"],
            "over_2_5_bias_pp": card["events"]["over_2_5"]["prediction_minus_actual_pp"],
            "btts_yes_brier": card["events"]["btts_yes"]["brier"],
            "total_5plus_brier": card["events"]["total_5plus"]["brier"],
        }
    a, b = result["baseline"], result["goals_xg_blend_50"]
    comparison = {key + "_blend_minus_baseline": round(b[key] - a[key], 8)
                  for key in ("one_x_two_brier", "one_x_two_logloss", "over_2_5_brier",
                              "btts_yes_brier", "total_5plus_brier")}
    period_bias = {p: {m: periods[p]["by_model"][m]["events"]["over_2_5"]["prediction_minus_actual_pp"]
                       for m in CANDIDATES} for p in PERIODS}
    _require(any(period_bias[p]["baseline"] > 0 for p in PERIODS) and
             any(period_bias[p]["baseline"] < 0 for p in PERIODS),
             "p38_predeclared_temporal_sign_reversal_not_reproduced")
    return {
        "status": "P38_RECHECKED_OLD_V8_AGGREGATES_ONLY_NOT_A_NEW_PYTHON_REPLAY",
        "matched_past_fixtures": 3657,
        "historical_period_counts": dict(PERIODS),
        "candidate_descriptive_scores": result,
        "blend_minus_baseline_descriptive_deltas": comparison,
        "over_2_5_bias_pp_by_period": period_bias,
        "tradeoff": "blend_better_on_ou_btts_but_worse_on_1x2_brier_in_this_inspected_archive",
        "source_original_45_gzip_replayed_in_this_stage": False,
        "source_available_before_historical_kickoff_authenticated": False,
        "untouched_forward_holdout": False,
        "new_weights_fitted": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def git_blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", type=Path, default=ROOT / SOURCE_PATH)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args(argv)
    if args.output.exists():
        print("P38_REFUSE_OVERWRITE_OLD_REPORT")
        return 2
    try:
        raw = args.source.read_bytes()
        if git_blob_sha(raw) != SOURCE_BLOB_SHA:
            raise ValueError("p38_archival_git_blob_sha_changed")
        payload = json.loads(raw.decode("utf-8"))
        report = audit_existing_v8(payload)
        report["source_p33_git_blob_sha"] = SOURCE_BLOB_SHA
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        report = {"status": "P38_SOURCE_OR_SCORE_AUDIT_BLOCKED", "reason": str(exc)[:200],
                  "production_ready": False, "selection_recommendation": "NO_CALL"}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2, allow_nan=False)
        fh.write("\n")
    return 0 if report["status"].startswith("P38_RECHECKED") else 1


if __name__ == "__main__":
    raise SystemExit(main())
