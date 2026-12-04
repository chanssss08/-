"""Research pooled xG must use configured shrinkage, not an implicit fixed prior.

These checks verify candidate mechanics only, never live forecast skill.
"""
import copy
import unittest

from historical_model import forecast_history
from forecast_robustness import audit_forecast_robustness
from test_historical_model import TARGET, ASOF, CONFIG, history


def asymmetric_history():
    rows = history()
    rows[0]["home_xg"] = 3.7
    rows[2]["home_xg"] = 2.9
    rows[1]["away_xg"] = 0.3
    return rows


class DynamicPriorExposureTests(unittest.TestCase):
    def forecast(self, rows, variant, prior):
        return forecast_history(TARGET, rows, analysis_at_utc=ASOF,
            config={**CONFIG, "research_variant": variant, "shrinkage": prior})

    def test_shrinkage_changes_both_pooled_candidate_distributions(self):
        for variant in ("pooled", "time_decay_pooled"):
            with self.subTest(variant=variant):
                rows = asymmetric_history()
                original_rows = copy.deepcopy(rows)
                outputs = [self.forecast(rows, variant, value)
                           for value in (2.0, 8.0, 16.0)]
                self.assertTrue(all(x["status"] == "RESEARCH_FORECAST" for x in outputs))
                self.assertEqual(len({tuple(x["probabilities"].items()) for x in outputs}), 3)
                self.assertEqual(
                    [x["research_parameters"]["prior_exposure"] for x in outputs],
                    [2.0, 8.0, 16.0])
                self.assertEqual(
                    outputs[1]["research_parameters"]["history_window_effect"],
                    "eligibility_only_for_pooled")
                self.assertTrue(all(not x["production_ready"] for x in outputs))
                self.assertEqual(rows, original_rows)

    def test_original_prior_eight_reproduces_pre_fix_candidate(self):
        rows = asymmetric_history()
        self.assertEqual(self.forecast(rows, "pooled", 8.0)["probabilities"],
                         {"H": 0.758223, "D": 0.147952, "A": 0.093825})
        self.assertEqual(self.forecast(rows, "time_decay_pooled", 8.0)["probabilities"],
                         {"H": 0.758061, "D": 0.148019, "A": 0.093920})

    def test_default_baseline_unchanged(self):
        rows = asymmetric_history()
        old = forecast_history(TARGET, rows, analysis_at_utc=ASOF, config=CONFIG)
        explicit = self.forecast(rows, "baseline", CONFIG["shrinkage"])
        self.assertEqual(old, explicit)
        self.assertNotIn("research_parameters", old)

    def test_robustness_grid_no_longer_compares_identical_shrinkages(self):
        rows = asymmetric_history()
        for variant in ("pooled", "time_decay_pooled"):
            with self.subTest(variant=variant):
                audit = audit_forecast_robustness(
                    TARGET, rows, analysis_at_utc=ASOF,
                    config={**CONFIG, "research_variant": variant})
                same_window = [x for x in audit["variants"] if x["window"] == 5]
                self.assertEqual([x["shrinkage"] for x in same_window],
                                 [4.0, 8.0, 16.0])
                self.assertEqual(len({tuple(x["probabilities"].items())
                                      for x in same_window}), 3)
                self.assertGreater(audit["probability_spans"]["H"], 0.0)
                self.assertFalse(audit["strong_direction_authorized"])

    def test_missing_history_stays_blocked(self):
        for variant in ("pooled", "time_decay_pooled"):
            result = self.forecast(history()[:2], variant, 8.0)
            self.assertEqual(result["status"], "BLOCKED_HISTORY_FORECAST")
            self.assertIsNone(result["probabilities"])


if __name__ == "__main__":
    unittest.main()
