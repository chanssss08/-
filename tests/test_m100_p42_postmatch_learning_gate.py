import unittest

from scripts.m100_p42_postmatch_learning_gate import audit_record, audit_payload


class PostmatchLearningGateTests(unittest.TestCase):
    def test_chat_recap_without_freeze_or_raw_sources_is_not_learnable(self):
        result = audit_record({
            "match_id": "chat:001",
            "reported_result": "2-1",
            "reported_pick": "D",
        })
        self.assertEqual(result["status"], "RESEARCH_ONLY_NOT_LEARNABLE")
        self.assertFalse(result["weight_update_authorized"])
        self.assertIn("missing_or_invalid_forecast_bundle_sha256", result["blockers"])

    def test_forecast_must_precede_kickoff(self):
        result = audit_record({
            "forecast_bundle_sha256": "a" * 64,
            "outcome_source_sha256": "b" * 64,
            "forecast_source_url": "https://example.test/forecast",
            "outcome_source_url": "https://example.test/result",
            "forecast_provider": "provider-a",
            "outcome_provider": "provider-b",
            "predeclared_holdout": True,
            "forecast_source_authenticated": True,
            "outcome_source_authenticated": True,
            "forecast_frozen_at_utc": "2026-11-20T10:00:00Z",
            "kickoff_utc": "2026-11-20T09:00:00Z",
            "outcome_observed_at_utc": "2026-11-20T11:00:00Z",
        })
        self.assertIn("forecast_not_frozen_before_kickoff", result["blockers"])

    def test_valid_record_only_enters_separate_research_replay(self):
        result = audit_record({
            "match_id": "test:001",
            "forecast_bundle_sha256": "a" * 64,
            "outcome_source_sha256": "b" * 64,
            "forecast_source_url": "https://example.test/forecast",
            "outcome_source_url": "https://example.test/result",
            "forecast_provider": "provider-a",
            "outcome_provider": "provider-b",
            "predeclared_holdout": True,
            "forecast_source_authenticated": True,
            "outcome_source_authenticated": True,
            "forecast_frozen_at_utc": "2026-11-20T08:00:00Z",
            "kickoff_utc": "2026-11-20T09:00:00Z",
            "outcome_observed_at_utc": "2026-11-20T11:00:00Z",
        })
        self.assertEqual(result["status"], "ELIGIBLE_FOR_SEPARATE_OFFLINE_RESEARCH_REPLAY")
        self.assertFalse(result["weight_update_authorized"])

    def test_aggregate_never_authorizes_weight_update(self):
        report = audit_payload({"records": [{"match_id": "chat:001"}]})
        self.assertEqual(report["records_seen"], 1)
        self.assertEqual(report["coefficient_changes"], 0)
        self.assertFalse(report["weight_update_authorized"])
        self.assertEqual(report["selection_recommendation"], "NO_CALL")

    def test_invalid_payload_rejected(self):
        with self.assertRaises(ValueError):
            audit_payload({"records": {}})


if __name__ == "__main__":
    unittest.main()
