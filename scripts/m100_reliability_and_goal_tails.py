"""Descriptive M100 frozen-forecast reliability and score-tail audit.

Use only COMPLETE, raw-result-byte-bound, predeclared cohorts emitted by the
M100 release gate. No model refitting, bin-specific post-hoc selection or
declarations of genuine chronological out-of-sample/production calibration.
"""
from __future__ import annotations

import math

SIDES = ("H", "D", "A")
TOTAL_BUCKETS = ("0", "1", "2", "3", "4+")
OVER_LINES = (0.5, 1.5, 2.5, 3.5, 4.5)
BIN_COUNT = 5
MIN_CALIBRATION_CASES = 200


def _probabilities(value):
    if not isinstance(value, dict) or set(value) != set(SIDES):
        raise ValueError("exact_three_way_probabilities_required")
    if any(type(value[side]) not in (int, float) or not math.isfinite(value[side])
           or not 0 <= value[side] <= 1 for side in SIDES):
        raise ValueError("invalid_three_way_probability")
    if abs(sum(value.values()) - 1) > 1e-6:
        raise ValueError("three_way_probabilities_do_not_sum_to_one")
    return value


def _poisson_five_buckets(home_mean, away_mean):
    if (type(home_mean) not in (int, float) or type(away_mean) not in (int, float)
            or not math.isfinite(home_mean) or not math.isfinite(away_mean)
            or not 0 <= home_mean <= 8 or not 0 <= away_mean <= 8):
        raise ValueError("invalid_frozen_goal_forecast_means")
    # The sum of two independent Poisson scores is Poisson(lambda_h+lambda_a).
    rate = home_mean + away_mean
    bucket = [math.exp(-rate)]
    for n in range(1, 5):
        bucket.append(bucket[-1] * rate / n)
    return {
        "0": bucket[0], "1": bucket[1], "2": bucket[2], "3": bucket[3],
        "4+": max(0.0, 1.0-sum(bucket[:4])),
        "_pmf4": bucket[4],
    }


