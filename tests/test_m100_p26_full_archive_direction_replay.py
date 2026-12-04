"""P2.6 strict source/fixture/performance reconciliation and CLI guard tests."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.m100_p26_direction_bias_audit import audit_direction_bias
from scripts.m100_p25_full_archive_chronological_replay import (
    main, verify_p26_same_fixture_report,
)
from scripts.m100_p22_three_model_full_archive_replay import evaluate_same_fixture
from test_m100_p25_full_archive_chronological_replay import synthetic_p25_reconcile
from test_m100_p25_temporal_challenger_gate import sample_rows


def synthetic_p26_reconcile():
    report = synthetic_p25_reconcile()
    report["p26_direction_bias_audit"] = audit_direction_bias(sample_rows())
    return report


class P26FullArchiveIntegrityTests(unittest.TestCase):
    def test_identical_p25_p26_original_case_scores_pass_when_source_gate_passes(self):
        report = synthetic_p26_reconcile()
        with patch("scripts.m100_p25_full_archive_chronological_replay.verify_p23_same_fixture_report",
                   return_value={"status": "P23_SOURCE_OK"}):
            result = verify_p26_same_fixture_report(report)
        self.assertEqual(result["reconciled_fixtures"], 500)
        self.assertTrue(result["original_probabilities_unchanged"])
        self.assertFalse(result["production_ready"])

    def test_corrupted_proper_score_blocks_p26_reconciliation(self):
        report = synthetic_p26_reconcile()
        report["p26_direction_bias_audit"]["periods"]["2025_26"]["candidates"][
            "baseline"]["one_x_two_brier"] += .01
        with patch("scripts.m100_p25_full_archive_chronological_replay.verify_p23_same_fixture_report",
                   return_value={"status": "P23_SOURCE_OK"}), self.assertRaisesRegex(
                       ValueError, "p26_original_p25_proper_score_mismatch"):
            verify_p26_same_fixture_report(report)

    def test_different_case_identity_blocks_p26_reconciliation(self):
        report = synthetic_p26_reconcile()
        report["p26_direction_bias_audit"]["same_fixture_ids_sha256"] = "wrong"
        with patch("scripts.m100_p25_full_archive_chronological_replay.verify_p23_same_fixture_report",
                   return_value={"status": "P23_SOURCE_OK"}), self.assertRaisesRegex(
                       ValueError, "invalid_p26_original_probability_reconciliation"):
            verify_p26_same_fixture_report(report)

    def test_unverified_original_p23_source_cannot_be_silently_skipped(self):
        report = synthetic_p26_reconcile()
        with self.assertRaises(ValueError):
            verify_p26_same_fixture_report(report)

    def test_p26_cannot_run_without_existing_p25_source_check(self):
        with self.assertRaisesRegex(ValueError, "p26_requires_source_verified_p25"):
            evaluate_same_fixture([], include_p26_direction_bias=True)

    def test_p26_cli_missing_45_original_bodies_creates_no_report(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "p26.json"
            with patch("scripts.m100_p25_full_archive_chronological_replay.run_original_source_verified",
                       side_effect=ValueError("missing_source_bytes")):
                rc = main(["--data-root", d, "--output", str(output),
                           "--include-p26-bias"])
            self.assertEqual(rc, 2)
            self.assertFalse(output.exists())

    def test_p26_cli_never_overwrites_existing_historical_report(self):
        with tempfile.TemporaryDirectory() as d:
            output = Path(d) / "p26.json"
            output.write_text("immutable", encoding="utf-8")
            self.assertEqual(main(["--output", str(output), "--include-p26-bias"]), 2)
            self.assertEqual(output.read_text(encoding="utf-8"), "immutable")


if __name__ == "__main__":
    unittest.main()
