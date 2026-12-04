"""P2.5 archival source/period reconciliation, fail-closed CLI tests."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.m100_p25_temporal_challenger_gate import audit_temporal_challengers
from scripts.m100_p25_full_archive_chronological_replay import (
    main, verify_p25_same_fixture_report,
)
from scripts.m100_p22_three_model_full_archive_replay import evaluate_same_fixture
from test_m100_p25_temporal_challenger_gate import sample_rows


def synthetic_p25_reconcile():
    candidate = audit_temporal_challengers(sample_rows())
    p23 = {"by_period": {}}
    for period, v in candidate["by_period"].items():
        p23["by_period"][period] = {
            "fixtures": v["fixtures"],
            "scorecards": {
                key: {"proper_score_metrics": {
                    "1x2_log_loss": scores["metrics"]["1x2_log_loss"],
                    "1x2_multiclass_brier": scores["metrics"]["1x2_brier"]}}
                for key, scores in v["scorecards"].items()}
        }
    return {
        "total_same_fixture_matched_forecasts": candidate["fixtures"],
        "p25_chronological_challenger_gate": candidate,
        "p23_goal_tail_reliability": p23,
    }


class P25FullArchiveSourceGateTests(unittest.TestCase):
    def test_p25_scores_rebuild_identically_from_p23_same_cases(self):
        report = synthetic_p25_reconcile()
        with patch("scripts.m100_p25_full_archive_chronological_replay.verify_p23_same_fixture_report",
                   return_value={"status": "P23_OK"}):
            out = verify_p25_same_fixture_report(report)
        self.assertEqual(out["reconciled_fixtures"], 500)
        self.assertFalse(out["production_ready"])

    def test_tampered_candidate_score_is_blocked(self):
        report = synthetic_p25_reconcile()
        report["p25_chronological_challenger_gate"]["by_period"]["2025_26"][
            "scorecards"]["baseline"]["metrics"]["1x2_brier"] += .001
        with patch("scripts.m100_p25_full_archive_chronological_replay.verify_p23_same_fixture_report",
                   return_value={"status": "P23_OK"}), self.assertRaisesRegex(
                       ValueError, "p25_p23_matched_probability_score_disagrees"):
            verify_p25_same_fixture_report(report)

    def test_missing_original_p23_source_replay_is_blocked(self):
        report = synthetic_p25_reconcile()
        with self.assertRaisesRegex(ValueError, "full_source_verified_p22"):
            verify_p25_same_fixture_report(report)

    def test_missing_candidate_or_missing_period_is_blocked(self):
        for removed in ("p25", "period"):
            report = synthetic_p25_reconcile()
            if removed == "p25":
                del report["p25_chronological_challenger_gate"]
            else:
                del report["p25_chronological_challenger_gate"]["by_period"][
                    "2026_27_partial"]
            with patch("scripts.m100_p25_full_archive_chronological_replay.verify_p23_same_fixture_report",
                       return_value={"status": "P23_OK"}), self.assertRaisesRegex(
                           ValueError, "invalid_p25_full_matched_temporal_audit"):
                verify_p25_same_fixture_report(report)

    def test_p25_requires_full_p23_case_export_opt_in(self):
        with self.assertRaisesRegex(ValueError, "p25_requires_explicit_p23"):
            evaluate_same_fixture(
                [], include_p23_tail_audit=False, include_p25_temporal_audit=True)

    def test_cli_missing_real_source_fails_without_new_fake_report(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "p25.json"
            with patch("scripts.m100_p25_full_archive_chronological_replay.run_original_source_verified",
                       side_effect=ValueError("missing_45_source_bodies")):
                code = main(["--data-root", d, "--output", str(output)])
            self.assertEqual(code, 2)
            self.assertFalse(output.exists())

    def test_cli_never_overwrites_prior_report(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "p25.json"
            output.write_text("original", encoding="utf-8")
            with patch("scripts.m100_p25_full_archive_chronological_replay.run_original_source_verified",
                       side_effect=AssertionError("must not call original replay")):
                self.assertEqual(main(["--data-root", d, "--output", str(output)]), 2)
            self.assertEqual(output.read_text(encoding="utf-8"), "original")


if __name__ == "__main__":
    unittest.main()
