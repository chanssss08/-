"""No bookmaker quotes in 1X2 / totals / Asian score-tail proper scorecards."""
import copy
import math
import unittest

from model import score_matrix
from m100_handicap_proper_scores import (
    KEYS, HOME_LINES, grade_handicap_settlements,
)
from m100_multimarket_score_audit import compare_multimarket_scorecards
from m100_goal_tail_stress import shared_tempo_score_matrix
from scripts.m100_archive_challenger_benchmark import evaluate_archive
from test_m100_archive_challenger_benchmark import synthetic


class AsianResearchProperScoreTests(unittest.TestCase):
    def test_deterministic_real_result_has_zero_brier_across_all_lines(self):
        matrix = [[0.0] * 31 for _ in range(31)]
        matrix[1][0] = 1
        scored = grade_handicap_settlements(matrix, 1, 0)
        self.assertEqual(set(scored), set(KEYS.values()))
        self.assertTrue(all(value == 0 for value in scored.values()))

    def test_quarter_line_half_settlement_distinguished_from_push(self):
        matrix = [[0.0] * 31 for _ in range(31)]
        matrix[0][0] = .5
        matrix[1][0] = .5
        scored = grade_handicap_settlements(
            matrix, 0, 0, home_lines=(-.25, .25))
        # At 0-0: -0.25 loses half, +0.25 wins half.
        # The model assigns 0.5 to each actual outcome class.
        self.assertAlmostEqual(scored["asian_home_minus_0_25_brier"], .5)
        self.assertAlmostEqual(scored["asian_home_plus_0_25_brier"], .5)

    def test_joint_stress_and_original_poisson_both_graded_from_same_goals(self):
        original = score_matrix(1.4, 1.1, max_goals=30)
        stressed = shared_tempo_score_matrix(
            1.4, 1.1, tempo_dispersion=.2)
        baseline = grade_handicap_settlements(original, 2, 1)
        candidate = grade_handicap_settlements(stressed, 2, 1)
        self.assertEqual(set(baseline), set(candidate))
        self.assertTrue(all(math.isfinite(v) and 0 <= v <= 2
                            for v in candidate.values()))
        self.assertTrue(any(abs(baseline[k]-candidate[k]) > 1e-8
                            for k in baseline))

    def test_fail_closed_on_bad_90min_goals_and_unproven_lines(self):
        matrix = score_matrix(1.2, 1.3, max_goals=30)
        for wrong in (None, True, -1, 51, 2.0):
            with self.subTest(actual=wrong), self.assertRaises(ValueError):
                grade_handicap_settlements(matrix, wrong, 0)
        for wrong in ((-.25, -.25), (0.1,), tuple(),
                      (-1., .5), ["-0.25"]):
            with self.subTest(lines=wrong), self.assertRaises(ValueError):
                grade_handicap_settlements(
                    matrix, 1, 1, home_lines=wrong)

    def test_market_free_fixture_benchmark_with_opt_in_asian_brier(self):
        rows = synthetic()
        selected = ("baseline", "shared_tempo_d10")
        original = copy.deepcopy(rows)
        result = evaluate_archive(
            rows, history_start="2022-01-01",
            evaluation_start="2022-03-10", evaluation_end="2022-04-20",
            max_evaluated=30,
            variants=selected, grade_asian_handicap_proper_scores=True)
        self.assertEqual(result["actual_compared_fixtures"], 30)
        self.assertTrue(result[
            "market_free_asian_handicap_proper_score_metrics_computed"])
        for candidate in selected:
            scorecard = result["scoreline_totals_btts_comparisons"][candidate]
            self.assertEqual(scorecard["matches"], 30)
            for key in KEYS.values():
                self.assertIn(key, scorecard)
                self.assertTrue(0 <= scorecard[key] <= 2)
        self.assertEqual(rows, original)
        self.assertFalse(result["model_weights_auto_updated"])
        self.assertFalse(result["production_ready"])

    def test_broad_multimarket_label_cannot_ignore_worse_asian_handicaps(self):
        fields = ("scoreline_log_loss", "over_2_5_brier",
                  "over_3_5_brier", "btts_brier")
        x = {"matches": 50, "fixture_identity_sha256": "a"*64}
        baseline = {**x, **{field: .5 for field in fields},
                    **{field: .5 for field in KEYS.values()}}
        candidate = {**x, **{field: .4 for field in fields},
                     **{field: .7 for field in KEYS.values()}}
        result = compare_multimarket_scorecards(
            {"baseline": baseline, "challenger": candidate}, "baseline")
        review = result["challenger"]
        self.assertFalse(review["research_broad_multimarket_improvement"])
        self.assertTrue(review["asian_proper_scores_included"])
        self.assertEqual(len(review["worsened_proper_scores"]), 4)
        self.assertEqual(len(review["improved_proper_scores"]), 4)
        missing = copy.deepcopy(candidate)
        del missing["asian_home_minus_1_brier"]
        with self.assertRaisesRegex(ValueError, "partial_asian_proper_scorecards"):
            compare_multimarket_scorecards(
                {"baseline": baseline, "challenger": missing}, "baseline")

    def test_existing_default_benchmark_keeps_original_columns(self):
        original = evaluate_archive(
            synthetic(), history_start="2022-01-01",
            evaluation_start="2022-03-10", evaluation_end="2022-04-20",
            max_evaluated=30,
            variants=("baseline",))
        score = original["scoreline_totals_btts_comparisons"]["baseline"]
        self.assertNotIn("asian_home_minus_0_25_brier", score)
        self.assertFalse(original[
            "market_free_asian_handicap_proper_score_metrics_computed"])


if __name__ == "__main__":
    unittest.main()
