"""M100 P3.0 health must not imply predictive accuracy or trained weights."""
import unittest
import engine


class P30GoalShapeHealthTests(unittest.TestCase):
    def test_goal_shape_review_is_diagnostic_not_production_reweighting(self):
        health = engine.health()
        value = health["research_goal_shape_diagnostics"]
        self.assertEqual(
            value["status"],
            "P30_ONE_SCORE_MATRIX_GOAL_SHAPE_DIAGNOSTIC_CODE_AVAILABLE")
        self.assertEqual(value["eight_reviewed_2026_11_16_matches_one_sided_3plus"], 4)
        self.assertFalse(value["postmatch_sample_used_for_probability_reweighting"])
        self.assertFalse(value["actual_historical_3657_case_replay_completed"])
        self.assertFalse(value["full_private_repository_integration_tests_completed"])
        self.assertFalse(value["model_parameters_or_goal_means_modified"])
        self.assertFalse(value["bookmaker_quotes_or_lineups_used"])
        self.assertFalse(value["prediction_or_bet_authorized"])
        self.assertEqual(value["selection_recommendation"], "NO_CALL")
        self.assertFalse(health["production_ready"])


if __name__ == "__main__":
    unittest.main()
