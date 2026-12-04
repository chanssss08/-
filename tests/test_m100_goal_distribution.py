"""M100 goal scorelines must expose tail mass and never force 2–3 goals."""
import math
import unittest

from m100_goal_distribution import audit_goal_distribution
from m100_engine import analyze
from test_m100_engine import envelope


class GoalTailResearchTests(unittest.TestCase):
    def test_zero_mean_is_a_legitimate_zero_zero_score(self):
        report = audit_goal_distribution(0, 0)
        self.assertEqual(report['exact_goals_0_to_3_and_4plus']['0'], 1)
        self.assertEqual(report['top_scorelines'][0]['score'], '0-0')
        self.assertEqual(report['probability_4plus_total'], 0)
        self.assertEqual(report['both_teams_to_score'], 0)

    def test_high_expected_total_cannot_be_forced_to_two_three_goal_bucket(self):
        report = audit_goal_distribution(3.5, 3.5)
        self.assertGreater(report['probability_4plus_total'], .85)
        self.assertLess(report['probability_2_or_3_total'], .20)
        self.assertEqual(report['selection_recommendation'], 'NO_CALL')

    def test_all_five_goal_buckets_add_to_one(self):
        for h,a in [(0,0),(0.3,0.1),(1.1,1.2),(1.7,1.5),(3.5,2.4),(8,8)]:
            with self.subTest(means=(h,a)):
                report = audit_goal_distribution(h,a)
                self.assertAlmostEqual(sum(report['exact_goals_0_to_3_and_4plus'].values()),1,places=6)
                self.assertAlmostEqual(
                    report['probability_4plus_total'],
                    report['exact_goals_0_to_3_and_4plus']['4+'],places=8)
                self.assertLessEqual(report['cumulative_top_scoreline_mass'],1.0)

    def test_half_goal_thresholds_are_complementary_and_monotonic(self):
        for home, away in [(0, 0), (0.2, 0.7), (1.5, 1.3), (5, 6), (8, 8)]:
            with self.subTest(means=(home, away)):
                result = audit_goal_distribution(home, away)
                lines = result["half_goal_line_probabilities"]
                self.assertEqual(list(lines), ["0.5", "1.5", "2.5", "3.5", "4.5"])
                previous = 1.0
                for pair in lines.values():
                    self.assertAlmostEqual(pair["over"] + pair["under"], 1.0, places=7)
                    self.assertLessEqual(pair["over"], previous + 1e-8)
                    previous = pair["over"]
                self.assertAlmostEqual(lines["3.5"]["under"],
                                       sum(result["exact_goals_0_to_3_and_4plus"][str(n)]
                                           for n in range(4)), places=7)
                self.assertEqual(result["selection_recommendation"], "NO_CALL")

    def test_original_score_matrix_preserves_extreme_eight_plus_tail(self):
        from m100_goal_tail_stress import audit_goal_tail_stress
        for home, away in ((0, 0), (1.2, 1.3), (2.5, 1.5), (6, 5)):
            with self.subTest(home=home, away=away):
                report = audit_goal_distribution(home, away)
                tail = report["extended_goal_tail_probability"]
                self.assertAlmostEqual(
                    report["probability_4plus_total"], tail["4+"], places=8)
                self.assertTrue(all(tail[f"{n}+"] + 1e-8 >= tail[f"{n+1}+"]
                                    for n in (4, 5, 6, 7)))
                reference = audit_goal_tail_stress(
                    home, away)["scenarios"]["independent_poisson_reference"]
                self.assertAlmostEqual(
                    tail["8+"],
                    reference["tail_probabilities"]["8plus"], places=7)

    def test_poisson_zero_probability_with_means_three(self):
        report = audit_goal_distribution(2,1)
        self.assertAlmostEqual(report['exact_goals_0_to_3_and_4plus']['0'],math.exp(-3),places=7)

    def test_scoreline_list_is_ranked_and_deterministic(self):
        first = audit_goal_distribution(1.2,1.4)
        second = audit_goal_distribution(1.2,1.4)
        self.assertEqual(first, second)
        self.assertEqual(len(first['top_scorelines']),8)
        probs = [x['probability'] for x in first['top_scorelines']]
        self.assertEqual(probs,sorted(probs,reverse=True))

    def test_invalid_means_and_count_rejected_not_guessed(self):
        for h,a in [(None,1),(float('nan'),1),(-1,0),(9,1),(True,1)]:
            with self.subTest(means=(h,a)), self.assertRaises(ValueError):
                audit_goal_distribution(h,a)
        with self.assertRaises(ValueError):
            audit_goal_distribution(1,1,score_count=0)

    def test_market_price_changes_do_not_change_goal_distribution(self):
        a = envelope()
        baseline = analyze(a)
        for quote in a['market_quotes']['1x2']:
            quote.update(home=1.1,draw=8,away=25)
        updated = analyze(a)
        self.assertEqual(baseline['goal_distribution_audit'], updated['goal_distribution_audit'])
        self.assertFalse(updated['goal_distribution_audit']['market_inputs_used'])
        self.assertFalse(updated['production_ready'])

    def test_blocked_history_has_no_scoreline_recommendation(self):
        report = analyze({"target": {}, "history": []})
        self.assertEqual(report['goal_distribution_audit']['status'],'NOT_AVAILABLE_RESEARCH_BLOCKED')
        self.assertNotIn('top_scorelines',report['goal_distribution_audit'])

    def test_bad_screenshot_identity_cannot_leak_scores(self):
        a = envelope()
        a['screenshot_match_card'] = {
            "match_code":"周六006","competition":"League",
            "home_team":"Home","away_team":"Away","screenshot_odds":1.3}
        report = analyze(a)
        self.assertEqual(report['status'],'BLOCKED_SCREENSHOT_FIXTURE_IDENTITY')
        self.assertNotIn('top_scorelines',report['goal_distribution_audit'])

    def test_diagnostics_never_modify_research_model_probability(self):
        data = envelope()
        report = analyze(data)
        self.assertEqual(report['research_forecast']['status'],'RESEARCH_FORECAST')
        self.assertEqual(report['goal_distribution_audit']['selection_recommendation'],'NO_CALL')
        self.assertFalse(report['goal_distribution_audit']['historical_calibration_verified'])
        self.assertFalse(report['goal_distribution_audit']['production_ready'])
        self.assertEqual(report['direction'],'NO_CALL')


if __name__ == '__main__':
    unittest.main()
