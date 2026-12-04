"""The M100 research scoring guard must not hide markets harmed by a challenger."""
import copy
import unittest

from m100_multimarket_score_audit import (
    grade_score_matrix, summarize_score_grades, compare_multimarket_scorecards)
from model import score_matrix


class MultiMarketScoreTradeoffTests(unittest.TestCase):
    def test_dixon_coles_like_1x2_gain_cannot_hide_score_and_btts_losses(self):
        old={"matches":1693, "scoreline_log_loss":2.900602,
             "over_2_5_brier":.247701, "over_3_5_brier":.208054,
             "btts_brier":.247047}
        new={"matches":1693, "scoreline_log_loss":2.903270,
             "over_2_5_brier":.247701, "over_3_5_brier":.208054,
             "btts_brier":.247741}
        out=compare_multimarket_scorecards({"time_decay_pooled":old,
                                             "time_decay_pooled_dc":new},
                                            "time_decay_pooled")
        dc=out["time_decay_pooled_dc"]
        self.assertEqual(dc["worsened_proper_scores"],
                         ["scoreline_log_loss", "btts_brier"])
        self.assertFalse(dc["research_broad_multimarket_improvement"])
        self.assertFalse(dc["production_promotion_authorized"])
        self.assertFalse(dc["independent_holdout_verified"])

    def test_improved_some_metrics_is_not_all_markets(self):
        ref={"matches":100,"scoreline_log_loss":3.,
             "over_2_5_brier":.2,"over_3_5_brier":.2,"btts_brier":.22}
        other={"matches":100,"scoreline_log_loss":2.99,
               "over_2_5_brier":.199,"over_3_5_brier":.199,"btts_brier":.222}
        out=compare_multimarket_scorecards({"pooled":ref, "scale":other},"pooled")
        self.assertFalse(out["scale"]["research_broad_multimarket_improvement"])
        self.assertEqual(out["scale"]["worsened_proper_scores"],["btts_brier"])
        self.assertEqual(out["scale"]["paired_fixture_count"],100)

    def test_report_requires_same_fixture_count(self):
        ref={"matches":100,"scoreline_log_loss":3.,
             "over_2_5_brier":.2,"over_3_5_brier":.2,"btts_brier":.22}
        changed={**ref, "matches":99}
        with self.assertRaisesRegex(ValueError,"unpaired_multimarket_scorecards"):
            compare_multimarket_scorecards({"pooled":ref, "scale":changed},"pooled")
        with self.assertRaisesRegex(ValueError,"invalid_reference_scorecard"):
            compare_multimarket_scorecards({"pooled":ref},"unknown")

    def test_exact_score_prob_floor_and_source_row_not_modified(self):
        matrix=score_matrix(8,8,max_goals=30)
        original=copy.deepcopy(matrix)
        graded=grade_score_matrix(matrix, 30, 30)
        self.assertLessEqual(graded["scoreline_log_loss"],-__import__("math").log(1e-15)+1e-10)
        self.assertEqual(matrix,original)
        self.assertTrue(all(value>=0 for key,value in graded.items()
                            if key.endswith("_brier")))

    def test_summary_all_metrics_from_the_same_cases(self):
        matrix=score_matrix(1,1,max_goals=30)
        cases=[{"multimarket":{"candidate":grade_score_matrix(matrix,h,a)}} for h,a in
               [(0,0),(2,1),(1,2)]]
        result=summarize_score_grades(cases,"candidate")
        self.assertEqual(result["matches"],3)
        self.assertGreater(result["scoreline_log_loss"],0)
        self.assertGreater(result["over_2_5_brier"],0)


if __name__=="__main__":
    unittest.main()
