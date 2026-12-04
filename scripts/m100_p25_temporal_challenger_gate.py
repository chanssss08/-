"""P2.5 chronological, matched-fixture three-model selection screen (research only).

Select ONE already-declared candidate on 2024-25 outcomes, freeze that choice,
and inspect strictly later 2025-26 and 2026-27 partial outcomes. This is an
already-inspected historical comparison, NOT an untouched/live holdout, model
calibration, forward result, or authority to publish a betting direction.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
import hashlib
import json
import math
import random

from scripts.m100_p23_reliability_tail_audit import (
    CANDIDATES, PERIODS, OUTCOMES, _check_case, _observed,
)

LEAGUES = (
    "england_premier_league", "spain_la_liga", "germany_bundesliga",
    "italy_serie_a", "france_ligue_1",
)
# Thresholds govern whether a scorecard is reportable, NOT model readiness.
MIN_PER_LEAGUE = {"2024_25": 30, "2025_26": 30, "2026_27_partial": 10}
METRICS = ("1x2_log_loss", "1x2_brier", "over_2_5_brier",
           "over_3_5_brier", "total_6plus_brier")
BOOTSTRAP_SEED = 20261114
BOOTSTRAP_REPLICATES = 400


def _losses(row, variant):
    actual, _, observed_events = _observed(row["actual_goals"])
    predicted = row["per_variant"][variant]
    one = predicted["1x2"]
    events = predicted["events"]
    return {
        "1x2_log_loss": -math.log(max(one[actual], 1e-15)),
        "1x2_brier": math.fsum((one[k] - int(k == actual)) ** 2 for k in OUTCOMES),
        "over_2_5_brier": (events["over_2_5"] - int(observed_events["over_2_5"])) ** 2,
        "over_3_5_brier": (events["over_3_5"] - int(observed_events["over_3_5"])) ** 2,
        "total_6plus_brier": (events["total_6plus"] - int(observed_events["total_6plus"])) ** 2,
    }


def _scorecard(rows, variant):
    n = len(rows)
    losses = [_losses(row, variant) for row in rows]
    predictions = [row["per_variant"][variant]["1x2"] for row in rows]
    results = [_observed(row["actual_goals"]) for row in rows]
    return {
        "fixtures": n,
        "metrics": {metric: round(math.fsum(r[metric] for r in losses) / n, 8)
                    for metric in METRICS},
        "primary_1x2_accuracy": round(sum(
            max(OUTCOMES, key=lambda k: p[k]) == outcome[0]
            for p, outcome in zip(predictions, results)) / n, 8),
        "draw_predicted_mean": round(math.fsum(p["D"] for p in predictions) / n, 8),
        "draw_observed_fraction": round(sum(outcome[0] == "D" for outcome in results) / n, 8),
        "total_6plus_predicted_mean": round(math.fsum(
            row["per_variant"][variant]["events"]["total_6plus"]
            for row in rows) / n, 8),
        "total_6plus_observed_fraction": round(sum(
            observed[2]["total_6plus"] for observed in results) / n, 8),
        "total_6plus_observed_count": sum(
            observed[2]["total_6plus"] for observed in results),
    }


def _paired_day_ci(rows, candidate, *, seed=BOOTSTRAP_SEED,
                   replicates=BOOTSTRAP_REPLICATES):
    """Same-day fixtures always re-sample together, preserving pairing."""
    if candidate == "baseline":
        return None
    daily = defaultdict(list)
    for row in rows:
        source = _losses(row, "baseline")
        other = _losses(row, candidate)
        daily[row["date"]].append({k: other[k] - source[k] for k in METRICS})
    if len(daily) < 20:
        raise ValueError("too_few_independent_calendar_day_blocks")
    blocks = [daily[k] for k in sorted(daily)]
    rng = random.Random(seed)
    per_metric = {}
    for key in METRICS:
        observed = math.fsum(v[key] for day in blocks for v in day) / len(rows)
        sims = []
        for _ in range(replicates):
            selected = [blocks[rng.randrange(len(blocks))] for _ in blocks]
            sims.append(math.fsum(v[key] for day in selected for v in day)
                        / sum(len(day) for day in selected))
        sims.sort()
        low, high = sims[int(.025 * (replicates - 1))], sims[int(.975 * (replicates - 1))]
        per_metric[key] = {
            "candidate_minus_baseline": round(observed, 8),
            "descriptive_95pct_day_block_interval": [round(low, 8), round(high, 8)],
            "interval_crosses_zero": low <= 0 <= high,
            "positive_means_candidate_worse": True,
        }
    return {"calendar_days": len(blocks), "replicates": replicates,
            "seed": seed, "paired": per_metric}


def audit_temporal_challengers(rows):
    """Hard-fail on a partial/malformed five-league × three-period replay."""
    if not isinstance(rows, list) or not rows:
        raise ValueError("complete_case_rows_required")
    seen = set()
    grouped = {period: [] for period in PERIODS}
    leagues_per_period = {period: defaultdict(list) for period in PERIODS}
    for row in rows:
        _check_case(row, CANDIDATES, seen)
        if row["competition"] not in LEAGUES:
            raise ValueError("out_of_scope_competition")
        periods = [period for period, (start, end) in PERIODS.items()
                   if start <= row["date"] <= end]
        if len(periods) != 1:
            raise ValueError("fixture_outside_predeclared_temporal_periods")
        period = periods[0]
        grouped[period].append(row)
        leagues_per_period[period][row["competition"]].append(row)
    if len(seen) != len(rows):
        raise ValueError("fixture_identity_not_unique")
    by_period = {}
    for period, cohort in grouped.items():
        if len(set(r["date"] for r in cohort)) < 20:
            raise ValueError("insufficient_calendar_days:" + period)
        for league in LEAGUES:
            if len(leagues_per_period[period][league]) < MIN_PER_LEAGUE[period]:
                raise ValueError("incomplete_league_period:" + period + ":" + league)
        by_period[period] = {
            "fixtures": len(cohort),
            "calendar_days": len(set(r["date"] for r in cohort)),
            "scorecards": {name: _scorecard(cohort, name) for name in CANDIDATES},
            "by_league": {league: {"fixtures": len(leagues_per_period[period][league]),
                                   "scorecards": {name: _scorecard(leagues_per_period[period][league], name)
                                                  for name in CANDIDATES}}
                          for league in LEAGUES},
        }
    train = by_period["2024_25"]["scorecards"]
    # No later-period data enters candidate selection. Stable ties retain baseline.
    chosen = min(CANDIDATES, key=lambda name:
                 (train[name]["metrics"]["1x2_log_loss"],
                  train[name]["metrics"]["1x2_brier"],
                  CANDIDATES.index(name)))
    validation_rows = grouped["2025_26"]
    holdout_rows = grouped["2026_27_partial"]
    validation_ci = _paired_day_ci(validation_rows, chosen)
    later_ci = _paired_day_ci(holdout_rows, chosen)
    valid = by_period["2025_26"]["scorecards"]
    later = by_period["2026_27_partial"]["scorecards"]
    metrics = ("1x2_log_loss", "1x2_brier")
    validation_better = (chosen != "baseline" and all(
        valid[chosen]["metrics"][name] < valid["baseline"]["metrics"][name]
        for name in metrics))
    later_nonworse = (chosen != "baseline" and all(
        later[chosen]["metrics"][name] <= later["baseline"]["metrics"][name]
        for name in metrics))
    validation_uncertainty_excludes_zero = (chosen != "baseline" and
        validation_ci["paired"]["1x2_log_loss"][
            "descriptive_95pct_day_block_interval"][1] < 0)
    per_league_nonregression = (chosen != "baseline" and all(
        by_period["2025_26"]["by_league"][league]["scorecards"][chosen]
            ["metrics"]["1x2_log_loss"] -
        by_period["2025_26"]["by_league"][league]["scorecards"]["baseline"]
            ["metrics"]["1x2_log_loss"] <= 0.02
        for league in LEAGUES))
    screened = all((validation_better, later_nonworse,
                    validation_uncertainty_excludes_zero, per_league_nonregression))
    fixture_checksum = hashlib.sha256(json.dumps(
        sorted((r["date"], r["competition"], r["match_id"]) for r in rows),
        separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
    return {
        "status": "P25_CHRONOLOGICAL_THREE_MODEL_RESEARCH_ONLY",
        "calendar_windows": dict(PERIODS),
        "fixtures": len(rows), "fixtures_reconciled": len(seen),
        "same_fixture_ids_sha256": fixture_checksum,
        "predeclared_candidates": list(CANDIDATES),
        "training_selection_only_uses_2024_25": True,
        "training_selected_candidate": chosen,
        "selection_metric": "2024_25_1x2_log_loss_then_brier_then_fixed_order",
        "by_period": by_period,
        "validation_selected_vs_baseline_day_block_ci": validation_ci,
        "later_partial_selected_vs_baseline_day_block_ci": later_ci,
        "research_challenger_screen": {
            "validation_1x2_logloss_and_brier_better": validation_better,
            "later_partial_1x2_logloss_and_brier_nonworse": later_nonworse,
            "validation_logloss_95pct_day_interval_upper_below_zero":
                validation_uncertainty_excludes_zero,
            "validation_each_league_logloss_regression_at_most_0_02": per_league_nonregression,
            "passed_for_further_future_testing_only": screened,
        },
        "all_candidates_evaluated_on_same_outcomes": True,
        "retrospective_data_already_inspected": True,
        "upstream_source_publication_times_authenticated": False,
        "predeclared_untouched_live_cohort_verified": False,
        "asian_handicap_prices_or_roi_evaluated": False,
        "future_results_used_to_select_training_candidate": False,
        "retrained_goal_rates_or_weights": False,
        "chosen_candidate_deployed": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }
