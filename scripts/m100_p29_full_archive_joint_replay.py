"""P2.9 full-original-source replay for coherent 31x31 five-market scoring.

Consumes the SAME original dataset and 45 archived compressed source bodies as
P2.2-P2.8. Requires P2.7 raw-source and V8 epoch reconciliation, P2.8
training-only validation, and P2.9 same-case matrix reconstruction. This is
research evidence only: official pre-match availability remains unauthenticated.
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
from scripts.m100_p23_reliability_tail_audit import CANDIDATES, PERIODS
from scripts.m100_p25_temporal_challenger_gate import LEAGUES
from scripts.m100_p27_archive_acceptance import (
    DATASET_NAME, REFERENCE_NAME, EXPECTED_GIT_BLOB_SHA,
    EXPECTED_DATASET_BYTES, EXPECTED_MATCHED_FIXTURES, EXPECTED_PERIODS,
    git_blob_sha1,
)
from scripts.m100_p28_full_archive_shadow_replay import verify_p28_source_coherent_shadow
from scripts.m100_p29_joint_score_matrix import MARKET_FIELDS, NO_DEPLOY_REASON

P29_SAME_COHORT_POOLED_SCORE_TOL = 0.00005


def verify_p29_full_joint_source_replay(report, mirror, *, fingerprint):
    """Do not accept a joint-market result until the full P2.8/P2.7 gates pass."""
    parent = verify_p28_source_coherent_shadow(
        report, mirror, fingerprint=fingerprint)
    joint = report.get("p29_joint_score_matrix")
    p28 = report["p28_shadow_calibration"]
    p25 = report["p25_chronological_challenger_gate"]
    if (not isinstance(joint, dict) or
            joint.get("status") != "P29_COHERENT_JOINT_SCORE_MATRIX_RESEARCH_ONLY" or
            joint.get("fixtures") != EXPECTED_MATCHED_FIXTURES or
            joint.get("source_p28_original_case_sha256") !=
                p25["same_fixture_ids_sha256"] or
            joint.get("source_1x2_goal_bucket_btts_and_asian_derived_from_same_matrix")
                is not True or
            joint.get("calibration_offsets_frozen_only_on_2024_25_historical_outcomes")
                is not True or
            joint.get("pre_match_rates_reconstructed_only_from_prior_history")
                is not True or
            joint.get("shadow_competition_cohorts_identical") is not True or
            joint.get("asian_prices_or_value_not_evaluated") is not True or
            joint.get("source_upstream_prematch_publication_authenticated") is not False or
            joint.get("independent_forward_accuracy_verified") is not False or
            joint.get("retrained_or_deployed_live_model") is not False or
            joint.get("production_ready") is not False or
            joint.get("selection_recommendation") != "NO_CALL" or
            set(joint.get("candidate_results", {})) != set(CANDIDATES)):
        raise ValueError("p29_missing_incomplete_or_promoted_joint_matrix_cohort")
    baseline = report.get("pooled_proper_scores_and_direction_accuracy")
    if not isinstance(baseline, dict) or set(baseline) != set(CANDIDATES):
        raise ValueError("p29_original_p22_pooled_scorecard_missing")
    for variant in CANDIDATES:
        data = joint["candidate_results"][variant]
        periods = data.get("by_period")
        if (data.get("live_parameters_unchanged") is not True or
                not isinstance(periods, dict) or
                set(periods) != set(PERIODS)):
            raise ValueError("p29_unverified_original_score_matrix_variant")
        pooled = data["pooled_descriptive_scores"]
        if pooled.get("fixtures") != EXPECTED_MATCHED_FIXTURES:
            raise ValueError("p29_pooled_same_fixture_denominator_mismatch")
        for field in MARKET_FIELDS:
            observed = pooled["markets"]["original"][field]
            reference = baseline[variant].get(field)
            if (type(observed) not in (int, float) or
                    not math.isfinite(observed) or
                    type(reference) not in (int, float) or
                    not math.isfinite(reference) or
                    abs(observed-reference) > P29_SAME_COHORT_POOLED_SCORE_TOL):
                raise ValueError("p29_original_p22_full_market_score_drift:" +
                                 variant + ":" + field)
        for period, n in EXPECTED_PERIODS.items():
            card = periods[period]
            old = p28["candidate_results"][variant]["periods"][period]
            if (card.get("fixtures") != n or
                    set(card.get("by_league", {})) != set(LEAGUES)):
                raise ValueError("p29_original_temporal_cohort_changed:" + period)
            for field, p28_field in (("log_loss", "1x2_log_loss"),
                                     ("multiclass_brier", "1x2_brier")):
                for newer, older in (("original", "original"), ("shadow", "shadow")):
                    actual = card["markets"][newer][field]
                    expected = old[older]["metrics"][p28_field]
                    if (type(actual) not in (int, float) or not math.isfinite(actual)
                            or abs(actual - expected) > P29_SAME_COHORT_POOLED_SCORE_TOL):
                        raise ValueError("p29_original_p28_unpaired_calibration_score")
            for league in LEAGUES:
                block = card["by_league"][league]
                old_league = p25["by_period"][period]["by_league"][league]
                if block.get("fixtures") != old_league["fixtures"]:
                    raise ValueError("p29_original_league_pairing_missing")
        if sum(periods[p]["fixtures"] for p in PERIODS) != EXPECTED_MATCHED_FIXTURES:
            raise ValueError("p29_original_full_calendar_count_incomplete")
    return {
        "status": "P29_ORIGINAL_SOURCE_VERIFIED_FIVE_MARKETS_JOINT_RESEARCH_ONLY",
        "full_original_source_verification": parent["source"],
        "complete_original_gzip_bodies_verified": parent["full_original_source_bodies"],
        "complete_original_xg_rows_verified": parent["fully_reconciled_original_rows"],
        "same_fixture_original_challenger_cases": EXPECTED_MATCHED_FIXTURES,
        "original_fixture_id_sha256": joint["source_p28_original_case_sha256"],
        "original_p22_all_five_market_families_reconciled": True,
        "original_p28_1x2_shadow_reproduced_by_coherent_score_matrix": True,
        "five_market_families": joint["five_market_families"],
        "three_candidate_per_period_original_and_matrix_tilted_scores":
            joint["candidate_results"],
        "research_qualifications_do_not_authorize_bets": True,
        "retrospective_data_not_untouched_forward_holdout": True,
        "source_original_prematch_availability_unverified": True,
        "no_deploy_reason": NO_DEPLOY_REASON,
        "official_live_probabilities_changed": False,
        "official_market_1x2_asian_totals_picks_changed": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def execute_p29(data_root, *, mirror_reference=None):
    root = Path(data_root).resolve()
    prior = Path(mirror_reference) if mirror_reference is not None else root / REFERENCE_NAME
    mirror = json.loads(prior.read_text(encoding="utf-8"))
    fingerprint = git_blob_sha1(root / DATASET_NAME)
    if fingerprint != {"sha": EXPECTED_GIT_BLOB_SHA, "size": EXPECTED_DATASET_BYTES}:
        raise ValueError("p29_original_source_archive_epoch_mismatch")
    report = run_original_source_verified(
        root, include_p23_tail_audit=True,
        include_p25_temporal_audit=True, include_p26_direction_bias=True,
        include_p28_shadow_calibration=True, include_p29_joint_matrix=True)
    return verify_p29_full_joint_source_replay(
        report, mirror, fingerprint=fingerprint)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data/matches"))
    parser.add_argument("--reference-p22", type=Path, default=None)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("P29_REFUSES_TO_OVERWRITE_OLD_REPLAY_EVIDENCE", file=sys.stderr)
        return 2
    try:
        result = execute_p29(args.data_root, mirror_reference=args.reference_p22)
    except (OSError, ValueError, TypeError, KeyError, OverflowError,
            AttributeError) as exc:
        result = {
            "status": "P29_ORIGINAL_SOURCE_OR_JOINT_MARKET_REPLAY_BLOCKED",
            "blockers": [type(exc).__name__ + ":" + str(exc)[:300]],
            "verified_source_replay_passed": False,
            "market_matrix_promotion": False,
            "production_ready": False,
            "selection_recommendation": "NO_CALL",
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, indent=2, allow_nan=False)
            output.write("\n")
    except OSError as exc:
        print("P29_REPLAY_REPORT_WRITE_BLOCKED:" + str(exc)[:160],
              file=sys.stderr)
        return 2
    print(json.dumps({"status": result["status"],
                      "production_ready": False,
                      "selection_recommendation": "NO_CALL"}, ensure_ascii=False))
    return 0 if result["status"] == (
        "P29_ORIGINAL_SOURCE_VERIFIED_FIVE_MARKETS_JOINT_RESEARCH_ONLY") else 1


if __name__ == "__main__":
    raise SystemExit(main())
