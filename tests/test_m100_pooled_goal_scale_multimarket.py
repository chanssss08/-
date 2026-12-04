"""Goal-scale research candidate and multi-market evidence gate.

Retrospective score improvements never constitute authenticated forward ROI.
"""
import copy
import unittest

from historical_model import forecast_history
from m100_engine import analyze
from model import score_matrix, from_score_matrix
from m100_multimarket_score_audit import grade_score_matrix
from m100_research_line_projection import market_free_line_projection
from scripts.m100_archive_challenger_benchmark import evaluate_archive, VARIANTS
from test_historical_model import TARGET, ASOF, CONFIG, history
from test_m100_engine import envelope
from test_m100_archive_challenger_benchmark import synthetic

GOAL_VARIANT = "time_decay_pooled_goals_94"


class PooledGoalScaleResearchTests(unittest.TestCase):
    def test_candidate_only_changes_means_and_distribution(self):
        rows = history()
        original = copy.deepcopy(rows)
        cfg = {**CONFIG, "research_variant": "time_decay_pooled", "shrinkage": 2.0}
        p = forecast_history(TARGET, rows, analysis_at_utc=ASOF, config=cfg)
        q = forecast_history(TARGET, rows, analysis_at_utc=ASOF,
                             config={**cfg, "research_variant": GOAL_VARIANT})
        self.assertEqual(p["status"], "RESEARCH_FORECAST")
        self.assertEqual(q["status"], "RESEARCH_FORECAST")
        self.assertAlmostEqual(q["goal_forecast"]["home"], p["goal_forecast"]["home"] * .94)
        self.assertAlmostEqual(q["goal_forecast"]["away"], p["goal_forecast"]["away"] * .94)
        self.assertEqual(q["goal_mean_calibration"]["factor"], .94)
        self.assertEqual(q["structural"], from_score_matrix(score_matrix(
            q["goal_forecast"]["home"], q["goal_forecast"]["away"], max_goals=30)))
        self.assertNotEqual(q["input_snapshot_sha256"], p["input_snapshot_sha256"])
        self.assertEqual(rows, original)
        self.assertFalse(q["production_ready"])
        self.assertFalse(q["lineup_adjustment_applied"])

    def test_engine_full_probability_consistency_and_no_call(self):
        data = envelope()
        data["history_config"] = {**CONFIG, "research_variant": GOAL_VARIANT, "shrinkage": 2.0}
        report = analyze(data)
        self.assertEqual(report["status"], "RESEARCH_ANALYZED")
        self.assertEqual(report["direction"], "NO_CALL")
        self.assertFalse(report["production_ready"])
        means = report["research_forecast"]["goal_forecast"]
        matrix = score_matrix(means["home"], means["away"], max_goals=30)
        self.assertEqual(from_score_matrix(matrix), report["research_forecast"]["structural"])
        self.assertAlmostEqual(
            report["goal_distribution_audit"]["probability_4plus_total"],
            sum(x for h, row in enumerate(matrix) for a, x in enumerate(row) if h+a>=4),
            places=8)
        expect = market_free_line_projection(means["home"], means["away"])
        self.assertEqual(report["odds_free_line_projection"]["totals"], expect["totals"])
        self.assertEqual(report["odds_free_line_projection"]["asian_handicap_home_line"],
                         expect["asian_handicap_home_line"])
        robustness = report["forecast_robustness_audit"]
        self.assertEqual(robustness["research_variant"], GOAL_VARIANT)
        self.assertEqual(robustness["applied_goal_mean_factor"], .94)
        self.assertTrue(robustness["time_decay_applied"])
        self.assertFalse(robustness["low_score_dependency_applied"])

    def test_scores_and_btts_are_actual_proper_scores(self):
        matrix = score_matrix(1.0, 1.0, max_goals=30)
        metrics = grade_score_matrix(matrix, 0, 0)
        self.assertAlmostEqual(metrics["scoreline_log_loss"], 2.0, places=7)
        self.assertEqual(metrics["observed_draw"], 1)
        self.assertAlmostEqual(metrics["predicted_draw_probability"],
                               from_score_matrix(matrix)["probabilities"]["D"], places=5)
        self.assertTrue(0 < metrics["over_2_5_brier"] < 1)
        self.assertTrue(0 < metrics["over_3_5_brier"] < 1)
        self.assertTrue(0 < metrics["btts_brier"] < 1)
        for x in (True, -1, 51, 1.4):
            with self.subTest(x=x), self.assertRaises(ValueError):
                grade_score_matrix(matrix, x, 1)

    def test_archive_fixture_identical_and_default_variants_unmodified(self):
        self.assertEqual(VARIANTS,
                         ("baseline", "time_decay", "pooled", "time_decay_pooled"))
        report = evaluate_archive(
            synthetic(), history_start="2022-01-01", evaluation_start="2022-03-10",
            evaluation_end="2022-04-20", max_evaluated=30, shrinkage=2.0,
            variants=("baseline", "time_decay_pooled", GOAL_VARIANT,
                      "time_decay_pooled_dc"))
        self.assertEqual(report["actual_compared_fixtures"], 30)
        self.assertEqual(set(report["scoreline_totals_btts_comparisons"]),
                         {"baseline", "time_decay_pooled", GOAL_VARIANT,
                          "time_decay_pooled_dc"})
        self.assertTrue(report["same_fixtures_all_candidates"])
        self.assertEqual(report["scoreline_totals_btts_comparisons"][GOAL_VARIANT]["matches"], 30)
        self.assertFalse(report["untouched_holdout_verified"])
        self.assertFalse(report["production_ready"])

    def test_blocked_without_eligible_xg(self):
        cfg = {**CONFIG, "research_variant": GOAL_VARIANT, "shrinkage": 2.0}
        bad = forecast_history(TARGET, history()[:1], analysis_at_utc=ASOF, config=cfg)
        self.assertEqual(bad["status"], "BLOCKED_HISTORY_FORECAST")
        self.assertIsNone(bad["probabilities"])


if __name__ == "__main__":
    unittest.main()
