"""P2.6 five-league 1X2 decision-bias diagnostics, research-only.

This preserves each candidate's original score-matrix probabilities. It does
NOT revise xG, change goal totals, fit on retrospective labels, or deploy bets.
Pass the identical source-verified P2.5 case rows; inspect direction frequency,
proper-score calibration, and selection-margin risk by chronological period.
"""
from __future__ import annotations

from collections import Counter
import math

from scripts.m100_p23_reliability_tail_audit import CANDIDATES, OUTCOMES, PERIODS, _observed
from scripts.m100_p25_temporal_challenger_gate import LEAGUES, audit_temporal_challengers

# Frozen a priori, not tuned after seeing match results.
MARGIN_BANDS = (('close', 0.0, 0.08), ('medium', 0.08, 0.20), ('clear', 0.20, 1.01))
MIN_ASSESSABLE = 30
BIAS_ALERT = 0.05


def _direction_rows(rows, candidate):
    """Summarize ORIGINAL 1X2 outputs; no probability reconstruction."""
    if not rows:
        return {"fixtures": 0, "assessable": False}
    actuals = Counter()
    top_picks = Counter()
    margins = {band: {"n": 0, "hit": 0, "draw_n": 0} for band, _, _ in MARGIN_BANDS}
    p_sum = {key: [] for key in OUTCOMES}
    correct = 0
    log_losses = []
    brier_losses = []
    for row in rows:
        original = row["per_variant"][candidate]["1x2"]
        ranked = sorted(OUTCOMES, key=lambda key: (-original[key], OUTCOMES.index(key)))
        choice, runner_up = ranked[:2]
        actual = _observed(row["actual_goals"])[0]
        gap = original[choice] - original[runner_up]
        band = next(name for name, lo, hi in MARGIN_BANDS if lo <= gap < hi)
        group = margins[band]
        group["n"] += 1
        group["hit"] += int(choice == actual)
        group["draw_n"] += int(actual == "D")
        correct += int(choice == actual)
        top_picks[choice] += 1
        actuals[actual] += 1
        for key in OUTCOMES:
            p_sum[key].append(original[key])
        log_losses.append(-math.log(max(original[actual], 1e-15)))
        brier_losses.append(math.fsum((original[k] - int(k == actual))**2 for k in OUTCOMES))
    n = len(rows)
    class_summary = {
        k: {"probability_mean": round(math.fsum(p_sum[k]) / n, 8),
            "observed_fraction": round(actuals[k] / n, 8),
            "predicted_minus_observed": round((math.fsum(p_sum[k]) - actuals[k]) / n, 8),
            "top_choice_fraction": round(top_picks[k] / n, 8)}
        for k in OUTCOMES
    }
    return {"fixtures": n, "assessable": n >= MIN_ASSESSABLE,
            "classes": class_summary,
            "top_choice_accuracy": round(correct / n, 8),
            "one_x_two_log_loss": round(math.fsum(log_losses) / n, 8),
            "one_x_two_brier": round(math.fsum(brier_losses) / n, 8),
            "selection_margin_bands": {
                key: {"fixtures": group["n"],
                      "assessable": group["n"] >= MIN_ASSESSABLE,
                      "top_choice_accuracy": (round(group["hit"] / group["n"], 8)
                                              if group["n"] >= MIN_ASSESSABLE else None),
                      "realized_draw_fraction": (round(group["draw_n"] / group["n"], 8)
                                                  if group["n"] >= MIN_ASSESSABLE else None)}
                for key, group in margins.items()},
            "original_probability_masses_unchanged": True}


def audit_direction_bias(rows):
    """Use P2.5's full original-ID, 5-league and temporal integrity check."""
    parent = audit_temporal_challengers(rows)
    by_period = {}
    for period, (start, end) in PERIODS.items():
        current = [r for r in rows if start <= r["date"] <= end]
        cards = {candidate: _direction_rows(current, candidate)
                 for candidate in CANDIDATES}
        for candidate in CANDIDATES:
            old = parent["by_period"][period]["scorecards"][candidate]
            new = cards[candidate]
            if (new["fixtures"] != old["fixtures"]
                    or abs(new["one_x_two_log_loss"] - old["metrics"]["1x2_log_loss"]) > 2e-8
                    or abs(new["one_x_two_brier"] - old["metrics"]["1x2_brier"]) > 2e-8
                    or abs(new["top_choice_accuracy"] - old["primary_1x2_accuracy"]) > 2e-8):
                raise ValueError("p26_p25_original_matrix_probability_mismatch:" + period)
        by_period[period] = {"fixtures": len(current), "candidates": cards,
                             "by_league": {league: {candidate: _direction_rows(
                                 [r for r in current if r["competition"] == league], candidate)
                                 for candidate in CANDIDATES}
                                 for league in LEAGUES}}
    # These are descriptive alerts, NOT reasons to fit weights on held-out games.
    future = ("2025_26", "2026_27_partial")
    xg = [by_period[p]["candidates"]["baseline"]["classes"] for p in future]
    alerts = {
        "persistent_home_probability_overprediction_gt_5pp":
            all(period["H"]["predicted_minus_observed"] > BIAS_ALERT for period in xg),
        "persistent_draw_probability_underprediction_gt_5pp":
            all(period["D"]["predicted_minus_observed"] < -BIAS_ALERT for period in xg),
        "persistent_home_top_choice_excess_gt_10pp":
            all(period["H"]["top_choice_fraction"] - period["H"]["observed_fraction"] > .10
                for period in xg),
    }
    return {"status": "P26_DIRECTION_CLASS_AND_MARGIN_BIAS_RESEARCH_ONLY",
            "fixtures": parent["fixtures"],
            "same_fixture_ids_sha256": parent["same_fixture_ids_sha256"],
            "periods": by_period,
            "baseline_later_period_descriptive_alerts": alerts,
            "fixed_margin_bands": [{"name": n, "lower": lo, "upper_exclusive": hi}
                                   for n, lo, hi in MARGIN_BANDS],
            "candidate_changed": False,
            "original_goal_matrix_and_market_probabilities_unchanged": True,
            "retrospective_data_already_inspected": True,
            "source_prematch_publication_authenticated": False,
            "genuine_forward_validation_passed": False,
            "betting_roi_or_asian_prices_evaluated": False,
            "production_ready": False, "selection_recommendation": "NO_CALL"}
