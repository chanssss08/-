"""Freeze-first reliability plus 0/1/2/3/4+ score tails; descriptive only."""
import copy
import math
import tempfile
import unittest
from pathlib import Path

from scripts.m100_reliability_and_goal_tails import evaluate_completed_cohort
from test_m100_outcome_cohort_gate import case_data, calculate


def sample(mid="fixture-1", *, actual="H", home_goals=2, away_goals=0,
           home_mean=1.5, away_mean=1.0, probabilities=None):
    return {
        "status": "RESEARCH_RESULT_SCORED", "model_scope": "m100_historical_xg_research",
        "match_id": mid, "actual": actual,
        "probabilities": probabilities or {"H": 0.5, "D": 0.25, "A": 0.25},
        "actual_goals": {"home": home_goals, "away": away_goals},
        "frozen_goal_forecast": {"home": home_mean, "away": away_mean},
        "outcome_bytes_bound": True, "production_ready": False,
    }


class FrozenReliabilityTests(unittest.TestCase):
    def test_extreme_goals_are_4plus_not_forced_into_2_or_3(self):
        rows = [sample("seven", actual="H", home_goals=5, away_goals=2),
                sample("zero", actual="D", home_goals=0, away_goals=0)]
        report = evaluate_completed_cohort(rows)
        self.assertEqual(report["evaluated_matches"], 2)
        self.assertEqual(report["goal_total_buckets"]["4+"]["observed_frequency"], 0.5)
        self.assertEqual(report["goal_total_buckets"]["0"]["observed_frequency"], 0.5)
        self.assertEqual(report["goal_total_buckets"]["2"]["observed_frequency"], 0)
        self.assertEqual(report["goal_total_buckets"]["3"]["observed_frequency"], 0)
        self.assertFalse(report["production_ready"])
        self.assertFalse(report["historical_prematch_availability_verified"])

    def test_poisson_zero_means_are_certain_zero_goals(self):
        report = evaluate_completed_cohort([sample(actual="D", home_goals=0, away_goals=0,
                                                   home_mean=0., away_mean=0.)])
        buckets = report["goal_total_buckets"]
        self.assertEqual(buckets["0"]["mean_forecast_probability"], 1.0)
        self.assertEqual(buckets["1"]["mean_forecast_probability"], 0)
        self.assertEqual(buckets["4+"]["mean_forecast_probability"], 0)
        self.assertEqual(report["total_over_half_lines"]["0.5"]["mean_forecast_probability"], 0)

    def test_expected_goal_buckets_sum_to_one(self):
        for total in (0., 0.5, 2., 5.5, 10., 16.):
            with self.subTest(total=total):
                a = min(total/2, 8.)
                b = total - a
                report = evaluate_completed_cohort([sample(home_mean=a, away_mean=b)])
                values = report["goal_total_buckets"]
                self.assertAlmostEqual(sum(v["mean_forecast_probability"] for v in values.values()), 1, places=5)
                self.assertGreaterEqual(values["4+"]["mean_forecast_probability"], 0)
                self.assertLessEqual(values["4+"]["mean_forecast_probability"], 1)

    def test_exact_poisson_math_at_two_expected_goals(self):
        report = evaluate_completed_cohort([sample(home_mean=1, away_mean=1)])
        b = report["goal_total_buckets"]
        self.assertAlmostEqual(b["0"]["mean_forecast_probability"], math.exp(-2), places=5)
        self.assertAlmostEqual(b["1"]["mean_forecast_probability"], 2*math.exp(-2), places=5)
        self.assertAlmostEqual(b["2"]["mean_forecast_probability"], 2*math.exp(-2), places=5)
        self.assertAlmostEqual(b["3"]["mean_forecast_probability"], 4/3*math.exp(-2), places=5)
        self.assertGreater(b["4+"]["mean_forecast_probability"], .14)

    def test_over_half_goal_lines_monotonic(self):
        report = evaluate_completed_cohort([sample(home_mean=1.5, away_mean=1.4)])
        values = list(report["total_over_half_lines"].values())
        self.assertTrue(all(values[i]["mean_forecast_probability"] >
                            values[i+1]["mean_forecast_probability"] for i in range(4)))

    def test_high_score_4plus_is_not_an_arbitrary_poisson_truncation(self):
        report = evaluate_completed_cohort([sample(home_mean=7.5, away_mean=7.5,
                                                   actual="H", home_goals=6, away_goals=4)])
        self.assertGreater(report["goal_total_buckets"]["4+"]["mean_forecast_probability"], 0.99)
        self.assertGreater(report["total_over_half_lines"]["4.5"]["mean_forecast_probability"], 0.99)

    def test_draw_frequency_kept_separately_and_never_artificially_raised(self):
        records = [sample("draw", actual="D", home_goals=1, away_goals=1),
                   sample("win", actual="H", home_goals=2, away_goals=0)]
        report = evaluate_completed_cohort(records)
        self.assertEqual(report["score_1x2"]["by_class"]["D"]["mean_forecast"], 0.25)
        self.assertEqual(report["score_1x2"]["by_class"]["D"]["observed_frequency"], 0.5)
        self.assertEqual(report["score_1x2"]["top_choice_accuracy"], 0.5)
        self.assertFalse(report["calibrated_model_parameters_changed"])

    def test_five_bins_keep_one_even_at_probability_one(self):
        record = sample(actual="H", probabilities={"H": 1, "D": 0, "A": 0})
        r = evaluate_completed_cohort([record])
        self.assertEqual(r["score_1x2"]["by_class"]["H"]["reliability_bins"][4]["count"], 1)
        self.assertEqual(r["score_1x2"]["by_class"]["D"]["reliability_bins"][0]["count"], 1)

    def test_two_hundred_observations_not_proof_of_independence(self):
        records = [sample(str(i)) for i in range(200)]
        r = evaluate_completed_cohort(records)
        self.assertTrue(r["minimum_size_met"])
        self.assertFalse(r["independent_untouched_holdout_verified"])
        self.assertFalse(r["source_clock_authenticated"])
        self.assertFalse(r["production_ready"])

    def test_one_match_is_not_statistically_adequate(self):
        r = evaluate_completed_cohort([sample()])
        self.assertFalse(r["minimum_size_met"])
        self.assertEqual(r["evaluated_matches"], 1)

    def test_duplicate_match_id_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate_fixture"):
            evaluate_completed_cohort([sample(), sample()])

    def test_rejects_unbound_outcome_even_with_consistent_probabilities(self):
        record = sample()
        record["outcome_bytes_bound"] = False
        with self.assertRaisesRegex(ValueError, "source_unbound"):
            evaluate_completed_cohort([record])

    def test_rejects_invalid_probability_distribution(self):
        for p in (
            {"H": .9, "D": .7, "A": 0},
            {"H": .5, "D": .25},
            {"H": True, "D": 0, "A": 1},
            {"H": float("nan"), "D": 0, "A": 1},
        ):
            with self.subTest(probs=p), self.assertRaises(ValueError):
                evaluate_completed_cohort([sample(probabilities=p)])

    def test_rejects_result_direction_that_disagrees_with_actual_score(self):
        with self.assertRaisesRegex(ValueError, "inconsistent_with_goals"):
            evaluate_completed_cohort([sample(actual="A", home_goals=2, away_goals=0)])

    def test_rejects_invalid_realized_and_predicted_goals(self):
        for bad in (float("nan"), None, True, -1, 20):
            with self.subTest(bad=bad):
                item = sample()
                item["frozen_goal_forecast"]["home"] = bad
                with self.assertRaises(ValueError):
                    evaluate_completed_cohort([item])
        item = sample()
        item["actual_goals"]["home"] = True
        with self.assertRaises(ValueError):
            evaluate_completed_cohort([item])

    def test_input_records_immutable(self):
        records = [sample("a"), sample("b", actual="D", home_goals=1, away_goals=1)]
        old = copy.deepcopy(records)
        evaluate_completed_cohort(records)
        self.assertEqual(records, old)

    def test_release_gate_reports_full_cohort_diagnostics_without_opening_production(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case_data(root)
            report = calculate(root)
            diag = report["reliability_and_goal_tail_diagnostics"]
            self.assertEqual(report["scored_matches"], 1)
            self.assertEqual(diag["evaluated_matches"], 1)
            self.assertEqual(diag["goal_total_buckets"]["1"]["observed_frequency"], 1)
            self.assertFalse(diag["minimum_size_met"])
            self.assertIsNotNone(report["metrics"])
            self.assertFalse(report["production_gate_open"])

    def test_release_gate_does_not_report_tail_accuracy_on_missing_cohort_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, _, _, index = case_data(root)
            index["planned_match_ids"].append("missing")
            report = calculate(root, index)
            self.assertIsNone(report["metrics"])
            self.assertIsNone(report["reliability_and_goal_tail_diagnostics"])
            self.assertEqual(report["scored_matches"], 0)

    def test_release_gate_suppresses_diagnostic_if_raw_outcome_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, _, _, index = case_data(root)
            index["entries"][0].pop("outcome_raw")
            report = calculate(root, index)
            self.assertIsNone(report["reliability_and_goal_tail_diagnostics"])
            self.assertEqual(report["scored_matches"], 0)


if __name__ == "__main__":
    unittest.main()
