"""Measured-xG opponent-strength candidate: opt-in, not a fake accuracy upgrade."""
import copy
import unittest

from historical_model import forecast_history
from m100_engine import analyze
from test_historical_model import TARGET, ASOF, CONFIG, history
from test_m100_engine import envelope


def candidate(rows=None, *, variant="time_decay_opponent_pooled"):
    return forecast_history(
        TARGET, history() if rows is None else rows,
        analysis_at_utc=ASOF,
        config={**CONFIG, "research_variant": variant})


class OpponentStrengthCandidateTests(unittest.TestCase):
    def test_measured_opponent_adjustment_is_explicitly_opt_in(self):
        before = candidate(variant="baseline")
        after = candidate()
        self.assertEqual(before["status"], "RESEARCH_FORECAST")
        self.assertEqual(after["status"], "RESEARCH_FORECAST")
        self.assertFalse(before["opponent_strength_adjustment_applied"])
        self.assertTrue(after["opponent_strength_adjustment_applied"])
        self.assertTrue(after["opponent_adjustment_still_requires_independent_validation"])
        self.assertTrue(after["research_parameters"]["pooling"])
        self.assertTrue(after["rates"]["opponent_adjustment"])
        self.assertEqual(after["research_variant"], "time_decay_opponent_pooled")
        self.assertAlmostEqual(sum(after["probabilities"].values()), 1.0, places=5)
        self.assertFalse(after["market_inputs_used"])
        self.assertFalse(after["production_ready"])

    def test_history_source_order_and_no_caller_mutation(self):
        rows = history()
        rows[0]["home_xg"] = 3.5
        rows[1]["home_xg"] = 0.5
        rows[2]["home_xg"] = 2.7
        rows[3]["away_xg"] = 1.8
        frozen = copy.deepcopy(rows)
        x = candidate(rows)
        y = candidate(list(reversed(rows)))
        self.assertEqual(x["status"], "RESEARCH_FORECAST")
        self.assertEqual(x["probabilities"], y["probabilities"])
        self.assertEqual(x["input_snapshot_sha256"], y["input_snapshot_sha256"])
        self.assertEqual(rows, frozen)
        self.assertLess(x["rates"]["last_parameter_change"], 0.001)

    def test_timestamps_and_unavailable_history_cannot_leak(self):
        original = candidate()
        rows = history()
        rows.append({**rows[0], "match_id": "late",
                     "date": "2026-10-15", "home_xg": 9.5,
                     "available_at_utc": "2026-10-22T10:00:00Z"})
        late = candidate(rows)
        self.assertEqual(late["probabilities"], original["probabilities"])
        self.assertEqual(late["excluded"]["not_available_at_cutoff"], 1)
        rows[-1]["available_at_utc"] = "2026-10-19T10:00:00Z"
        rows[-1]["home_xg"] = float("nan")
        blocked = candidate(rows)
        self.assertEqual(blocked["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertIsNone(blocked["probabilities"])

    def test_under_observed_fixture_is_not_imputed(self):
        blocked = candidate(history()[:2])
        self.assertEqual(blocked["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertIn("insufficient_prior_history", blocked["issues"])

    def test_engine_does_not_promote_experimental_strength_to_a_bet(self):
        data = envelope()
        data["history_config"] = {
            **data["history_config"],
            "research_variant": "time_decay_opponent_pooled"}
        before = copy.deepcopy(data)
        report = analyze(data)
        self.assertEqual(data, before)
        self.assertEqual(report["status"], "RESEARCH_ANALYZED")
        self.assertEqual(report["direction"], "NO_CALL")
        self.assertEqual(report["research_forecast"]["research_variant"],
                         "time_decay_opponent_pooled")
        self.assertTrue(report["research_forecast"]["opponent_strength_adjustment_applied"])
        self.assertFalse(report["production_ready"])
        robustness = report["forecast_robustness_audit"]
        self.assertEqual(robustness["research_variant"],
                         "time_decay_opponent_pooled")
        self.assertTrue(robustness["opponent_adjustment_applied"])
        self.assertTrue(robustness["pooled_window_is_history_eligibility_only"])
        self.assertNotIn("opponent_adjustment", robustness["factors_not_applied"])
        self.assertFalse(robustness["strong_direction_authorized"])

    def test_unrecognized_variant_is_never_silently_used(self):
        bad = candidate(variant="opponent_strength_100_percent")
        self.assertEqual(bad["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertIn("unsupported_research_variant", bad["issues"])


if __name__ == "__main__":
    unittest.main()
