"""Regression tests for M100 pre-kickoff evidence boundaries.

These tests prove internal cutoff behavior, NOT third-party timestamp authenticity.
"""
import unittest
from historical_model import forecast_history

TARGET = {
    "match_id": "future", "competition": "L", "home_team": "Home",
    "away_team": "Away", "kickoff_utc": "2026-10-25T18:00:00Z",
}
CUTOFF = "2026-10-24T12:00:00Z"
CONFIG = {"window": 3, "min_team_history": 2, "min_league_history": 4, "shrinkage": 2.0}


def records():
    fixtures = [
        ("Home", "X", "2026-10-10"),
        ("Y", "Away", "2026-10-11"),
        ("Home", "Y", "2026-10-12"),
        ("X", "Away", "2026-10-13"),
    ]
    return [
        {
            "match_id": f"m{i}", "competition": "L", "date": day,
            "home_team": home, "away_team": away,
            "home_xg": 1.6, "away_xg": 1.1, "completed": True,
            "available_at_utc": "2026-10-20T09:00:00Z",
            "source_url": "https://example.org/record",
            "source_body_sha256": "a" * 64,
        }
        for i, (home, away, day) in enumerate(fixtures)
    ]


class PrematchProvenanceBoundaryTests(unittest.TestCase):
    def predict(self, rows):
        return forecast_history(TARGET, rows, analysis_at_utc=CUTOFF, config=CONFIG)

    def test_late_received_historical_xg_cannot_affect_prediction(self):
        baseline = self.predict(records())
        self.assertEqual(baseline["status"], "RESEARCH_FORECAST")
        late = {
            **records()[0], "match_id": "late", "date": "2026-10-14",
            "home_xg": 19.0, "available_at_utc": "2026-10-24T13:00:00Z",
        }
        result = self.predict(records() + [late])
        self.assertEqual(result["probabilities"], baseline["probabilities"])
        self.assertEqual(result["input_snapshot_sha256"], baseline["input_snapshot_sha256"])
        self.assertEqual(result["excluded"]["not_available_at_cutoff"], 1)

    def test_missing_or_unparseable_source_evidence_blocks(self):
        for patch in (
            {"source_url": ""},
            {"source_body_sha256": "not-a-sha"},
            {"available_at_utc": None},
        ):
            with self.subTest(patch=patch):
                rows = records()
                rows[0].update(patch)
                self.assertEqual(self.predict(rows)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_target_fixture_xg_is_never_a_history_feature(self):
        rows = records() + [{
            **records()[0], "match_id": TARGET["match_id"],
            "date": "2026-10-14",
        }]
        self.assertEqual(self.predict(rows)["status"], "BLOCKED_HISTORY_FORECAST")

    def test_research_never_claims_authenticated_provenance_or_production(self):
        result = self.predict(records())
        self.assertFalse(result["external_provenance_authenticated"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["market_inputs_used"])


if __name__ == "__main__":
    unittest.main()
