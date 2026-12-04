import unittest
from model import analyze
from prematch_xg_gate import audit_rolling_xg


class PrematchRollingXgTests(unittest.TestCase):
    def fixture(self):
        return {"competition": "Test", "fixture_date": "2026-10-20",
                "kickoff_utc": "2026-10-20T15:00:00Z",
                "home_team": "A", "away_team": "B",
                "xg_home": 1.4, "xg_away": 0.9,
                "odds_1x2": {"H": 2.0, "D": 3.4, "A": 4.0},
                "rolling_xg": {"source": "archived-feed", "available_at_utc": "2026-10-20T14:00:00Z",
                               "home": 1.3, "away": 1.0}}

    def test_pre_kickoff_contract(self):
        self.assertEqual(audit_rolling_xg(self.fixture())["status"], "PREMATCH_TIMESTAMP_CONTRACT_PASSED")

    def test_at_kickoff_or_later_blocked(self):
        for stamp in ("2026-10-20T15:00:00Z", "2026-10-20T15:01:00Z"):
            m = self.fixture()
            m["rolling_xg"]["available_at_utc"] = stamp
            self.assertEqual(audit_rolling_xg(m)["status"], "BLOCKED")

    def test_missing_timezone_and_source_blocked(self):
        m = self.fixture()
        m["rolling_xg"]["available_at_utc"] = "2026-10-20T14:00:00"
        self.assertEqual(audit_rolling_xg(m)["status"], "BLOCKED")
        m = self.fixture()
        m["rolling_xg"]["source"] = ""
        self.assertEqual(audit_rolling_xg(m)["status"], "BLOCKED")

    def test_timezone_offsets_compare_absolute_instants(self):
        m = self.fixture()
        m["rolling_xg"]["available_at_utc"] = "2026-10-20T23:01:00+08:00"
        self.assertEqual(audit_rolling_xg(m)["status"], "BLOCKED")
        m["rolling_xg"]["available_at_utc"] = "2026-10-20T22:59:00+08:00"
        self.assertEqual(audit_rolling_xg(m)["status"], "PREMATCH_TIMESTAMP_CONTRACT_PASSED")

    def test_diagnostic_never_changes_prediction(self):
        m = self.fixture()
        with_evidence = analyze(m)
        without = analyze({k: v for k, v in m.items() if k != "rolling_xg"})
        self.assertEqual(with_evidence["probabilities"], without["probabilities"])
        self.assertFalse(with_evidence["rolling_xg_audit"]["prediction_adjustment_applied"])


if __name__ == "__main__":
    unittest.main()
