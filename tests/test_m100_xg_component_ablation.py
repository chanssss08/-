import copy
from datetime import date, timedelta
import unittest

from model import score_matrix, from_score_matrix
from scripts.audit_m100_xg_component_ablation import (
    evaluate_component_ablation, probability_1x2, CANDIDATES
)


def fixtures(n=100):
    start = date(2024, 1, 1)
    rows = []
    for i in range(n):
        home = f"Team-{i%8}"
        away = f"Team-{(3*i+1)%8}"
        rows.append({
            "source": "Understat",
            "source_match_id": str(10000+i),
            "league": "sample_league",
            "season_start_year": 2024,
            "date": (start + timedelta(days=i)).isoformat(),
            "home_team": home, "away_team": away,
            "home_xg": 0.9+(i%4)*0.2, "away_xg": 0.8+(i%3)*0.15,
            "home_goals": i%3, "away_goals": (i+1)%3,
        })
    return rows


class ComponentAblationTests(unittest.TestCase):
    def test_recurrence_matches_existing_model_matrix(self):
        for h, a in ((1.4, 1.1), (0., 0.), (0.2, 2.7)):
            with self.subTest(means=(h, a)):
                computed = probability_1x2(h, a)
                reference = from_score_matrix(score_matrix(h, a, max_goals=30))["probabilities"]
                for side in "HDA":
                    self.assertAlmostEqual(computed[side], reference[side], places=5)

    def test_no_same_day_leakage(self):
        rows = fixtures(95)
        original = evaluate_component_ablation(rows, include_cases=True)
        comparison = rows[67]
        ref = next(x for x in original["cases"] if x["match_id"] == comparison["source_match_id"])
        added = {**rows[0], "source_match_id": "added-source-999",
                 "date": comparison["date"], "home_team": "Extra Home",
                 "away_team": "Extra Away", "home_xg": 8., "away_xg": 8.}
        edited = evaluate_component_ablation(rows+[added], include_cases=True)
        same = next(x for x in edited["cases"] if x["match_id"] == comparison["source_match_id"])
        self.assertEqual(ref["probabilities"], same["probabilities"])
        self.assertLess(ref["max_training_date"], comparison["date"])

    def test_outcomes_never_enter_forecast_probability(self):
        rows = fixtures()
        baseline = evaluate_component_ablation(rows, include_cases=True)
        changed = copy.deepcopy(rows)
        changed[70]["home_goals"], changed[70]["away_goals"] = 9, 0
        altered = evaluate_component_ablation(changed, include_cases=True)
        before = next(x for x in baseline["cases"] if x["match_id"] == rows[70]["source_match_id"])
        after = next(x for x in altered["cases"] if x["match_id"] == rows[70]["source_match_id"])
        self.assertEqual(before["probabilities"], after["probabilities"])

    def test_all_candidates_have_exact_same_scored_match_set(self):
        r = evaluate_component_ablation(fixtures(100))
        self.assertEqual(r["status"], "CALENDAR_ABLATION_DIAGNOSTIC_NOT_AUTHENTICATED")
        self.assertFalse(r["production_ready"])
        self.assertFalse(r["historical_availability_verified"])
        self.assertFalse(r["untouched_holdout_verified"])
        self.assertTrue(r["same_day_history_excluded"])
        self.assertTrue(r["same_fixture_pairing"])
        self.assertEqual(set(r["overall"]), set(CANDIDATES))
        self.assertGreater(r["evaluated_matches"], 0)
        self.assertEqual(
            {v["matches"] for v in r["overall"].values()}, {r["evaluated_matches"]}
        )
        self.assertEqual(r["model_market_blend_weight"], 0)
        self.assertEqual(r["model_lineup_weight"], 0)

    def test_duplicate_fixture_is_blocked(self):
        rows = fixtures()
        with self.assertRaises(ValueError):
            evaluate_component_ablation(rows+[copy.deepcopy(rows[0])])

    def test_duplicate_source_identifier_is_blocked(self):
        rows = fixtures()
        duplicate = copy.deepcopy(rows[1])
        duplicate["source_match_id"] = rows[0]["source_match_id"]
        with self.assertRaises(ValueError):
            evaluate_component_ablation(rows+[duplicate])

    def test_invalid_target_xg_is_blocked(self):
        for bad in (True, float("nan"), -1, None):
            with self.subTest(bad=bad):
                rows = fixtures(55)
                rows[0]["home_xg"] = bad
                with self.assertRaises(ValueError):
                    evaluate_component_ablation(rows)

    def test_output_without_cases_is_compact(self):
        result = evaluate_component_ablation(fixtures(95))
        self.assertNotIn("cases", result)
        self.assertEqual(sum(r["matches"] for r in result["by_league"]["sample_league"].values()) %
                         len(CANDIDATES), 0)


if __name__ == "__main__":
    unittest.main()
