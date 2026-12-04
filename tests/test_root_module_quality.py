import unittest
from audit import audit
from backtest import run_backtest
from training import build_dataset

class RootModuleTests(unittest.TestCase):
    def test_audit_rejects_duplicate_ids(self):
        row = {"match_id":"m1","home_goals":1,"away_goals":0}
        out = audit([row, row])
        self.assertFalse(out["valid"])
    def test_backtest_metrics_are_computed(self):
        out = run_backtest([{"match_id":"m1","actual":"H","probabilities":{"H":0.7,"D":0.2,"A":0.1}}])
        self.assertEqual(out["samples"], 1)
        self.assertEqual(out["accuracy"], 1.0)
        self.assertGreater(out["log_loss"], 0)
    def test_backtest_rejects_invalid_probability_sum(self):
        out = run_backtest([{"match_id":"m1","actual":"H","probabilities":{"H":0.7,"D":0.7,"A":0.1}}])
        self.assertEqual(out["status"], "BLOCKED_NO_VALID_PREDICTIONS")
    def test_training_blocks_post_kickoff_features(self):
        out = build_dataset([{"match_id":"m1","kickoff_utc":"2026-01-01T12:00:00Z",
            "features_captured_at_utc":"2026-01-01T12:00:00Z","features":{"odds":2.0}}])
        self.assertEqual(out["accepted_count"], 0)
    def test_training_accepts_prematch_features(self):
        out = build_dataset([{"match_id":"m1","kickoff_utc":"2026-01-01T12:00:00Z",
            "features_captured_at_utc":"2026-01-01T11:00:00Z","features":{"odds":2.0}}])
        self.assertEqual(out["accepted_count"], 1)
        self.assertIsNone(out["learned_weights"])

if __name__ == "__main__":
    unittest.main()
