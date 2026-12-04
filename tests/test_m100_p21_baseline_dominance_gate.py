"""P2.1 real (retrospective) 7065-case paired proper-score evidence guard."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from scripts.m100_p21_baseline_dominance_gate import (
    audit_historical_baseline, main,
)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/matches"


def pair():
    return json.loads((DATA / "xg_paired_backtest.json").read_bytes())


def manifest():
    return json.loads((DATA / "understat_xg_manifest.json").read_bytes())


class P21BaselineDominanceTests(unittest.TestCase):
    def test_real_artifacts_baseline_beats_xg_on_both_proper_scores(self):
        before_pair, before_manifest = pair(), manifest()
        result = audit_historical_baseline(before_pair, before_manifest)
        self.assertEqual(result["paired_historical_fixtures"], 7065)
        self.assertEqual(result["paired_earlier_seasons"], 5322)
        self.assertEqual(result["paired_2025_26_reported_holdout"], 1743)
        self.assertEqual(result["overall_xg_minus_goals_only_proper_score"],
                         {"log_loss": 0.001053, "brier_score": 0.000662})
        self.assertEqual(result["archive_rows_added_after_saved_paired_scorecard"], 350)
        self.assertTrue(result["research_xg_loses_both_overall_proper_scores"])
        self.assertTrue(result["goals_only_lower_both_losses_every_league"])
        self.assertTrue(result["goals_only_lower_both_losses_every_season"])
        self.assertTrue(result["2025_26_95pct_intervals_overlap_zero"])
        self.assertFalse(result["candidate_selection_or_weight_changes_allowed"])
        self.assertFalse(result["new_untouched_forward_holdout_verified"])
        self.assertFalse(result["production_ready"])
        self.assertEqual(before_pair, pair())
        self.assertEqual(before_manifest, manifest())

    def test_misaligned_league_counts_rejected(self):
        data = pair()
        data["by_league"]["italy_serie_a"]["goals_only"]["matches"] += 1
        with self.assertRaisesRegex(ValueError, "unpaired_model_fixture_denominator"):
            audit_historical_baseline(data, manifest())

    def test_paired_count_truncation_rejected(self):
        data = pair()
        del data["by_season"]["2022-23"]
        with self.assertRaisesRegex(ValueError, "paired_archive_scope"):
            audit_historical_baseline(data, manifest())

    def test_relabelled_delta_fails(self):
        data = pair()
        data["by_season"]["2024-25"]["delta_goals_minus_xg"]["log_loss"] = 0.01
        with self.assertRaisesRegex(ValueError, "published_delta_inconsistent"):
            audit_historical_baseline(data, manifest())

    def test_comparison_mean_spoofing_fails(self):
        data = pair()
        league = data["by_league"]["spain_la_liga"]
        league["historical_xg"]["brier_score"] += .08
        league["delta_goals_minus_xg"]["brier_score"] -= .08
        with self.assertRaisesRegex(ValueError, "paired_axis_mean_disagrees"):
            audit_historical_baseline(data, manifest())

    def test_wrong_claim_of_holdout_interval_or_split_fails(self):
        data = pair()
        data["paired_uncertainty"]["independent_holdout_2025_26"][
            "observed_delta"]["log_loss"] = 0.4
        with self.assertRaisesRegex(ValueError, "uncertainty_interval_or_point_disagrees"):
            audit_historical_baseline(data, manifest())

    def test_future_records_not_silently_counted_as_paired_backtest(self):
        current = manifest()
        current["records_imported"] = 14000
        with self.assertRaisesRegex(ValueError, "paired_archive_scope"):
            audit_historical_baseline(pair(), current)
        current = manifest()
        current["records_imported"] += 123
        audit = audit_historical_baseline(pair(), current)
        self.assertEqual(audit["archive_rows_added_after_saved_paired_scorecard"], 473)
        self.assertTrue(audit["latest_raw_archive_was_not_replayed_by_this_check"])

    def test_wrong_declared_leagues_or_broken_scope_fails(self):
        for changed in ({"scope": []}, {"scope": {"leagues": []}},
                        {"scope": {"leagues": {"A": "foo"}}}):
            data = manifest()
            data.update(changed)
            with self.subTest(changed=changed), self.assertRaisesRegex(
                    ValueError, "paired_archive_scope"):
                audit_historical_baseline(pair(), data)

    def test_no_overconfidence_from_higher_hit_rate(self):
        result = audit_historical_baseline(pair(), manifest())
        self.assertGreater(result["xg_top_choice_accuracy_minus_goals_only"], 0)
        self.assertTrue(result["research_xg_loses_both_overall_proper_scores"])
        self.assertEqual(result["selection_recommendation"], "NO_CALL")
        self.assertFalse(result["model_or_market_outperformance_proven"])
        self.assertFalse(result["automatic_goals_only_replacement_performed"])

    def test_preexisting_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as td:
            output = Path(td) / "baseline_gate.json"
            output.write_text("original")
            self.assertEqual(main([
                "--paired", str(DATA/"xg_paired_backtest.json"),
                "--manifest", str(DATA/"understat_xg_manifest.json"),
                "--output", str(output)]), 2)
            self.assertEqual(output.read_text(), "original")


if __name__ == "__main__":
    unittest.main()
