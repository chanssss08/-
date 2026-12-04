"""M100 P2.9 research: derive 1X2, goals, BTTS and Asian from ONE score matrix.

Only retrospective research; NEVER alter live model parameters or return a
betting pick. P2.8's standalone 1X2 shadow is not market-coherent. This module
applies its *train-only fixed class intercepts* directly to every 31x31 score
cell, then recomputes ALL markets from that same adjusted matrix. No bookmaker
quotes, snapshots, lineups or realized scores enter forecast construction.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import math
import random

from model import _round_1x2_unit_mass
from m100_score_dependence import research_score_matrix, validate_matrix
from m100_multimarket_score_audit import grade_score_matrix
from m100_handicap_proper_scores import grade_handicap_settlements
from m100_paired_block_uncertainty import METRICS
from scripts.m100_p23_reliability_tail_audit import (
    CANDIDATES, OUTCOMES, PERIODS, GOAL_BUCKETS,
    _tail_events_from_buckets, _observed,
)
from scripts.m100_p28_shadow_calibration import (
    LOGIT_CAP, TRAIN, VALIDATE, LATER, audit_shadow_calibration,
    _tilt as p28_class_tilt,
)
from scripts.m100_p25_temporal_challenger_gate import LEAGUES, MIN_PER_LEAGUE

STABLE_SOURCE_1X2_TOL = 0.000002
STABLE_P22_SCORE_TOL = 0.00005
STABLE_P28_SHADOW_TOL = 0.00002
CALENDAR_DAY_REPLICATES = 400
CALENDAR_DAY_SEED = 20261116
NO_DEPLOY_REASON = "retrospective_ex_post_archive_not_verified_prematch"
MARKET_FIELDS = tuple(METRICS)


def _require(value, issue):
    if not value:
        raise ValueError(issue)


def _matrix_marginals(matrix):
    """Exact same score cells for all event probabilities, no independent market."""
    validate_matrix(matrix)
    outcomes = {k: 0. for k in OUTCOMES}
    buckets = {k: 0. for k in GOAL_BUCKETS}
    btts = 0.
    for home, row in enumerate(matrix):
        for away, p in enumerate(row):
            outcomes["H" if home > away else "D" if home == away else "A"] += p
            buckets[str(home + away) if home + away < 8 else "8+"] += p
            if home and away:
                btts += p
    tail = _tail_events_from_buckets(buckets)
    tail["btts_yes"] = btts
    _require(abs(math.fsum(outcomes.values()) - 1.) <= 1e-10 and
             abs(math.fsum(buckets.values()) - 1.) <= 1e-10,
             "p29_joint_score_matrix_probability_mass_lost")
    return {"1x2": outcomes, "goal_buckets": buckets, "events": tail}


def tilt_score_matrix(original, offsets):
    """Reweight exact score cells with 2024-25-frozen H/D class factors.

    The same transformed 31x31 matrix must be used for ALL derived markets.
    Outcome-group conditional score distributions stay fixed; the *mixture*
    between H/D/A groups changes, so totals and Asian must be rescored too.
    """
    validate_matrix(original)
    _require(isinstance(offsets, dict) and set(offsets) == set(OUTCOMES) and
             type(offsets["A"]) in (int, float) and offsets["A"] == 0 and
             all(type(offsets[k]) in (int, float) and
                 math.isfinite(offsets[k]) and
                 abs(offsets[k]) <= LOGIT_CAP + 1e-12
                 for k in OUTCOMES),
             "p29_frozen_p28_offsets_out_of_bounds")
    factor = {k: math.exp(offsets[k]) for k in OUTCOMES}
    transformed = []
    for h, line in enumerate(original):
        transformed.append([
            value * factor["H" if h > a else "D" if h == a else "A"]
            for a, value in enumerate(line)])
    mass = math.fsum(value for line in transformed for value in line)
    _require(math.isfinite(mass) and mass > 0, "p29_tilted_matrix_zero_mass")
    transformed = [[p / mass for p in line] for line in transformed]
    validate_matrix(transformed)
    prior = _matrix_marginals(original)["1x2"]
    target = p28_class_tilt(prior, offsets)
    actual = _matrix_marginals(transformed)["1x2"]
    for k in OUTCOMES:
        _require(abs(target[k] - actual[k]) <= 5e-12,
                 "p29_joint_matrix_1x2_shadow_identity_drift:" + k)
    return transformed


def _score_joint_matrix(matrix, actual_home, actual_away):
    marg = _matrix_marginals(matrix)
    outcome, _, occurred = _observed({"home": actual_home, "away": actual_away})
    # Match the original P2.2 six-decimal integer-mass 1X2 serialization,
    # including deterministic top-choice ties. All probabilities are still
    # projections of this same validated score matrix, never fitted separately.
    probabilities = _round_1x2_unit_mass(marg["1x2"])
    graded = grade_score_matrix(matrix, actual_home, actual_away)
    asian = grade_handicap_settlements(matrix, actual_home, actual_away)
    first = max(OUTCOMES, key=lambda k: probabilities[k])
    scores = {
        "log_loss": -math.log(max(probabilities[outcome], 1e-15)),
        "multiclass_brier": math.fsum(
            (probabilities[k] - int(k == outcome)) ** 2 for k in OUTCOMES),
        "single_choice_accuracy": int(first == outcome),
        "scoreline_log_loss": graded["scoreline_log_loss"],
        "over_2_5_brier": graded["over_2_5_brier"],
        "over_3_5_brier": graded["over_3_5_brier"],
        "btts_brier": graded["btts_brier"],
        "asian_home_minus_1_brier": asian["asian_home_minus_1_brier"],
        "asian_home_minus_0_25_brier": asian["asian_home_minus_0_25_brier"],
        "asian_home_plus_0_25_brier": asian["asian_home_plus_0_25_brier"],
        "asian_home_plus_1_brier": asian["asian_home_plus_1_brier"],
    }
    _require(set(scores) == set(MARKET_FIELDS),
             "p29_original_five_market_proper_score_fields_missing")
    sixplus = (marg["events"]["total_6plus"] -
               int(occurred["total_6plus"])) ** 2
    return scores, sixplus, marg


def _calendar_day_paired_ci(cases, market_fields=MARKET_FIELDS):
    """Fixture-preserving paired day blocks, not a prospective significance test."""
    days = defaultdict(list)
    for case in cases:
        days[case["date"]].append({
            field: (case["shadow"][field] - case["original"][field])
            for field in market_fields})
    _require(len(days) >= 20, "p29_too_few_independent_calendar_days")
    blocks = [days[d] for d in sorted(days)]
    rng = random.Random(CALENDAR_DAY_SEED)
    out = {}
    for field in market_fields:
        point = math.fsum(row[field] for day in blocks for row in day) / len(cases)
        sims = []
        for _ in range(CALENDAR_DAY_REPLICATES):
            sample = [blocks[rng.randrange(len(blocks))] for _ in blocks]
            sims.append(math.fsum(row[field] for day in sample for row in day) /
                        sum(len(day) for day in sample))
        sims.sort()
        lo = sims[int(.025 * (CALENDAR_DAY_REPLICATES - 1))]
        hi = sims[int(.975 * (CALENDAR_DAY_REPLICATES - 1))]
        out[field] = {
            "shadow_minus_original": round(point, 8),
            "descriptive_95pct_day_block_ci": [round(lo, 8), round(hi, 8)],
            "ci_includes_zero": lo <= 0 <= hi,
        }
    return {"calendar_day_blocks": len(blocks),
            "bootstrap_replicates": CALENDAR_DAY_REPLICATES,
            "bootstrap_seed": CALENDAR_DAY_SEED,
            "paired_by_fixture": True,
            "descriptive_not_prospective": True,
            "metrics": out}


def _summarize(cases):
    count = len(cases)
    _require(count > 0, "p29_empty_joint_score_cohort")
    summary = {"fixtures": count, "markets": {}}
    for name in ("original", "shadow"):
        summary["markets"][name] = {
            field: round(math.fsum(case[name][field] for case in cases) / count, 8)
            for field in MARKET_FIELDS}
        summary["markets"][name]["total_6plus_brier"] = round(
            math.fsum(case[name + "_6plus"] for case in cases) / count, 8)
    summary["shadow_minus_original"] = {
        key: round(summary["markets"]["shadow"][key] -
                   summary["markets"]["original"][key], 8)
        for key in (*MARKET_FIELDS, "total_6plus_brier")}
    return summary


def _case_hash(rows):
    return hashlib.sha256(json.dumps(
        sorted((r["date"], r["competition"], r["match_id"]) for r in rows),
        separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def audit_joint_score_matrices(probability_rows, goal_rate_rows, paired_scores,
                               *, p28_report, include_p31_goal_shape=False):
    """Original P2.5/P2.8 case identities + prior-rate reconstruction + 5 markets.

    rate rows contain ONLY prior-model expected home/away goals and fixture IDs.
    Final goals are used ONLY as 90-min scoring labels after forecasts created.
    """
    _require(type(include_p31_goal_shape) is bool,
             "p31_goal_shape_capture_flag_must_be_bool")
    _require(isinstance(probability_rows, list) and probability_rows and
             isinstance(goal_rate_rows, list) and
             isinstance(paired_scores, list) and
             len(goal_rate_rows) == len(probability_rows) ==
             len(paired_scores) and
             isinstance(p28_report, dict) and
             p28_report.get("status") ==
             "P28_FROZEN_TRAINING_1X2_SHADOW_CALIBRATION_RESEARCH_ONLY" and
             p28_report.get("fixtures") == len(probability_rows) and
             p28_report.get("production_ready") is False and
             p28_report.get("retrained_or_deployed_production_model") is False and
             p28_report.get("same_fixture_ids_sha256") == _case_hash(probability_rows) and
             set(p28_report.get("candidate_results", {})) == set(CANDIDATES),
             "p29_complete_same_fixture_source_bound_p28_required")
    original_ids = set()
    output_cases = {c: [] for c in CANDIDATES}
    shape_cases = ([{"date": r["date"], "competition": r["competition"],
                     "match_id": r["match_id"], "actual_goals": dict(r["actual_goals"]),
                     "per_variant": {}} for r in probability_rows]
                   if include_p31_goal_shape else None)
    for case_index, (original, rates, old_scores) in enumerate(zip(
            probability_rows, goal_rate_rows, paired_scores)):
        fixture = (original["date"], original["competition"], original["match_id"])
        _require(fixture not in original_ids and
                 fixture == (rates.get("date"), rates.get("competition"),
                             rates.get("match_id")) and
                 (original["date"], original["match_id"]) ==
                 (old_scores.get("date"), old_scores.get("match_id")) and
                 isinstance(rates.get("per_variant"), dict) and
                 set(rates["per_variant"]) == set(CANDIDATES) and
                 isinstance(old_scores.get("per_variant"), dict) and
                 set(old_scores["per_variant"]) == set(CANDIDATES),
                 "p29_missing_duplicate_or_mismatched_case")
        original_ids.add(fixture)
        home = original["actual_goals"]["home"]
        away = original["actual_goals"]["away"]
        _require(type(home) is int and type(away) is int and
                 0 <= home <= 50 and 0 <= away <= 50,
                 "p29_invalid_90min_actual_score")
        for variant in CANDIDATES:
            prior_means = rates["per_variant"][variant]
            _require(isinstance(prior_means, dict) and
                     set(prior_means) == {"home_mean", "away_mean"} and
                     all(type(prior_means[k]) in (int, float) and
                         math.isfinite(prior_means[k]) and
                         0 <= prior_means[k] <= 8
                         for k in prior_means),
                     "p29_invalid_pre_match_goal_mean_capture")
            original_matrix = research_score_matrix(
                prior_means["home_mean"], prior_means["away_mean"], variant=variant)
            old_predictions = original["per_variant"][variant]
            marg = _matrix_marginals(original_matrix)
            for key in OUTCOMES:
                _require(abs(marg["1x2"][key] -
                             old_predictions["1x2"][key]) < STABLE_SOURCE_1X2_TOL,
                         "p29_source_original_1x2_not_from_same_matrix")
            for key in GOAL_BUCKETS:
                _require(abs(marg["goal_buckets"][key] -
                             old_predictions["goal_buckets"][key]) <= 1e-9,
                         "p29_source_goal_bucket_matrix_disagrees")
            for key, chance in old_predictions["events"].items():
                _require(key in marg["events"] and
                         abs(marg["events"][key] - chance) <= 1e-9,
                         "p29_source_original_event_matrix_disagrees")
            frozen = p28_report["candidate_results"][variant][
                "frozen_2024_25_class_intercepts"]
            joint_matrix = tilt_score_matrix(original_matrix, frozen)
            if include_p31_goal_shape:
                from m100_goal_shape_risk import profile_goal_shape
                from scripts.m100_p31_goal_shape_reliability import EVENTS as P31_EVENTS
                original_shape = profile_goal_shape(original_matrix)["events"]
                joint_shape = profile_goal_shape(joint_matrix)["events"]
                shape_cases[case_index]["per_variant"][variant] = {
                    "original": {k: original_shape[k] for k in P31_EVENTS},
                    "joint": {k: joint_shape[k] for k in P31_EVENTS},
                }
            orig_grades, orig_sixplus, _ = _score_joint_matrix(
                original_matrix, home, away)
            shadow_grades, shadow_sixplus, adjusted = _score_joint_matrix(
                joint_matrix, home, away)
            for field in MARKET_FIELDS:
                old = old_scores["per_variant"][variant].get(field)
                _require(type(old) in (int, float) and math.isfinite(old) and
                         abs(old - orig_grades[field]) <=
                         (STABLE_P22_SCORE_TOL if field in (
                             "log_loss", "multiclass_brier") else 2e-8),
                         "p29_original_p22_same_case_market_score_drift:" +
                         variant + ":" + field)
            predicted_standalone = p28_class_tilt(
                old_predictions["1x2"], frozen)
            for key in OUTCOMES:
                _require(abs(adjusted["1x2"][key] -
                             predicted_standalone[key]) <=
                         STABLE_SOURCE_1X2_TOL,
                         "p29_group_tilt_disagrees_with_frozen_p28_shadow")
            output_cases[variant].append({
                "match_id": original["match_id"], "date": original["date"],
                "competition": original["competition"],
                "original": orig_grades, "shadow": shadow_grades,
                "original_6plus": orig_sixplus, "shadow_6plus": shadow_sixplus,
            })
    result_by_variant = {}
    for variant in CANDIDATES:
        all_cases = output_cases[variant]
        reports = {}
        for period, (start, end) in PERIODS.items():
            cohort = [case for case in all_cases if start <= case["date"] <= end]
            old = p28_report["candidate_results"][variant]["periods"][period]
            _require(len(cohort) == old["fixtures"], "p29_p28_period_denominator_drift")
            summary = _summarize(cohort)
            for stat, ref in (("log_loss", "1x2_log_loss"),
                              ("multiclass_brier", "1x2_brier")):
                _require(abs(summary["markets"]["original"][stat] -
                             old["original"]["metrics"][ref]) <=
                         STABLE_P28_SHADOW_TOL and
                         abs(summary["markets"]["shadow"][stat] -
                             old["shadow"]["metrics"][ref]) <=
                         STABLE_P28_SHADOW_TOL,
                         "p29_original_vs_frozen_p28_1x2_aggregate_drift")
            by_league = {}
            for league in LEAGUES:
                sample = [case for case in cohort if case["competition"] == league]
                _require(len(sample) == old["by_league"][league]["fixtures"] and
                         len(sample) >= MIN_PER_LEAGUE[period],
                         "p29_p28_league_denominator_drift")
                league_card = _summarize(sample)
                original_league = old["by_league"][league]
                for market_version in ("original", "shadow"):
                    for scored, previous in (("log_loss", "1x2_log_loss"),
                                             ("multiclass_brier", "1x2_brier")):
                        _require(abs(league_card["markets"][market_version][scored] -
                                     original_league[market_version]["metrics"][previous])
                                 <= STABLE_P28_SHADOW_TOL,
                                 "p29_original_p28_league_calibration_score_drift")
                    if market_version == "original":
                        _require(abs(
                            league_card["markets"]["original"]["single_choice_accuracy"] -
                            original_league["original"]["top_choice_accuracy"])
                            <= STABLE_P28_SHADOW_TOL,
                            "p29_original_p28_league_direction_accuracy_drift")
                # Shadow direction may differ at a nearly tied top-two choice:
                # P2.8 operates on the previously rounded 1X2 source, while
                # this matrix-projected 1X2 is the actual multi-market model.
                # Keep that exact difference visible instead of concealing it
                # or falsely requiring identical decisions at rounding ties.
                league_card["shadow_vs_standalone_p28_direction_accuracy_delta"] = round(
                    league_card["markets"]["shadow"]["single_choice_accuracy"] -
                    original_league["shadow"]["top_choice_accuracy"], 8)
                by_league[league] = league_card
            reports[period] = {
                **summary, "by_league": by_league,
                "paired_calendar_day_uncertainty":
                    _calendar_day_paired_ci(cohort),
            }
        _require(sum(r["fixtures"] for r in reports.values()) == len(all_cases),
                 "p29_joint_matrix_period_dropped_fixtures")
        validation = reports[VALIDATE]["shadow_minus_original"]
        later = reports[LATER]["shadow_minus_original"]
        quality = {
            "validation_1x2_logloss_brier_nonworse":
                validation["log_loss"] <= 0 and validation["multiclass_brier"] <= 0,
            "later_1x2_logloss_brier_nonworse":
                later["log_loss"] <= 0 and later["multiclass_brier"] <= 0,
            "validation_goal_and_asian_proper_scores_nonworse":
                all(validation[k] <= 0 for k in MARKET_FIELDS
                    if k not in ("log_loss", "multiclass_brier",
                                 "single_choice_accuracy")) and
                validation["total_6plus_brier"] <= 0,
            "later_goal_and_asian_proper_scores_nonworse":
                all(later[k] <= 0 for k in MARKET_FIELDS
                    if k not in ("log_loss", "multiclass_brier",
                                 "single_choice_accuracy")) and
                later["total_6plus_brier"] <= 0,
        }
        quality["eligible_for_new_untouched_prospective_research_only"] = all(
            quality.values())
        result_by_variant[variant] = {
            "by_period": reports,
            "pooled_descriptive_scores": _summarize(all_cases),
            "multimarket_research_screen": quality,
            "live_parameters_unchanged": True,
        }
    report = {
        "status": "P29_COHERENT_JOINT_SCORE_MATRIX_RESEARCH_ONLY",
        "fixtures": len(probability_rows),
        "source_p28_original_case_sha256": p28_report["same_fixture_ids_sha256"],
        "pre_match_rates_reconstructed_only_from_prior_history": True,
        "source_1x2_goal_bucket_btts_and_asian_derived_from_same_matrix": True,
        "calibration_offsets_frozen_only_on_2024_25_historical_outcomes": True,
        "shadow_competition_cohorts_identical": True,
        "candidate_results": result_by_variant,
        "five_market_families": ["1x2", "exact_score", "goal_totals",
                                 "both_teams_score", "asian_handicap"],
        "asian_handicap_four_fixed_home_lines": [-1.0, -0.25, 0.25, 1.0],
        "asian_prices_or_value_not_evaluated": True,
        "source_upstream_prematch_publication_authenticated": False,
        "independent_forward_accuracy_verified": False,
        "retrained_or_deployed_live_model": False,
        "production_ready": False, "selection_recommendation": "NO_CALL",
    }
    if include_p31_goal_shape:
        from scripts.m100_p31_goal_shape_reliability import audit_goal_shape_reliability
        report["p31_goal_shape_reliability"] = audit_goal_shape_reliability(
            shape_cases, joint_report=report)
    return report
