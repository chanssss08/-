"""P2.9 health: code-ready coherent matrix gate is not a verified live model."""
import unittest
import engine


class P29JointMarketHealthTests(unittest.TestCase):
    def test_joint_market_replay_is_not_advertised_as_production(self):
        health = engine.health()
        value = health["research_joint_market_score_matrix"]
        self.assertEqual(
            value["status"],
            "P29_SOURCE_GATED_COHERENT_SCORE_MATRIX_CODE_NOT_FULLY_REPLAYED")
        self.assertEqual(len(value["recomputed_markets_from_same_matrix"]), 5)
        self.assertEqual(value["fixed_home_asian_lines"], [-1., -.25, .25, 1.])
        self.assertFalse(value["original_source_body_full_python_replay_confirmed"])
        self.assertFalse(value["historical_3657_case_joint_scoring_confirmed"])
        self.assertFalse(value["formal_model_weights_or_coefficients_changed"])
        self.assertFalse(value["independent_future_holdout_verified"])
        self.assertFalse(value["production_ready"])
        self.assertFalse(health["production_ready"])


if __name__ == "__main__":
    unittest.main()
