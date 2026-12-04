"""P3.1 health: retrospective joint event scoring cannot reopen production."""
import unittest
import engine


class P31GoalShapeResearchHealthTests(unittest.TestCase):
    def test_original_source_replay_not_claimed_to_have_run(self):
        status = engine.health()
        p31 = status["research_goal_shape_reliability"]
        self.assertEqual(
            p31["status"],
            "P31_FOUR_CLASS_SCORE_RELIABILITY_CODE_NO_FULL_SOURCE_REPLAY")
        self.assertTrue(p31["proper_scoring_and_date_league_grouping_available"])
        self.assertFalse(p31["original_understat_45_gzip_python_source_replay_executed"])
        self.assertFalse(p31["original_3657_case_python_replay_executed"])
        self.assertFalse(p31["postmatch_8_match_weights_fitted"])
        self.assertFalse(p31["full_forward_pre_kickoff_source_authenticated"])
        self.assertFalse(p31["official_model_parameters_changed"])
        self.assertFalse(status["production_ready"])
        self.assertEqual(p31["selection_recommendation"], "NO_CALL")


if __name__ == "__main__":
    unittest.main()
