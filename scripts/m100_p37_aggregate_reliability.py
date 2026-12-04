"""P3.7 cross-cohort consistency for P3.1 source-bound research scorecards.

Reconcile predictions and proper scores across the *same* 3,657 fixtures.
This gate does not refit a model or prove that historical inputs existed before
kickoff. Report values are rounded upstream to eight decimals.
"""
from __future__ import annotations

import math

PERIOD_COUNTS = {"2024_25": 1673, "2025_26": 1693, "2026_27_partial": 291}
LEAGUES = (
    "england_premier_league", "spain_la_liga", "germany_bundesliga",
    "italy_serie_a", "france_ligue_1",
)
EVENTS = (
    "over_2_5", "btts_yes", "both_teams_score_and_over_2_5",
    "over_2_5_without_btts", "one_sided_3plus", "one_sided_5plus",
    "home_wins_by_3plus", "away_wins_by_3plus",
)
METRICS = tuple(x + "_brier" for x in EVENTS) + (
    "over_btts_fourclass_brier", "over_btts_fourclass_log_loss",
)
DAY_METRICS = ("fourclass_brier", "one_sided_3plus_brier")
ROUNDED_MEAN_TOL = 4e-8


def _number(value):
    return type(value) in (float, int) and math.isfinite(value)


def _mean(children, field, *, metric=None, version=None):
    total = sum(child["fixtures"] for child in children)
    if total < 1:
        raise ValueError("p37_empty_cohort")
    if version is not None:
        values = [c["proper_scores"][version][field] for c in children]
    elif metric is not None:
        values = [c["event_reliability"][field][metric] for c in children]
    else:
        raise ValueError("p37_invalid_weighted_metric")
    if not all(_number(v) for v in values):
        raise ValueError("p37_nonfinite_group_metric")
    return math.fsum(c["fixtures"] * value for c, value in zip(children, values)) / total


def _compare(parent, children):
    if not isinstance(parent, dict) or not isinstance(children, list) or not children:
        raise ValueError("p37_missing_aggregate_scorecards")
    if type(parent.get("fixtures")) is not int or parent["fixtures"] != sum(c["fixtures"] for c in children):
        raise ValueError("p37_aggregate_fixture_denominator_mismatch")
    for version in ("original", "joint"):
        for field in METRICS:
            own = parent["proper_scores"][version][field]
            weighted = _mean(children, field, version=version)
            if not _number(own) or abs(own - weighted) > ROUNDED_MEAN_TOL:
                raise ValueError("p37_weighted_proper_score_inconsistent")
    for event in EVENTS:
        for field in ("original_mean_forecast", "joint_mean_forecast"):
            own = parent["event_reliability"][event][field]
            weighted = _mean(children, event, metric=field)
            if not _number(own) or abs(own - weighted) > ROUNDED_MEAN_TOL:
                raise ValueError("p37_weighted_forecast_mean_inconsistent")


def _day_block(card):
    info = card.get("paired_calendar_day_uncertainty")
    if not isinstance(info, dict):
        raise ValueError("p37_missing_day_block_uncertainty")
    if (type(info.get("days")) is not int
            or not 20 <= info["days"] <= card["fixtures"]
            or type(info.get("replicates")) is not int
            or info["replicates"] != 200
            or type(info.get("seed")) is not int
            or info["seed"] != 20261117
            or info.get("paired_by_fixture_and_calendar_day") is not True
            or info.get("descriptive_not_independent_forward_significance") is not True):
        raise ValueError("p37_invalid_day_block_sampling_provenance")
    intervals = info.get("intervals_joint_minus_original")
    if not isinstance(intervals, dict) or set(intervals) != set(DAY_METRICS):
        raise ValueError("p37_incomplete_day_block_intervals")
    for name in DAY_METRICS:
        bounds = intervals[name]
        limit = 2.0 if name == "fourclass_brier" else 1.0
        if (not isinstance(bounds, list) or len(bounds) != 2
                or not all(_number(v) and -limit-1e-7 <= v <= limit+1e-7 for v in bounds)
                or bounds[0] > bounds[1]):
            raise ValueError("p37_invalid_day_block_interval_bounds")


def verify_aggregated_reliability(payload, candidates):
    """Fail-closed validator for the report already gated by P3.4/P3.6."""
    try:
        cards = payload["fourclass_over_under_btts_and_unilateral_tail_scores"]
        if not isinstance(cards, dict) or set(cards) != set(candidates):
            raise ValueError("p37_missing_original_candidates")
        for candidate in candidates:
            block = cards[candidate]
            periods = block["by_period"]
            if not isinstance(periods, dict) or set(periods) != set(PERIOD_COUNTS):
                raise ValueError("p37_missing_period")
            for name, expected in PERIOD_COUNTS.items():
                period = periods[name]
                leagues = period["by_league"]
                if not isinstance(leagues, dict) or set(leagues) != set(LEAGUES):
                    raise ValueError("p37_missing_five_league_detail")
                children = [leagues[league] for league in LEAGUES]
                if type(period.get("fixtures")) is not int or period["fixtures"] != expected:
                    raise ValueError("p37_invalid_period_total")
                _compare(period, children)
                _day_block(period)
            _compare(block["pooled"], [periods[k] for k in PERIOD_COUNTS])
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError, ZeroDivisionError) as exc:
        cause = str(exc)
        return False, cause if cause.startswith("p37_") else "p37_malformed_original_reliability_report"
    return True, "p37_weighted_scores_and_day_blocks_reconciled"
