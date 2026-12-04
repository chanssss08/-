"""Full-league paired Gamma-Poisson research replay; not a tuned release gate."""
import copy
from pathlib import Path
import tempfile
import unittest

from scripts.m100_score_tail_full_archive_compare import (
    CANDIDATES, LEAGUES, run_archive, summarize_leagues, main,
)
from scripts.m100_archive_challenger_benchmark import evaluate_archive
from test_m100_archive_challenger_benchmark import synthetic


def five_leagues():
    rows = []
    for league_index, league in enumerate(LEAGUES):
        league_rows = synthetic(110)
        for idx, case in enumerate(league_rows):
            case["league"] = league
            case["source_match_id"] = str(1000000 + league_index*10000 + idx)
            case["source_url"] = ("https://understat.com/league/" + league +
                                  "/2022")
        rows.extend(league_rows)
    return rows


def example_report(rows=None):
    return run_archive(
        five_leagues() if rows is None else rows,
        history_start="2022-01-01",
        evaluation_start="2022-03-10",
        evaluation_end="2022-04-20",
        max_evaluated_per_league=55)


class TailFullArchiveResearchTests(unittest.TestCase):
    def test_all_leagues_are_covered_with_identical_baseline_eligible_fixtures(self):
        rows = five_leagues()
        before = copy.deepcopy(rows)
        report = example_report(rows)
        self.assertEqual(report["status"],
                         "FULL_AVAILABLE_FIVE_LEAGUE_SHARED_TEMPO_PAIRED_RESEARCH_ONLY")
        self.assertEqual(report["total_matched_historical_fixtures"], 210)
        self.assertEqual(set(report["eligible_score_counts_by_competition"]),
                         set(LEAGUES))
        self.assertEqual(report["candidate_variants_predeclared"], list(CANDIDATES))
        self.assertEqual(report["eligible_score_counts_by_competition"][
            "france_ligue_1"]["matched_retro_fixtures"], 42)
        self.assertEqual(rows, before)
        self.assertTrue(report["same_fixtures_in_each_candidate"])
        self.assertFalse(report["model_probabilities_or_coefficients_retrained"])
        self.assertFalse(report["production_ready"])

    def test_weighted_pooled_metrics_equal_matched_per_league_scorecards(self):
        report = example_report()
        for candidate in CANDIDATES:
            for metric in ("log_loss", "multiclass_brier", "single_choice_accuracy"):
                per_league = [
                    league["research_1x2"][candidate][metric]
                    for league in report["eligible_score_counts_by_competition"].values()]
                observed = report["pooled_weighted_by_matched_fixture_count"][
                    candidate]["outcome_1x2"][metric]
                self.assertAlmostEqual(observed, sum(per_league)/len(LEAGUES),
                                       places=6)
            for metric in ("over_2_5_brier", "over_3_5_brier",
                           "btts_brier", "scoreline_log_loss"):
                self.assertIn(metric, report[
                    "pooled_weighted_by_matched_fixture_count"][candidate][
                        "scoreline_over_under_btts"])
        self.assertEqual(report["total_matched_historical_fixtures"], 210)
        self.assertFalse(report["actual_betting_roi_calculated"])
        self.assertFalse(report["untouched_out_of_sample_test_passed"])

    def test_score_distribution_is_a_separate_hypothesis_not_result_fitted(self):
        report = example_report()
        self.assertEqual(report["candidate_shared_tempo_dispersion"], {
            "shared_tempo_d10": 0.10, "shared_tempo_d20": 0.20})
        for candidate in CANDIDATES[1:]:
            pair = report["paired_candidate_minus_baseline"][candidate]
            self.assertEqual(
                set(pair["scoreline_over_under_btts"]),
                {k + "_candidate_minus_baseline" for k in (
                    "scoreline_log_loss", "over_2_5_brier",
                    "over_3_5_brier", "btts_brier",
                    "predicted_draw_probability", "observed_draw",
                    "asian_home_minus_1_brier", "asian_home_minus_0_25_brier",
                    "asian_home_plus_0_25_brier", "asian_home_plus_1_brier")})
            self.assertTrue(pair["no_auto_promotion_even_if_all_losses_improve"])
        self.assertTrue(report["quarter_and_whole_handicap_five_class_brier_included"])
        self.assertTrue(report["asian_lines_are_model_only_not_actual_market_quotes"])
        self.assertFalse(report["dispersion_estimated_from_previous_chat_results"])

    def test_calendar_history_and_fixture_id_not_selected_after_results(self):
        rows = five_leagues()
        report = example_report(rows)
        again = example_report(list(reversed(rows)))
        # generation timestamp can differ; deterministic scoring and identities
        self.assertEqual(
            report["eligible_score_counts_by_competition"],
            again["eligible_score_counts_by_competition"])
        self.assertEqual(
            report["pooled_weighted_by_matched_fixture_count"],
            again["pooled_weighted_by_matched_fixture_count"])

    def test_rejects_partial_league_and_cap_breach(self):
        rows = five_leagues()
        incomplete = [row for row in rows
                      if row["league"] != "france_ligue_1"]
        with self.assertRaisesRegex(ValueError, "league_replay_unpaired_or_capped"):
            example_report(incomplete)
        with self.assertRaisesRegex(ValueError, "league_replay_unpaired_or_capped"):
            run_archive(rows, history_start="2022-01-01",
                        evaluation_start="2022-03-10",
                        evaluation_end="2022-04-20",
                        max_evaluated_per_league=30)

    def test_no_nonempty_eligibility_invented_from_wrong_archive(self):
        with self.assertRaises(ValueError):
            run_archive([])
        rows = five_leagues()
        rows[0]["home_xg"] = float("nan")
        with self.assertRaises(ValueError):
            example_report(rows)

    def test_immutable_report_name_and_invalid_output_does_not_pass(self):
        with tempfile.TemporaryDirectory() as folder:
            original = Path(folder) / "archive.jsonl"
            report = Path(folder) / "report.json"
            original.write_text("{}\n", encoding="utf-8")
            report.write_text("already present", encoding="utf-8")
            self.assertEqual(main(["--input", str(original),
                                   "--output", str(report)]), 2)
            self.assertEqual(report.read_text(), "already present")


if __name__ == "__main__":
    unittest.main()
