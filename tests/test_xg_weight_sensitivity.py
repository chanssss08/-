import unittest
from scripts.analyze_xg_weight_sensitivity import WEIGHTS, summarize

class XGWeightSensitivityTests(unittest.TestCase):
    def test_weights_are_predeclared_and_include_baseline_and_full_xg(self):
        self.assertEqual(WEIGHTS, (0.0, 0.25, 0.5, 0.75, 1.0))

    def test_empty_summary_is_safe(self):
        self.assertEqual(summarize([]), {
            "matches": 0, "log_loss": None, "brier_score": None,
            "direction_accuracy": None,
        })

    def test_summary_metrics(self):
        items = [
            {"log_loss": 1.0, "brier": 0.5, "pick": True},
            {"log_loss": 2.0, "brier": 0.25, "pick": False},
        ]
        self.assertEqual(summarize(items), {
            "matches": 2, "log_loss": 1.5, "brier_score": 0.375,
            "direction_accuracy": 0.5,
        })

if __name__ == "__main__":
    unittest.main()
