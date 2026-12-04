"""P3.1 original full-source replay fails closed, including Brier checksum."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_m100_p31_goal_shape_reliability import sample_rows
from scripts.m100_p31_goal_shape_reliability import (
    CANDIDATES, LEAGUES, PERIODS, audit_goal_shape_reliability,
)
from scripts.m100_p31_full_archive_goal_shape_replay import (
    main, verify_p31_source_verified_replay,
)
from scripts.m100_p22_three_model_full_archive_replay import evaluate_same_fixture

FIXED_PERIOD_COUNTS = {"2024_25": 200, "2025_26": 200, "2026_27_partial": 100}


def _fixture_report():
    rows, stub = sample_rows()
    p31 = audit_goal_shape_reliability(rows, joint_report=stub)
    joint = copy.deepcopy(stub)
    joint["p31_goal_shape_reliability"] = p31
    for candidate in CANDIDATES:
        for period in PERIODS:
            card = p31["candidate_results"][candidate]["by_period"][period]
            target = joint["candidate_results"][candidate]["by_period"][period]
            target["markets"] = {
                "original": {
                    "over_2_5_brier": card["proper_scores"]["original"]["over_2_5_brier"],
                    "btts_brier": card["proper_scores"]["original"]["btts_yes_brier"],
                },
                "shadow": {
                    "over_2_5_brier": card["proper_scores"]["joint"]["over_2_5_brier"],
                    "btts_brier": card["proper_scores"]["joint"]["btts_yes_brier"],
                },
            }
            for league in LEAGUES:
                summary = card["by_league"][league]
                target["by_league"][league]["markets"] = {
                    "original": {
                        "over_2_5_brier": summary["proper_scores"]["original"]["over_2_5_brier"],
                        "btts_brier": summary["proper_scores"]["original"]["btts_yes_brier"],
                    },
                    "shadow": {
                        "over_2_5_brier": summary["proper_scores"]["joint"]["over_2_5_brier"],
                        "btts_brier": summary["proper_scores"]["joint"]["btts_yes_brier"],
                    },
                }
    return {"p29_joint_score_matrix": joint}


class P31OriginalSourceGateTests(unittest.TestCase):
    def audited(self, report):
        from scripts.m100_p31_full_archive_goal_shape_replay import SUCCESS
        expected = {
            "original_fixture_id_sha256":
                report["p29_joint_score_matrix"]["source_p28_original_case_sha256"],
            "full_original_source_verification": "P27_MOCK_ONLY",
            "complete_original_gzip_bodies_verified": 45,
            "complete_original_xg_rows_verified": 14635,
        }
        with patch(
            "scripts.m100_p31_full_archive_goal_shape_replay.verify_p29_full_joint_source_replay",
            return_value=expected,
        ), patch(
            "scripts.m100_p31_full_archive_goal_shape_replay.EXPECTED_MATCHED_FIXTURES",
            500,
        ), patch(
            "scripts.m100_p31_full_archive_goal_shape_replay.EXPECTED_PERIODS",
            FIXED_PERIOD_COUNTS,
        ):
            result = verify_p31_source_verified_replay(
                report, {}, fingerprint={"sha": "0"*40, "size": 0})
        return result

    def test_complete_synthetic_source_and_markets_reconcile_under_mock(self):
        report = _fixture_report()
        out = self.audited(report)
        self.assertEqual(out["same_fixture_original_cases"], 500)
        self.assertTrue(out["same_matrix_over_and_btts_graded_against_original_p29"])
        self.assertTrue(out["same_source_original_1x2_and_five_markets_crosschecked"])
        self.assertFalse(out["production_ready"])
        self.assertEqual(out["selection_recommendation"], "NO_CALL")

    def test_prior_p29_full_archive_gate_cannot_be_bypassed(self):
        report = _fixture_report()
        with self.assertRaises((ValueError, KeyError, TypeError)):
            verify_p31_source_verified_replay(
                report, {}, fingerprint={"sha": "0"*40, "size": 0})

    def test_source_identity_checksum_tamper_blocks(self):
        report = _fixture_report()
        report["p29_joint_score_matrix"]["p31_goal_shape_reliability"][
            "original_fixture_id_sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "unverified_or_promoted"):
            self.audited(report)

    def test_cohort_period_denominator_drift_blocks(self):
        report = _fixture_report()
        report["p29_joint_score_matrix"]["p31_goal_shape_reliability"][
            "candidate_results"]["baseline"]["by_period"]["2024_25"]["fixtures"] -= 1
        with self.assertRaisesRegex(ValueError, "period_cohort_mismatch"):
            self.audited(report)

    def test_model_market_over_btts_brier_drift_blocks(self):
        report = _fixture_report()
        report["p29_joint_score_matrix"]["p31_goal_shape_reliability"][
            "candidate_results"]["goals_only"]["by_period"]["2025_26"][
                "proper_scores"]["original"]["btts_yes_brier"] += .02
        with self.assertRaisesRegex(ValueError, "p29_score_drift"):
            self.audited(report)

    def test_rare_goal_count_forgery_blocks(self):
        report = _fixture_report()
        target = report["p29_joint_score_matrix"]["p31_goal_shape_reliability"][
            "candidate_results"]["baseline"]["by_period"]["2024_25"][
                "event_reliability"]["one_sided_5plus"]
        target["rare_event_below_50_observations"] = False
        with self.assertRaisesRegex(ValueError, "observed_counts_invalid"):
            self.audited(report)

    def test_fourway_counts_must_sum_to_fixture_count(self):
        report = _fixture_report()
        report["p29_joint_score_matrix"]["p31_goal_shape_reliability"][
            "candidate_results"]["baseline"]["by_period"]["2024_25"][
                "joint_outcome_partition_counts"]["over_btts"] += 1
        with self.assertRaisesRegex(ValueError, "actual_label_total_drift"):
            self.audited(report)

    def test_production_promoted_shadow_refused(self):
        report = _fixture_report()
        report["p29_joint_score_matrix"]["p31_goal_shape_reliability"][
            "production_ready"] = True
        with self.assertRaisesRegex(ValueError, "unverified_or_promoted"):
            self.audited(report)

    def test_flag_cannot_skip_source_matrix_p29_gate(self):
        with self.assertRaisesRegex(ValueError, "p31_requires_p29"):
            evaluate_same_fixture([], include_p31_goal_shape=True)

    def test_missing_historical_archive_creates_blocked_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"blocked.json"
            self.assertEqual(main(["--data-root", tmp, "--output", str(path)]), 1)
            status = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                status["status"],
                "P31_ORIGINAL_SOURCE_OR_FOURCLASS_GOAL_SHAPE_REPLAY_BLOCKED")
            self.assertFalse(status["complete_python_source_replay_verified"])
            self.assertFalse(status["production_ready"])

    def test_previous_report_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"old.json"
            path.write_text("unchanged", encoding="utf-8")
            self.assertEqual(main(["--output", str(path)]), 2)
            self.assertEqual(path.read_text(encoding="utf-8"), "unchanged")


if __name__ == "__main__":
    unittest.main()
