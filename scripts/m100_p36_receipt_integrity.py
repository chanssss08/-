"""P3.6 content-level validation for an actual P3.1 original-source replay receipt.

The P3.4 parent verifies exit status and source counts. Here we verify nested
cohort denominators, outcome labels and proper scores. This is retrospective
research only; it cannot authenticate pre-match source availability.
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
PARTITIONS = ("over_btts", "over_no_btts", "under_btts", "under_no_btts")
METRICS = tuple(name + "_brier" for name in EVENTS) + (
    "over_btts_fourclass_brier", "over_btts_fourclass_log_loss",
)


def _count(value):
    return type(value) is int and value >= 0


def _finite(value, lo=0.0, hi=float("inf")):
    return type(value) in (int, float) and math.isfinite(value) and lo <= value <= hi


def _summary(card, expected):
    """Return an audited observed-label histogram and event-count map."""
    if not isinstance(card, dict) or type(card.get("fixtures")) is not int or card["fixtures"] != expected:
        raise ValueError("p36_invalid_nested_fixture_denominator")
    labels = card.get("joint_outcome_partition_counts")
    if (not isinstance(labels, dict) or set(labels) != set(PARTITIONS)
            or not all(_count(labels[k]) for k in PARTITIONS)
            or sum(labels.values()) != expected):
        raise ValueError("p36_partition_counts_do_not_sum_to_fixtures")
    if card.get("raw_results_used_only_as_scoring_labels") is not True:
        raise ValueError("p36_result_labels_not_scoring_only")
    observed = card.get("event_reliability")
    if not isinstance(observed, dict) or set(observed) != set(EVENTS):
        raise ValueError("p36_missing_event_reliability")
    over_btts, over_no, under_btts, _ = (labels[k] for k in PARTITIONS)
    derived = {
        "over_2_5": over_btts + over_no,
        "btts_yes": over_btts + under_btts,
        "both_teams_score_and_over_2_5": over_btts,
        "over_2_5_without_btts": over_no,
        "one_sided_3plus": over_no,
    }
    event_counts = {}
    for event in EVENTS:
        entry = observed[event]
        if not isinstance(entry, dict):
            raise ValueError("p36_malformed_event_summary")
        n = entry.get("observed_count")
        if not _count(n) or n > expected or (event in derived and n != derived[event]):
            raise ValueError("p36_event_count_not_supported_by_labels")
        if (entry.get("rare_event_below_50_observations") is not (n < 50)
                or not _finite(entry.get("observed_fraction"), 0, 1)
                or abs(entry["observed_fraction"] - n / expected) > 5e-8):
            raise ValueError("p36_event_rate_or_rare_flag_invalid")
        for key in ("original_mean_forecast", "joint_mean_forecast"):
            if not _finite(entry.get(key), 0, 1):
                raise ValueError("p36_invalid_forecast_mean")
        event_counts[event] = n
    if (event_counts["one_sided_5plus"] > over_no
            or event_counts["home_wins_by_3plus"] + event_counts["away_wins_by_3plus"] < over_no
            or event_counts["home_wins_by_3plus"] + event_counts["away_wins_by_3plus"] > over_btts + over_no):
        raise ValueError("p36_goal_tail_event_counts_inconsistent")
    scores = card.get("proper_scores")
    if not isinstance(scores, dict) or set(scores) != {"original", "joint"}:
        raise ValueError("p36_missing_paired_scores")
    for side in ("original", "joint"):
        metrics = scores[side]
        if not isinstance(metrics, dict) or set(metrics) != set(METRICS):
            raise ValueError("p36_incomplete_proper_score_metrics")
        for metric in METRICS:
            bound = (float("inf") if metric.endswith("log_loss") else
                     2.0 if metric == "over_btts_fourclass_brier" else 1.0)
            if not _finite(metrics[metric], 0, bound + 1e-7):
                raise ValueError("p36_nonfinite_or_invalid_proper_score")
    delta = card.get("joint_minus_original")
    if not isinstance(delta, dict) or set(delta) != set(METRICS):
        raise ValueError("p36_missing_paired_score_delta")
    for metric in METRICS:
        v = delta[metric]
        if (not _finite(v, -float("inf"), float("inf")) or
                abs(v - (scores["joint"][metric] - scores["original"][metric])) > 5e-8):
            raise ValueError("p36_paired_score_delta_mismatch")
    return tuple(labels[k] for k in PARTITIONS), event_counts


def verify_p31_deep_receipt(payload, candidates):
    """Supplement P3.4 status/count checks, failing closed on corrupt JSON."""
    try:
        h = payload.get("same_original_case_hash")
        if (not isinstance(h, str) or len(h) != 64 or
                any(c not in "0123456789abcdef" for c in h)):
            raise ValueError("p36_missing_or_invalid_same_fixture_hash")
        if (payload.get("historical_2024_25_training_inspected") is not True or
                payload.get("subsequent_2025_26_and_2026_27_not_untouched_holdouts") is not True):
            raise ValueError("p36_retrospective_not_marked_as_inspected")
        cards = payload.get("fourclass_over_under_btts_and_unilateral_tail_scores")
        if not isinstance(cards, dict) or set(cards) != set(candidates):
            raise ValueError("p36_missing_candidate_scorecards")
        common_periods, common_pooled = {}, None
        for candidate in candidates:
            item = cards[candidate]
            if (not isinstance(item, dict) or
                    item.get("all_forecasts_from_same_original_or_joint_matrix") is not True or
                    item.get("new_weights_learned_from_outcomes") is not False):
                raise ValueError("p36_source_matrix_or_model_fit_claim_invalid")
            pooled, pooled_events = _summary(item.get("pooled"), 3657)
            if common_pooled is None:
                common_pooled = (pooled, pooled_events)
            elif common_pooled != (pooled, pooled_events):
                raise ValueError("p36_candidate_actual_labels_disagree")
            period_partition_totals = [0, 0, 0, 0]
            period_event_totals = {event: 0 for event in EVENTS}
            periods = item.get("by_period")
            if not isinstance(periods, dict) or set(periods) != set(PERIOD_COUNTS):
                raise ValueError("p36_missing_chronological_period")
            for period, n in PERIOD_COUNTS.items():
                pcard = periods[period]
                histogram, events = _summary(pcard, n)
                if period in common_periods and common_periods[period] != (histogram, events):
                    raise ValueError("p36_candidate_period_labels_disagree")
                common_periods[period] = (histogram, events)
                for i, v in enumerate(histogram):
                    period_partition_totals[i] += v
                for key, v in events.items():
                    period_event_totals[key] += v
                leagues = pcard.get("by_league")
                if not isinstance(leagues, dict) or set(leagues) != set(LEAGUES):
                    raise ValueError("p36_missing_original_five_league_cohorts")
                league_hist = [0, 0, 0, 0]
                league_events = {event: 0 for event in EVENTS}
                league_matches = 0
                for league in LEAGUES:
                    entry = leagues[league]
                    if not isinstance(entry, dict) or not _count(entry.get("fixtures")) or entry["fixtures"] < 1:
                        raise ValueError("p36_empty_or_invalid_league_cohort")
                    league_matches += entry["fixtures"]
                    local_hist, local_events = _summary(entry, entry["fixtures"])
                    for i, v in enumerate(local_hist):
                        league_hist[i] += v
                    for key, v in local_events.items():
                        league_events[key] += v
                if (league_matches != n or tuple(league_hist) != histogram or league_events != events):
                    raise ValueError("p36_league_and_period_labels_do_not_reconcile")
            if tuple(period_partition_totals) != pooled or period_event_totals != pooled_events:
                raise ValueError("p36_pooled_and_period_labels_do_not_reconcile")
    except (ValueError, TypeError, KeyError, AttributeError, ZeroDivisionError, OverflowError) as exc:
        code = str(exc)
        return False, code if code.startswith("p36_") else "p36_unexpected_malformed_receipt"
    # P3.7 adds score, forecast-mean and same-day uncertainty aggregation.
    from scripts.m100_p37_aggregate_reliability import verify_aggregated_reliability
    ok, reason = verify_aggregated_reliability(payload, candidates)
    if not ok:
        return False, reason
    return True, "p36_nested_same_fixture_scorecards_reconciled"
