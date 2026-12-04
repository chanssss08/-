"""P2.7 independently replay 45 original bodies + 14,635 xG rows.

Research-only offline source/benchmark acceptance. This is an *executable gate*,
not evidence that this Python program has already been run on a complete Windows
checkout or that old Understat data existed before each kickoff.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.m100_p22_three_model_full_archive_replay import (
    LEAGUES, CANDIDATES, run_original_source_verified,
)
from scripts.m100_p25_full_archive_chronological_replay import (
    verify_p26_same_fixture_report,
)

DATASET_NAME = "understat_xg_2018_2026.jsonl"
REFERENCE_NAME = "m100_p22_full_archive_js_formula_replay_20261112.json"
EXPECTED_SOURCE_BODIES = 45
EXPECTED_ARCHIVE_ROWS = 14635
EXPECTED_DATASET_BYTES = 6321404
EXPECTED_GIT_BLOB_SHA = "5129d0b5e31e11bf983ac123f1440573b61849a0"
EXPECTED_ORIGINAL_FIXTURES = 3854
EXPECTED_MATCHED_FIXTURES = 3657
EXPECTED_HISTORY_EXCLUSIONS = 197
EXPECTED_PERIODS = {"2024_25": 1673, "2025_26": 1693, "2026_27_partial": 291}
MIRROR_VARIANTS = {"baseline": "xg", "goals_only": "goals",
                   "goals_xg_blend_50": "blend"}
MIRROR_SCORE_FIELDS = {
    "log_loss": "log_loss",
    "multiclass_brier": "multiclass_brier",
    "single_choice_accuracy": "top_choice_accuracy",
    "scoreline_log_loss": "exact_score_log_loss",
    "over_2_5_brier": "over_2_5_brier",
    "over_3_5_brier": "over_3_5_brier",
    "btts_brier": "btts_brier",
}
# 8 decimal mirror precision, allowing small cross-language numeric divergence.
MAX_MIRROR_ABS_DISAGREEMENT = 0.00005


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _finite_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def git_blob_sha1(path: Path):
    """Git content object fingerprint, including the Git 'blob <size>\\0' prefix."""
    path = Path(path)
    size = path.stat().st_size
    digest = hashlib.sha1()
    digest.update(b"blob " + str(size).encode("ascii") + b"\0")
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"sha": digest.hexdigest(), "size": size}


def validate_p27_source_verified_replay(report, reference, *, source_sha, source_bytes):
    """Fail closed on altered source epoch, source/fixture drift, score drift.

    Both reports describe retrospectively inspected data. Passing this gate
    DOES NOT certify as-of history, live betting accuracy, or weight promotion.
    """
    _require(isinstance(report, dict) and isinstance(reference, dict),
             "p27_report_and_reference_objects_required")
    # A complete and successful P2.6 chain must include the P2.5/P2.3/P2.2
    # checks as well as the 45 original-source-body integrity check.
    verify_p26_same_fixture_report(report)
    source = report.get("verified_source_body_integrity_replay")
    _require(isinstance(source, dict) and
             source.get("status") ==
             "LOCAL_XG_BYTES_AND_EXTRACTED_ROWS_MATCH_RESEARCH_ONLY" and
             source.get("archive_source_bodies") == EXPECTED_SOURCE_BODIES and
             source.get("archive_rows") == EXPECTED_ARCHIVE_ROWS and
             re.fullmatch("[0-9a-f]{64}", str(source.get("dataset_sha256", ""))) is not None and
             source.get("original_publisher_time_attested") is False and
             report.get("source_byte_count") == EXPECTED_DATASET_BYTES,
             "p27_45_body_and_14635_row_byte_verified_source_required")
    _require(source_sha == EXPECTED_GIT_BLOB_SHA and
             source_bytes == EXPECTED_DATASET_BYTES,
             "p27_understat_archive_epoch_changed_since_mirror")
    _require(reference.get("status") ==
             "REAL_14635_ROW_V8_ARITHMETIC_REPLAY_NOT_PRIVATE_PYTHON_ACCEPTANCE" and
             reference.get("source_git_blob_sha") == source_sha and
             reference.get("archive_rows") == EXPECTED_ARCHIVE_ROWS and
             reference.get("original_fixtures") == EXPECTED_ORIGINAL_FIXTURES and
             reference.get("same_fixture_scored") == EXPECTED_MATCHED_FIXTURES and
             reference.get("excluded_insufficient_history") ==
             EXPECTED_HISTORY_EXCLUSIONS and
             reference.get("tested_raw_github_blob_in_v8") is True and
             reference.get("private_python_full_runner_executed") is False and
             reference.get("production_ready") is False and
             reference.get("selection_recommendation") == "NO_CALL",
             "p27_original_fixed_v8_mirror_reference_invalid")
    _require(report.get("original_fixtures_in_window") ==
             EXPECTED_ORIGINAL_FIXTURES and
             report.get("total_same_fixture_matched_forecasts") ==
             EXPECTED_MATCHED_FIXTURES and
             report.get("excluded_reconciled") == EXPECTED_HISTORY_EXCLUSIONS,
             "p27_original_cohort_denominators_mismatch")
    models = report.get("pooled_proper_scores_and_direction_accuracy")
    reference_models = reference.get("pooled_proper_scores")
    _require(isinstance(models, dict) and set(models) == set(CANDIDATES) and
             isinstance(reference_models, dict) and
             set(reference_models) == set(CANDIDATES),
             "p27_three_candidates_or_scores_missing")
    actual_leagues = report.get("by_league")
    reference_leagues = reference.get("by_league_1x2")
    _require(isinstance(actual_leagues, dict) and set(actual_leagues) ==
             set(LEAGUES) and isinstance(reference_leagues, dict) and
             set(reference_leagues) == set(LEAGUES),
             "p27_five_league_denominators_missing")
    by_league = {}
    for league in LEAGUES:
        a, b = actual_leagues[league], reference_leagues[league]
        _require(isinstance(a, dict) and isinstance(b, dict),
                 "p27_league_scorecard_not_an_object:" + league)
        exclusions = a.get("excluded_due_to_prior_history")
        _require(isinstance(exclusions, dict) and
                 all(type(v) is int and v >= 0 for v in exclusions.values()) and
                 a.get("original_fixtures_in_window") == b.get("original") and
                 a.get("scored") == b.get("n") and
                 sum(exclusions.values()) == b.get("excluded") and
                 all(type(b.get(k)) is int for k in ("original", "n", "excluded")) and
                 b.get("original") == b.get("n") + b.get("excluded"),
                 "p27_league_cohort_mismatch:" + league)
        by_league[league] = {"original": b["original"],
                             "matched": b["n"], "excluded": b["excluded"]}
    p25 = report.get("p25_chronological_challenger_gate")
    p26 = report.get("p26_direction_bias_audit")
    _require(isinstance(p25, dict) and isinstance(p26, dict) and
             p25.get("production_ready") is False and
             p26.get("production_ready") is False and
             p25.get("same_fixture_ids_sha256") ==
             p26.get("same_fixture_ids_sha256") and
             isinstance(p25.get("by_period"), dict) and
             set(p25["by_period"]) == set(EXPECTED_PERIODS) and
             isinstance(p26.get("periods"), dict) and
             set(p26["periods"]) == set(EXPECTED_PERIODS),
             "p27_original_chronological_case_identity_drift")
    for key, count in EXPECTED_PERIODS.items():
        _require(isinstance(p25["by_period"][key], dict) and
                 isinstance(p26["periods"][key], dict) and
                 p25["by_period"][key].get("fixtures") == count and
                 p26["periods"][key].get("fixtures") == count,
                 "p27_chronological_period_count_mismatch:" + key)
    score_deviations = {}
    replayed_scores = {}
    for model in CANDIDATES:
        live = models[model]
        prior = reference_models[model]
        _require(isinstance(live, dict) and isinstance(prior, dict),
                 "p27_missing_model_scorecards:" + model)
        deviations = {}
        for present_field, historical_field in MIRROR_SCORE_FIELDS.items():
            value, expected = live.get(present_field), prior.get(historical_field)
            _require(_finite_number(value) and _finite_number(expected),
                     "p27_nonfinite_proper_score:" + model + ":" + present_field)
            delta = value - expected
            _require(abs(delta) <= MAX_MIRROR_ABS_DISAGREEMENT,
                     "p27_python_v8_same_cohort_score_disagreement:" + model +
                     ":" + present_field)
            deviations[present_field] = round(delta, 9)
        p23 = report["p23_goal_tail_reliability"]["pooled"][model]
        observed = p23["proper_score_metrics"]["total_6plus_brier"]
        expected = prior.get("total_6plus_brier")
        _require(_finite_number(observed) and _finite_number(expected) and
                 abs(observed - expected) <= MAX_MIRROR_ABS_DISAGREEMENT,
                 "p27_python_v8_6plus_goal_tail_score_disagreement:" + model)
        deviations["total_6plus_brier"] = round(observed - expected, 9)
        score_deviations[model] = deviations
        replayed_scores[model] = {field: live[field] for field in MIRROR_SCORE_FIELDS}
        replayed_scores[model]["total_6plus_brier"] = observed
    _require(report.get("production_ready") is False and
             report.get("selection_recommendation") == "NO_CALL" and
             report.get("goal_models_weights_auto_updated") is False,
             "p27_production_gate_must_remain_closed")
    return {
        "status": "P27_ORIGINAL_45_BODY_14635_ROW_PYTHON_REPLAY_ACCEPTED_RESEARCH_ONLY",
        "original_compressed_bodies_verified": EXPECTED_SOURCE_BODIES,
        "original_understat_rows_verified": EXPECTED_ARCHIVE_ROWS,
        "original_dataset_git_blob_sha1": source_sha,
        "original_dataset_sha256": source["dataset_sha256"],
        "evaluated_original_90min_fixtures": EXPECTED_ORIGINAL_FIXTURES,
        "same_fixture_three_candidate_comparisons": EXPECTED_MATCHED_FIXTURES,
        "eligible_exclusions_reconciled": EXPECTED_HISTORY_EXCLUSIONS,
        "fixed_league_counts": by_league,
        "fixed_chronological_counts": dict(EXPECTED_PERIODS),
        "identical_case_ids_sha256": p25["same_fixture_ids_sha256"],
        "python_minus_original_v8_mirror": score_deviations,
        "python_replayed_pooled_metrics": replayed_scores,
        "p26_baseline_later_period_direction_bias_alerts":
            p26.get("baseline_later_period_descriptive_alerts", {}),
        "mirror_absolute_tolerance_predeclared": MAX_MIRROR_ABS_DISAGREEMENT,
        "original_replay_and_scorecards_reconciled": True,
        "original_publisher_identity_authenticated": False,
        "pre_match_source_publication_time_authenticated": False,
        "untouched_prospective_holdout_validated": False,
        "live_model_weights_changed": False,
        "betting_roi_validated": False,
        "production_ready": False, "selection_recommendation": "NO_CALL",
    }


def execute_p27(data_root: Path, *, reference_path: Path | None = None):
    root = Path(data_root).resolve()
    reference_path = (Path(reference_path) if reference_path is not None else
                      root / REFERENCE_NAME)
    reference = json.loads(reference_path.read_text(encoding="utf-8"))
    fp = git_blob_sha1(root / DATASET_NAME)
    if (fp["sha"] != EXPECTED_GIT_BLOB_SHA or
            fp["size"] != EXPECTED_DATASET_BYTES):
        raise ValueError("p27_original_dataset_epoch_not_identical_to_p22")
    report = run_original_source_verified(
        root, include_p23_tail_audit=True,
        include_p25_temporal_audit=True, include_p26_direction_bias=True)
    return validate_p27_source_verified_replay(
        report, reference, source_sha=fp["sha"], source_bytes=fp["size"])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=Path("data/matches"))
    parser.add_argument("--reference-p22", type=Path, default=None)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    if args.output.exists():
        print("P27_REFUSES_TO_OVERWRITE_PREVIOUS_EVIDENCE", file=sys.stderr)
        return 2
    try:
        result = execute_p27(args.data_root, reference_path=args.reference_p22)
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        result = {
            "status": "P27_ORIGINAL_ARCHIVE_REPLAY_BLOCKED",
            "blockers": [type(exc).__name__ + ":" + str(exc)[:260]],
            "full_45_body_python_replay_passed": False,
            "production_ready": False, "selection_recommendation": "NO_CALL",
        }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with args.output.open("x", encoding="utf-8") as output:
            json.dump(result, output, ensure_ascii=False, allow_nan=False, indent=2)
            output.write("\n")
    except OSError as exc:
        print("P27_AUDIT_WRITE_FAILED:" + str(exc)[:200], file=sys.stderr)
        return 2
    print(json.dumps({"status": result["status"], "production_ready": False},
                     ensure_ascii=False))
    return 0 if result["status"] == (
        "P27_ORIGINAL_45_BODY_14635_ROW_PYTHON_REPLAY_ACCEPTED_RESEARCH_ONLY") else 1


if __name__ == "__main__":
    raise SystemExit(main())
