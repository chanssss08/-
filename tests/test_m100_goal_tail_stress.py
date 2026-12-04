"""M100 goal-total tail stress: all math local, no live data or CI required."""
import copy
import math
import unittest

from m100_goal_tail_stress import (
    audit_goal_tail_stress, total_goal_distribution, shared_tempo_score_matrix)
from m100_engine import analyze
from test_m100_engine import envelope


class TailStressResearchTests(unittest.TestCase):
    def test_zero_mean_does_not_create_phantom_goal_tails(self):
        for dispersion in (0, .1, .2):
            with self.subTest(d=dispersion):
                v = total_goal_distribution(0, tempo_dispersion=dispersion)
                self.assertEqual(v["exact_0_through_7"]["0"], 1)
                self.assertEqual(v["probability_4plus"], 0)
                self.assertEqual(v["tail_probabilities"]["8plus"], 0)

    def test_exact_total_mass_and_nested_score_tails(self):
        for total in (0, .5, 2.5, 3, 7, 16):
            for dispersion in (0, .1, .2):
                with self.subTest(total=total, d=dispersion):
                    item = total_goal_distribution(total, tempo_dispersion=dispersion)
                    self.assertAlmostEqual(
                        sum(item["exact_0_through_7"].values())
                        + item["tail_probabilities"]["8plus"], 1, places=8)
                    self.assertAlmostEqual(
                        item["probability_0_or_1"] + item["probability_2_or_3"]
                        + item["probability_4plus"], 1, places=8)
                    for i in range(4, 8):
                        self.assertGreaterEqual(
                            item["tail_probabilities"][f"{i}plus"] + 1e-8,
                            item["tail_probabilities"][f"{i+1}plus"])
                    over = [x["over"] for x in
                            item["half_goal_line_probabilities"].values()]
                    self.assertTrue(all(over[i] + 1e-8 >= over[i+1]
                                        for i in range(len(over)-1)))

    def test_original_poisson_limit_is_exact(self):
        r = total_goal_distribution(3)
        self.assertAlmostEqual(r["exact_0_through_7"]["0"], math.exp(-3), places=9)
        self.assertAlmostEqual(r["exact_0_through_7"]["1"], 3*math.exp(-3), places=9)

    def test_six_and_eight_plus_are_explicit_and_not_force_increased(self):
        mid = audit_goal_tail_stress(1.25, 1.25)
        self.assertGreater(
            mid["scenario_minus_poisson_reference_probability"]
               ["shared_tempo_d0_20"]["eight_plus_probability_delta"], 0)
        high = audit_goal_tail_stress(3, 2)
        self.assertLess(
            high["scenario_minus_poisson_reference_probability"]
                ["shared_tempo_d0_20"]["four_plus_probability_delta"], 0)
        self.assertFalse(mid["proven_forward_accuracy_or_improvement"])
        self.assertFalse(mid["production_ready"])

    def test_same_total_mean_preserves_total_stress(self):
        first = audit_goal_tail_stress(1.5, 1.0)
        second = audit_goal_tail_stress(1.0, 1.5)
        self.assertEqual(first["scenarios"], second["scenarios"])
        self.assertEqual(first["selection_recommendation"], "NO_CALL")

    def test_impossible_inputs_are_rejected_without_fake_average(self):
        for value in (None, True, -1, float("nan"), float("inf"), 17):
            with self.subTest(total=value), self.assertRaises(ValueError):
                total_goal_distribution(value)
        for value in (None, True, -.1, float("nan"), .5):
            with self.subTest(dispersion=value), self.assertRaises(ValueError):
                total_goal_distribution(2, tempo_dispersion=value)
        for h, a in ((9, 1), (1, None), (-1, 2), (True, 2)):
            with self.subTest(means=(h, a)), self.assertRaises(ValueError):
                audit_goal_tail_stress(h, a)

    def test_engine_retains_original_research_forecast_and_market_independence(self):
        original = envelope()
        independent = copy.deepcopy(original)
        before = analyze(original)
        self.assertEqual(before["status"], "RESEARCH_ANALYZED")
        self.assertEqual(original, independent)
        stress = before["goal_tail_stress_audit"]
        self.assertTrue(stress["poisson_reference_matches_selected_score_matrix"])
        self.assertEqual(stress["status"],
                         "UNFITTED_GOAL_TOTAL_TAIL_SENSITIVITY_RESEARCH_ONLY")
        self.assertAlmostEqual(
            stress["scenarios"]["independent_poisson_reference"]["probability_4plus"],
            before["goal_distribution_audit"]["probability_4plus_total"],
            places=7)
        for row in independent["market_quotes"]["1x2"]:
            row.update(home=1.1, draw=8, away=20)
        after = analyze(independent)
        self.assertEqual(stress, after["goal_tail_stress_audit"])
        self.assertEqual(before["research_forecast"], after["research_forecast"])
        self.assertEqual(after["direction"], "NO_CALL")
        self.assertFalse(after["production_ready"])

    def test_dc_low_score_model_not_mislabeled_independent_poisson(self):
        data = envelope()
        data["history_config"] = {
            **data["history_config"],
            "research_variant": "time_decay_pooled_dc"}
        report = analyze(data)
        self.assertEqual(report["status"], "RESEARCH_ANALYZED")
        self.assertFalse(report["goal_tail_stress_audit"][
            "poisson_reference_matches_selected_score_matrix"])
        self.assertEqual(report["goal_tail_stress_audit"][
            "selected_model_variant"], "time_decay_pooled_dc")
        self.assertFalse(report["production_ready"])

    def test_shared_tempo_joint_score_matrix_matches_exact_total_goals(self):
        for home, away in ((0, 0), (1.3, 1.4), (2, 1), (3, 2)):
            for d in (0.1, 0.2):
                with self.subTest(means=(home, away), dispersion=d):
                    matrix = shared_tempo_score_matrix(
                        home, away, tempo_dispersion=d)
                    self.assertEqual(len(matrix), 31)
                    self.assertAlmostEqual(
                        sum(sum(row) for row in matrix), 1, places=9)
                    self.assertAlmostEqual(
                        sum(h * sum(row) for h, row in enumerate(matrix)),
                        home, places=6)
                    self.assertAlmostEqual(
                        sum(a * p for row in matrix
                            for a, p in enumerate(row)), away, places=6)
                    expected = total_goal_distribution(
                        home + away, tempo_dispersion=d)
                    for cutoff in (4, 5, 6, 7, 8):
                        mass = sum(p for h, row in enumerate(matrix)
                                   for a, p in enumerate(row)
                                   if h + a >= cutoff)
                        self.assertAlmostEqual(
                            mass, expected["tail_probabilities"][
                                str(cutoff) + "plus"], places=7)

    def test_shared_tempo_leaves_means_but_changes_draw_probability(self):
        from model import score_matrix, from_score_matrix
        from m100_multimarket_score_audit import grade_score_matrix
        home, away = 1.5, 1.2
        poisson = score_matrix(home, away, max_goals=30)
        changed = shared_tempo_score_matrix(
            home, away, tempo_dispersion=.2)
        p = from_score_matrix(poisson)["probabilities"]
        q = from_score_matrix(changed)["probabilities"]
        self.assertNotEqual(p, q)
        self.assertAlmostEqual(sum(q.values()), 1, places=6)
        before = grade_score_matrix(poisson, 2, 1)
        after = grade_score_matrix(changed, 2, 1)
        self.assertNotEqual(before["scoreline_log_loss"],
                            after["scoreline_log_loss"])
        self.assertFalse(audit_goal_tail_stress(home, away)[
            "proven_forward_accuracy_or_improvement"])

    def test_shared_tempo_excess_grid_tail_rejected_not_renormalized(self):
        with self.assertRaisesRegex(
                ValueError, "shared_tempo_unrepresented_31x31_score_tail"):
            shared_tempo_score_matrix(8, 8, tempo_dispersion=.2)
        for wrong in (None, 0, .05, .4, float("nan"), True):
            with self.subTest(d=wrong), self.assertRaises(ValueError):
                shared_tempo_score_matrix(1, 1, tempo_dispersion=wrong)
        with self.assertRaisesRegex(ValueError, "30_goal_grid_required"):
            shared_tempo_score_matrix(1, 1, tempo_dispersion=.1,
                                      max_goals=10)

    def test_missing_xg_blocks_tail_stress_without_fake_tail(self):
        blocked = analyze({"target": {}, "history": []})
        self.assertEqual(
            blocked["goal_tail_stress_audit"]["status"],
            "NOT_AVAILABLE_RESEARCH_BLOCKED")
        self.assertNotIn("scenarios", blocked["goal_tail_stress_audit"])
        self.assertFalse(blocked["production_ready"])

    def test_screenshot_fixture_mismatch_cannot_leak_goal_tails(self):
        data = envelope()
        data["screenshot_match_card"] = {
            "match_code": "周六006", "competition": "League",
            "home_team": "Home", "away_team": "Away", "screenshot_odds": 1.3}
        blocked = analyze(data)
        self.assertEqual(blocked["status"], "BLOCKED_SCREENSHOT_FIXTURE_IDENTITY")
        self.assertNotIn("scenarios", blocked["goal_tail_stress_audit"])


if __name__ == "__main__":
    unittest.main()
