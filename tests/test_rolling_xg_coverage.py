from __future__ import annotations
import importlib.util
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit_rolling_xg_coverage.py"
SPEC = importlib.util.spec_from_file_location("audit_rolling_xg_coverage", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)

def row(date, league, home, away, value=1.0):
    return {"date": date, "league": league, "home_team": home, "away_team": away,
            "home_xg_for_prev": value, "home_xg_against_prev": value,
            "away_xg_for_prev": value, "away_xg_against_prev": value,
            "home_prior_matches": 3 if value is not None else 0,
            "away_prior_matches": 3 if value is not None else 0,
            "minimum_history": 3, "history_window": 5,
            "source": "Understat", "source_match_id": f"synthetic-{date}-{home}-{away}",
            "source_url": "https://example.test/xg",
            "history_cutoff_exclusive": date,
            "feature_policy": "strictly_earlier_calendar_dates_only"}

class RollingXGCoverageAuditTests(unittest.TestCase):
    def test_reports_overall_and_per_league_coverage(self):
        rows = [row("2025-01-01", "league_a", "A", "B"),
                row("2025-01-02", "league_a", "A", "C"),
                row("2025-01-01", "league_b", "D", "E", None)]
        report = MODULE.summarize(rows)
        self.assertEqual(report["status"], "AUDIT_PASS_WITH_LIMITATIONS")
        self.assertEqual(report["total"]["records"], 3)
        self.assertEqual(report["total"]["all_four_features_complete"], 2)
        self.assertEqual(report["by_league"]["league_a"]["records"], 2)
        self.assertEqual(report["by_league"]["league_b"]["all_four_features_complete"], 0)
        self.assertFalse(report["historical_pre_kickoff_timestamp_verified"])
        self.assertFalse(report["prediction_engine_integrated"])

    def test_main_writes_valid_json_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "features.jsonl"
            output = root / "audit.json"
            source.write_text(json.dumps(row("2025-01-01", "league_a", "A", "B")) + "\n", encoding="utf-8")
            with patch("sys.argv", ["audit_rolling_xg_coverage.py", "--input", str(source), "--output", str(output)]):
                self.assertEqual(MODULE.main(), 0)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(report["total"]["records"], 1)

    def test_detects_cutoff_mismatch_and_bad_values(self):
        bad = row("2025-01-01", "league_a", "A", "B", float("nan"))
        bad["history_cutoff_exclusive"] = "2025-01-02"
        report = MODULE.summarize([bad])
        self.assertEqual(report["status"], "AUDIT_FAILED")
        self.assertGreaterEqual(report["error_count"], 2)

class RollingCoverageContractTests(unittest.TestCase):
    def test_malformed_rows_do_not_crash_or_count_as_ready(self):
        report = MODULE.summarize([None, [], True, "bad"])
        self.assertEqual(report["status"], "AUDIT_FAILED")
        self.assertEqual(report["total"]["records"], 4)
        self.assertEqual(report["total"]["all_four_features_complete"], 0)

    def test_unhashable_and_missing_identity_are_diagnostic_errors(self):
        bad = row("2025-01-01", [], None, "B")
        report = MODULE.summarize([bad])
        self.assertEqual(report["status"], "AUDIT_FAILED")

    def test_invalid_calendar_date_is_not_valid_coverage(self):
        report = MODULE.summarize([row("2025-02-30", "test", "A", "B")])
        self.assertEqual(report["status"], "AUDIT_FAILED")
        self.assertEqual(report["total"]["all_four_features_complete"], 0)

    def test_bad_history_counts_do_not_crash_or_count_ready(self):
        for value in (None, "3", True, -1, 6, []):
            bad = row("2025-01-01", "test", "A", "B")
            bad["home_prior_matches"] = value
            report = MODULE.summarize([bad])
            self.assertEqual(report["status"], "AUDIT_FAILED")
            self.assertEqual(report["total"]["both_teams_min_history_rows"], 0)

    def test_values_before_minimum_history_are_rejected(self):
        bad = row("2025-01-01", "test", "A", "B")
        bad["home_prior_matches"] = 0
        self.assertEqual(MODULE.summarize([bad])["status"], "AUDIT_FAILED")

    def test_null_values_with_ready_history_are_rejected(self):
        bad = row("2025-01-01", "test", "A", "B", None)
        bad["home_prior_matches"] = 3
        self.assertEqual(MODULE.summarize([bad])["status"], "AUDIT_FAILED")

    def test_negative_or_oversized_features_are_not_complete(self):
        for value in (-1, 10 ** 1000):
            report = MODULE.summarize([row("2025-01-01", "test", "A", "B", value)])
            self.assertEqual(report["status"], "AUDIT_FAILED")
            self.assertEqual(report["total"]["all_four_features_complete"], 0)

    def test_normalized_duplicate_fixtures_are_flagged(self):
        first = row("2025-01-01", "test", "A", "B")
        second = row("2025-01-01", " TEST ", " a ", "b")
        report = MODULE.summarize([first, second])
        self.assertEqual(report["status"], "AUDIT_FAILED")
        self.assertEqual(report["total"]["all_four_features_complete"], 0)

    def test_empty_dataset_is_not_a_passing_audit(self):
        self.assertEqual(MODULE.summarize([])["status"], "AUDIT_FAILED")

    def test_missing_provenance_is_not_complete_coverage(self):
        bad = row("2025-01-01", "test", "A", "B")
        del bad["source"]
        report = MODULE.summarize([bad])
        self.assertEqual(report["status"], "AUDIT_FAILED")
        self.assertEqual(report["total"]["all_four_features_complete"], 0)

    def test_duplicate_source_ids_on_different_dates_are_not_ready(self):
        first = row("2025-01-01", "test", "A", "B")
        second = row("2025-01-02", "test", "C", "D")
        second["source_match_id"] = first["source_match_id"]
        report = MODULE.summarize([first, second])
        self.assertEqual(report["status"], "AUDIT_FAILED")
        self.assertEqual(report["valid_records"], 0)


if __name__ == "__main__":
    unittest.main()
