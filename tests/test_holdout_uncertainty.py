import unittest

from scripts.audit_holdout_uncertainty import paired_bootstrap


class HoldoutUncertaintyTests(unittest.TestCase):
    def report(self):
        return {
            "holdout_season": "2025-26",
            "score_only_predictions": [
                {"match_id": "m1", "date": "2025-08-01", "actual": "H", "log_loss": 1.0, "brier_score": 0.8},
                {"match_id": "m2", "date": "2025-08-01", "actual": "D", "log_loss": 1.1, "brier_score": 0.7},
                {"match_id": "m3", "date": "2025-08-02", "actual": "A", "log_loss": 0.9, "brier_score": 0.6},
            ],
            "team_poisson_predictions": [
                {"match_id": "m1", "date": "2025-08-01", "actual": "H", "log_loss": 0.8, "brier_score": 0.6},
                {"match_id": "m2", "date": "2025-08-01", "actual": "D", "log_loss": 1.0, "brier_score": 0.65},
                {"match_id": "m3", "date": "2025-08-02", "actual": "A", "log_loss": 1.0, "brier_score": 0.7},
            ],
        }

    def test_paired_date_cluster_bootstrap_is_reproducible(self):
        first = paired_bootstrap(self.report(), replicates=100, seed=42)
        second = paired_bootstrap(self.report(), replicates=100, seed=42)
        self.assertEqual(first, second)
        self.assertEqual(first["matches_compared"], 3)
        self.assertEqual(first["distinct_match_dates"], 2)
        self.assertAlmostEqual(first["log_loss"]["score_only_minus_team_poisson"], 0.06666667, places=7)

    def test_rejects_actual_or_date_mismatch(self):
        report = self.report()
        report["team_poisson_predictions"][0]["actual"] = "D"
        with self.assertRaisesRegex(ValueError, "date or actual differs"):
            paired_bootstrap(report, replicates=10)

    def test_rejects_duplicate_match_ids(self):
        report = self.report()
        report["score_only_predictions"][1]["match_id"] = "m1"
        with self.assertRaisesRegex(ValueError, "duplicate match_id"):
            paired_bootstrap(report, replicates=10)


if __name__ == "__main__":
    unittest.main()
