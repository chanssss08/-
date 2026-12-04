"""Whole-archive model choice/goal bias diagnostics, tested without network or Actions."""
import copy
import unittest

from scripts.m100_archive_challenger_benchmark import evaluate_archive
from scripts.m100_model_bias_audit import audit_bias, evaluate_all
from test_m100_archive_challenger_benchmark import synthetic

VARIANTS = ("baseline", "time_decay_opponent_pooled")


def fake_case(n, *, home_choice=True, actual="A"):
    p = {"H": .7, "D": .1, "A": .2} if home_choice else {
        "H": .2, "D": .1, "A": .7}
    events = {"over_2_5": .6, "over_3_5": .3,
              "btts_yes": .5,
              "total_0_1": .2, "total_2_3": .5, "total_4_plus": .3}
    real = {"over_2_5": False, "over_3_5": False, "btts_yes": False,
            "total_0_1": True, "total_2_3": False, "total_4_plus": False}
    return {
        "match_id": f"understat:{n}", "date": "2025-09-01",
        "league": "england_premier_league", "actual": actual,
        "forecast_probabilities_by_candidate": {
            "baseline": p, "time_decay_opponent_pooled": dict(p)},
        "goal_event_probabilities_by_candidate": {
            "baseline": events, "time_decay_opponent_pooled": dict(events)},
        "actual_binary_events": real,
    }


