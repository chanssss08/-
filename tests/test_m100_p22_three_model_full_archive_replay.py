"""P2.2 synthetic regression tests; real full archive run is a separate gate."""
import copy
import unittest
from unittest.mock import patch

from scripts.m100_archive_challenger_benchmark import evaluate_archive
from scripts.m100_p22_goals_candidates import (
    prior_goals_proxy, estimate_prior_goals_only, blend_equal_goal_means,
)
from scripts.m100_p22_three_model_full_archive_replay import (
    LEAGUES, CANDIDATES, evaluate_same_fixture, run_original_source_verified,
)
from test_m100_archive_challenger_benchmark import synthetic


def five_leagues(n=160):
    all_rows = []
    for ix, league in enumerate(LEAGUES):
        for item in synthetic(n):
            record = copy.deepcopy(item)
            record["league"] = league
            record["source_match_id"] = str(int(record["source_match_id"]) + 100000*ix)
            all_rows.append(record)
    return all_rows


class P22ThreeModelResearchTests(unittest.TestCase):
    def test_proxy_never_overwrites_original_xg_input(self):
        original = {"match_id": "id", "date": "2022-01-01",
                    "home_goals": 2, "away_goals": 1,
                    "home_xg": 0.8, "away_xg": 3.1}
        saved = copy.deepcopy(original)
        proxy = prior_goals_proxy(original)
        self.assertEqual(proxy["home_xg"], 2.0)
        self.assertEqual(proxy["away_xg"], 1.0)
        self.assertEqual(original, saved)
        self.assertNotEqual(proxy["home_xg"], original["home_xg"])

    def test_bad_prior_goal_input_rejected_without_replacement(self):
        for home in (True, -1, 1.5, None, 51):
            with self.subTest(home=home), self.assertRaisesRegex(
                    ValueError, "invalid_prior_completed_score"):
                prior_goals_proxy({"match_id": "x", "date": "2022-01-01",
                                   "home_goals": home, "away_goals": 0})

    def test_blend_requires_two_independently_estimated_inputs(self):
        x = {"status": "ESTIMATED", "home": 1.4, "away": 0.6}
        y = {"status": "ESTIMATED", "home": 1.0, "away": 1.4}
        out = blend_equal_goal_means(x, y)
        self.assertEqual(out["status"], "ESTIMATED")
        self.assertAlmostEqual(out["home"], 1.2)
        self.assertAlmostEqual(out["away"], 1.0)
        self.assertAlmostEqual(sum(out["structural"]["probabilities"].values()), 1)
        self.assertFalse(out["coefficients_fitted"])
        self.assertFalse(out["production_ready"])
        bad = blend_equal_goal_means({"status": "BLOCKED"}, y)
        self.assertEqual(bad["status"], "BLOCKED")

    def test_fixed_hybrid_rejects_invalid_numbers(self):
        for value in (True, float("nan"), float("inf"), -0.5, 8.4):
            with self.subTest(value=value):
                self.assertEqual(blend_equal_goal_means(
                    {"status": "ESTIMATED", "home": value, "away": 1.0},
                    {"status": "ESTIMATED", "home": 0.5, "away": 1.0})["status"],
                    "BLOCKED")

    def test_three_candidates_use_exact_same_eligible_fixture_ids(self):
        r = evaluate_archive(
            synthetic(115), history_start="2022-01-01",
            evaluation_start="2022-03-10", evaluation_end="2022-04-20",
            max_evaluated=100, variants=CANDIDATES,
            capture_case_probabilities=True)
        self.assertEqual(r["selected_candidates_predeclared"], list(CANDIDATES))
        self.assertEqual(r["actual_compared_fixtures"], 42)
        self.assertTrue(r["candidate_goals_only_uses_actual_prior_90min_goals_not_xg"])
        self.assertTrue(r["fixed_blend_of_two_prior_goal_means_applied"])
        self.assertTrue(r["outcome_target_today_never_used_as_goal_feature"])
        for key in CANDIDATES:
            self.assertEqual(r["comparisons"][key]["matches"], 42)
        self.assertEqual(len(r["research_case_probabilities"]), 42)
        self.assertFalse(r["production_ready"])

    def test_results_of_last_fixture_cannot_enter_same_fixture_prediction(self):
        def research(rows):
            return evaluate_archive(
                rows, history_start="2022-01-01",
                evaluation_start="2022-03-10",
                evaluation_end="2022-04-20",
                max_evaluated=100, variants=CANDIDATES,
                capture_case_probabilities=True)["research_case_probabilities"]
        rows = synthetic(115)
        base = research(rows)
        last_date = base[-1]["date"]
        edited = copy.deepcopy(rows)
        last_row = next(x for x in edited if x["date"] == last_date)
        last_row.update(home_goals=9, away_goals=7,
                        home_xg=3.9, away_xg=0.1)
        new = research(edited)
        self.assertEqual(
            [x["forecast_probabilities_by_candidate"] for x in base],
            [x["forecast_probabilities_by_candidate"] for x in new])
        self.assertNotEqual(base[-1]["actual"], new[-1]["actual"])

    def test_future_extra_fixture_does_not_shift_prior_forecast(self):
        rows = synthetic(115)
        params = dict(history_start="2022-01-01",
                      evaluation_start="2022-03-10",
                      evaluation_end="2022-04-20",
                      max_evaluated=100, variants=CANDIDATES)
        before = evaluate_archive(rows, **params)
        changed = copy.deepcopy(rows)
        changed[-1]["home_goals"] = 15
        changed[-1]["away_goals"] = 14
        changed[-1]["home_xg"] = 5.0
        self.assertEqual(before, evaluate_archive(changed, **params))

    def test_full_five_league_census_and_1x2_multimarket_matched(self):
        rows = five_leagues(155)
        before = copy.deepcopy(rows)
        r = evaluate_same_fixture(rows, history_start="2022-01-01",
                                  evaluation_start="2022-03-10",
                                  evaluation_end="2022-05-15")
        self.assertEqual(r["status"],
                         "FIVE_LEAGUE_THREE_CANDIDATE_PAIRED_CALENDAR_RESEARCH_ONLY")
        self.assertEqual(r["original_fixtures_in_window"], 335)
        self.assertEqual(r["total_same_fixture_matched_forecasts"], 335)
        for candidate in CANDIDATES:
            self.assertEqual(
                r["pooled_proper_scores_and_direction_accuracy"][candidate]["matches"],
                r["total_same_fixture_matched_forecasts"])
        self.assertEqual(r["excluded_reconciled"], 0)
        self.assertEqual(set(r["by_league"]), set(LEAGUES))
        self.assertEqual(set(r["pooled_proper_scores_and_direction_accuracy"]),
                         set(CANDIDATES))
        self.assertTrue(r["same_fixture_and_prior_date_windows_for_all_candidates"])
        for league in LEAGUES:
            self.assertEqual(r["by_league"][league]["scored"], 67)
        for challenger in CANDIDATES[1:]:
            self.assertEqual(r["paired_day_block_uncertainty"][challenger]["fixtures"], 335)
        self.assertEqual(rows, before)
        self.assertFalse(r["forward_untouched_holdout_passed"])
        self.assertFalse(r["production_ready"])

    def test_reversed_file_order_yields_exact_same_research_scores(self):
        rows = five_leagues(155)
        config = dict(history_start="2022-01-01",
                      evaluation_start="2022-03-10",
                      evaluation_end="2022-05-15")
        a = evaluate_same_fixture(rows, **config)
        b = evaluate_same_fixture(list(reversed(rows)), **config)
        self.assertEqual(a, b)

    def test_incomplete_one_league_rejects_not_five_league_pass(self):
        rows = [r for r in five_leagues(155)
                if r["league"] != "france_ligue_1"]
        with self.assertRaisesRegex(ValueError, "partial_duplicated_capped"):
            evaluate_same_fixture(rows, history_start="2022-01-01",
                                  evaluation_start="2022-03-10",
                                  evaluation_end="2022-05-15")

    def test_only_a_full_45_body_archive_integrity_report_may_authorize_replay(self):
        bad = {
            "status": "LOCAL_XG_BYTES_AND_EXTRACTED_ROWS_MATCH_RESEARCH_ONLY",
            "imported_rows_verified_against_source_bodies": 14635,
            "complete_source_bodies_verified": 44,
            "source_identity_authenticated": False,
            "historical_prematch_availability_verified": False}
        with patch("scripts.m100_p22_three_model_full_archive_replay.verify_local_xg",
                   return_value=bad), self.assertRaisesRegex(
                   ValueError, "complete_45_original_source_body"):
            run_original_source_verified("not-a-real-data-directory")

    def test_identical_comparison_without_goals_candidate_still_works(self):
        rows = synthetic(110)
        a = evaluate_archive(rows, history_start="2022-01-01",
                             evaluation_start="2022-03-10",
                             evaluation_end="2022-04-20",
                             max_evaluated=100, variants=("baseline",))
        b = evaluate_archive(rows, history_start="2022-01-01",
                             evaluation_start="2022-03-10",
                             evaluation_end="2022-04-20",
                             max_evaluated=100, variants=CANDIDATES)
        self.assertEqual(a["comparisons"]["baseline"], b["comparisons"]["baseline"])
        self.assertEqual(a["evaluated_fixture_id_sha256"], b["evaluated_fixture_id_sha256"])


if __name__ == "__main__":
    unittest.main()
