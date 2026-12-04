"""P2.8 source-verified archived three-candidate 1X2 shadow calibration replay.

Only accepts P2.7's complete 45-source-body + 14,635-row Python verification
and unchanged historical V8 reference scores. Produces a non-deployable,
research-only chronological class-intercept challenger, with no market or
goal-score-matrix modifications and no live model promotion.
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
from scripts.m100_p23_reliability_tail_audit import CANDIDATES, OUTCOMES, PERIODS
from scripts.m100_p25_temporal_challenger_gate import LEAGUES
from scripts.m100_p27_archive_acceptance import (
    DATASET_NAME, REFERENCE_NAME, EXPECTED_DATASET_BYTES,
    EXPECTED_GIT_BLOB_SHA, EXPECTED_MATCHED_FIXTURES, EXPECTED_PERIODS,
    git_blob_sha1, validate_p27_source_verified_replay,
)
from scripts.m100_p28_shadow_calibration import LOGIT_CAP, TRAIN, VALIDATE, LATER


def verify_p28_source_coherent_shadow(report, mirror, *, fingerprint):
    """Confirm full P2.7 original-case gate BEFORE inspecting 1X2 calibration.

    Shadow 1X2 cannot be represented as a new total/Asian/btts market without
    rebuilding a *joint* score matrix. We expressly prohibit that promotion.
    """
    proof = validate_p27_source_verified_replay(
        report, mirror, source_sha=fingerprint["sha"],
        source_bytes=fingerprint["size"])
    shadow = report.get("p28_shadow_calibration")
    p25 = report["p25_chronological_challenger_gate"]
    if (not isinstance(shadow, dict) or
            shadow.get("status") !=
                "P28_FROZEN_TRAINING_1X2_SHADOW_CALIBRATION_RESEARCH_ONLY"
            or shadow.get("fixtures") != EXPECTED_MATCHED_FIXTURES
            or shadow.get("same_fixture_ids_sha256") !=
               p25["same_fixture_ids_sha256"]
            or shadow.get("original_candidates") != list(CANDIDATES)
            or shadow.get("training_period_only") != TRAIN
            or shadow.get("validation_period") != VALIDATE
            or shadow.get("later_partial_period") != LATER
            or shadow.get("original_31_by_31_score_matrix_and_goal_markets_unchanged")
               is not True
            or shadow.get("shadow_1x2_not_jointly_consistent_with_original_totals_or_asian")
               is not True
            or shadow.get("retrained_or_deployed_production_model") is not False
            or shadow.get("independent_forward_validation_passed") is not False
            or shadow.get("production_ready") is not False
            or shadow.get("selection_recommendation") != "NO_CALL"
            or not isinstance(shadow.get("candidate_results"), dict)
            or set(shadow["candidate_results"]) != set(CANDIDATES)):
        raise ValueError("p28_missing_or_inconsistent_frozen_shadow_calibration")
    for model in CANDIDATES:
        candidate = shadow["candidate_results"][model]
        offsets = candidate.get("frozen_2024_25_class_intercepts")
        periods = candidate.get("periods")
        if (not isinstance(offsets, dict) or set(offsets) != set(OUTCOMES)
                or offsets.get("A") != 0.0
                or any(type(offsets[k]) not in (float, int)
                       or not math.isfinite(offsets[k])
                       or abs(offsets[k]) > LOGIT_CAP + 1e-10 for k in OUTCOMES)
                or not isinstance(periods, dict)
                or set(periods) != set(PERIODS)
                or candidate.get("calibration_applied_to_live_probabilities") is not False):
            raise ValueError("p28_invalid_training_only_parameters:" + model)
        for period, count in EXPECTED_PERIODS.items():
            card = periods[period]
            original = p25["by_period"][period]["scorecards"][model]
            if (card.get("fixtures") != count or
                    card.get("original", {}).get("fixtures") != count or
                    card.get("shadow", {}).get("fixtures") != count or
                    set(card.get("by_league", {})) != set(LEAGUES)):
                raise ValueError("p28_unmatched_original_fixture_period:" + period)
            for src, prior in (("1x2_log_loss", "1x2_log_loss"),
                               ("1x2_brier", "1x2_brier")):
                score = card["original"].get("metrics", {}).get(src)
                expected = original["metrics"][prior]
                if (type(score) not in (int, float) or not math.isfinite(score)
                        or abs(score - expected) > 2e-8):
                    raise ValueError("p28_original_p25_score_drift:" +
                                     model + ":" + period)
            for league in LEAGUES:
                a = card["by_league"][league]
                b = p25["by_period"][period]["by_league"][league]
                if (a.get("fixtures") != b["fixtures"] or
                        a["original"]["fixtures"] != b["fixtures"] or
                        a["shadow"]["fixtures"] != b["fixtures"]):
                    raise ValueError("p28_per_league_untouched_fixture_mismatch")
                for field in ("1x2_log_loss", "1x2_brier"):
                    observed = a["original"]["metrics"].get(field)
                    expected = b["scorecards"][model]["metrics"][field]
                    if (type(observed) not in (int, float) or
                            not math.isfinite(observed) or
                            abs(observed - expected) > 2e-8):
                        raise ValueError("p28_per_league_original_score_drift")
                if abs(a["original"]["top_choice_accuracy"] -
                       b["scorecards"][model]["primary_1x2_accuracy"]) > 2e-8:
                    raise ValueError("p28_per_league_original_accuracy_drift")
    return {
        "status": "P28_SOURCE_VERIFIED_2024_25_FIT_AND_LATER_SHADOW_AUDITED_RESEARCH_ONLY",
        "source": proof["status"],
        "full_original_source_bodies": proof["original_compressed_bodies_verified"],
        "fully_reconciled_original_rows": proof["original_understat_rows_verified"],
        "same_fixture_cases": proof["same_fixture_three_candidate_comparisons"],
        "fixed_original_case_hash": shadow["same_fixture_ids_sha256"],
        "original_p25_scores_and_each_league_reconciled": True,
        "historical_training_outcomes_only_in_2024_25": True,
        "later_validation_not_refitted": True,
        "reported_shadow_by_candidate": shadow["candidate_results"],
        "research_only_no_coherent_full_score_matrix_calibration": True,
        "any_candidate_production_promoted": False,
        "past_source_publication_time_proven": False,
        "untouched_forward_test_completed": False,
        "production_ready": False,
        "selection_recommendation": "NO_CALL",
    }


def execute_p28(data_root, *, reference_path=None):
    root = Path(data_root).resolve()
    mirror_path = (Path(reference_path) if reference_path is not None else
                   root / REFERENCE_NAME)
    mirror = json.loads(mirror_path.read_text(encoding="utf-8"))
    fingerprint = git_blob_sha1(root / DATASET_NAME)
    if (fingerprint["sha"] != EXPECTED_GIT_BLOB_SHA or
            fingerprint["size"] != EXPECTED_DATASET_BYTES):
        raise ValueError("p28_original_source_git_blob_epoch_mismatch")
    report = run_original_source_verified(
        root, include_p23_tail_audit=True,
        include_p25_temporal_audit=True, include_p26_direction_bias=True,
        include_p28_shadow_calibration=True)
    return verify_p28_source_coherent_shadow(
        report, mirror, fingerprint=fingerprint)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data/matches"))
    parser.add_argument("--reference-p22", type=Path, default=None)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("P28_REFUSES_TO_OVERWRITE_PREVIOUS_ORIGINAL_SOURCE_EVIDENCE",
              file=sys.stderr)
        return 2
    try:
        result = execute_p28(args.data_root, reference_path=args.reference_p22)
    except (OSError, ValueError, KeyError, TypeError, OverflowError,
            AttributeError) as exc:
        result = {
            "status": "P28_ORIGINAL_SOURCE_REPLAY_OR_SHADOW_CALIBRATION_BLOCKED",
            "blockers": [type(exc).__name__ + ":" + str(exc)[:300]],
            "full_original_python_source_verified": False,
            "model_promoted": False,
            "production_ready": False,
            "selection_recommendation": "NO_CALL",
        }
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write("\n")
    except OSError as exc:
        print("P28_REPORT_WRITE_BLOCKED:" + str(exc)[:200], file=sys.stderr)
        return 2
    print(json.dumps({"status": result["status"],
                      "production_ready": False,
                      "selection_recommendation": "NO_CALL"}, ensure_ascii=False))
    return 0 if result["status"] == (
        "P28_SOURCE_VERIFIED_2024_25_FIT_AND_LATER_SHADOW_AUDITED_RESEARCH_ONLY") else 1


if __name__ == "__main__":
    raise SystemExit(main())