class ModelBiasAuditTests(unittest.TestCase):
    def test_whole_cohort_not_fixed_small_subset_and_deterministic(self):
        samples = [fake_case(i, actual="H" if i % 5 == 0 else "A")
                   for i in range(101)]
        frozen = copy.deepcopy(samples)
        result = audit_bias(samples, candidates=VARIANTS)
        self.assertEqual(result["real_calendar_prior_fixtures"], 101)
        self.assertEqual(samples, frozen)
        self.assertEqual(result, audit_bias(list(reversed(samples)), candidates=VARIANTS))
        self.assertTrue(result["all_candidates_scored_exact_same_fixture_set"])
        self.assertEqual(result["fixtures_by_league"], {"england_premier_league": 101})
        baseline = result["candidate_direction_and_goal_bias"]["baseline"]
        home = baseline["observed_vs_selected_vs_forecast_1x2"]["H"]
        self.assertEqual(home["top_choice_count"], 101)
        self.assertEqual(home["actual_count"], 21)
        self.assertAlmostEqual(home["top_choice_share"], 1.0)
        self.assertIn("top_choice_concentration_vs_actual_H",
                      baseline["review_flags_heuristic_not_significance_tests"])
        self.assertIn("mean_class_probability_gap_H",
                      baseline["review_flags_heuristic_not_significance_tests"])
        self.assertEqual(baseline["model_modal_total_bucket_counts"]["total_2_3"], 101)
        self.assertEqual(baseline["observed_total_bucket_counts"]["total_0_1"], 101)
        self.assertIn("modal_goal_bucket_concentration_total_2_3",
                      baseline["review_flags_heuristic_not_significance_tests"])
        self.assertIn("england_premier_league",
                      result["by_league_direction_and_goal_bias"])
        self.assertIn("2025", result["by_calendar_year_direction_and_goal_bias"])
        self.assertFalse(result["model_weights_modified"])
        self.assertFalse(result["betting_direction_authorized"])
        self.assertFalse(result["production_ready"])

    def test_model_direction_switches_are_counted_without_manual_balancing(self):
        cases = [fake_case(i, actual="A") for i in range(51)]
        for row in cases:
            row["forecast_probabilities_by_candidate"]["time_decay_opponent_pooled"] = {
                "H": .2, "D": .1, "A": .7}
        result = audit_bias(cases, candidates=VARIANTS)
        delta = result["paired_candidate_minus_baseline"]["time_decay_opponent_pooled"]
        self.assertEqual(delta["paired_fixture_count"], 51)
        self.assertEqual(delta["top_direction_switches"]["changed_to_correct"], 51)
        self.assertEqual(delta["top_direction_switches"]["changed_from_correct"], 0)
        self.assertGreater(delta["candidate_minus_baseline_top_choice_accuracy"], 0)
        self.assertFalse(delta["winner_promoted"])
        self.assertFalse(result["source_publication_clocks_independently_attested"])

    def test_result_and_model_goal_buckets_must_reconcile(self):
        for mutation, hint in [
            (lambda row: row["actual_binary_events"].update({
                "over_3_5": True}), "actual_goal_bucket_labels_disagree"),
            (lambda row: row["goal_event_probabilities_by_candidate"]["baseline"].update({
                "total_4_plus": .4}), "invalid_model_total_goal_event_mass"),
            (lambda row: row["forecast_probabilities_by_candidate"]["baseline"].update({
                "H": .85}), "invalid_original_research_three_way_mass"),
            (lambda row: row["forecast_probabilities_by_candidate"]["baseline"].update({
                "H": float("nan")}), "invalid_original_research_three_way_mass"),
        ]:
            item = fake_case(1)
            mutation(item)
            with self.subTest(hint=hint), self.assertRaisesRegex(ValueError, hint):
                audit_bias([item], candidates=VARIANTS)

    def test_duplicate_id_and_missing_variant_are_rejected(self):
        a = fake_case(1)
        with self.assertRaisesRegex(ValueError, "duplicate_calendar_research_fixture"):
            audit_bias([a, copy.deepcopy(a)], candidates=VARIANTS)
        b = copy.deepcopy(a)
        del b["goal_event_probabilities_by_candidate"]["baseline"]
        with self.assertRaisesRegex(ValueError, "same_fixture_and_candidate"):
            audit_bias([b], candidates=VARIANTS)
        with self.assertRaisesRegex(ValueError, "invalid_whole_archive"):
            audit_bias([a], candidates=("time_decay_opponent_pooled",))
        with self.assertRaisesRegex(ValueError, "invalid_whole_archive"):
            audit_bias([a], candidates=("baseline", "baseline"))

    def test_same_fixture_real_archive_challenger_feeds_bias_directly(self):
        rows = synthetic(120)
        saved = copy.deepcopy(rows)
        report = evaluate_all(
            rows, leagues=("england_premier_league",),
            history_start="2022-01-01",
            evaluation_start="2022-03-10", evaluation_end="2022-05-15",
            max_evaluated_per_league=31)
        self.assertEqual(report["real_calendar_prior_fixtures"], 31)
        self.assertEqual(report["selected_model_names"], list(VARIANTS))
        self.assertTrue(report["underlying_same_fixture_benchmark_coverage"][
            "england_premier_league"]["both_models_same_fixtures"])
        self.assertEqual(report["paired_candidate_minus_baseline"][
            "time_decay_opponent_pooled"]["paired_fixture_count"], 31)
        self.assertFalse(report["untouched_forward_cohort_revalidated"])
        self.assertEqual(rows, saved)

    def test_no_future_xg_in_same_fixture_bias_record(self):
        rows = synthetic(120)
        original = evaluate_archive(
            rows, history_start="2022-01-01",
            evaluation_start="2022-03-10", evaluation_end="2022-05-15",
            max_evaluated=31, variants=VARIANTS,
            capture_case_probabilities=True)
        changed = copy.deepcopy(rows)
        last = original["research_case_probabilities"][-1]
        idx = next(i for i, row in enumerate(changed)
                   if f"understat:{row['source_match_id']}" == last["match_id"])
        changed[idx]["home_xg"] = 7.7
        changed[idx]["away_xg"] = 0.0
        later = evaluate_archive(
            changed, history_start="2022-01-01",
            evaluation_start="2022-03-10", evaluation_end="2022-05-15",
            max_evaluated=31, variants=VARIANTS,
            capture_case_probabilities=True)
        self.assertEqual(
            original["research_case_probabilities"],
            later["research_case_probabilities"])
        self.assertFalse(later["historical_prematch_source_availability_authenticated"])

    def test_standard_benchmark_output_unchanged_without_case_opt_in(self):
        rows = synthetic(110)
        result = evaluate_archive(
            rows, history_start="2022-01-01",
            evaluation_start="2022-03-10", evaluation_end="2022-04-20",
            max_evaluated=30)
        self.assertNotIn("research_case_probabilities", result)
        with self.assertRaisesRegex(ValueError, "invalid_case_probability_capture_flag"):
            evaluate_archive(
                rows, history_start="2022-01-01",
                evaluation_start="2022-03-10", evaluation_end="2022-04-20",
                max_evaluated=30, capture_case_probabilities="yes")


if __name__ == "__main__":
    unittest.main()
