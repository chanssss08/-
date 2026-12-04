from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/audit_historical_odds.py"
SPEC = importlib.util.spec_from_file_location("audit_historical_odds", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def sample_row():
    return {
        "odds_id": "test:1",
        "date": "2025-08-01",
        "season": "2025-26",
        "league": "test_league",
        "home_team": "Home",
        "away_team": "Away",
        "home_goals": 2,
        "away_goals": 1,
        "result": "H",
        "odds_1x2": {"home": 2.0, "draw": 3.2, "away": 4.0},
    }


def sample_manifest(count=1):
    return {
        "seasons_requested": ["2025-26"],
        "leagues_requested": {"test_league": "T1"},
        "records_imported": count,
        "timestamped_pre_match_odds_verified": False,
        "sources_imported": [{
            "season": "2025-26",
            "league": "test_league",
            "status": "imported",
            "url": "https://example.invalid/T1.csv",
            "sha256": "a" * 64,
            "odds_rows_imported": count,
        }],
    }


class HistoricalOddsAuditTests(unittest.TestCase):
    def test_valid_archive_passes_with_timestamp_limitation_warning(self):
        report = MODULE.audit([sample_row()], sample_manifest())
        self.assertEqual(report["status"], "STRUCTURAL_AUDIT_PASS_WITH_LIMITATIONS")
        self.assertEqual(report["blockers"], [])
        self.assertTrue(any("timestamped" in warning for warning in report["warnings"]))

    def test_missing_per_record_timestamps_are_explicitly_not_verifiable(self):
        report = MODULE.audit([sample_row()], sample_manifest())
        self.assertEqual(report["timestamp_audit"]["status"], "NOT_VERIFIABLE")
        self.assertEqual(report["timestamp_audit"]["rows_with_both_timestamps"], 0)
        self.assertEqual(report["timestamp_audit"]["missing_quote_timestamp_rows"], 1)
        self.assertEqual(report["timestamp_audit"]["missing_kickoff_timestamp_rows"], 1)
        self.assertEqual(report["timestamp_audit"]["verified_pre_kickoff_rows"], 0)
        self.assertTrue(any("pre-kickoff availability cannot be verified" in item for item in report["warnings"]))

    def test_timezone_aware_quote_before_kickoff_is_timestamp_verified(self):
        row = sample_row()
        row["odds_timestamp_utc"] = "2025-08-01T10:00:00+00:00"
        row["kickoff_utc"] = "2025-08-01T12:00:00+00:00"
        report = MODULE.audit([row], sample_manifest())
        self.assertEqual(report["timestamp_audit"]["status"], "VERIFIED_PRE_KICKOFF")
        self.assertEqual(report["timestamp_audit"]["quote_after_kickoff_rows"], 0)
        self.assertEqual(report["timestamp_audit"]["verified_pre_kickoff_rows"], 1)

    def test_quote_after_kickoff_is_blocked(self):
        row = sample_row()
        row["odds_timestamp_utc"] = "2025-08-01T13:00:00+00:00"
        row["kickoff_utc"] = "2025-08-01T12:00:00+00:00"
        report = MODULE.audit([row], sample_manifest())
        self.assertEqual(report["timestamp_audit"]["status"], "NOT_VERIFIABLE")
        self.assertTrue(any("quote timestamps after kickoff" in item for item in report["blockers"]))

    def test_invalid_asian_handicap_prices_are_blocked(self):
        row = sample_row()
        row["odds_asian_handicap"] = {
            "line_home": -0.5, "home": 1.9, "away": 1.0, "source": "AvgAH"
        }
        report = MODULE.audit([row], sample_manifest())
        self.assertTrue(any("invalid Asian handicap rows" in item for item in report["blockers"]))

    def test_valid_asian_handicap_is_counted(self):
        row = sample_row()
        row["odds_asian_handicap"] = {
            "line_home": -0.5, "home": 1.9, "away": 2.0, "source": "AvgAH"
        }
        report = MODULE.audit([row], sample_manifest())
        self.assertEqual(report["asian_handicap_rows"], 1)
        self.assertEqual(report["invalid_asian_handicap_rows"], 0)

    def test_invalid_decimal_odds_are_blocked(self):
        row = sample_row()
        row["odds_1x2"]["draw"] = 1.0
        report = MODULE.audit([row], sample_manifest())
        self.assertTrue(any("incomplete or invalid 1X2 prices" in item for item in report["blockers"]))

    def test_source_row_count_mismatch_is_blocked(self):
        report = MODULE.audit([sample_row()], sample_manifest(count=2))
        self.assertTrue(any("source/dataset count mismatch" in item for item in report["blockers"]))

    def test_score_result_conflict_is_blocked(self):
        row = sample_row()
        row["result"] = "A"
        report = MODULE.audit([row], sample_manifest())
        self.assertTrue(any("result/score conflict" in item for item in report["blockers"]))

    def test_duplicate_ids_are_blocked(self):
        row = sample_row()
        duplicate = dict(row)
        report = MODULE.audit([row, duplicate], sample_manifest(count=2))
        self.assertTrue(any("duplicate/missing odds IDs" in item for item in report["blockers"]))


class StrictPrematchTimestampTests(unittest.TestCase):
    def timed_row(self):
        return {**sample_row(), "odds_timestamp_utc": "2025-08-01T10:00:00Z",
                "kickoff_utc": "2025-08-01T12:00:00Z"}

    def test_quote_at_kickoff_is_not_pre_match(self):
        row = self.timed_row()
        row["odds_timestamp_utc"] = row["kickoff_utc"]
        report = MODULE.audit([row], sample_manifest())
        self.assertEqual(report["timestamp_audit"]["status"], "NOT_VERIFIABLE")
        self.assertEqual(report["timestamp_audit"]["quote_at_kickoff_rows"], 1)
        self.assertTrue(report["blockers"])

    def test_conflicting_quote_aliases_are_blocked(self):
        row = self.timed_row()
        row["quote_timestamp_utc"] = "2025-08-01T13:00:00Z"
        report = MODULE.audit([row], sample_manifest())
        self.assertEqual(report["timestamp_audit"]["conflicting_timestamp_alias_rows"], 1)
        self.assertEqual(report["timestamp_audit"]["status"], "NOT_VERIFIABLE")

    def test_conflicting_kickoff_aliases_are_blocked(self):
        row = self.timed_row()
        row["kickoff_timestamp_utc"] = "2025-08-01T09:00:00Z"
        report = MODULE.audit([row], sample_manifest())
        self.assertEqual(report["timestamp_audit"]["status"], "NOT_VERIFIABLE")

    def test_invalid_secondary_alias_cannot_hide_behind_valid_primary(self):
        for value in ("broken", "2025-08-01T10:00:00", False, 123):
            row = self.timed_row()
            row["captured_at_utc"] = value
            report = MODULE.audit([row], sample_manifest())
            self.assertEqual(report["timestamp_audit"]["status"], "NOT_VERIFIABLE")
            self.assertGreater(report["timestamp_audit"]["invalid_or_timezone_naive_timestamp_fields"], 0)

    def test_equivalent_aliases_and_empty_optional_aliases_are_allowed(self):
        row = self.timed_row()
        row.update(quote_timestamp_utc="2025-08-01T18:00:00+08:00", captured_at_utc=" ",
                   kickoff_timestamp_utc="2025-08-01T20:00:00+08:00")
        report = MODULE.audit([row], sample_manifest())
        self.assertEqual(report["timestamp_audit"]["status"], "VERIFIED_PRE_KICKOFF")

    def test_extreme_timezone_conversion_does_not_crash(self):
        row = self.timed_row()
        row["odds_timestamp_utc"] = "0001-01-01T00:00:00+14:00"
        self.assertEqual(MODULE.audit([row], sample_manifest())["timestamp_audit"]["status"], "NOT_VERIFIABLE")


if __name__ == "__main__":
    unittest.main()

