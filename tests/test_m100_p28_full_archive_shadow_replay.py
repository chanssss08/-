"""P2.8 full-original-archive source-gate and cross-report reconciliation tests."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.m100_p22_three_model_full_archive_replay import evaluate_same_fixture
from scripts.m100_p25_temporal_challenger_gate import audit_temporal_challengers
from scripts.m100_p28_shadow_calibration import audit_shadow_calibration
from scripts.m100_p28_full_archive_shadow_replay import (
    verify_p28_source_coherent_shadow, main,
)
from test_m100_p25_temporal_challenger_gate import sample_rows


def synthetic_reconciled():
    rows = sample_rows()
    p25 = audit_temporal_challengers(rows)
    shadow = audit_shadow_calibration(rows)
    return {
        "p25_chronological_challenger_gate": p25,
        "p28_shadow_calibration": shadow,
    }


class P28FullSourceResearchGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.valid = synthetic_reconciled()

    def checked(self, report):
        with patch(
            "scripts.m100_p28_full_archive_shadow_replay.validate_p27_source_verified_replay",
            return_value={
                "status": "P27_ORIGINAL_45_BODY_14635_ROW_PYTHON_REPLAY_ACCEPTED_RESEARCH_ONLY",
                "original_compressed_bodies_verified": 45,
                "original_understat_rows_verified": 14635,
                "same_fixture_three_candidate_comparisons": 500,
            }
        ), patch("scripts.m100_p28_full_archive_shadow_replay.EXPECTED_MATCHED_FIXTURES", 500), patch("scripts.m100_p28_full_archive_shadow_replay.EXPECTED_PERIODS", {k: v["fixtures"] for k, v in self.valid["p25_chronological_challenger_gate"]["by_period"].items()}):
            return verify_p28_source_coherent_shadow(
                report, {}, fingerprint={"sha": "a" * 40, "size": 100})

    def test_same_original_probability_cohort_passes_only_with_mocked_p27(self):
        report = copy.deepcopy(self.valid)
        before = copy.deepcopy(report)
        result = self.checked(report)
        self.assertEqual(report, before)
        self.assertEqual(result["same_fixture_cases"], 500)
        self.assertEqual(result["full_original_source_bodies"], 45)
        self.assertTrue(result["original_p25_scores_and_each_league_reconciled"])
        self.assertTrue(result["research_only_no_coherent_full_score_matrix_calibration"])
        self.assertFalse(result["production_ready"])

    def test_real_p27_source_verification_must_not_be_omitted(self):
        with self.assertRaises((KeyError, ValueError)):
            verify_p28_source_coherent_shadow(
                self.valid, {}, fingerprint={"sha": "a" * 40, "size": 100})

    def test_unpaired_original_fixture_fails(self):
        data = copy.deepcopy(self.valid)
        data["p28_shadow_calibration"]["same_fixture_ids_sha256"] = "different"
        with self.assertRaisesRegex(ValueError, "missing_or_inconsistent"):
            self.checked(data)

    def test_training_intercept_cannot_exceed_predeclared_cap(self):
        data = copy.deepcopy(self.valid)
        data["p28_shadow_calibration"]["candidate_results"]["baseline"][
            "frozen_2024_25_class_intercepts"]["H"] = 9.0
        with self.assertRaisesRegex(ValueError, "invalid_training_only_parameters"):
            self.checked(data)

    def test_p28_source_original_score_must_agree_with_p25(self):
        data = copy.deepcopy(self.valid)
        data["p28_shadow_calibration"]["candidate_results"]["baseline"][
            "periods"]["2025_26"]["original"]["metrics"]["1x2_log_loss"] += .10
        with self.assertRaisesRegex(ValueError, "original_p25_score_drift"):
            self.checked(data)

    def test_per_league_original_cohort_cannot_shrink(self):
        data = copy.deepcopy(self.valid)
        data["p28_shadow_calibration"]["candidate_results"]["baseline"][
            "periods"]["2025_26"]["by_league"][
                "england_premier_league"]["fixtures"] -= 1
        with self.assertRaisesRegex(ValueError, "per_league_untouched_fixture"):
            self.checked(data)

    def test_p28_per_league_original_brier_must_match_p25(self):
        data = copy.deepcopy(self.valid)
        data["p28_shadow_calibration"]["candidate_results"]["baseline"][
            "periods"]["2025_26"]["by_league"][
                "england_premier_league"]["original"]["metrics"]["1x2_brier"] += .001
        with self.assertRaisesRegex(ValueError, "per_league_original_score_drift"):
            self.checked(data)

    def test_original_matrix_or_goal_market_change_is_blocked(self):
        data = copy.deepcopy(self.valid)
        data["p28_shadow_calibration"][
            "original_31_by_31_score_matrix_and_goal_markets_unchanged"] = False
        with self.assertRaisesRegex(ValueError, "missing_or_inconsistent"):
            self.checked(data)

    def test_calibrated_research_cannot_be_deployed(self):
        data = copy.deepcopy(self.valid)
        data["p28_shadow_calibration"]["production_ready"] = True
        with self.assertRaisesRegex(ValueError, "missing_or_inconsistent"):
            self.checked(data)

    def test_p28_requires_existing_p23_p25_p26_optin_replay(self):
        with self.assertRaisesRegex(ValueError, "p28_requires_full_p26"):
            evaluate_same_fixture([], include_p28_shadow_calibration=True)

    def test_missing_original_45_body_source_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "blocked.json"
            self.assertEqual(main(["--data-root", d, "--output", str(output)]), 1)
            value = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(value["status"],
                             "P28_ORIGINAL_SOURCE_REPLAY_OR_SHADOW_CALIBRATION_BLOCKED")
            self.assertFalse(value["full_original_python_source_verified"])
            self.assertFalse(value["production_ready"])

    def test_existing_source_report_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "immutable.json"
            output.write_text("immutable", encoding="utf-8")
            self.assertEqual(main(["--output", str(output)]), 2)
            self.assertEqual(output.read_text(encoding="utf-8"), "immutable")


if __name__ == "__main__":
    unittest.main()
