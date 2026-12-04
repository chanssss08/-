"""M100 P3.1 complete original 45-source goal-shape score audit.

Never mistake an already inspected historical retrospective for an untouched
future holdout or promote model weights. P2.9 original 1X2/Asian/Totals/BTTS
source reconciliation must PASS before the four-class goal-shape result does.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_p22_three_model_full_archive_replay import run_original_source_verified
from scripts.m100_p27_archive_acceptance import (
    DATASET_NAME, REFERENCE_NAME, EXPECTED_GIT_BLOB_SHA,
    EXPECTED_DATASET_BYTES, EXPECTED_MATCHED_FIXTURES, EXPECTED_PERIODS,
    git_blob_sha1,
)
from scripts.m100_p29_full_archive_joint_replay import verify_p29_full_joint_source_replay
from scripts.m100_p23_reliability_tail_audit import (
    CANDIDATES as ORIGINAL_CANDIDATES, PERIODS as ORIGINAL_PERIODS,
)
from scripts.m100_p25_temporal_challenger_gate import (
    LEAGUES as ORIGINAL_LEAGUES, MIN_PER_LEAGUE as ORIGINAL_MIN_PER_LEAGUE,
)
from scripts.m100_p31_goal_shape_reliability import (
    CANDIDATES, PERIODS, LEAGUES, EVENTS, PARTITIONS, MIN_RARE_OBSERVED,
)

P31_ORIGINAL_P29_EVENT_BRIER_TOL = 0.00000005
SUCCESS = "P31_VERIFIED_45_BODY_GOAL_SHAPE_FOURCLASS_REPLAY_RESEARCH_ONLY"


def verify_p31_source_verified_replay(report, mirror, *, fingerprint):
    if (CANDIDATES != ORIGINAL_CANDIDATES or PERIODS != ORIGINAL_PERIODS or
            LEAGUES != ORIGINAL_LEAGUES):
        raise ValueError("p31_source_period_or_candidate_schema_changed")
    from scripts.m100_p31_goal_shape_reliability import MIN_PER_LEAGUE
    if MIN_PER_LEAGUE != ORIGINAL_MIN_PER_LEAGUE:
        raise ValueError("p31_original_minimum_league_reliability_changed")
    parent = verify_p29_full_joint_source_replay(
        report, mirror, fingerprint=fingerprint)
    joint = report["p29_joint_score_matrix"]
    p31 = joint.get("p31_goal_shape_reliability")
    if (not isinstance(p31, dict)
            or p31.get("status") !=
                "P31_FULL_ORIGINAL_CASE_GOAL_SHAPE_RELIABILITY_RESEARCH_ONLY"
            or p31.get("fixtures") != EXPECTED_MATCHED_FIXTURES
            or p31.get("original_fixture_id_sha256") !=
                parent["original_fixture_id_sha256"]
            or set(p31.get("candidate_results", {})) != set(CANDIDATES)
            or p31.get("predeclared_joint_events") != list(EVENTS)
            or p31.get("four_class_outcome_partition") != list(PARTITIONS)
            or p31.get("source_original_45_gzip_and_14635_rows_verified_by_this_helper")
                is not False
            or p31.get("new_model_parameters_learned") is not False
            or p31.get("postmatch_8_game_labels_used_to_fit") is not False
            or p31.get("historical_prematch_source_availability_verified") is not False
            or p31.get("independent_forward_validation_passed") is not False
            or p31.get("no_additional_market_or_lineup_input") is not True
            or p31.get("production_ready") is not False
            or p31.get("selection_recommendation") != "NO_CALL"):
        raise ValueError("p31_missing_unverified_or_promoted_original_goal_shape_replay")
    for variant in CANDIDATES:
        candidate = p31["candidate_results"][variant]
        if (candidate.get("new_weights_learned_from_outcomes") is not False or
                candidate.get("all_forecasts_from_same_original_or_joint_matrix")
                is not True or
                candidate["pooled"]["fixtures"] != EXPECTED_MATCHED_FIXTURES or
                set(candidate.get("by_period", {})) != set(PERIODS)):
            raise ValueError("p31_invalid_candidate_original_match_identity")
        counts = 0
        for period, expected_n in EXPECTED_PERIODS.items():
            block = candidate["by_period"][period]
            old = joint["candidate_results"][variant]["by_period"][period]
            if (block.get("fixtures") != expected_n or
                    old.get("fixtures") != expected_n or
                    set(block.get("by_league", {})) != set(LEAGUES)):
                raise ValueError("p31_original_period_cohort_mismatch")
            counts += expected_n
            for new, previous in ((block, old), *(
                (block["by_league"][league], old["by_league"][league])
                for league in LEAGUES)):
                if new["fixtures"] != previous["fixtures"]:
                    raise ValueError("p31_original_league_case_denominator_drift")
                hist = new["joint_outcome_partition_counts"]
                if (not isinstance(hist, dict) or set(hist) != set(PARTITIONS)
                        or any(type(hist[k]) is not int or hist[k] < 0
                               for k in PARTITIONS)
                        or sum(hist.values()) != new["fixtures"]):
                    raise ValueError("p31_fourclass_actual_label_total_drift")
                if set(new["event_reliability"]) != set(EVENTS):
                    raise ValueError("p31_event_calibration_dimension_missing")
                for event in EVENTS:
                    stat = new["event_reliability"][event]
                    observed = stat["observed_count"]
                    if (type(observed) is not int
                            or not 0 <= observed <= new["fixtures"]
                            or stat["rare_event_below_50_observations"] is not
                            (observed < MIN_RARE_OBSERVED)):
                        raise ValueError("p31_event_observed_counts_invalid")
                    for key in ("original_mean_forecast", "joint_mean_forecast",
                                "observed_fraction"):
                        value = stat[key]
                        if (type(value) not in (int, float) or
                                not math.isfinite(value) or
                                not 0 <= value <= 1):
                            raise ValueError("p31_event_nonfinite_or_out_of_bounds")
                    if abs(stat["observed_fraction"] -
                           observed / new["fixtures"]) > 1e-7:
                        raise ValueError("p31_event_rate_disagrees_with_count")
                for version in ("original", "joint"):
                    score = new["proper_scores"][version]
                    ref_score = previous["markets"][
                        "original" if version == "original" else "shadow"]
                    for event_field, old_field in (
                            ("over_2_5_brier", "over_2_5_brier"),
                            ("btts_yes_brier", "btts_brier")):
                        a = score[event_field]
                        b = ref_score[old_field]
                        if (type(a) not in (int, float) or
                                type(b) not in (int, float) or
                                not math.isfinite(a) or
                                not math.isfinite(b) or
                                abs(a - b) > P31_ORIGINAL_P29_EVENT_BRIER_TOL):
                            raise ValueError(
                                "p31_same_fixture_over_or_btts_p29_score_drift")
                    if any(type(x) not in (float, int) or
                           not math.isfinite(x) or x < 0
                           for x in score.values()):
                        raise ValueError("p31_invalid_fourclass_proper_scores")
                    if (score["over_btts_fourclass_brier"] > 2.0000001
                            or score["one_sided_3plus_brier"] > 1.0000001):
                        raise ValueError("p31_fourclass_proper_score_range_error")
                    if abs(score["one_sided_3plus_brier"] -
                           score["over_2_5_without_btts_brier"]) > 1e-8:
                        raise ValueError("p31_joint_unilateral_event_drift")
        if counts != EXPECTED_MATCHED_FIXTURES:
            raise ValueError("p31_missing_original_calendar_cases")
    return {
        "status": SUCCESS,
        "full_original_source_verification": parent["full_original_source_verification"],
        "original_gzip_bodies_verified": parent["complete_original_gzip_bodies_verified"],
        "original_xg_rows_verified": parent["complete_original_xg_rows_verified"],
        "same_fixture_original_cases": EXPECTED_MATCHED_FIXTURES,
        "same_original_case_hash": p31["original_fixture_id_sha256"],
        "same_source_original_1x2_and_five_markets_crosschecked": True,
        "same_matrix_over_and_btts_graded_against_original_p29": True,
        "fourclass_over_under_btts_and_unilateral_tail_scores":
            p31["candidate_results"],
        "three_predeclared_candidates": list(CANDIDATES),
        "historical_2024_25_training_inspected": True,
        "subsequent_2025_26_and_2026_27_not_untouched_holdouts": True,
        "authenticated_original_publisher_prematch_availability": False,
        "new_weights_fitted_from_eight_game_postmatch_review": False,
        "official_live_model_modified": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def execute_p31(data_root, *, reference_p22=None):
    root = Path(data_root).resolve()
    ref = Path(reference_p22) if reference_p22 else root / REFERENCE_NAME
    mirror = json.loads(ref.read_text(encoding="utf-8"))
    fingerprint = git_blob_sha1(root / DATASET_NAME)
    if fingerprint != {"sha": EXPECTED_GIT_BLOB_SHA, "size": EXPECTED_DATASET_BYTES}:
        raise ValueError("p31_original_data_blob_sha_or_size_drift")
    report = run_original_source_verified(
        root, include_p23_tail_audit=True,
        include_p25_temporal_audit=True, include_p26_direction_bias=True,
        include_p28_shadow_calibration=True, include_p29_joint_matrix=True,
        include_p31_goal_shape=True)
    return verify_p31_source_verified_replay(report, mirror, fingerprint=fingerprint)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data/matches"))
    parser.add_argument("--reference-p22", type=Path, default=None)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("P31_REFUSE_OVERWRITE_PREVIOUS_REPLAY_REPORT", file=sys.stderr)
        return 2
    try:
        result = execute_p31(args.data_root, reference_p22=args.reference_p22)
    except (OSError, ValueError, TypeError, KeyError, OverflowError,
            AttributeError, RecursionError) as exc:
        result = {
            "status": "P31_ORIGINAL_SOURCE_OR_FOURCLASS_GOAL_SHAPE_REPLAY_BLOCKED",
            "blockers": [type(exc).__name__ + ":" + str(exc)[:300]],
            "complete_python_source_replay_verified": False,
            "production_ready": False,
            "selection_recommendation": "NO_CALL",
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except OSError as exc:
        print("P31_REPORT_WRITE_BLOCKED:" + str(exc)[:160], file=sys.stderr)
        return 2
    print(json.dumps({"status": result["status"],
                      "production_ready": False,
                      "selection_recommendation": "NO_CALL"}, ensure_ascii=False))
    return 0 if result["status"] == SUCCESS else 1


if __name__ == "__main__":
    raise SystemExit(main())
