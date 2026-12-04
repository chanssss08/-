import copy
import unittest
from scripts.evaluate_m100_calendar import evaluate, CANDIDATES
from test_m100_calendar import sample


class DynamicResearchTests(unittest.TestCase):
    def test_same_target_poison_does_not_change_forecast(self):
        for candidate in CANDIDATES[1:]:
            rows, outcomes = sample()
            original = evaluate(rows, outcomes, candidate=candidate)["cases"][0]
            next(r for r in rows if r["match_id"] == original["match_id"])["home_xg"] = 20
            result = evaluate(rows, outcomes, candidate=candidate)["cases"][0]
            self.assertEqual(original["model"], result["model"])
            self.assertAlmostEqual(sum(result["model"].values()), 1)

    def test_history_order_invariance_and_input_preservation(self):
        rows, outcomes = sample()
        saved = copy.deepcopy(rows)
        a = evaluate(rows, outcomes, candidate="time_decay_opponent")
        b = evaluate(list(reversed(rows)), list(reversed(outcomes)), candidate="time_decay_opponent")
        self.assertEqual(a["cases"], b["cases"])
        self.assertEqual(rows, saved)
        self.assertFalse(a["untouched_holdout"])

    def test_invalid_candidate_is_rejected(self):
        rows, outcomes = sample()
        with self.assertRaises(ValueError):
            evaluate(rows, outcomes, candidate="best_fit_from_outcomes")
