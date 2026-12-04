import unittest

from scripts.evaluate_independent_holdout import metrics, score_probs


class IndependentHoldoutModelTests(unittest.TestCase):
    def test_score_probabilities_are_finite_and_normalized(self):
        probs = score_probs(1.45, 1.10)
        self.assertEqual(set(probs), {"H", "D", "A"})
        self.assertTrue(all(0.0 <= p <= 1.0 for p in probs.values()))
        self.assertAlmostEqual(sum(probs.values()), 1.0, places=10)

    def test_metrics_recompute_log_loss_and_brier(self):
        predictions = [
            {"log_loss": 0.5, "brier_score": 0.2},
            {"log_loss": 1.5, "brier_score": 0.6},
        ]
        self.assertEqual(metrics(predictions), {
            "matches": 2, "log_loss": 1.0, "brier_score": 0.4
        })

    def test_empty_metrics_are_explicit(self):
        self.assertEqual(metrics([]), {
            "matches": 0, "log_loss": None, "brier_score": None
        })


if __name__ == "__main__":
    unittest.main()
