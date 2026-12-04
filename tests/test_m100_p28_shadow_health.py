"""P2.8 release honesty: code available does not mean fitted live model."""
import unittest
import engine


class P28ShadowHealthTests(unittest.TestCase):
    def test_health_reports_unverified_shadow_not_a_production_update(self):
        value = engine.health()["research_1x2_shadow_calibration"]
        self.assertEqual(value["status"],
                         "P28_CODE_AVAILABLE_FULL_45_SOURCE_PYTHON_REPLAY_UNVERIFIED")
        self.assertEqual(value["train_period"], "2024_25")
        self.assertEqual(value["validation_period"], "2025_26")
        self.assertEqual(len(value["three_candidate_models"]), 3)
        self.assertFalse(value["official_predictions_recalibrated"])
        self.assertFalse(value["shadow_1x2_coherent_with_goals_and_asian"])
        self.assertFalse(value["actual_original_archive_python_replay_verified"])
        self.assertFalse(value["genuine_uninspected_forward_holdout_passed"])
        self.assertFalse(value["any_betting_direction_authorized"])
        self.assertFalse(value["production_ready"])
        self.assertFalse(engine.health()["production_ready"])


if __name__ == "__main__":
    unittest.main()
