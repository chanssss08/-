"""Synthetic P2.7 source-epoch, five-league and strict-mirror gate tests.

No test here may be reported as the full 45-gzip / 14,635-row replay.
"""
from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.m100_p27_archive_acceptance import (
    EXPECTED_DATASET_BYTES, EXPECTED_GIT_BLOB_SHA,
    EXPECTED_PERIODS, LEAGUES, CANDIDATES,
    validate_p27_source_verified_replay, git_blob_sha1, main,
)

COUNTS = ((831, 798, 33), (849, 793, 56),
          (667, 625, 42), (831, 792, 39), (676, 649, 27))
SCORES = {"log_loss": 1.00678903, "multiclass_brier": .60091095,
          "top_choice_accuracy": .51271534, "exact_score_log_loss": 2.9501119,
          "over_2_5_brier": .24635129, "over_3_5_brier": .21277520,
          "btts_brier": .24904581, "total_6plus_brier": .06132167}


def fixture_reports():
    reference = {
        "status": "REAL_14635_ROW_V8_ARITHMETIC_REPLAY_NOT_PRIVATE_PYTHON_ACCEPTANCE",
        "source_git_blob_sha": EXPECTED_GIT_BLOB_SHA,
        "archive_rows": 14635, "original_fixtures": 3854,
        "same_fixture_scored": 3657, "excluded_insufficient_history": 197,
        "tested_raw_github_blob_in_v8": True,
        "private_python_full_runner_executed": False,
        "production_ready": False, "selection_recommendation": "NO_CALL",
        "by_league_1x2": {}, "pooled_proper_scores": {},
    }
    report = {
        "verified_source_body_integrity_replay": {
            "status": "LOCAL_XG_BYTES_AND_EXTRACTED_ROWS_MATCH_RESEARCH_ONLY",
            "archive_source_bodies": 45, "archive_rows": 14635,
            "dataset_sha256": "a" * 64,
            "original_publisher_time_attested": False,
        },
        "source_byte_count": EXPECTED_DATASET_BYTES,
        "original_fixtures_in_window": 3854,
        "total_same_fixture_matched_forecasts": 3657,
        "excluded_reconciled": 197,
        "pooled_proper_scores_and_direction_accuracy": {},
        "by_league": {}, "p23_goal_tail_reliability": {"pooled": {}},
        "p25_chronological_challenger_gate": {
            "same_fixture_ids_sha256": "b" * 64,
            "production_ready": False,
            "by_period": {k: {"fixtures": n} for k, n in EXPECTED_PERIODS.items()},
        },
        "p26_direction_bias_audit": {
            "same_fixture_ids_sha256": "b" * 64,
            "production_ready": False,
            "periods": {k: {"fixtures": n} for k, n in EXPECTED_PERIODS.items()},
        },
        "production_ready": False, "selection_recommendation": "NO_CALL",
        "goal_models_weights_auto_updated": False,
    }
    for league, (n, scored, excluded) in zip(LEAGUES, COUNTS):
        reference["by_league_1x2"][league] = {
            "original": n, "n": scored, "excluded": excluded}
        report["by_league"][league] = {
            "original_fixtures_in_window": n, "scored": scored,
            "excluded_due_to_prior_history": {"insufficient": excluded}}
    for candidate in CANDIDATES:
        reference["pooled_proper_scores"][candidate] = dict(SCORES)
        report["pooled_proper_scores_and_direction_accuracy"][candidate] = {
            "log_loss": SCORES["log_loss"],
            "multiclass_brier": SCORES["multiclass_brier"],
            "single_choice_accuracy": SCORES["top_choice_accuracy"],
            "scoreline_log_loss": SCORES["exact_score_log_loss"],
            "over_2_5_brier": SCORES["over_2_5_brier"],
            "over_3_5_brier": SCORES["over_3_5_brier"],
            "btts_brier": SCORES["btts_brier"],
        }
        report["p23_goal_tail_reliability"]["pooled"][candidate] = {
            "proper_score_metrics": {
                "total_6plus_brier": SCORES["total_6plus_brier"]}}
    return report, reference


