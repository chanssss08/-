"""Coverage/provenance gap-report regressions for historical bookmaker odds."""
import copy
import unittest

from scripts.m100_historical_market_gap_report import summarize
from test_historical_odds_audit import MODULE, sample_manifest, sample_row


class HistoricalMarketGapReportTests(unittest.TestCase):
    def report(self, row=None, manifest=None):
        manifest = manifest if manifest is not None else sample_manifest()
        audit = MODULE.audit([row if row is not None else sample_row()], manifest)
        return summarize(audit, manifest)

    def test_missing_quote_and_kickoff_times_create_source_queue(self):
        result = self.report()
        self.assertEqual(result["status"], "HISTORICAL_PREMATCH_EVIDENCE_MISSING")
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["historical_prematch_odds_authenticated"])
        self.assertEqual(result["historical_quote_eligibility_count"], 0)
        self.assertEqual(result["missing_quote_timestamp"], 1)
        self.assertEqual(result["missing_kickoff_timestamp"], 1)
        self.assertEqual(result["cohorts"][0]["season"], "2025-26")
        self.assertEqual(result["cohorts"][0]["league"], "test_league")

    def test_declared_timestamps_do_not_promote_authentication(self):
        row = sample_row()
        row.update(odds_timestamp_utc="2025-08-01T10:00:00Z",
                   kickoff_utc="2025-08-01T12:00:00Z")
        manifest = sample_manifest()
        manifest["timestamped_pre_match_odds_verified"] = True
        result = self.report(row, manifest)
        self.assertEqual(result["declared_before_kickoff_unattested"], 1)
        self.assertFalse(result["historical_prematch_odds_authenticated"])
        self.assertEqual(result["historical_quote_eligibility_count"], 0)

    def test_manifest_archive_count_disagreement_fails_closed(self):
        row = sample_row()
        manifest = sample_manifest()
        audit = MODULE.audit([row], manifest)
        modified = copy.deepcopy(manifest)
        modified["records_imported"] = 100
        result = summarize(audit, modified)
        self.assertEqual(result["status"], "INVALID_AUDIT_INPUT")
        self.assertIn("odds_manifest_total_mismatch", result["issues"])

    def test_missing_cohort_data_not_interpreted_as_complete(self):
        manifest = sample_manifest()
        audit = MODULE.audit([sample_row()], manifest)
        audit["timestamp_audit"].pop("by_season_league")
        result = summarize(audit, manifest)
        self.assertEqual(result["status"], "INVALID_AUDIT_INPUT")
        self.assertIn("missing_cohort_chronology", result["issues"])

    def test_forged_authenticated_count_is_rejected(self):
        manifest = sample_manifest()
        audit = MODULE.audit([sample_row()], manifest)
        audit["timestamp_audit"]["externally_authenticated_prematch_rows"] = 1
        result = summarize(audit, manifest)
        self.assertEqual(result["status"], "INVALID_AUDIT_INPUT")
        self.assertIn("unsupported_historical_authentication_claim", result["issues"])

    def test_wrong_source_identity_is_rejected(self):
        manifest = sample_manifest()
        audit = MODULE.audit([sample_row()], manifest)
        modified = copy.deepcopy(manifest)
        modified["sources_imported"][0]["league"] = "different_league"
        result = summarize(audit, modified)
        self.assertEqual(result["status"], "INVALID_AUDIT_INPUT")
        self.assertTrue(any("source_cohort_missing_chronology" in x
                            for x in result["issues"]))


if __name__ == "__main__":
    unittest.main()
