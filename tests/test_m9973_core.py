import unittest
from model import analyze, devig, score_matrix, from_score_matrix, validate_1x2

class M9973CoreTests(unittest.TestCase):
    def test_devig_sums_to_one(self):
        self.assertAlmostEqual(sum(devig({"H": 2.0, "D": 3.5, "A": 4.0}).values()), 1.0, places=10)
    def test_partial_odds_rejected_without_xg(self):
        out = analyze({"odds_1x2": {"H": 1.8, "D": 3.5}})
        self.assertEqual(out["status"], "INSUFFICIENT_DATA")
        self.assertEqual(out["direction"], "NO_CALL")
    def test_missing_xg_not_fabricated(self):
        out = analyze({"odds_1x2": {"H": 2.0, "D": 3.4, "A": 4.0}})
        self.assertEqual(out["basis"], "de_vigged_market_only")
        self.assertIsNone(out["structural"])
        self.assertEqual(out["value_candidates"], [])
    def test_xg_generates_normalized_distribution(self):
        result = from_score_matrix(score_matrix(1.5, 1.0))
        self.assertAlmostEqual(sum(result["probabilities"].values()), 1.0, places=5)
        self.assertGreater(result["total_goals_over"]["2.5"], 0)
    def test_xg_range_guard(self):
        with self.assertRaises(ValueError):
            score_matrix(9, 1)
    def test_ou_requires_both_prices(self):
        out = analyze({"odds_1x2": {"H": 1.8, "D": 3.6, "A": 4.8},
                       "totals": {"2.5": {"over": 1.85}}})
        self.assertEqual(out["totals"]["lines"]["2.5"]["status"], "UNASSESSED")
    def test_market_weight_cap(self):
        out = analyze({"xg_home": 1.7, "xg_away": 0.9,
                       "odds_1x2": {"H": 1.9, "D": 3.5, "A": 4.5}})
        self.assertEqual(out["data_quality"]["market_blend_cap"], 0.25)
        self.assertTrue(out["structural"])
    def test_handicap_does_not_claim_cover_probability(self):
        out = analyze({"odds_1x2": {"H": 1.8, "D": 3.6, "A": 4.8},
                       "asian_handicap": {"line": -0.75, "home": 1.95, "away": 1.91}})
        self.assertEqual(out["asian_handicap"]["status"], "MARKET_ONLY_DIAGNOSTIC")
        self.assertIn("no handicap cover probability", out["asian_handicap"]["warning"])
    def test_nonfinite_odds_rejected(self):
        result, errors = validate_1x2({"H": 1.9, "D": 3.4, "A": float("nan")})
        self.assertIsNone(result)
        self.assertTrue(errors)
    def test_zero_xg_is_valid(self):
        self.assertAlmostEqual(sum(sum(row) for row in score_matrix(0, 1.0)), 1.0, places=8)
    def test_goal_rate_inputs_do_not_masquerade_as_observed_xg(self):
        out = analyze({
            "team_rates": {
                "home": {"home_scored_per_match": 1.8, "home_conceded_per_match": 0.9},
                "away": {"away_scored_per_match": 1.2, "away_conceded_per_match": 1.5},
            },
            "league_rates": {"home_goals_per_match": 1.5, "away_goals_per_match": 1.2},
            "odds_1x2": {"H": 1.9, "D": 3.5, "A": 4.5},
        })
        self.assertEqual(out["data_quality"]["xg_source"], "missing")
        self.assertFalse(out["data_quality"]["goal_rate_proxies_used_as_xg"])
        self.assertIsNone(out["structural"])
        self.assertEqual(out["basis"], "de_vigged_market_only")
    def test_missing_team_rates_do_not_create_xg(self):
        out = analyze({"odds_1x2": {"H": 2.0, "D": 3.4, "A": 4.0},
                       "team_rates": {"home": {"home_scored_per_match": 1.8}}})
        self.assertEqual(out["data_quality"]["xg_source"], "missing")
        self.assertIsNone(out["structural"])


    def test_history_rates_use_only_prior_results(self):
        from model import derive_xg_from_history
        history = []
        for day in range(1, 6):
            history.append({"date": f"2026-08-{day:02d}", "league": "L",
                "home_team": "Home", "away_team": f"A{day}", "home_goals": 2, "away_goals": 1})
            history.append({"date": f"2026-08-{day:02d}", "league": "L",
                "home_team": f"B{day}", "away_team": "Away", "home_goals": 1, "away_goals": 2})
        xg, audit = derive_xg_from_history({"fixture_date": "2026-08-10", "competition": "L",
            "home_team": "Home", "away_team": "Away", "historical_matches": history})
        self.assertIsNotNone(xg)  # legacy goal-rate diagnostic helper only
        self.assertTrue(audit["strictly_pre_fixture"])
        self.assertEqual(audit["eligible_prior_matches"], 10)

    def test_history_rates_reject_insufficient_samples(self):
        from model import derive_xg_from_history
        xg, audit = derive_xg_from_history({"fixture_date": "2026-08-10", "competition": "L",
            "home_team": "Home", "away_team": "Away", "historical_matches": []})
        self.assertIsNone(xg)
        self.assertEqual(audit["status"], "INSUFFICIENT_HISTORY")

    def test_analyze_labels_history_derived_xg(self):
        history = []
        for day in range(1, 6):
            history.append({"date": f"2026-08-{day:02d}", "league": "L",
                "home_team": "Home", "away_team": f"A{day}", "home_goals": 2, "away_goals": 1})
            history.append({"date": f"2026-08-{day:02d}", "league": "L",
                "home_team": f"B{day}", "away_team": "Away", "home_goals": 1, "away_goals": 2})
        out = analyze({"fixture_date": "2026-08-10", "competition": "L", "home_team": "Home",
            "away_team": "Away", "historical_matches": history,
            "odds_1x2": {"H": 2.0, "D": 3.4, "A": 4.0}})
        self.assertEqual(out["data_quality"]["xg_source"], "missing")
        self.assertFalse(out["data_quality"]["goal_rate_proxies_used_as_xg"])
        self.assertIsNone(out["structural"])
        self.assertEqual(out["basis"], "de_vigged_market_only")


    def test_history_rates_exclude_same_day_and_future(self):
        from model import derive_xg_from_history
        history = []
        for day in range(1, 6):
            history.append({"date": f"2026-08-{day:02d}", "league": "L",
                "home_team": "Home", "away_team": f"A{day}", "home_goals": 2, "away_goals": 1})
            history.append({"date": f"2026-08-{day:02d}", "league": "L",
                "home_team": f"B{day}", "away_team": "Away", "home_goals": 1, "away_goals": 2})
        history += [
            {"date": "2026-08-10", "league": "L", "home_team": "Home", "away_team": "SameDay",
             "home_goals": 9, "away_goals": 0},
            {"date": "2026-08-11", "league": "L", "home_team": "Home", "away_team": "Future",
             "home_goals": 9, "away_goals": 0},
        ]
        xg, audit = derive_xg_from_history({"fixture_date": "2026-08-10", "competition": "L",
            "home_team": "Home", "away_team": "Away", "historical_matches": history})
        self.assertIsNotNone(xg)
        self.assertEqual(audit["eligible_prior_matches"], 10)
        self.assertTrue(audit["strictly_pre_fixture"])

    def test_history_rates_scope_to_competition(self):
        from model import derive_xg_from_history
        history = []
        for day in range(1, 6):
            history.append({"date": f"2026-08-{day:02d}", "league": "L",
                "home_team": "Home", "away_team": f"A{day}", "home_goals": 2, "away_goals": 1})
            history.append({"date": f"2026-08-{day:02d}", "league": "L",
                "home_team": f"B{day}", "away_team": "Away", "home_goals": 1, "away_goals": 2})
        for day in range(1, 15):
            history.append({"date": f"2026-08-{day:02d}", "league": "Other",
                "home_team": f"X{day}", "away_team": f"Y{day}", "home_goals": 8, "away_goals": 0})
        xg, audit = derive_xg_from_history({"fixture_date": "2026-08-10", "competition": "L",
            "home_team": "Home", "away_team": "Away", "historical_matches": history})
        self.assertIsNotNone(xg)
        self.assertEqual(audit["eligible_prior_matches"], 10)


    def test_input_quality_marks_market_only_as_partial_without_fabricating_xg(self):
        from model import assess_input_quality
        quality = assess_input_quality({"home_team": "Home", "away_team": "Away",
            "odds_1x2": {"H": 2.0, "D": 3.4, "A": 4.0}})
        self.assertEqual(quality["status"], "PARTIAL")
        self.assertEqual(quality["team_data_status"], "PARTIAL")
        self.assertFalse(quality["evidence"]["verified_explicit_xg"])
        self.assertIn("verified_xg", quality["missing"])
        self.assertTrue(quality["no_imputation"])

    def test_input_quality_ready_requires_both_xg_and_complete_odds(self):
        from model import assess_input_quality
        quality = assess_input_quality({"home_team": "Home", "away_team": "Away",
            "competition": "L", "fixture_date": "2026-08-10",
            "xg_home": 1.4, "xg_away": 0.9,
            "odds_1x2": {"H": 2.0, "D": 3.4, "A": 4.0},
            "lineups": ["provided"], "injuries": ["provided"],
            "totals": {"2.5": {"over": 1.9, "under": 1.9}},
            "asian_handicap": {"line": -0.25, "home": 1.9, "away": 1.9}, "historical_matches": []})
        self.assertEqual(quality["status"], "COMPLETE_UNVERIFIED")
        self.assertEqual(quality["team_data_status"], "PROVIDED_UNVERIFIED")
        self.assertFalse(quality["evidence"]["verified_explicit_xg"])
        self.assertEqual(quality["missing"], [])

    def test_input_quality_rejects_missing_team_identity(self):
        from model import assess_input_quality
        quality = assess_input_quality({"xg_home": 1.4, "xg_away": 0.9})
        self.assertEqual(quality["status"], "PARTIAL")
        self.assertEqual(quality["team_data_status"], "INSUFFICIENT_DATA")
        self.assertIn("home_team", quality["missing"])
        self.assertIn("away_team", quality["missing"])

    def test_recent_goal_features_use_only_prior_matches(self):
        from model import derive_recent_goal_features
        history = []
        for i in range(1, 6):
            history.append({"date": f"2026-08-{i:02d}", "league": "L",
                "home_team": "Home", "away_team": f"Rival{i}",
                "home_goals": 2, "away_goals": 0})
            history.append({"date": f"2026-08-{i:02d}", "league": "L",
                "home_team": f"Rival{i}", "away_team": "Away",
                "home_goals": 1, "away_goals": 1})
        history.extend([
            {"date": "2026-09-10", "league": "L", "home_team": "Home",
             "away_team": "Future", "home_goals": 9, "away_goals": 0},
            {"date": "2026-09-11", "league": "OTHER", "home_team": "Away",
             "away_team": "Other", "home_goals": 0, "away_goals": 9},
        ])
        result = derive_recent_goal_features({"fixture_date": "2026-09-10",
            "competition": "L", "home_team": "Home", "away_team": "Away",
            "historical_matches": history})
        self.assertEqual(result["status"], "ASSESSED")
        self.assertTrue(result["strictly_pre_fixture"])
        self.assertEqual(result["eligible_history_rows"], 10)
        self.assertEqual(result["home_team"]["all_venues"]["last5"]["scored"], 2.0)
        self.assertEqual(result["away_team"]["all_venues"]["last5"]["scored"], 1.0)
        self.assertFalse(result["prediction_adjustment_applied"])

    def test_recent_goal_features_partial_when_sample_small(self):
        from model import derive_recent_goal_features
        result = derive_recent_goal_features({"fixture_date": "2026-09-10",
            "competition": "L", "home_team": "Home", "away_team": "Away",
            "historical_matches": [{"date": "2026-09-01", "league": "L",
                "home_team": "Home", "away_team": "Away",
                "home_goals": 1, "away_goals": 0}]})
        self.assertEqual(result["status"], "PARTIAL")
        self.assertEqual(result["home_team"]["all_venues"]["available_samples"], 1)
        self.assertEqual(result["away_team"]["all_venues"]["available_samples"], 1)

if __name__ == "__main__":
    unittest.main()