class P27FullArchiveResearchTests(unittest.TestCase):
    def checked(self, report, mirror):
        with patch("scripts.m100_p27_archive_acceptance.verify_p26_same_fixture_report",
                   return_value={"status": "UPSTREAM_SOURCE_AND_P26_PASSED"}):
            return validate_p27_source_verified_replay(
                report, mirror, source_sha=EXPECTED_GIT_BLOB_SHA,
                source_bytes=EXPECTED_DATASET_BYTES)

    def test_matched_and_closed_research_report(self):
        report, mirror = fixture_reports()
        before = copy.deepcopy(report)
        result = self.checked(report, mirror)
        self.assertEqual(report, before)
        self.assertEqual(result["original_compressed_bodies_verified"], 45)
        self.assertEqual(result["original_understat_rows_verified"], 14635)
        self.assertEqual(result["same_fixture_three_candidate_comparisons"], 3657)
        self.assertEqual(len(result["fixed_league_counts"]), 5)
        self.assertEqual(sum(result["fixed_chronological_counts"].values()), 3657)
        self.assertTrue(result["original_replay_and_scorecards_reconciled"])
        self.assertFalse(result["production_ready"])
        self.assertEqual(result["selection_recommendation"], "NO_CALL")

    def test_real_original_source_check_is_not_implicitly_skipped(self):
        report, mirror = fixture_reports()
        with self.assertRaisesRegex(ValueError, "source"):
            validate_p27_source_verified_replay(
                report, mirror, source_sha=EXPECTED_GIT_BLOB_SHA,
                source_bytes=EXPECTED_DATASET_BYTES)

    def test_changed_original_dataset_epoch_blocks_mirror(self):
        report, mirror = fixture_reports()
        with patch("scripts.m100_p27_archive_acceptance.verify_p26_same_fixture_report"):
            with self.assertRaisesRegex(ValueError, "archive_epoch_changed"):
                validate_p27_source_verified_replay(
                    report, mirror, source_sha="0"*40,
                    source_bytes=EXPECTED_DATASET_BYTES)

    def test_incomplete_original_bodies_do_not_pass(self):
        report, mirror = fixture_reports()
        report["verified_source_body_integrity_replay"]["archive_source_bodies"] = 44
        with self.assertRaisesRegex(ValueError, "45_body"):
            self.checked(report, mirror)

    def test_missing_one_league_blocks_full_census(self):
        report, mirror = fixture_reports()
        del report["by_league"][LEAGUES[0]]
        with self.assertRaisesRegex(ValueError, "five_league"):
            self.checked(report, mirror)

    def test_197_insufficient_history_exclusions_must_reconcile_by_league(self):
        report, mirror = fixture_reports()
        report["by_league"][LEAGUES[1]][
            "excluded_due_to_prior_history"]["insufficient"] += 1
        with self.assertRaisesRegex(ValueError, "league_cohort_mismatch"):
            self.checked(report, mirror)

    def test_all_three_models_must_exist(self):
        report, mirror = fixture_reports()
        del report["pooled_proper_scores_and_direction_accuracy"][CANDIDATES[-1]]
        with self.assertRaisesRegex(ValueError, "three_candidates"):
            self.checked(report, mirror)

    def test_one_x_two_js_mirror_score_drift_fails(self):
        report, mirror = fixture_reports()
        report["pooled_proper_scores_and_direction_accuracy"]["baseline"][
            "log_loss"] += .0002
        with self.assertRaisesRegex(ValueError, "score_disagreement"):
            self.checked(report, mirror)

    def test_goal_tail_js_mirror_score_drift_fails(self):
        report, mirror = fixture_reports()
        report["p23_goal_tail_reliability"]["pooled"]["goals_only"][
            "proper_score_metrics"]["total_6plus_brier"] += .0001
        with self.assertRaisesRegex(ValueError, "6plus"):
            self.checked(report, mirror)

    def test_late_period_total_must_match_same_fixture_cohort(self):
        report, mirror = fixture_reports()
        report["p26_direction_bias_audit"]["periods"]["2026_27_partial"][
            "fixtures"] += 1
        with self.assertRaisesRegex(ValueError, "chronological_period"):
            self.checked(report, mirror)

    def test_unclosed_release_gate_fails(self):
        report, mirror = fixture_reports()
        report["goal_models_weights_auto_updated"] = True
        with self.assertRaisesRegex(ValueError, "production_gate"):
            self.checked(report, mirror)

    def test_git_blob_hash_includes_correct_size_prefix(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.jsonl"
            data = b"example\nfixture\n"
            path.write_bytes(data)
            expected = hashlib.sha1(
                b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()
            self.assertEqual(git_blob_sha1(path), {"sha": expected, "size": len(data)})

    def test_missing_source_is_a_blocked_audit_not_false_success(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "p27.json"
            code = main(["--data-root", d, "--output", str(output)])
            self.assertEqual(code, 1)
            blocked = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(blocked["status"], "P27_ORIGINAL_ARCHIVE_REPLAY_BLOCKED")
            self.assertFalse(blocked["full_45_body_python_replay_passed"])

    def test_older_report_cannot_be_silently_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "p27.json"
            output.write_text("do-not-overwrite", encoding="utf-8")
            self.assertEqual(main(["--data-root", d, "--output", str(output)]), 2)
            self.assertEqual(output.read_text(encoding="utf-8"), "do-not-overwrite")


if __name__ == "__main__":
    unittest.main()
