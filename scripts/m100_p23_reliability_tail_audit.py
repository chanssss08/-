"""M100 P2.3 1X2 reliability and 4+/5+/6+/8+ total-goal tail audit.

Research-only retrospective proper scoring. Accepts SAME full-time fixtures
and explicit probability distributions for each predeclared model. No fitting
or source-time authentication; descriptive ECE is not a calibrated forecast.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
import math
import random

OUTCOMES = ("H", "D", "A")
GOAL_BUCKETS = ("0", "1", "2", "3", "4", "5", "6", "7", "8+")
EVENTS = ("over_2_5", "over_3_5", "over_5_5", "total_4plus",
          "total_5plus", "total_6plus", "total_8plus", "btts_yes")
CANDIDATES = ("baseline", "goals_only", "goals_xg_blend_50")
RELIABILITY_BIN_EDGES = (0., .2, .4, .6, .8, 1.)
PERIODS = {
    "2024_25": ("2024-08-01", "2025-07-31"),
    "2025_26": ("2025-08-01", "2026-07-31"),
    "2026_27_partial": ("2026-08-01", "2026-10-31"),
}
MIN_OVERALL = 200
MIN_GROUP = 60
MIN_TAIL_POSITIVES_FOR_RELIABLE_ASSESSMENT = 50
_METRIC_NAMES = ("1x2_log_loss", "1x2_multiclass_brier",
                 "goal_bucket_log_loss", "goal_bucket_multiclass_brier",
                 "total_4plus_brier", "total_5plus_brier",
                 "total_6plus_brier", "total_8plus_brier")


def _day(value):
    if type(value) is not str:
        raise ValueError("invalid_fixture_calendar_day")
    try:
        day = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("invalid_fixture_calendar_day") from exc
    if day.isoformat() != value:
        raise ValueError("invalid_fixture_calendar_day")
    return value


def _probs(obj, keys, error):
    if (not isinstance(obj, dict) or set(obj) != set(keys)
            or any(type(obj[key]) not in (int, float)
                   or not math.isfinite(obj[key]) or
                   not 0 <= obj[key] <= 1 for key in keys)
            or abs(math.fsum(obj.values()) - 1.0) > 1e-6):
        raise ValueError(error)
    return obj


def _tail_events_from_buckets(buckets):
    def at_least(minimum):
        return math.fsum(buckets[str(k)] for k in range(minimum, 8)) + buckets["8+"]
    return {
        "over_2_5": at_least(3),
        "over_3_5": at_least(4),
        "over_5_5": at_least(6),
        "total_4plus": at_least(4),
        "total_5plus": at_least(5),
        "total_6plus": at_least(6),
        "total_8plus": buckets["8+"],
    }


def _check_case(row, variants, seen):
    if (not isinstance(row, dict) or set(row) != {
            "match_id", "date", "competition", "actual_goals", "per_variant"}
            or type(row["match_id"]) is not str or not row["match_id"].strip()
            or row["match_id"] in seen
            or type(row["competition"]) is not str or not row["competition"].strip()):
        raise ValueError("missing_duplicate_or_malformed_fixture_identity")
    seen.add(row["match_id"])
    _day(row["date"])
    goals = row["actual_goals"]
    if (not isinstance(goals, dict) or set(goals) != {"home", "away"}
            or any(type(goals[k]) is not int or not 0 <= goals[k] <= 50
                   for k in ("home", "away"))):
        raise ValueError("invalid_full_time_goal_count")
    per = row["per_variant"]
    if type(per) is not dict or set(per) != set(variants):
        raise ValueError("missing_or_extra_fixed_candidate")
    for variant in variants:
        pred = per[variant]
        if not isinstance(pred, dict) or set(pred) != {"1x2", "goal_buckets", "events"}:
            raise ValueError("missing_candidate_probability_dimensions")
        _probs(pred["1x2"], OUTCOMES, "invalid_1x2_probability_mass")
        buckets = _probs(pred["goal_buckets"], GOAL_BUCKETS,
                         "invalid_total_goal_bucket_probability_mass")
        ev = pred["events"]
        if (not isinstance(ev, dict) or set(ev) != set(EVENTS)
                or any(type(ev[k]) not in (int, float)
                       or not math.isfinite(ev[k]) or not 0 <= ev[k] <= 1
                       for k in EVENTS)):
            raise ValueError("invalid_tail_or_btts_probabilities")
        derived = _tail_events_from_buckets(buckets)
        if any(abs(ev[k] - p) > 1e-6 for k, p in derived.items()):
            raise ValueError("tail_event_disagrees_with_same_score_matrix")
    return row


def _observed(goals):
    h, a = goals["home"], goals["away"]
    total = h + a
    actual = "H" if h > a else "A" if a > h else "D"
    bucket = str(total) if total < 8 else "8+"
    events = {
        "over_2_5": total >= 3, "over_3_5": total >= 4,
        "over_5_5": total >= 6, "total_4plus": total >= 4,
        "total_5plus": total >= 5, "total_6plus": total >= 6,
        "total_8plus": total >= 8, "btts_yes": h > 0 and a > 0,
    }
    return actual, bucket, events


def _case_losses(row, variant):
    actual, bucket, actual_events = _observed(row["actual_goals"])
    p = row["per_variant"][variant]
    one = p["1x2"]
    goals = p["goal_buckets"]
    ev = p["events"]
    scores = {
        "1x2_log_loss": -math.log(max(one[actual], 1e-15)),
        "1x2_multiclass_brier": math.fsum(
            (one[k] - int(k == actual))**2 for k in OUTCOMES),
        "goal_bucket_log_loss": -math.log(max(goals[bucket], 1e-15)),
        "goal_bucket_multiclass_brier": math.fsum(
            (goals[k] - int(k == bucket))**2 for k in GOAL_BUCKETS),
    }
    for event in ("total_4plus", "total_5plus", "total_6plus", "total_8plus"):
        scores[event + "_brier"] = (ev[event] - int(actual_events[event]))**2
    return scores


def _group_metrics(rows, variants):
    n = len(rows)
    if n < MIN_GROUP:
        raise ValueError("insufficient_group_fixtures_for_descriptive_audit")
    out = {}
    for variant in variants:
        class_rel = {}
        for label in OUTCOMES:
            bins = []
            for i in range(5):
                lower, upper = RELIABILITY_BIN_EDGES[i:i+2]
                group = [row for row in rows
                         if (lower <= row["per_variant"][variant]["1x2"][label] <
                             upper if i < 4 else
                             lower <= row["per_variant"][variant]["1x2"][label] <= upper)]
                count = len(group)
                predicted = (math.fsum(r["per_variant"][variant]["1x2"][label]
                                       for r in group) / count if count else None)
                observed = (sum(_observed(r["actual_goals"])[0] == label
                                for r in group) / count if count else None)
                bins.append({"interval": [lower, upper], "count": count,
                             "mean_forecast": (round(predicted, 8)
                                               if predicted is not None else None),
                             "observed_frequency": (round(observed, 8)
                                                    if observed is not None else None),
                             "assessable_min_30_cases": count >= 30})
            if sum(b["count"] for b in bins) != n:
                raise ValueError("one_x_two_reliability_bins_lost_cases")
            ece = math.fsum(b["count"] / n * abs(
                b["mean_forecast"] - b["observed_frequency"])
                            for b in bins if b["count"])
            class_rel[label] = {"fixed_width_descriptive_ece": round(ece, 8),
                                "bins": bins,
                                "posthoc_probability_reweighting_performed": False}
        bucket_means = {}
        for bucket in GOAL_BUCKETS:
            expected = math.fsum(row["per_variant"][variant]["goal_buckets"][bucket]
                                 for row in rows) / n
            realized = sum(_observed(row["actual_goals"])[1] == bucket
                           for row in rows)
            bucket_means[bucket] = {
                "mean_forecast": round(expected, 8),
                "actual_count": realized,
                "observed_fraction": round(realized/n, 8),
                "rare_bucket_claims_blocked_if_fewer_than_50_observed": realized < 50,
            }
        tail = {}
        for event in EVENTS:
            forecast = math.fsum(row["per_variant"][variant]["events"][event]
                                 for row in rows) / n
            realized = sum(_observed(row["actual_goals"])[2][event]
                           for row in rows)
            brier = math.fsum(
                (row["per_variant"][variant]["events"][event] -
                 int(_observed(row["actual_goals"])[2][event]))**2
                for row in rows) / n
            tail[event] = {"mean_forecast": round(forecast, 8),
                           "actual_count": realized,
                           "observed_fraction": round(realized/n, 8),
                           "brier": round(brier, 8),
                           "rare_event_under_50_positives": (
                               realized < MIN_TAIL_POSITIVES_FOR_RELIABLE_ASSESSMENT)}
        losses = {
            key: round(math.fsum(_case_losses(row, variant)[key]
                                  for row in rows) / n, 8)
            for key in _METRIC_NAMES
        }
        correct = sum(
            max(OUTCOMES, key=lambda k: row["per_variant"][variant]["1x2"][k])
            == _observed(row["actual_goals"])[0] for row in rows)
        out[variant] = {
            "fixtures": n, "proper_score_metrics": losses,
            "top_choice_accuracy": round(correct/n, 8),
            "1x2_reliability": class_rel, "total_goal_buckets": bucket_means,
            "total_goal_events": tail,
        }
    return out


def _calendar_day_ci(rows, variants, *, seed=20261112, replicates=400):
    byday = defaultdict(list)
    for row in rows:
        byday[row["date"]].append(row)
    if len(byday) < 20:
        raise ValueError("insufficient_calendar_days_for_paired_uncertainty")
    ordered = []
    for day in sorted(byday):
        subset = byday[day]
        base = [_case_losses(row, "baseline") for row in subset]
        row = {"date": day, "n": len(subset), "candidates": {}}
        for v in variants:
            if v == "baseline":
                continue
            other = [_case_losses(r, v) for r in subset]
            row["candidates"][v] = {k: math.fsum(
                a[k] - b[k] for a, b in zip(other, base)) for k in _METRIC_NAMES}
        ordered.append(row)
    n = len(rows)
    rnd = random.Random(seed)
    report = {}
    for candidate in variants:
        if candidate == "baseline":
            continue
        vals = {}
        for k in _METRIC_NAMES:
            point = math.fsum(x["candidates"][candidate][k]
                              for x in ordered) / n
            sims = []
            for _ in range(replicates):
                selected = [ordered[rnd.randrange(len(ordered))]
                            for _ in ordered]
                denominator = sum(r["n"] for r in selected)
                sims.append(math.fsum(r["candidates"][candidate][k]
                                      for r in selected) / denominator)
            sims.sort()
            low = sims[int(.025 * (replicates-1))]
            high = sims[int(.975 * (replicates-1))]
            vals[k] = {
                "candidate_minus_baseline": round(point, 8),
                "descriptive_95pct_day_block_interval":
                    [round(low, 8), round(high, 8)],
                "interval_contains_zero": low <= 0 <= high,
                "positive_means_candidate_worse": True,
            }
        report[candidate] = vals
    return {"calendar_days": len(ordered),
            "replicates": replicates, "seed": seed,
            "independent_future_calibration_claimed": False,
            "paired_candidate_metrics": report}


def audit_tail_reliability(rows, *, variants=CANDIDATES,
                           min_overall=MIN_OVERALL):
    """Only descriptive audit; no auto-selected winner or fitted multipliers."""
    if (not isinstance(rows, list) or len(rows) < min_overall
            or type(min_overall) is not int or min_overall < MIN_OVERALL
            or tuple(variants) != CANDIDATES):
        raise ValueError("incomplete_or_unpredeclared_reliability_cohort")
    seen = set()
    for row in rows:
        _check_case(row, variants, seen)
    leagues = sorted({row["competition"] for row in rows})
    if len(leagues) != 5:
        raise ValueError("five_competitions_required")
    # Validate every declared season before computing league metrics so a
    # missing entire period fails with the correct explicit source blocker,
    # rather than a misleading league size or downstream numerical error.
    for period, (start, end) in PERIODS.items():
        if sum(start <= r["date"] <= end for r in rows) < MIN_GROUP:
            raise ValueError("missing_full_declared_calendar_period:" + period)
    by_league = {}
    for league in leagues:
        subset = [r for r in rows if r["competition"] == league]
        by_league[league] = _group_metrics(subset, variants)
    by_period = {}
    for period, (start, end) in PERIODS.items():
        subset = [r for r in rows if start <= r["date"] <= end]
        if len(subset) < MIN_GROUP:
            raise ValueError("missing_full_declared_calendar_period:" + period)
        by_period[period] = {"fixtures": len(subset),
                             "scorecards": _group_metrics(subset, variants)}
    if sum(by_period[key]["fixtures"] for key in PERIODS) != len(rows):
        raise ValueError("unaccounted_reliability_fixture_outside_period")
    all_cards = _group_metrics(rows, variants)
    ci = _calendar_day_ci(rows, variants)
    return {
        "status": "P23_FIVE_LEAGUE_RELIABILITY_AND_GOAL_TAIL_RESEARCH_ONLY",
        "fixtures": len(rows), "competitions": leagues,
        "predeclared_variants": list(variants),
        "tail_bucket_labels": list(GOAL_BUCKETS),
        "tail_event_labels": list(EVENTS),
        "descriptive_only": True,
        "pooled": all_cards,
        "by_league": by_league, "by_period": by_period,
        "paired_calendar_day_uncertainty": ci,
        "source_publisher_clocks_authenticated": False,
        "source_originally_available_before_old_kickoffs": False,
        "untouched_prospective_holdout_passed": False,
        "minimum_tail_positives_for_reliable_assessment": 50,
        "no_model_tuning_or_weight_change": True,
        "production_ready": False, "selection_recommendation": "NO_CALL",
    }
