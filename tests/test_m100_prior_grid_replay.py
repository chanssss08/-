"""Reject phantom shrinkage comparisons and fixture-identity substitutions."""
import unittest
from unittest.mock import patch

from scripts.m100_prior_grid_replay import replay
from scripts.m100_archive_challenger_benchmark import evaluate_archive
from test_m100_archive_challenger_benchmark import synthetic


class PooledPriorReplayTests(unittest.TestCase):
    def test_runner_rejects_non_numeric_and_duplicate_priors(self):
        for priors in ([], [2, 8], (False, 8.0), (float("nan"),),
                       (8.0, 8), (0.0,)):
            with self.subTest(priors=priors), self.assertRaises(ValueError):
                replay(synthetic(), priors=priors)

    def test_single_archive_benchmark_honors_prior_and_preserves_default(self):
        rows = synthetic()
        common = dict(history_start="2022-01-01",
                      evaluation_start="2022-03-10",
                      evaluation_end="2022-04-20", max_evaluated=30,
                      variants=("baseline", "pooled", "time_decay_pooled"))
        old = evaluate_archive(rows, **common)
        explicit = evaluate_archive(rows, shrinkage=8.0, **common)
        other = evaluate_archive(rows, shrinkage=2.0, **common)
        self.assertEqual(old, explicit)
        self.assertEqual(old["actual_compared_fixtures"], other["actual_compared_fixtures"])
        self.assertEqual(old["evaluated_fixture_id_sha256"],
                         other["evaluated_fixture_id_sha256"])
        self.assertNotEqual(old["comparisons"]["pooled"],
                            other["comparisons"]["pooled"])
        self.assertFalse(other["production_ready"])

    def test_reject_invalid_prior(self):
        for bad in (0, -2, False, float("nan"), float("inf"), "8", 1001):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                evaluate_archive(synthetic(), shrinkage=bad)

    def test_same_count_but_different_fixture_ids_is_blocked(self):
        def out(rows, *, league, evaluation_start, variants, shrinkage, **kw):
            score = {"matches": 5, "log_loss": 1.0,
                     "multiclass_brier": 0.6, "single_choice_accuracy": 0.5}
            return {"league": league, "actual_compared_fixtures": 5,
                    "evaluated_fixture_id_sha256": (
                        "changed" if shrinkage == 16 else "same"),
                    "comparisons": {v: score for v in variants}}
        with patch("scripts.m100_prior_grid_replay.evaluate_archive",
                   side_effect=out):
            with self.assertRaisesRegex(ValueError, "changed_fixture_identities"):
                replay([{}], priors=(2.0, 8.0, 16.0),
                       leagues=("england_premier_league",))

    def test_selection_uses_earlier_season_only(self):
        def out(rows, *, league, evaluation_start, variants, shrinkage, **kw):
            selection = evaluation_start == "2024-08-01"
            loss = (1.0 + abs(shrinkage - 2.0) / 100) if selection else (
                1.0 + abs(shrinkage - 16.0) / 100)
            base = {"matches": 5, "log_loss": 1.0,
                    "multiclass_brier": 0.6, "single_choice_accuracy": 0.5}
            return {"league": league, "actual_compared_fixtures": 5,
                    "evaluated_fixture_id_sha256": "abc",
                    "comparisons": {
                        "baseline": base,
                        "pooled": {**base, "log_loss": loss},
                        "time_decay_pooled": {**base, "log_loss": loss + 0.01},
                    }}
        with patch("scripts.m100_prior_grid_replay.evaluate_archive",
                   side_effect=out), patch(
                       "scripts.m100_prior_grid_replay.paired_followup",
                       return_value={"same_fixture_paired_count": 5,
                                     "paired_deltas": {}}):
            result = replay([{}], priors=(2.0, 8.0, 16.0),
                            leagues=("england_premier_league",))
        self.assertEqual(result["selected_research_candidate"], "pooled@2")
        self.assertEqual(
            result["later_selected_minus_default_baseline_if_available"]["log_loss"],
            0.14)
        self.assertFalse(result["selected_candidate_auto_promoted"])
        self.assertFalse(result["later_period_is_independently_untouched"])
        self.assertFalse(result["official_forward_accuracy_certified"])
        self.assertFalse(result["production_ready"])


if __name__ == "__main__":
    unittest.main()