def evaluate_completed_cohort(records):
    """Compare realized results to *previously frozen* 1X2 and goal means.

    Callers must first verify that every planned match is scored against exact
    archived raw outcome bytes. This function cannot independently establish
    those facts and cannot authorize a production gate or strategy ROI.
    """
    if not isinstance(records, list) or not records:
        raise ValueError("empty_or_invalid_research_cohort")
    ids = set()
    n = len(records)
    class_sums = {side: [0., 0., 0., 0.] for side in SIDES}
    bins = {side: [{"count": 0, "forecast_sum": 0., "observed_sum": 0.}
                   for _ in range(BIN_COUNT)] for side in SIDES}
    totals = {key: [0., 0.] for key in TOTAL_BUCKETS}
    overs = {str(line): [0., 0.] for line in OVER_LINES}
    confusion = {pred: {actual: 0 for actual in SIDES} for pred in SIDES}
    log_loss = brier = 0.
    for i, record in enumerate(records):
        if not isinstance(record, dict) or not isinstance(record.get("match_id"), str) or not record["match_id"].strip():
            raise ValueError(f"invalid_match_identity_{i}")
        mid = record["match_id"]
        if mid in ids:
            raise ValueError("duplicate_fixture_in_reliability_cohort")
        ids.add(mid)
        if (record.get("outcome_bytes_bound") is not True or
                record.get("status") != "RESEARCH_RESULT_SCORED" or
                record.get("production_ready") is not False):
            raise ValueError("source_unbound_or_invalid_research_record")
        actual = record.get("actual")
        if actual not in SIDES:
            raise ValueError("invalid_actual_direction")
        probabilities = _probabilities(record.get("probabilities"))
        goals = record.get("actual_goals")
        if not isinstance(goals, dict) or set(goals) != {"home", "away"} or any(
            type(goals[k]) is not int or not 0 <= goals[k] <= 50 for k in ("home", "away")
        ):
            raise ValueError("invalid_realized_goal_count")
        inferred = "H" if goals["home"] > goals["away"] else "D" if goals["home"] == goals["away"] else "A"
        if actual != inferred:
            raise ValueError("scored_direction_inconsistent_with_goals")
        means = record.get("frozen_goal_forecast")
        if not isinstance(means, dict) or set(means) != {"home", "away"}:
            raise ValueError("missing_frozen_goal_forecast")
        poisson = _poisson_five_buckets(means["home"], means["away"])
        if any(not math.isfinite(x) for x in poisson.values()):
            raise ValueError("nonfinite_expected_goal_bucket")
        observed_total = goals["home"] + goals["away"]
        observed_key = str(observed_total) if observed_total <= 3 else "4+"
        for label in TOTAL_BUCKETS:
            totals[label][0] += poisson[label]
            totals[label][1] += observed_key == label
        for line in OVER_LINES:
            # At x.5 the full-time total has no pushes. For >=5 use the
            # first five exact masses, not a low truncated score matrix.
            threshold = int(line) + 1
            if threshold <= 4:
                expected_over = 1 - sum(poisson[str(k)] for k in range(threshold))
            else:
                expected_over = 1 - (sum(poisson[str(k)] for k in range(4)) + poisson["_pmf4"])
            overs[str(line)][0] += expected_over
            overs[str(line)][1] += observed_total >= threshold
        for side in SIDES:
            prob = probabilities[side]
            reality = int(actual == side)
            class_sums[side][0] += prob
            class_sums[side][1] += reality
            class_sums[side][2] += (prob - reality) ** 2
            class_sums[side][3] += -math.log(max(prob if reality else 1 - prob, 1e-15))
            bin_id = min(int(prob * BIN_COUNT), BIN_COUNT - 1)
            item = bins[side][bin_id]
            item["count"] += 1
            item["forecast_sum"] += prob
            item["observed_sum"] += reality
        log_loss -= math.log(max(probabilities[actual], 1e-15))
        brier += sum((probabilities[side] - (side == actual)) ** 2 for side in SIDES)
        pick = max(SIDES, key=lambda x: probabilities[x])
        confusion[pick][actual] += 1

    def fraction(value):
        return round(value / n, 6)
    by_class = {}
    for side in SIDES:
        predicted, observed, squared, binary_loss = class_sums[side]
        reliability = []
        for ix, b in enumerate(bins[side]):
            count = b["count"]
            reliability.append({
                "interval": [ix / BIN_COUNT, (ix+1) / BIN_COUNT],
                "count": count,
                "mean_forecast": round(b["forecast_sum"]/count, 6) if count else None,
                "observed_frequency": round(b["observed_sum"]/count, 6) if count else None,
            })
        by_class[side] = {
            "mean_forecast": fraction(predicted),
            "observed_frequency": fraction(observed),
            "binary_brier": fraction(squared),
            "binary_log_loss": fraction(binary_loss),
            "reliability_bins": reliability,
        }
    return {
        "status": "COMPLETE_COHORT_DESCRIPTIVE_NOT_CALIBRATED",
        "model_scope": "m100_historical_xg_research",
        "evaluated_matches": n,
        "minimum_cases_for_reliability_assessment": MIN_CALIBRATION_CASES,
        "minimum_size_met": n >= MIN_CALIBRATION_CASES,
        "score_1x2": {
            "log_loss": fraction(log_loss),
            "multiclass_brier": fraction(brier),
            "top_choice_accuracy": round(sum(confusion[x][x] for x in SIDES)/n, 6),
            "predicted_vs_actual": confusion,
            "by_class": by_class,
        },
        "goal_total_buckets": {
            label: {"mean_forecast_probability": fraction(totals[label][0]),
                    "observed_frequency": fraction(totals[label][1])}
            for label in TOTAL_BUCKETS
        },
        "total_over_half_lines": {
            label: {"mean_forecast_probability": fraction(means[0]),
                    "observed_frequency": fraction(means[1])}
            for label, means in overs.items()
        },
        "historical_prematch_availability_verified": False,
        "source_clock_authenticated": False,
        "independent_untouched_holdout_verified": False,
        "calibrated_model_parameters_changed": False,
        "model_market_blend_applied": False,
        "production_ready": False,
        "warning": "Only descriptive realized-vs-frozen research forecasts. Source publisher/timestamp authentication and independent untouched holdout remain missing. Small samples are not reliable calibration evidence.",
    }
