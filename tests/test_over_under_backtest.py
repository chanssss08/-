import unittest

from scripts.backtest_over_under import backtest, binary_metrics, over_under_probabilities


class OverUnderBacktestTests(unittest.TestCase):
    def test_de_vigs_two_way_market(self):
        probs = over_under_probabilities({"over_2_5": 1.8, "under_2_5": 2.0})
        self.assertAlmostEqual(probs["over"] + probs["under"], 1.0, places=12)
        self.assertGreater(probs["over"], probs["under"])

    def test_rejects_invalid_two_way_prices(self):
        self.assertIsNone(over_under_probabilities({"over_2_5": 1.0, "under_2_5": 2.0}))
        self.assertIsNone(over_under_probabilities({"over_2_5": 1.8, "under_2_5": None}))

    def test_backtest_scores_only_unique_fixture_with_valid_score(self):
        results = [{
            "match_id": "m1", "date": "2025-08-15", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Villarreal", "away_team": "Oviedo",
            "home_goals": 2, "away_goals": 1, "result": "H",
        }]
        odds = [{
            "odds_id": "o1", "date": "2025-08-15", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Villarreal", "away_team": "Oviedo",
            "odds_over_under_2_5": {"over_2_5": 1.9, "under_2_5": 1.9, "source": "Avg"},
        }]
        report = backtest(results, odds)
        self.assertEqual(report["eligible_odds_rows"], 1)
        self.assertEqual(len(report["scored_rows"]), 1)
        self.assertTrue(report["scored_rows"][0]["actual_over"])
        self.assertEqual(binary_metrics(report["scored_rows"])["matches"], 1)


    def test_identity_join_without_exact_date_is_explicitly_flagged(self):
        results = [{
            "match_id": "m2", "date": "2025-08-16", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Villarreal", "away_team": "Oviedo",
            "home_goals": 1, "away_goals": 0, "result": "H",
        }]
        odds = [{
            "odds_id": "o3", "date": "2025-08-15", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Villarreal", "away_team": "Oviedo",
            "odds_over_under_2_5": {"over_2_5": 1.9, "under_2_5": 1.9, "source": "Avg"},
        }]
        report = backtest(results, odds)
        self.assertEqual(report["date_mismatch_join_count"], 1)
        self.assertEqual(report["scored_rows"][0]["join_method"], "identity_without_date")
        self.assertEqual(report["date_mismatch_join_sample"][0]["result_date"], "2025-08-16")

    def test_unmatched_fixture_is_not_force_matched(self):
        results = [{
            "match_id": "m1", "date": "2025-08-15", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Villarreal", "away_team": "Oviedo",
            "home_goals": 2, "away_goals": 1, "result": "H",
        }]
        odds = [{
            "odds_id": "o2", "date": "2025-08-15", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Real Madrid", "away_team": "Oviedo",
            "odds_over_under_2_5": {"over_2_5": 1.9, "under_2_5": 1.9},
        }]
        report = backtest(results, odds)
        self.assertEqual(len(report["scored_rows"]), 0)
        self.assertEqual(report["unmatched_odds_count"], 1)


if __name__ == "__main__":
    unittest.main()
