"""P2.8 frozen-training 1X2 class-bias *shadow* calibrator (research only).

Train a small class-intercept recalibration exclusively on 2024-25 archived
outcomes, freeze it, and evaluate the exact same P2.5/P2.6 fixture rows in
2025-26 and 2026-27 partial. These archives were already inspected. This
tool NEVER edits the underlying 31x31 score matrix, 1X2 production forecast,
goal totals, BTTS, Asian handicap or any betting direction. A 1X2-only
shadow recalibration is deliberately NOT a coherent deployable match model.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import math
import random

from scripts.m100_p23_reliability_tail_audit import CANDIDATES, OUTCOMES, PERIODS, _observed
from scripts.m100_p25_temporal_challenger_gate import (
    LEAGUES, MIN_PER_LEAGUE, audit_temporal_challengers,
)

TRAIN = "2024_25"
VALIDATE = "2025_26"
LATER = "2026_27_partial"
# Fixed BEFORE scoring these archived results; NOT selected by looking at validation.
LOGIT_CAP = 0.35
RIDGE_PENALTY = 0.10
LEARNING_RATE = 0.16
GRADIENT_STEPS = 250
NO_CALL_MARGIN = 0.08
BOOTSTRAP_SEED = 20261116
BOOTSTRAP_REPLICATES = 400
EVALUATED_METRICS = ("1x2_log_loss", "1x2_brier")


def _tilt(original, offsets):
    """Multiclass exponential tilt: away intercept anchored to zero."""
    if (not isinstance(original, dict) or set(original) != set(OUTCOMES)
            or type(offsets) is not dict or set(offsets) != {"H", "D", "A"}
            or offsets["A"] != 0.0 or
            any(type(offsets[k]) not in (int, float) or
                not math.isfinite(offsets[k]) or
                abs(offsets[k]) > LOGIT_CAP + 1e-12 for k in ("H", "D"))):
        raise ValueError("p28_invalid_original_probabilities_or_intercepts")
    values = {}
    for k in OUTCOMES:
        p = original[k]
        if type(p) not in (int, float) or not math.isfinite(p) or not 0 <= p <= 1:
            raise ValueError("p28_invalid_original_probability")
        values[k] = p * math.exp(offsets[k])
    mass = math.fsum(values.values())
    if not math.isfinite(mass) or mass <= 0:
        raise ValueError("p28_zero_or_nonfinite_probability_mass")
    result = {k: values[k] / mass for k in OUTCOMES}
    if abs(math.fsum(result.values()) - 1) > 1e-12:
        raise ValueError("p28_probability_normalization_error")
    return result


def _fit_training_only(rows, variant):
    """Deterministic, bounded, two-parameter regularized batch gradient descent."""
    if not rows or variant not in CANDIDATES:
        raise ValueError("p28_training_set_and_fixed_candidate_required")
    ordered = sorted(rows, key=lambda r: (r["date"], r["competition"], r["match_id"]))
    for row in ordered:
        if not PERIODS[TRAIN][0] <= row["date"] <= PERIODS[TRAIN][1]:
            raise ValueError("p28_training_future_label_leakage")
    offsets = {"H": 0.0, "D": 0.0, "A": 0.0}
    for _ in range(GRADIENT_STEPS):
        accum = {"H": [], "D": []}
        for row in ordered:
            actual = _observed(row["actual_goals"])[0]
            corrected = _tilt(row["per_variant"][variant]["1x2"], offsets)
            for k in ("H", "D"):
                accum[k].append(corrected[k] - int(actual == k))
        for k in ("H", "D"):
            gradient = math.fsum(accum[k]) / len(ordered) + RIDGE_PENALTY * offsets[k]
            offsets[k] = max(-LOGIT_CAP, min(LOGIT_CAP,
                         offsets[k] - LEARNING_RATE * gradient))
    return offsets


def _score_rows(rows, variant, offsets):
    """Original vs shadow scores, classes, and 8-point margin abstention."""
    n = len(rows)
    if not n:
        raise ValueError("p28_nonempty_same_fixture_period_required")
    sums = {name: [] for name in EVALUATED_METRICS}
    sum_p = {k: [] for k in OUTCOMES}
    actuals = {k: 0 for k in OUTCOMES}
    choices = {k: 0 for k in OUTCOMES}
    high_margin_count = 0
    high_margin_correct = 0
    top_correct = 0
    for row in rows:
        p = _tilt(row["per_variant"][variant]["1x2"], offsets)
        actual = _observed(row["actual_goals"])[0]
        ranked = sorted(OUTCOMES, key=lambda k: (-p[k], OUTCOMES.index(k)))
        first = ranked[0]
        gap = p[first] - p[ranked[1]]
        is_correct = int(first == actual)
        top_correct += is_correct
        choices[first] += 1
        actuals[actual] += 1
        for k in OUTCOMES:
            sum_p[k].append(p[k])
        sums["1x2_log_loss"].append(-math.log(max(p[actual], 1e-15)))
        sums["1x2_brier"].append(
            math.fsum((p[k] - int(k == actual)) ** 2 for k in OUTCOMES))
        if gap >= NO_CALL_MARGIN:
            high_margin_count += 1
            high_margin_correct += is_correct
    return {
        "fixtures": n,
        "metrics": {k: round(math.fsum(v) / n, 8) for k, v in sums.items()},
        "top_choice_accuracy": round(top_correct / n, 8),
        "classes": {
            k: {"predicted_mean": round(math.fsum(sum_p[k]) / n, 8),
                "observed_fraction": round(actuals[k] / n, 8),
                "top_choice_fraction": round(choices[k] / n, 8)}
            for k in OUTCOMES
        },
        "fixed_margin_shadow_no_call": {
            "margin": NO_CALL_MARGIN,
            "eligible_count": high_margin_count,
            "eligible_fraction": round(high_margin_count / n, 8),
            "eligible_hit_rate": (
                round(high_margin_correct / high_margin_count, 8)
                if high_margin_count >= 30 else None),
            "min_30_for_reportable_hit_rate": True,
        },
    }


def _day_block_ci(rows, variant, fitted):
    """Fixed-fixture paired, calendar-day bootstrap; descriptive only."""
    blocks = defaultdict(list)
    for row in rows:
        actual = _observed(row["actual_goals"])[0]
        original = row["per_variant"][variant]["1x2"]
        changed = _tilt(original, fitted)
        baseline_loss = -math.log(max(original[actual], 1e-15))
        shadow_loss = -math.log(max(changed[actual], 1e-15))
        blocks[row["date"]].append(shadow_loss - baseline_loss)
    if len(blocks) < 20:
        raise ValueError("p28_insufficient_independent_dates")
    grouped = [blocks[k] for k in sorted(blocks)]
    rnd = random.Random(BOOTSTRAP_SEED)
    simulations = []
    for _ in range(BOOTSTRAP_REPLICATES):
        draw = [grouped[rnd.randrange(len(grouped))] for _ in grouped]
        simulations.append(math.fsum(v for block in draw for v in block) /
                           sum(len(block) for block in draw))
    simulations.sort()
    low = simulations[int(.025 * (BOOTSTRAP_REPLICATES - 1))]
    high = simulations[int(.975 * (BOOTSTRAP_REPLICATES - 1))]
    return {"n_fixtures": len(rows), "n_calendar_day_blocks": len(grouped),
            "fixed_bootstrap_seed": BOOTSTRAP_SEED,
            "replicates": BOOTSTRAP_REPLICATES,
            "shadow_minus_original_log_loss_point": round(
                math.fsum(v for block in grouped for v in block) / len(rows), 8),
            "descriptive_95pct_interval": [round(low, 8), round(high, 8)],
            "upper_bound_below_zero": high < 0}


def audit_shadow_calibration(rows):
    """P2.5 full-case/period integrity check, then fit ONLY in train period."""
    parent = audit_temporal_challengers(rows)
    cohorts = {p: [r for r in rows
                   if start <= r["date"] <= end]
               for p, (start, end) in PERIODS.items()}
    results = {}
    for variant in CANDIDATES:
        fitted = _fit_training_only(cohorts[TRAIN], variant)
        by_period = {}
        for period, cohort in cohorts.items():
            original = _score_rows(cohort, variant,
                                   {"H": 0.0, "D": 0.0, "A": 0.0})
            corrected = _score_rows(cohort, variant, fitted)
            previous = parent["by_period"][period]["scorecards"][variant]
            for now, before in (("1x2_log_loss", "1x2_log_loss"),
                                ("1x2_brier", "1x2_brier")):
                if abs(original["metrics"][now] - previous["metrics"][before]) > 2e-8:
                    raise ValueError("p28_original_p25_metric_disagreement")
            if abs(original["top_choice_accuracy"] -
                   previous["primary_1x2_accuracy"]) > 2e-8:
                raise ValueError("p28_original_p25_top_choice_disagreement")
            by_league = {}
            for league in LEAGUES:
                part = [r for r in cohort if r["competition"] == league]
                if len(part) < MIN_PER_LEAGUE[period]:
                    raise ValueError("p28_missing_league_period")
                league_original = _score_rows(
                    part, variant, {"H": 0.0, "D": 0.0, "A": 0.0})
                league_previous = parent["by_period"][period]["by_league"][
                    league]["scorecards"][variant]
                for metric in EVALUATED_METRICS:
                    if abs(league_original["metrics"][metric] -
                           league_previous["metrics"][metric]) > 2e-8:
                        raise ValueError("p28_original_p25_league_metric_disagreement")
                if abs(league_original["top_choice_accuracy"] -
                       league_previous["primary_1x2_accuracy"]) > 2e-8:
                    raise ValueError("p28_original_p25_league_accuracy_disagreement")
                by_league[league] = {
                    "fixtures": len(part),
                    "original": league_original,
                    "shadow": _score_rows(part, variant, fitted),
                }
            by_period[period] = {
                "fixtures": len(cohort), "original": original,
                "shadow": corrected,
                "shadow_minus_original": {
                    key: round(corrected["metrics"][key] -
                               original["metrics"][key], 8)
                    for key in EVALUATED_METRICS},
                "by_league": by_league,
            }
        validation_ci = _day_block_ci(cohorts[VALIDATE], variant, fitted)
        heldout_ci = _day_block_ci(cohorts[LATER], variant, fitted)
        v = by_period[VALIDATE]["shadow_minus_original"]
        h = by_period[LATER]["shadow_minus_original"]
        no_league_harm = all(
            by_period[VALIDATE]["by_league"][league]["shadow"]["metrics"][
                "1x2_log_loss"] -
            by_period[VALIDATE]["by_league"][league]["original"]["metrics"][
                "1x2_log_loss"] <= .02 for league in LEAGUES)
        research_screen = {
            "validation_log_loss_and_brier_better":
                all(v[k] < 0 for k in EVALUATED_METRICS),
            "later_partial_log_loss_and_brier_nonworse":
                all(h[k] <= 0 for k in EVALUATED_METRICS),
            "validation_paired_day_ci_upper_below_zero":
                validation_ci["upper_bound_below_zero"],
            "validation_five_leagues_each_logloss_regression_at_most_002":
                no_league_harm,
        }
        research_screen["eligible_for_additional_untouched_testing_only"] = all(
            research_screen.values())
        results[variant] = {
            "frozen_2024_25_class_intercepts": {
                k: round(fitted[k], 10) for k in OUTCOMES},
            "periods": by_period,
            "validation_day_block_uncertainty": validation_ci,
            "later_partial_day_block_uncertainty": heldout_ci,
            "research_only_screen": research_screen,
            "calibration_applied_to_live_probabilities": False,
        }
    fingerprint = hashlib.sha256(json.dumps(
        sorted((r["date"], r["competition"], r["match_id"]) for r in rows),
        separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
    if fingerprint != parent["same_fixture_ids_sha256"]:
        raise ValueError("p28_source_case_checksum_mismatch")
    return {
        "status": "P28_FROZEN_TRAINING_1X2_SHADOW_CALIBRATION_RESEARCH_ONLY",
        "fixtures": parent["fixtures"],
        "same_fixture_ids_sha256": parent["same_fixture_ids_sha256"],
        "original_candidates": list(CANDIDATES),
        "training_period_only": TRAIN,
        "validation_period": VALIDATE,
        "later_partial_period": LATER,
        "frozen_penalty": RIDGE_PENALTY,
        "frozen_learning_rate": LEARNING_RATE,
        "frozen_steps": GRADIENT_STEPS,
        "frozen_logit_offset_cap": LOGIT_CAP,
        "candidate_results": results,
        "original_31_by_31_score_matrix_and_goal_markets_unchanged": True,
        "shadow_1x2_not_jointly_consistent_with_original_totals_or_asian": True,
        "shadow_directions_are_not_betting_recommendations": True,
        "retrospective_train_and_holdouts_previously_inspected": True,
        "upstream_original_prematch_source_time_authenticated": False,
        "independent_forward_validation_passed": False,
        "retrained_or_deployed_production_model": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }
