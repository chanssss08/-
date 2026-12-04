"""M100 archival coverage checks use correct denominators and fail closed."""
import copy
import json
import unittest
from pathlib import Path

from scripts.m100_feature_gate import assess

AUDIT = Path(__file__).resolve().parents[1] / "data" / "matches" / "feature_availability_audit.json"


class FeatureCoverageGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(AUDIT.read_text(encoding="utf-8"))

    def test_real_audit_reports_exact_match_coverage_but_not_prematch(self):
        result = assess(self.report)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(result["production_ready"])
        self.assertIn("historical_prematch_gate_closed", result["issues"])
        xg = result["features"]["xg"]
        self.assertEqual(xg["exact_result_matches"], 14266)
        self.assertEqual(xg["by_league"]["england_premier_league"]["matched_rows"], 3040)
        self.assertFalse(xg["prematch_verified"])

    def test_archive_count_must_not_be_used_as_match_denominator(self):
        report = copy.deepcopy(self.report)
        report["archived_feature_groups"]["xg"]["matched_result_coverage"] = (
            14266 / 14635)
        result = assess(report)
        self.assertIn("xg:matched_result_coverage_mismatch", result["issues"])

    def test_league_totals_must_reconcile(self):
        report = copy.deepcopy(self.report)
        report["archived_feature_groups"]["xg"]["coverage_by_league"]["italy_serie_a"]["exact_matches"] -= 1
        result = assess(report)
        self.assertIn("xg:league_totals_mismatch", result["issues"])

    def test_boolean_flags_must_be_booleans(self):
        report = copy.deepcopy(self.report)
        report["pre_match_feature_groups"]["xg"]["pre_kickoff_availability_verified"] = 1
        result = assess(report)
        self.assertIn("xg:invalid_prematch_flag", result["issues"])

    def test_counts_must_not_exceed_archive_records(self):
        report = copy.deepcopy(self.report)
        report["archived_feature_groups"]["asian_handicap_odds"]["complete_rows"] = 14285
        result = assess(report)
        self.assertIn("asian_handicap_odds:invalid_archive_counts", result["issues"])

    def test_postmatch_xg_cannot_be_marked_as_prematch(self):
        report = copy.deepcopy(self.report)
        report["pre_match_feature_groups"]["xg"]["pre_kickoff_availability_verified"] = True
        result = assess(report)
        self.assertIn("xg:postmatch_data_cannot_be_prematch_verified", result["issues"])


if __name__ == "__main__":
    unittest.main()
