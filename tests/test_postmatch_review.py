import unittest
from review.postmatch_review import outcome, total_goals_band, review


class TestPostmatchReview(unittest.TestCase):
    def test_outcome(self):
        self.assertEqual(outcome(2, 1), "H")
        self.assertEqual(outcome(1, 1), "D")
        self.assertEqual(outcome(0, 2), "A")

    def test_total_bands(self):
        self.assertEqual(total_goals_band(0), "0-1")
        self.assertEqual(total_goals_band(1), "0-1")
        self.assertEqual(total_goals_band(2), "2-3")
        self.assertEqual(total_goals_band(4), "4+")

    def test_metrics_and_missing_predictions(self):
        rows = [
            {"predicted_1x2": "H", "actual_1x2": "H", "predicted_home_goals": 2,
             "predicted_away_goals": 1, "actual_home_goals": 2, "actual_away_goals": 1,
             "predicted_total_band": "2-3"},
            {"predicted_1x2": "A", "actual_1x2": "D", "predicted_home_goals": 1,
             "predicted_away_goals": 2, "actual_home_goals": 3, "actual_away_goals": 3,
             "predicted_total_band": "2-3"},
            {"actual_1x2": "H"}
        ]
        result = review(rows)
        self.assertEqual(result["matches_submitted"], 3)
        self.assertEqual(result["direction_evaluable"], 2)
        self.assertEqual(result["direction_hits"], 1)
        self.assertEqual(result["exact_score_hits"], 1)
        self.assertEqual(result["total_band_evaluable"], 2)
        self.assertEqual(result["total_band_hits"], 1)
        self.assertEqual(result["home_goals_mae"], 1.0)
        self.assertEqual(result["away_goals_mae"], 0.5)
        self.assertEqual(result["total_goals_mae"], 1.5)
        self.assertEqual(result["goal_difference_mae"], 0.5)
        self.assertEqual(result["mean_signed_total_goals_error"], -1.5)

    def test_invalid_boolean_scores_are_not_evaluated(self):
        result = review([{
            "predicted_home_goals": True, "predicted_away_goals": 0,
            "actual_home_goals": 1, "actual_away_goals": 0
        }])
        self.assertEqual(result["exact_score_evaluable"], 0)
        self.assertIsNone(result["total_goals_mae"])

    def test_empty(self):
        result = review([])
        self.assertIsNone(result["direction_accuracy"])
        self.assertEqual(result["direction_evaluable"], 0)
        self.assertIsNone(result["home_goals_mae"])
        self.assertIsNone(result["total_goals_mae"])


if __name__ == "__main__":
    unittest.main()
