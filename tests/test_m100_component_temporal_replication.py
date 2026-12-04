"""M100 fixed five-variant two-season replication guards (synthetic tests)."""
import copy
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_m100_component_ablation import cohort
from scripts.m100_component_ablation import LEAGUES, SCORE_FIELDS, VARIANTS
from scripts.m100_component_temporal_replication import (
    PERIODS, STATUS, main, replicate_archive, summarize_two_periods,
)


def two_periods():
    late = cohort()
    early = copy.deepcopy(late)
    for i, league in enumerate(LEAGUES):
        item = early[league]
        item["evaluation_start"] = PERIODS["earlier"][1]
        item["evaluation_end"] = PERIODS["earlier"][2]
        fingerprint = "%064x" % (100 + i)
        item["evaluated_fixture_id_sha256"] = fingerprint
        for card in item["scoreline_totals_btts_comparisons"].values():
            card["fixture_identity_sha256"] = fingerprint
    return {"earlier": early, "later": late}


def with_paired_market_rows():
    records = two_periods()
    for period in PERIODS:
        for league in LEAGUES:
            report = records[period][league]
            rows = []
            for index in range(100):
                day = (date.fromisoformat(PERIODS[period][1]) +
                       timedelta(days=index // 4)).isoformat()
                ident = "understat:" + period + ":" + league + ":" + str(index)
                per_variant = {
                    name: {
                        "log_loss": report["comparisons"][name]["log_loss"],
                        "multiclass_brier": report["comparisons"][name]["multiclass_brier"],
                        "single_choice_accuracy": int(index % 2 == 0),
                        **{field: report["scoreline_totals_btts_comparisons"][name][field]
                           for field in SCORE_FIELDS},
                    }
                    for name in VARIANTS}
                rows.append({"match_id": ident, "date": day,
                             "per_variant": per_variant})
            digest = hashlib.sha256(json.dumps(
                [(row["date"], row["match_id"]) for row in rows],
                separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()
            report["evaluated_fixture_id_sha256"] = digest
            for card in report["scoreline_totals_btts_comparisons"].values():
                card["fixture_identity_sha256"] = digest
            report["research_case_full_market_scores"] = rows
    return records


class TemporalComponentReplicationTests(unittest.TestCase):
    def test_complete_opt_in_market_intervals_on_both_seasons(self):
        reports = with_paired_market_rows()
        result = summarize_two_periods(reports)
        self.assertTrue(result["paired_uncertainty_intervals_computed"])
        self.assertIn("earlier", result["per_league_paired_day_block_uncertainty"])
        self.assertIn("later", result["per_league_paired_day_block_uncertainty"])
        check = result["per_league_paired_day_block_uncertainty"]["earlier"][LEAGUES[0]]
        self.assertEqual(check["baseline__to__pooled"]["fixtures"], 100)
        self.assertEqual(check["baseline__to__pooled"]["calendar_day_blocks"], 25)
        self.assertFalse(check["baseline__to__pooled"]["production_ready"])
        self.assertFalse(result["model_promoted"])

    def test_opt_in_export_cannot_be_partial_or_drift_from_aggregate(self):
        reports = with_paired_market_rows()
        reports["later"][LEAGUES[0]].pop("research_case_full_market_scores")
        with self.assertRaisesRegex(ValueError, "partial_case_score"):
            summarize_two_periods(reports)
        reports = with_paired_market_rows()
        reports["earlier"][LEAGUES[0]]["research_case_full_market_scores"][0][
            "per_variant"]["pooled"]["log_loss"] += .3
        with self.assertRaisesRegex(ValueError, "disagree_with_saved_aggregate"):
            summarize_two_periods(reports)

    def test_complete_two_seasons_and_all_leagues_no_promotion(self):
        records = two_periods()
        original = copy.deepcopy(records)
        result = summarize_two_periods(records)
        self.assertEqual(records, original)
        self.assertEqual(result["status"], STATUS)
        self.assertEqual(result["earlier"]["matches"], 500)
        self.assertEqual(result["later"]["matches"], 500)
        self.assertEqual(result["total_compared_fixtures_across_periods"], 1000)
        self.assertTrue(result["paired_incremental_replication"][
            "baseline__to__pooled"]["no_regressed_market_or_league_in_either_season"])
        self.assertFalse(result["model_parameters_changed"])
        self.assertFalse(result["model_promoted"])
        self.assertFalse(result["production_ready"])
        self.assertFalse(result["genuinely_untouched_forward_holdout"])

    def test_one_league_harm_cannot_hide_under_good_aggregate_or_other_season(self):
        records = two_periods()
        field = SCORE_FIELDS[-1]
        records["earlier"][LEAGUES[0]]["scoreline_totals_btts_comparisons"]["pooled"][field] = .55
        result = summarize_two_periods(records)
        pooled = result["paired_incremental_replication"]["baseline__to__pooled"]
        self.assertLess(pooled["seasons"]["earlier"]["eight_market_delta"][field], 0)
        self.assertEqual(pooled["market_replication_pattern"][field], "improves_both")
        self.assertFalse(pooled["no_regressed_market_or_league_in_either_season"])
        self.assertIn(LEAGUES[0], pooled["seasons"]["earlier"]["leagues_with_market_regressions"])

    def test_single_league_1x2_log_loss_harm_is_never_hidden(self):
        records = two_periods()
        records["earlier"][LEAGUES[0]]["comparisons"]["pooled"]["log_loss"] = 1.53
        result = summarize_two_periods(records)
        contrast = result["paired_incremental_replication"]["baseline__to__pooled"]
        self.assertLess(contrast["seasons"]["earlier"]["direction_delta"]["log_loss"], 0)
        self.assertIn(LEAGUES[0],
                      contrast["seasons"]["earlier"]["leagues_with_1x2_log_loss_regressions"])
        self.assertFalse(contrast["no_regressed_market_or_league_in_either_season"])

    def test_opposite_period_effects_are_reported(self):
        records = two_periods()
        for row in records["earlier"].values():
            row["comparisons"]["pooled"]["log_loss"] = 1.55
            row["scoreline_totals_btts_comparisons"]["pooled"][SCORE_FIELDS[0]] = .55
        result = summarize_two_periods(records)
        compare = result["paired_incremental_replication"]["baseline__to__pooled"]
        self.assertEqual(compare["market_replication_pattern"][SCORE_FIELDS[0]], "worsens_either")
        self.assertGreater(compare["seasons"]["earlier"]["direction_delta"]["log_loss"], 0)
        self.assertLess(compare["seasons"]["later"]["direction_delta"]["log_loss"], 0)
        self.assertFalse(compare["no_regressed_market_or_league_in_either_season"])

    def test_missing_season_league_or_variant_blocked(self):
        records = two_periods()
        del records["earlier"]
        with self.assertRaisesRegex(ValueError, "both_predeclared"):
            summarize_two_periods(records)
        records = two_periods()
        del records["later"][LEAGUES[-1]]
        with self.assertRaisesRegex(ValueError, "complete_five"):
            summarize_two_periods(records)
        records = two_periods()
        del records["later"][LEAGUES[0]]["comparisons"]["time_decay"]
        with self.assertRaises(ValueError):
            summarize_two_periods(records)

    def test_reused_identity_or_nonpredeclared_dates_blocked(self):
        records = two_periods()
        early, late = records["earlier"][LEAGUES[0]], records["later"][LEAGUES[0]]
        early["evaluated_fixture_id_sha256"] = late["evaluated_fixture_id_sha256"]
        for card in early["scoreline_totals_btts_comparisons"].values():
            card["fixture_identity_sha256"] = early["evaluated_fixture_id_sha256"]
        with self.assertRaisesRegex(ValueError, "same_fixture_set"):
            summarize_two_periods(records)
        records = two_periods()
        records["earlier"][LEAGUES[0]]["evaluation_start"] = "2024-09-01"
        with self.assertRaisesRegex(ValueError, "period_does_not_match|different_evaluation"):
            summarize_two_periods(records)

    def test_per_league_incomplete_or_unsafe_score_is_blocked(self):
        for key in ("wrong_n", "missing_asian", "source_authenticated", "cap", "promoted"):
            records = two_periods()
            row = records["earlier"][LEAGUES[0]]
            if key == "wrong_n":
                row["comparisons"]["pooled"]["matches"] = 99
            elif key == "missing_asian":
                del row["scoreline_totals_btts_comparisons"]["pooled"][SCORE_FIELDS[-1]]
            elif key == "source_authenticated":
                row["historical_prematch_source_availability_authenticated"] = True
            elif key == "cap":
                row["evaluation_sample_cap"] = 100
            else:
                row["production_ready"] = True
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize_two_periods(records)

    def test_replicate_archive_calls_exactly_ten_fixed_trials(self):
        records = two_periods()
        observed = []

        def fake(rows, **kwargs):
            observed.append(kwargs)
            period = ("earlier" if kwargs["evaluation_start"] == PERIODS["earlier"][1]
                      else "later")
            return copy.deepcopy(records[period][kwargs["league"]])

        with patch("scripts.m100_component_temporal_replication.evaluate_archive",
                   side_effect=fake):
            result = replicate_archive([{"fake": "test-only"}])
        self.assertEqual(len(observed), 10)
        self.assertEqual(result["total_compared_fixtures_across_periods"], 1000)
        self.assertEqual({x["league"] for x in observed}, set(LEAGUES))
        self.assertEqual({(x["history_start"], x["evaluation_start"], x["evaluation_end"])
                          for x in observed}, set(PERIODS.values()))
        self.assertTrue(all(x["max_evaluated"] == 2000
                            and x["variants"] == VARIANTS
                            and x["grade_asian_handicap_proper_scores"] is True
                            for x in observed))

    def test_cli_exclusive_output_and_synthetic_result_not_promoted(self):
        records = two_periods()

        def fake(rows, **kwargs):
            period = ("earlier" if kwargs["evaluation_start"] == PERIODS["earlier"][1]
                      else "later")
            return copy.deepcopy(records[period][kwargs["league"]])

        with tempfile.TemporaryDirectory() as tmp:
            input_path = Path(tmp) / "mock_archive.jsonl"
            output_path = Path(tmp) / "new.json"
            input_path.write_text('{"synthetic":true}\n', encoding="utf-8")
            with patch("scripts.m100_component_temporal_replication.evaluate_archive",
                       side_effect=fake):
                self.assertEqual(main(["--input", str(input_path),
                                      "--output", str(output_path)]), 0)
            result = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertFalse(result["production_ready"])
            self.assertFalse(result["original_publication_clock_authenticated"])
            original = output_path.read_bytes()
            self.assertEqual(main(["--input", str(input_path),
                                   "--output", str(output_path)]), 2)
            self.assertEqual(output_path.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
