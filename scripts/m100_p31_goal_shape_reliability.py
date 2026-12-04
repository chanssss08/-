"""P3.1 same-fixture goal-shape reliability; no postmatch fitting or live model use.

Inputs must come from the *same original and P2.9 matrix-tilted* scores, paired
with the exact P2.9 fixed source cohort. This file never tunes predictions.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
import hashlib
import json
import math
import random

CANDIDATES = ("baseline", "goals_only", "goals_xg_blend_50")
LEAGUES = (
    "england_premier_league", "spain_la_liga", "germany_bundesliga",
    "italy_serie_a", "france_ligue_1",
)
PERIODS = {
    "2024_25": ("2024-08-01", "2025-07-31"),
    "2025_26": ("2025-08-01", "2026-07-31"),
    "2026_27_partial": ("2026-08-01", "2026-10-31"),
}
MIN_PER_LEAGUE = {"2024_25": 30, "2025_26": 30, "2026_27_partial": 10}
EVENTS = (
    "over_2_5", "btts_yes", "both_teams_score_and_over_2_5",
    "over_2_5_without_btts", "one_sided_3plus", "one_sided_5plus",
    "home_wins_by_3plus", "away_wins_by_3plus",
)
PARTITIONS = ("over_btts", "over_no_btts", "under_btts", "under_no_btts")
VERSIONS = ("original", "joint")
MIN_RARE_OBSERVED = 50
DAY_BLOCK_REPLICATES = 200
DAY_BLOCK_SEED = 20261117


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _hash(rows):
    return hashlib.sha256(json.dumps(
        sorted((r["date"], r["competition"], r["match_id"]) for r in rows),
        separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def _profile_events(profile):
    _require(isinstance(profile, dict) and set(profile) == set(EVENTS),
             "p31_incomplete_joint_goal_shape_events")
    _require(all(type(p) in (float, int) and math.isfinite(p) and
                 0 <= p <= 1 for p in profile.values()),
             "p31_invalid_joint_goal_shape_probability")
    ov = profile["over_2_5"]
    ob = profile["both_teams_score_and_over_2_5"]
    on = profile["over_2_5_without_btts"]
    ub = profile["btts_yes"] - ob
    un = 1 - ob - on - ub
    _require(abs(ov - ob - on) <= 2e-8 and
             abs(profile["one_sided_3plus"] - on) <= 2e-8 and
             profile["one_sided_5plus"] <= on + 2e-8 and
             all(-2e-8 <= x <= 1 + 2e-8 for x in (ob, on, ub, un)) and
             abs(math.fsum((ob, on, ub, un)) - 1) <= 2e-8,
             "p31_over_btts_probability_partition_drift")
    # A victory by 3+ goals implies at least 3 total goals. Conversely,
    # EVERY 3+ one-sided score is a victory by 3+, while 4-1/1-4 also
    # qualifies as a 3+ victory with BTTS Yes. These are necessary
    # probability inequalities for ANY legitimate score matrix; they are
    # independent of the particular Poisson/DC family or its parameters.
    # Never accept arbitrary cached marginal fields that merely sum to one.
    three_goal_winning_margin = math.fsum((
        profile["home_wins_by_3plus"], profile["away_wins_by_3plus"]))
    _require(on - 2e-8 <= three_goal_winning_margin <= ov + 2e-8,
             "p32_joint_three_goal_margin_event_inconsistent")
    # Upstream serializes to 9 decimals. Sub-2e-8 roundoff is clamped;
    # it must never refit or replace original score-matrix probabilities.
    four = tuple(max(0.0, x) for x in (ob, on, ub, un))
    total = math.fsum(four)
    _require(abs(total - 1) <= 2e-8, "p31_four_class_mass_lost")
    return tuple(p / total for p in four)


def _actual_events(goals):
    _require(isinstance(goals, dict) and set(goals) == {"home", "away"} and
             all(type(goals[k]) is int and 0 <= goals[k] <= 50
                 for k in ("home", "away")), "p31_invalid_90_minute_label")
    h, a = goals["home"], goals["away"]
    over = h + a >= 3
    btts = h > 0 and a > 0
    outcome = {
        "over_2_5": over,
        "btts_yes": btts,
        "both_teams_score_and_over_2_5": over and btts,
        "over_2_5_without_btts": over and not btts,
        "one_sided_3plus": over and not btts,
        "one_sided_5plus": h + a >= 5 and not btts,
        "home_wins_by_3plus": h - a >= 3,
        "away_wins_by_3plus": a - h >= 3,
    }
    category = (0 if btts else 1) if over else (2 if btts else 3)
    return outcome, category


def _single_scores(profile, observed, actual_class):
    four = _profile_events(profile)
    out = {name + "_brier": (profile[name] - int(observed[name])) ** 2
           for name in EVENTS}
    out["over_btts_fourclass_brier"] = math.fsum(
        (p - int(i == actual_class)) ** 2 for i, p in enumerate(four))
    out["over_btts_fourclass_log_loss"] = -math.log(max(four[actual_class], 1e-15))
    return out


def _summarize(rows, candidate):
    _require(rows, "p31_empty_league_period_sample")
    n = len(rows)
    score = {v: [] for v in VERSIONS}
    pred = {v: defaultdict(list) for v in VERSIONS}
    counts = {event: 0 for event in EVENTS}
    partition_counts = {key: 0 for key in PARTITIONS}
    for row in rows:
        observed, category = _actual_events(row["actual_goals"])
        partition_counts[PARTITIONS[category]] += 1
        for event in EVENTS:
            counts[event] += int(observed[event])
        for version in VERSIONS:
            profile = row["per_variant"][candidate][version]
            score[version].append(_single_scores(profile, observed, category))
            for event in EVENTS:
                pred[version][event].append(profile[event])
    metric_fields = tuple(score["original"][0])
    metrics = {
        v: {key: round(math.fsum(s[key] for s in score[v]) / n, 8)
            for key in metric_fields}
        for v in VERSIONS}
    event_stats = {
        event: {
            "observed_count": counts[event],
            "observed_fraction": round(counts[event] / n, 8),
            "original_mean_forecast": round(math.fsum(pred["original"][event]) / n, 8),
            "joint_mean_forecast": round(math.fsum(pred["joint"][event]) / n, 8),
            "rare_event_below_50_observations": counts[event] < MIN_RARE_OBSERVED,
        } for event in EVENTS}
    return {
        "fixtures": n,
        "proper_scores": metrics,
        "joint_minus_original": {
            k: round(metrics["joint"][k] - metrics["original"][k], 8)
            for k in metric_fields},
        "event_reliability": event_stats,
        "joint_outcome_partition_counts": partition_counts,
        "raw_results_used_only_as_scoring_labels": True,
    }


def _day_block(rows, variant):
    blocks = defaultdict(list)
    for row in rows:
        observed, category = _actual_events(row["actual_goals"])
        pred = row["per_variant"][variant]
        a = _single_scores(pred["original"], observed, category)
        b = _single_scores(pred["joint"], observed, category)
        blocks[row["date"]].append({
            "fourclass_brier": b["over_btts_fourclass_brier"] -
                               a["over_btts_fourclass_brier"],
            "one_sided_3plus_brier": b["one_sided_3plus_brier"] -
                                     a["one_sided_3plus_brier"],
        })
    _require(len(blocks) >= 20, "p31_insufficient_independent_calendar_days")
    day_values = [blocks[day] for day in sorted(blocks)]
    rng = random.Random(DAY_BLOCK_SEED)
    draws = {field: [] for field in ("fourclass_brier", "one_sided_3plus_brier")}
    for _ in range(DAY_BLOCK_REPLICATES):
        sample = [day_values[rng.randrange(len(day_values))] for _ in day_values]
        for field in draws:
            draws[field].append(math.fsum(r[field] for day in sample for r in day) /
                                sum(len(day) for day in sample))
    return {
        "days": len(day_values), "replicates": DAY_BLOCK_REPLICATES,
        "seed": DAY_BLOCK_SEED, "paired_by_fixture_and_calendar_day": True,
        "descriptive_not_independent_forward_significance": True,
        "intervals_joint_minus_original": {
            key: [round(sorted(values)[int(.025 * (DAY_BLOCK_REPLICATES - 1))], 8),
                  round(sorted(values)[int(.975 * (DAY_BLOCK_REPLICATES - 1))], 8)]
            for key, values in draws.items()},
    }


def audit_goal_shape_reliability(rows, *, joint_report):
    """Grade one cohort's original and matrix-tilted P2.9 event projections.

    Only a full source-verified caller can attest archival gzips. This helper
    independently checks identities, 3 candidate matrices and 5x3 cohorts.
    """
    _require(isinstance(rows, list) and rows and isinstance(joint_report, dict)
             and joint_report.get("status") ==
             "P29_COHERENT_JOINT_SCORE_MATRIX_RESEARCH_ONLY"
             and joint_report.get("fixtures") == len(rows)
             and joint_report.get("production_ready") is False
             and joint_report.get("selection_recommendation") == "NO_CALL"
             and set(joint_report.get("candidate_results", {})) == set(CANDIDATES),
             "p31_complete_original_p29_joint_source_required")
    _require(joint_report.get("source_p28_original_case_sha256") == _hash(rows),
             "p31_same_fixture_original_source_checksum_mismatch")
    identities = set()
    for row in rows:
        _require(isinstance(row, dict) and set(row) == {
            "date", "competition", "match_id", "actual_goals", "per_variant"},
            "p31_malformed_source_fixture")
        try:
            dt = date.fromisoformat(row["date"])
            _require(dt.isoformat() == row["date"], "p31_noncanonical_calendar_day")
        except (TypeError, ValueError) as exc:
            raise ValueError("p31_noncanonical_calendar_day") from exc
        _require(type(row["match_id"]) is str and bool(row["match_id"]) and
                 row["competition"] in LEAGUES and
                 any(a <= row["date"] <= z for a, z in PERIODS.values()) and
                 row["match_id"] not in identities,
                 "p31_duplicate_out_of_scope_or_mismatched_fixture")
        identities.add(row["match_id"])
        _actual_events(row["actual_goals"])
        _require(isinstance(row["per_variant"], dict) and
                 set(row["per_variant"]) == set(CANDIDATES),
                 "p31_candidate_or_goal_shape_missing")
        for variant in CANDIDATES:
            profiles = row["per_variant"][variant]
            _require(isinstance(profiles, dict) and set(profiles) == set(VERSIONS),
                     "p31_original_or_joint_profile_missing")
            for version in VERSIONS:
                _profile_events(profiles[version])
    out = {}
    for candidate in CANDIDATES:
        stored = joint_report["candidate_results"][candidate]["by_period"]
        _require(set(stored) == set(PERIODS), "p31_missing_chronological_market_period")
        periods = {}
        for period, (start, end) in PERIODS.items():
            subset = [row for row in rows if start <= row["date"] <= end]
            _require(len(subset) == stored[period]["fixtures"],
                     "p31_chronological_original_market_denominator_mismatch")
            by_league = {}
            for league in LEAGUES:
                league_rows = [row for row in subset if row["competition"] == league]
                _require(len(league_rows) == stored[period]["by_league"][league]["fixtures"] and
                         len(league_rows) >= MIN_PER_LEAGUE[period],
                         "p31_league_original_market_denominator_mismatch")
                by_league[league] = _summarize(league_rows, candidate)
            periods[period] = {
                **_summarize(subset, candidate),
                "by_league": by_league,
                "paired_calendar_day_uncertainty": _day_block(subset, candidate),
            }
        _require(sum(p["fixtures"] for p in periods.values()) == len(rows),
                 "p31_original_periods_dropped_fixtures")
        out[candidate] = {
            "pooled": _summarize(rows, candidate),
            "by_period": periods,
            "all_forecasts_from_same_original_or_joint_matrix": True,
            "new_weights_learned_from_outcomes": False,
        }
    return {
        "status": "P31_FULL_ORIGINAL_CASE_GOAL_SHAPE_RELIABILITY_RESEARCH_ONLY",
        "fixtures": len(rows),
        "original_fixture_id_sha256": _hash(rows),
        "candidate_results": out,
        "predeclared_joint_events": list(EVENTS),
        "four_class_outcome_partition": list(PARTITIONS),
        "source_original_45_gzip_and_14635_rows_verified_by_this_helper": False,
        "historical_prematch_source_availability_verified": False,
        "new_model_parameters_learned": False,
        "postmatch_8_game_labels_used_to_fit": False,
        "no_additional_market_or_lineup_input": True,
        "independent_forward_validation_passed": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }
