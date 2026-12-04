import unittest

from scripts.audit_feature_availability import prematch_feature_summary
import test_release_gate as gate_tests


class ArchivedFeatureGateIntegrationTests(unittest.TestCase):
    def test_complete_archived_features_cannot_open_prematch_release_gate(self):
        artifacts = gate_tests.passing_artifacts()
        archived = {name: {
            "fields": ["home", "away"], "source_dataset": "synthetic.jsonl",
            "records_checked": 100, "complete_rows": 100, "coverage": 1.0,
            "status": "AVAILABLE",
        } for name in ("1x2_odds", "asian_handicap_odds", "over_under_odds", "xg", "lineups", "injuries")}
        artifacts["feature_availability_audit.json"]["pre_match_feature_groups"] = prematch_feature_summary(archived)
        report = gate_tests.ReleaseGateTests().run_audit(artifacts)
        self.assertFalse(report["production_gate_open"])
        self.assertTrue(any("required historical pre-match features unavailable" in item
                            for item in report["blockers"]))


if __name__ == "__main__":
    unittest.main()
