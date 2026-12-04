"""Historical market evidence coverage must never be promoted by row counts.

Tests construct cohorts and independently check source-availability flags,
declared timestamp chronology and invalid/missing observation boundaries.
"""
import copy
import unittest

from test_historical_odds_audit import MODULE, sample_manifest, sample_row


class M100OddsEvidenceCohorts(unittest.TestCase):
    def test_missing_archive_times_accounted_per_cohort(self):
        report = MODULE.audit([sample_row()], sample_manifest())
        x = report["timestamp_audit"]
        cohort = x["by_season_league"]["2025-26|test_league"]
        self.assertEqual(cohort["records"], 1)
        self.assertEqual(cohort["missing_quote_timestamp"], 1)
        self.assertEqual(cohort["missing_kickoff_timestamp"], 1)
        self.assertEqual(cohort["declared_quote_before_kickoff"], 0)
        self.assertEqual(cohort["externally_authenticated_prematch_rows"], 0)
        self.assertFalse(x["historical_source_timestamp_authenticated"])

    def test_declared_time_order_never_authenticates_source(self):
        row = sample_row()
        row.update(odds_timestamp_utc="2025-08-01T09:00:00Z",
                   kickoff_utc="2025-08-01T12:00:00Z")
        manifest = sample_manifest()
        manifest["timestamped_pre_match_odds_verified"] = True
        out = MODULE.audit([row], manifest)["timestamp_audit"]
        self.assertEqual(out["declared_quote_before_kickoff_rows"], 1)
        self.assertEqual(out["externally_authenticated_prematch_rows"], 0)
        self.assertFalse(out["historical_source_timestamp_authenticated"])
        self.assertEqual(out["prematch_evidence_gate"],
                         "BLOCKED_UNAUTHENTICATED_HISTORICAL_TIMESTAMPS")

    def test_after_kickoff_never_qualifies_as_declared_prematch(self):
        row = sample_row()
        row.update(odds_timestamp_utc="2025-08-01T13:00:00Z",
                   kickoff_utc="2025-08-01T12:00:00Z")
        out = MODULE.audit([row], sample_manifest())["timestamp_audit"]
        cohort = out["by_season_league"]["2025-26|test_league"]
        self.assertEqual(cohort["quote_after_kickoff"], 1)
        self.assertEqual(cohort["declared_quote_before_kickoff"], 0)
        self.assertEqual(cohort["externally_authenticated_prematch_rows"], 0)

    def test_quote_and_kickoff_alias_conflicts_not_silently_dropped(self):
        row = sample_row()
        row.update(odds_timestamp_utc="2025-08-01T10:00:00Z",
                   quote_timestamp_utc="2025-08-01T10:30:00Z",
                   kickoff_utc="2025-08-01T12:00:00Z")
        out = MODULE.audit([row], sample_manifest())["timestamp_audit"]
        cohort = out["by_season_league"]["2025-26|test_league"]
        self.assertEqual(cohort["conflicting_aliases"], 1)
        self.assertEqual(cohort["quote_timestamp_present"], 0)
        self.assertEqual(cohort["externally_authenticated_prematch_rows"], 0)

    def test_two_seasons_are_not_combined_into_one_timestamp_cohort(self):
        first = sample_row()
        second = copy.deepcopy(first)
        second.update(odds_id="test:2", season="2024-25", date="2025-03-01",
                      odds_timestamp_utc="2025-02-28T17:00:00Z",
                      kickoff_utc="2025-03-01T12:00:00Z")
        manifest = sample_manifest(count=2)
        manifest["seasons_requested"] = ["2024-25", "2025-26"]
        manifest["sources_imported"] = [
            {**manifest["sources_imported"][0], "season": "2024-25",
             "odds_rows_imported": 1},
            {**manifest["sources_imported"][0], "season": "2025-26",
             "odds_rows_imported": 1},
        ]
        out = MODULE.audit([first, second], manifest)["timestamp_audit"]
        by_cohort = out["by_season_league"]
        self.assertEqual(by_cohort["2024-25|test_league"]["declared_quote_before_kickoff"], 1)
        self.assertEqual(by_cohort["2025-26|test_league"]["missing_quote_timestamp"], 1)
        self.assertEqual(sum(c["records"] for c in by_cohort.values()), 2)
        self.assertEqual(sum(c["externally_authenticated_prematch_rows"] for c in by_cohort.values()), 0)


if __name__ == "__main__":
    unittest.main()
