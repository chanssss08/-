"""M100 historical xG archive integrity regression tests."""
import unittest
from historical_xg_archive_audit import audit_historical_xg_archives


class HistoricalXGArchiveBoundaryTests(unittest.TestCase):
    def test_missing_archive_manifest_fails_closed(self):
        result = audit_historical_xg_archives(
            history=[{"match_id": "m1"}], eligible_history_ids=["m1"],
            archives_by_match={}, target_kickoff_utc="2026-10-25T18:00:00Z",
            analysis_at_utc="2026-10-24T12:00:00Z")
        self.assertFalse(result["eligible"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["source_authenticated"])
        self.assertIn("archive_match_id_set_mismatch", str(result["issues"]))

    def test_missing_historical_availability_cannot_be_backfilled(self):
        row = {
            "match_id": "m1", "date": "2026-10-10",
            "available_at_utc": None, "home_xg": 1.2, "away_xg": 0.8,
            "source_url": "https://example.org/xg",
            "source_body_sha256": "a" * 64,
        }
        result = audit_historical_xg_archives(
            history=[row], eligible_history_ids=["m1"],
            archives_by_match={"m1": {"captures": [], "raw_bodies": {}}},
            target_kickoff_utc="2026-10-25T18:00:00Z",
            analysis_at_utc="2026-10-24T12:00:00Z")
        self.assertFalse(result["eligible"])
        self.assertFalse(result["timestamp_authenticated"])

    def test_archive_identity_set_must_match_eligible_history_exactly(self):
        result = audit_historical_xg_archives(
            history=[{"match_id": "m1"}, {"match_id": "m2"}],
            eligible_history_ids=["m1"],
            archives_by_match={"m1": {"captures": [], "raw_bodies": {}},
                               "extra": {"captures": [], "raw_bodies": {}}},
            target_kickoff_utc="2026-10-25T18:00:00Z",
            analysis_at_utc="2026-10-24T12:00:00Z")
        self.assertFalse(result["eligible"])
        self.assertIn("archive_match_id_set_mismatch", str(result["issues"]))

    def test_archive_audit_never_claims_external_authentication(self):
        result = audit_historical_xg_archives(
            history=[{"match_id": "m1"}], eligible_history_ids=[],
            archives_by_match={}, target_kickoff_utc="2026-10-25T18:00:00Z",
            analysis_at_utc="2026-10-24T12:00:00Z")
        self.assertFalse(result["source_authenticated"])
        self.assertFalse(result["timestamp_authenticated"])
        self.assertFalse(result["production_ready"])


if __name__ == "__main__":
    unittest.main()
