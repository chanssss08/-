"""P2.2 five-league, same-fixture xG versus goals-only versus fixed 50/50 replay.

Research-only. Original Understat archive was captured after old matches. The
real runner requires all local archived source bytes to be verified before
evaluating. It never changes live model coefficients or opens production.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import hashlib
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_archive_challenger_benchmark import evaluate_archive
from scripts.m100_xg_source_integrity_gate import verify_local_xg
from m100_paired_block_uncertainty import paired_day_block_intervals, METRICS

LEAGUES = (
    "england_premier_league", "spain_la_liga", "germany_bundesliga",
    "italy_serie_a", "france_ligue_1",
)
CANDIDATES = ("baseline", "goals_only", "goals_xg_blend_50")
HISTORY_START = "2022-08-01"
EVALUATION_START = "2024-08-01"
EVALUATION_END = "2026-10-31"
MAX_PER_LEAGUE = 2000
MIN_SCORED_PER_LEAGUE = 60


def _valid_day(day):
    if type(day) is not str:
        raise ValueError("canonical_date_required")
    try:
        parsed = date.fromisoformat(day)
    except ValueError as exc:
        raise ValueError("canonical_date_required") from exc
    if day != parsed.isoformat():
        raise ValueError("canonical_date_required")
    return day


def evaluate_same_fixture(rows, *,
                          history_start=HISTORY_START,
                          evaluation_start=EVALUATION_START,
                          evaluation_end=EVALUATION_END,
                          include_p23_tail_audit=False,
                          include_p25_temporal_audit=False,
                          include_p26_direction_bias=False,
                          include_p28_shadow_calibration=False,
                          include_p29_joint_matrix=False,
                          include_p31_goal_shape=False):
    """Three predeclared variants, matched denominators and complete census.

    No retrospective tuning or selecting a winner by observing the same
    evaluation period. All benchmark cases must belong to the original
    league archive, with zero case omissions beyond declared insufficiency.
    """
    if type(include_p23_tail_audit) is not bool:
        raise ValueError("invalid_research_goal_tail_request")
    if (type(include_p25_temporal_audit) is not bool or
            (include_p25_temporal_audit and not include_p23_tail_audit)):
        raise ValueError("p25_requires_explicit_p23_full_matrix_case_export")
    if (type(include_p26_direction_bias) is not bool or
            (include_p26_direction_bias and not include_p25_temporal_audit)):
        raise ValueError("p26_requires_source_verified_p25_original_case_rows")
    if (type(include_p28_shadow_calibration) is not bool or
            (include_p28_shadow_calibration and not include_p26_direction_bias)):
        raise ValueError("p28_requires_full_p26_original_score_matrix_cases")
    if (type(include_p29_joint_matrix) is not bool or
            (include_p29_joint_matrix and not include_p28_shadow_calibration)):
        raise ValueError("p29_requires_p28_full_original_score_matrix_and_market_cases")
    if (type(include_p31_goal_shape) is not bool or
            (include_p31_goal_shape and not include_p29_joint_matrix)):
        raise ValueError("p31_requires_p29_original_joint_matrix_source_replay")
    if not isinstance(rows, list) or not rows or not (
            _valid_day(history_start) < _valid_day(evaluation_start)
            <= _valid_day(evaluation_end)):
        raise ValueError("invalid_full_archive_or_calendar_period")
    league_reports, complete_cases, scored_ids = {}, [], set()
    goal_tail_cases = []
    prior_joint_matrix_rates = []
    for league in LEAGUES:
        original_rows = [
            row for row in rows
            if isinstance(row, dict) and row.get("league") == league
            and isinstance(row.get("date"), str)
            and evaluation_start <= row["date"] <= evaluation_end
        ]
        result = evaluate_archive(
            rows, league=league, history_start=history_start,
            evaluation_start=evaluation_start, evaluation_end=evaluation_end,
            max_evaluated=MAX_PER_LEAGUE, variants=CANDIDATES,
            grade_asian_handicap_proper_scores=True,
            capture_case_full_market_scores=True,
            capture_tail_reliability_rows=include_p23_tail_audit,
            capture_case_joint_matrix_rates=include_p29_joint_matrix)
        n, exclusions = result["actual_compared_fixtures"], result["excluded"]
        cases = result.pop("research_case_full_market_scores")
        if include_p23_tail_audit:
            new_tail_cases = result.pop("research_case_reliability_tail_rows")
            if (len(new_tail_cases) != len(cases) or
                    [(r["date"], r["match_id"]) for r in new_tail_cases] !=
                    [(r["date"], r["match_id"]) for r in cases]):
                raise ValueError("multigoal_probability_export_fixture_mismatch")
            goal_tail_cases.extend(new_tail_cases)
        if include_p29_joint_matrix:
            new_rates = result.pop("research_case_prior_model_goal_means")
            if (len(new_rates) != len(cases) or
                    [(r["date"], r["match_id"]) for r in new_rates] !=
                    [(r["date"], r["match_id"]) for r in cases]):
                raise ValueError("p29_original_prior_model_rates_fixture_drift")
            prior_joint_matrix_rates.extend(new_rates)
        if (result.get("status") != "DATE_ORDERED_ARCHIVE_CHALLENGER_DIAGNOSTIC_NOT_FORWARD_VALIDATION"
                or result.get("selected_candidates_predeclared") != list(CANDIDATES)
                or result.get("evaluation_sample_cap") != MAX_PER_LEAGUE
                or type(n) is not int or n < MIN_SCORED_PER_LEAGUE
                or n >= MAX_PER_LEAGUE or len(cases) != n
                or not isinstance(exclusions, dict)
                or any(type(x) is not int or x < 0 for x in exclusions.values())
                or n + sum(exclusions.values()) != len(original_rows)
                or result.get("same_day_matches_excluded_from_features") is not True
                or result.get("outcome_target_today_never_used_as_goal_feature") is not True
                or result.get("model_weights_auto_updated") is not False
                or result.get("production_ready") is not False
                or result.get("untouched_holdout_verified") is not False):
            raise ValueError("partial_duplicated_capped_or_unpaired_league:" + league)
        for candidate in CANDIDATES:
            if (result["comparisons"].get(candidate, {}).get("matches") != n
                    or result["scoreline_totals_btts_comparisons"].get(
                        candidate, {}).get("matches") != n):
                raise ValueError("candidate_scoring_denominator_mismatch:" + league)
        fixture_pairs = [[case["date"], case["match_id"]] for case in cases]
        stamp = hashlib.sha256(json.dumps(
            fixture_pairs, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")).hexdigest()
        if stamp != result.get("evaluated_fixture_id_sha256"):
            raise ValueError("original_benchmark_fixture_hash_mismatch")
        for case in cases:
            if (case["match_id"] in scored_ids or
                    not evaluation_start <= case["date"] <= evaluation_end
                    or set(case["per_variant"]) != set(CANDIDATES)
                    or any(set(case["per_variant"][v]) != set(METRICS)
                           for v in CANDIDATES)):
                raise ValueError("duplicate_out_of_window_or_missing_market_score")
            scored_ids.add(case["match_id"])
        complete_cases.extend(cases)
        league_reports[league] = {
            "original_fixtures_in_window": len(original_rows),
            "scored": n, "excluded_due_to_prior_history": dict(exclusions),
            "fixture_id_sha256": stamp,
            "comparison_1x2": result["comparisons"],
            "comparison_scoreline_totals_btts":
                result["scoreline_totals_btts_comparisons"],
            "pairwise_candidate_minus_xg_baseline":
                result["delta_candidate_minus_baseline"],
            "calendar_year_breakdown": result["by_year"],
            "same_90min_scores_for_all_candidates": True,
        }
    if len(complete_cases) != len(scored_ids):
        raise ValueError("cross_competition_fixture_collision")
    scorecards = {}
    for candidate in CANDIDATES:
        # Needed by the P2.3/P2.9 original-source same-fixture cohort gate.
        # Record the actual, already matched case denominator; do not
        # modify a single score or the composition of the evaluation cohort.
        scorecards[candidate] = {"matches": len(complete_cases)}
        for field in METRICS:
            values = [case["per_variant"][candidate][field] for case in complete_cases]
            if (not values or any(type(x) not in (int, float)
                    or not math.isfinite(x) for x in values)):
                raise ValueError("invalid_paired_case_metric:" + field)
            scorecards[candidate][field] = round(math.fsum(values) / len(values), 8)
    paired = {
        v: paired_day_block_intervals(
            complete_cases, reference="baseline", candidate=v,
            replicates=600, seed=20261112)
        for v in CANDIDATES if v != "baseline"
    }
    all_original_in_window = sum(
        row["original_fixtures_in_window"] for row in league_reports.values())
    if len(complete_cases) + sum(
            sum(row["excluded_due_to_prior_history"].values())
            for row in league_reports.values()) != all_original_in_window:
        raise ValueError("whole_census_did_not_reconcile")
    report = {
        "status": "FIVE_LEAGUE_THREE_CANDIDATE_PAIRED_CALENDAR_RESEARCH_ONLY",
        "league_order": list(LEAGUES),
        "candidates_predeclared_without_fitting": list(CANDIDATES),
        "historical_start": history_start,
        "evaluation_start": evaluation_start,
        "evaluation_end": evaluation_end,
        "original_fixtures_in_window": all_original_in_window,
        "total_same_fixture_matched_forecasts": len(complete_cases),
        "excluded_reconciled": all_original_in_window - len(complete_cases),
        "all_five_leagues_complete": True,
        "same_fixture_and_prior_date_windows_for_all_candidates": True,
        "goals_only_uses_prior_actual_goals_not_estimated_xg": True,
        "blend_is_fixed_half_xg_half_goals_goal_means_not_pvalues": True,
        "all_candidate_probabilities_from_their_own_score_matrix": True,
        "pooled_proper_scores_and_direction_accuracy": scorecards,
        "paired_day_block_uncertainty": paired,
        "by_league": league_reports,
        "goal_models_weights_auto_updated": False,
        "selection_of_winner_from_inspected_data_not_authorized": True,
        "historical_source_publisher_clock_authenticated": False,
        "forward_untouched_holdout_passed": False,
        "actual_bookmaker_prices_queried": False,
        "lineups_required": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }
    if include_p23_tail_audit:
        from scripts.m100_p23_reliability_tail_audit import audit_tail_reliability
        if len(goal_tail_cases) != len(complete_cases):
            raise ValueError("multigoal_tail_case_count_mismatch")
        report["p23_goal_tail_reliability"] = audit_tail_reliability(goal_tail_cases)
        if report["p23_goal_tail_reliability"]["fixtures"] != len(complete_cases):
            raise ValueError("multigoal_tail_scored_denominator_mismatch")
        if include_p25_temporal_audit:
            from scripts.m100_p25_temporal_challenger_gate import audit_temporal_challengers
            report["p25_chronological_challenger_gate"] = (
                audit_temporal_challengers(goal_tail_cases))
            if report["p25_chronological_challenger_gate"]["fixtures"] != len(complete_cases):
                raise ValueError("p25_chronological_candidate_denominator_mismatch")
            if include_p26_direction_bias:
                from scripts.m100_p26_direction_bias_audit import audit_direction_bias
                report["p26_direction_bias_audit"] = audit_direction_bias(goal_tail_cases)
                if (report["p26_direction_bias_audit"]["fixtures"] != len(complete_cases)
                        or report["p26_direction_bias_audit"]["same_fixture_ids_sha256"] !=
                        report["p25_chronological_challenger_gate"]["same_fixture_ids_sha256"]):
                    raise ValueError("p26_original_case_cohort_mismatch")
                if include_p28_shadow_calibration:
                    from scripts.m100_p28_shadow_calibration import audit_shadow_calibration
                    report["p28_shadow_calibration"] = audit_shadow_calibration(goal_tail_cases)
                    if (report["p28_shadow_calibration"]["fixtures"] != len(complete_cases)
                            or report["p28_shadow_calibration"]["same_fixture_ids_sha256"] !=
                            report["p25_chronological_challenger_gate"]["same_fixture_ids_sha256"]):
                        raise ValueError("p28_original_case_cohort_mismatch")
                    if include_p29_joint_matrix:
                        from scripts.m100_p29_joint_score_matrix import audit_joint_score_matrices
                        report["p29_joint_score_matrix"] = audit_joint_score_matrices(
                            goal_tail_cases, prior_joint_matrix_rates,
                            complete_cases, p28_report=report["p28_shadow_calibration"],
                            include_p31_goal_shape=include_p31_goal_shape)
                        if (report["p29_joint_score_matrix"]["fixtures"] !=
                                len(complete_cases) or
                                report["p29_joint_score_matrix"]["source_p28_original_case_sha256"] !=
                                report["p25_chronological_challenger_gate"]["same_fixture_ids_sha256"]):
                            raise ValueError("p29_joint_original_matrix_case_cohort_drift")
                        if include_p31_goal_shape:
                            p31 = report["p29_joint_score_matrix"]["p31_goal_shape_reliability"]
                            if (p31["fixtures"] != len(complete_cases) or
                                    p31["original_fixture_id_sha256"] !=
                                    report["p25_chronological_challenger_gate"]["same_fixture_ids_sha256"]):
                                raise ValueError("p31_matched_original_full_case_source_drift")
    return report


def run_original_source_verified(data_root, *, include_p23_tail_audit=False,
                                 include_p25_temporal_audit=False,
                                 include_p26_direction_bias=False,
                                 include_p28_shadow_calibration=False,
                                 include_p29_joint_matrix=False,
                          include_p31_goal_shape=False):
    """Require exact original 45 compressed source bodies and all 14,635 rows."""
    root = Path(data_root).resolve()
    audit = verify_local_xg(root)
    if (audit.get("status") != "LOCAL_XG_BYTES_AND_EXTRACTED_ROWS_MATCH_RESEARCH_ONLY"
            or audit.get("imported_rows_verified_against_source_bodies") != 14635
            or audit.get("complete_source_bodies_verified") != 45
            or audit.get("source_identity_authenticated") is not False
            or audit.get("historical_prematch_availability_verified") is not False):
        raise ValueError("complete_45_original_source_body_verification_required")
    raw = (root / "understat_xg_2018_2026.jsonl").read_bytes()
    if hashlib.sha256(raw).hexdigest() != audit.get("original_dataset_sha256"):
        raise ValueError("original_source_dataset_changed_after_integrity_audit")
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    report = evaluate_same_fixture(
        rows, include_p23_tail_audit=include_p23_tail_audit,
        include_p25_temporal_audit=include_p25_temporal_audit,
        include_p26_direction_bias=include_p26_direction_bias,
        include_p28_shadow_calibration=include_p28_shadow_calibration,
        include_p29_joint_matrix=include_p29_joint_matrix,
        include_p31_goal_shape=include_p31_goal_shape)
    report["verified_source_body_integrity_replay"] = {
        "status": audit["status"],
        "dataset_sha256": audit["original_dataset_sha256"],
        "archive_source_bodies": audit["complete_source_bodies_verified"],
        "archive_rows": audit["imported_rows_verified_against_source_bodies"],
        "original_publisher_time_attested": False,
    }
    report["source_byte_count"] = len(raw)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-root", type=Path, default=Path("data/matches"))
    p.add_argument("--output", required=True, type=Path)
    args = p.parse_args(argv)
    if args.output.exists():
        print("P22_REFUSE_OVERWRITE_EXISTING_REPORT", file=sys.stderr)
        return 2
    try:
        report = run_original_source_verified(args.data_root)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(report, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print("P22_SOURCE_VERIFIED_REPLAY_BLOCKED:" + str(exc)[:350], file=sys.stderr)
        return 2
    print(json.dumps({
        "status": report["status"],
        "scored": report["total_same_fixture_matched_forecasts"],
        "source_bodies": report["verified_source_body_integrity_replay"]["archive_source_bodies"],
        "source_authenticated_at_past_kickoffs": False,
        "production_ready": False}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
