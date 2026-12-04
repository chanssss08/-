"""Opt-in M100 goals_96 historical calibration: never change default or production."""
import copy
import unittest
from historical_model import forecast_history
from m100_engine import analyze
from test_historical_model import TARGET, ASOF, CONFIG, history
from test_m100_engine import envelope


class GoalMeanChallengerTests(unittest.TestCase):
    def forecast(self, rows=None, variant="baseline"):
        return forecast_history(
            TARGET, history() if rows is None else rows,
            analysis_at_utc=ASOF, config={**CONFIG, "research_variant": variant})

    def test_candidate_reduces_both_means_without_changing_baseline(self):
        original = self.forecast()
        candidate = self.forecast(variant="goals_96")
        self.assertEqual(original["status"], "RESEARCH_FORECAST")
        self.assertEqual(candidate["status"], "RESEARCH_FORECAST")
        self.assertNotIn("goal_mean_calibration", original)
        self.assertEqual(candidate["research_variant"], "goals_96")
        self.assertEqual(candidate["goal_mean_calibration"]["factor"], 0.96)
        for side in ("home", "away"):
            self.assertAlmostEqual(
                candidate["goal_forecast"][side], original["goal_forecast"][side] * 0.96)
        self.assertNotEqual(candidate["input_snapshot_sha256"],
                            original["input_snapshot_sha256"])
        self.assertAlmostEqual(sum(candidate["probabilities"].values()), 1.0)
        self.assertFalse(candidate["market_inputs_used"])
        self.assertFalse(candidate["lineup_adjustment_applied"])
        self.assertFalse(candidate["production_ready"])

    def test_ordinary_baseline_is_immutable_after_candidate(self):
        rows = history()
        before = self.forecast(rows)
        saved_rows = copy.deepcopy(rows)
        self.forecast(rows, variant="goals_96")
        after = self.forecast(rows)
        self.assertEqual(before, after)
        self.assertEqual(rows, saved_rows)

    def test_candidate_cannot_bypass_missing_history(self):
        blocked = self.forecast(history()[:2], variant="goals_96")
        self.assertEqual(blocked["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertIsNone(blocked["probabilities"])
        self.assertNotIn("goal_mean_calibration", blocked)

    def test_integrated_candidate_never_creates_market_or_bet_call(self):
        original = analyze(envelope())
        env = envelope()
        env["history_config"] = {**CONFIG, "research_variant": "goals_96"}
        result = analyze(env)
        self.assertEqual(result["status"], "RESEARCH_ANALYZED")
        self.assertEqual(result["research_forecast"]["research_variant"], "goals_96")
        self.assertEqual(original["research_forecast"]["research_variant"], "baseline")
        self.assertEqual(result["direction"], "NO_CALL")
        self.assertFalse(result["market_comparison"]["probability_blending_applied"])
        self.assertFalse(result["production_ready"])


if __name__ == "__main__":
    unittest.main()
