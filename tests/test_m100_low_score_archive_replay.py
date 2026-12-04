"""Reproducible fixed-variant archive comparison without forward-live claims."""
import unittest

from scripts.m100_archive_challenger_benchmark import VARIANTS, evaluate_archive
from test_m100_archive_challenger_benchmark import synthetic


class LowScoreArchiveReplayTests(unittest.TestCase):
    def evaluate(self, rows=None, **kwargs):
        return evaluate_archive(
            synthetic() if rows is None else rows,
            history_start="2022-01-01",
            evaluation_start="2022-03-10",
            evaluation_end="2022-04-20",
            max_evaluated=30, shrinkage=2.0, **kwargs)

    def test_opt_in_candidate_scored_on_same_exact_fixtures(self):
        result=self.evaluate(variants=("baseline", "time_decay_pooled",
                                       "time_decay_pooled_dc"))
        self.assertEqual(result["actual_compared_fixtures"],30)
        self.assertEqual(set(result["comparisons"]),
                         {"baseline", "time_decay_pooled", "time_decay_pooled_dc"})
        self.assertTrue(all(x["matches"]==30 for x in result["comparisons"].values()))
        self.assertTrue(result["same_fixtures_all_candidates"])
        self.assertTrue(result["same_day_matches_excluded_from_features"])
        self.assertFalse(result["historical_prematch_source_availability_authenticated"])
        self.assertFalse(result["untouched_holdout_verified"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["model_weights_auto_updated"])

    def test_old_default_benchmark_variants_stay_unchanged(self):
        self.assertEqual(VARIANTS, ("baseline", "time_decay", "pooled",
                                    "time_decay_pooled"))
        old=self.evaluate(variants=VARIANTS)
        assert "time_decay_pooled_dc" not in old["comparisons"]
        self.assertEqual(len(old["comparisons"]),4)

    def test_new_variant_deterministic_with_reverse_input(self):
        args={"variants":("baseline","time_decay_pooled","time_decay_pooled_dc")}
        self.assertEqual(self.evaluate(variants=args["variants"]),
                         self.evaluate(list(reversed(synthetic())), variants=args["variants"]))

    def test_reject_misspelled_research_variant(self):
        with self.assertRaisesRegex(ValueError,"invalid_predeclared_challenger_settings"):
            self.evaluate(variants=("baseline","time_decay_pooled_Dc"))


if __name__=="__main__":
    unittest.main()
