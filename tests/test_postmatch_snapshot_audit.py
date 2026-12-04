import unittest
from postmatch_snapshot_audit import audit_frozen_predictions


def record(**overrides):
    x = {"match_id": "fixture-1", "kickoff_utc": "2026-10-23T00:45:00+08:00",
         "frozen_at_utc": "2026-10-22T20:00:00+08:00",
         "source_verified_at_utc": "2026-10-22T19:00:00+08:00",
         "source_body_sha256": "a" * 64, "prediction": {"direction": "A"}, "actual": "A"}
    x.update(overrides)
    return x


class FrozenPredictionAuditTests(unittest.TestCase):
    def test_declared_freeze_is_research_only(self):
        x = audit_frozen_predictions([record()], cutoff_utc="2026-10-24T00:00:00Z")
        self.assertEqual(x["status"], "UNVERIFIED_RESEARCH_SCORE")
        self.assertEqual(x["accuracy"], 1.0)
        self.assertFalse(x["production_ready"])

    def test_post_kickoff_prediction_blocked(self):
        x = audit_frozen_predictions([record(frozen_at_utc="2026-10-23T01:00:00+08:00")],
                                     cutoff_utc="2026-10-24T00:00:00Z")
        self.assertEqual(x["status"], "BLOCKED")
        self.assertIsNone(x["accuracy"])

    def test_no_cherry_picking_duplicate_versions(self):
        x = audit_frozen_predictions([record(), record(prediction={"direction": "H"})],
                                     cutoff_utc="2026-10-24T00:00:00Z")
        self.assertEqual(x["status"], "BLOCKED")
        self.assertEqual(x["scored_matches"], 0)

    def test_no_partial_scoring_when_one_bad(self):
        x = audit_frozen_predictions([record(), record(match_id="fixture-2", actual=None)],
                                     cutoff_utc="2026-10-24T00:00:00Z")
        self.assertEqual(x["status"], "BLOCKED")
        self.assertIsNone(x["accuracy"])

    def test_prevents_target_leakage_fields(self):
        x = audit_frozen_predictions([record(prediction={"direction": "A", "score": "1-0"})],
                                     cutoff_utc="2026-10-24T00:00:00Z")
        self.assertEqual(x["status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
