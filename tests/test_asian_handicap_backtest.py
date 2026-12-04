import unittest

from scripts.backtest_asian_handicap import backtest, handicap_components, metrics, settle_handicap


class AsianHandicapBacktestTests(unittest.TestCase):
    def test_quarter_lines_split_to_adjacent_half_lines(self):
        self.assertEqual(handicap_components(-0.75), [-1.0, -0.5])
        self.assertEqual(handicap_components(0.25), [0.0, 0.5])
        self.assertEqual(handicap_components(-1.0), [-1.0])
        self.assertIsNone(handicap_components(0.3))
        self.assertIsNone(handicap_components(float("nan")))

    def test_full_win_loss_and_push(self):
        win = settle_handicap(2, 0, -0.5, 1.9, 2.0)
        loss = settle_handicap(0, 1, -0.5, 1.9, 2.0)
        push = settle_handicap(2, 1, -1.0, 1.9, 2.0)
        self.assertEqual(win["home_settlement"], "win")
        self.assertAlmostEqual(win["home_profit_per_unit"], 0.9)
        self.assertEqual(loss["home_settlement"], "loss")
        self.assertEqual(loss["home_profit_per_unit"], -1.0)
        self.assertEqual(push["home_settlement"], "push")
        self.assertEqual(push["home_profit_per_unit"], 0.0)

    def test_quarter_line_half_win_and_half_loss(self):
        home = settle_handicap(1, 0, -0.75, 2.0, 2.0)
        self.assertEqual(home["home_settlement"], "half_win")
        self.assertEqual(home["home_profit_per_unit"], 0.5)
        level = settle_handicap(0, 0, -0.25, 2.0, 2.0)
        self.assertEqual(level["home_settlement"], "half_loss")
        self.assertEqual(level["home_profit_per_unit"], -0.5)

    def test_backtest_joins_only_unique_valid_fixture(self):
        results = [{
            "match_id": "m1", "date": "2025-08-15", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Villarreal", "away_team": "Oviedo",
            "home_goals": 1, "away_goals": 0,
        }]
        odds = [{
            "odds_id": "o1", "date": "2025-08-15", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Villarreal", "away_team": "Oviedo",
            "odds_asian_handicap": {"line_home": -0.75, "home": 2.0, "away": 1.9, "source": "AvgAH"},
        }]
        report = backtest(results, odds)
        self.assertEqual(report["eligible_odds_rows"], 1)
        self.assertEqual(len(report["scored_rows"]), 1)
        self.assertEqual(report["scored_rows"][0]["home_settlement"], "half_win")
        self.assertEqual(report["scored_rows"][0]["join_method"], "exact_date")
        self.assertEqual(report["date_mismatch_join_count"], 0)
        self.assertEqual(metrics(report["scored_rows"])["matches"], 1)

    def test_identity_join_without_exact_date_is_explicitly_flagged(self):
        results = [{
            "match_id": "m2", "date": "2025-08-16", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Villarreal", "away_team": "Oviedo",
            "home_goals": 1, "away_goals": 0,
        }]
        odds = [{
            "odds_id": "o3", "date": "2025-08-15", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Villarreal", "away_team": "Oviedo",
            "odds_asian_handicap": {"line_home": -0.5, "home": 1.9, "away": 2.0, "source": "AvgAH"},
        }]
        report = backtest(results, odds)
        self.assertEqual(report["date_mismatch_join_count"], 1)
        self.assertEqual(report["scored_rows"][0]["join_method"], "identity_without_date")
        self.assertEqual(report["date_mismatch_join_sample"][0]["result_date"], "2025-08-16")

    def test_unmatched_fixture_is_not_force_matched(self):
        results = [{
            "match_id": "m1", "date": "2025-08-15", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Villarreal", "away_team": "Oviedo",
            "home_goals": 1, "away_goals": 0,
        }]
        odds = [{
            "odds_id": "o2", "date": "2025-08-15", "season": "2025-26",
            "league": "spain_la_liga", "home_team": "Real Madrid", "away_team": "Oviedo",
            "odds_asian_handicap": {"line_home": -0.5, "home": 1.9, "away": 2.0, "source": "AvgAH"},
        }]
        report = backtest(results, odds)
        self.assertEqual(report["scored_rows"], [])
        self.assertEqual(report["unmatched_odds_count"], 1)
        self.assertEqual(report["unmatched_odds_sample"][0]["home_team"], "Real Madrid")
        self.assertTrue(any(item["normalized_name"] == "real madrid" for item in report["unmatched_team_name_audit"]))


if __name__ == "__main__":
    unittest.main()
