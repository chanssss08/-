"""P3.7 tests use *only synthetic* source-like scorecards, not actual games."""
import copy
import unittest
from scripts.m100_p37_aggregate_reliability import (
    PERIOD_COUNTS, LEAGUES, EVENTS, METRICS, verify_aggregated_reliability,
)

CANDIDATES = ("baseline", "goals_only", "goals_xg_blend_50")


def summary(n):
    original = {key: (0.8 if key.endswith("log_loss") else 0.4 if key == "over_btts_fourclass_brier" else 0.2) for key in METRICS}
    joint = {key: round(v + .01, 8) for key, v in original.items()}
    return {
        "fixtures": n,
        "proper_scores": {"original": original, "joint": joint},
        "event_reliability": {event: {"original_mean_forecast": 0.5,
                                     "joint_mean_forecast": 0.49} for event in EVENTS},
    }


def receipt():
    periods = {}
    for period, n in PERIOD_COUNTS.items():
        card = summary(n)
        card["by_league"] = {league: summary(n//5 + (i < n%5)) for i, league in enumerate(LEAGUES)}
        card["paired_calendar_day_uncertainty"] = {
            "days": 100, "replicates": 200, "seed": 20261117,
            "paired_by_fixture_and_calendar_day": True,
            "descriptive_not_independent_forward_significance": True,
            "intervals_joint_minus_original": {
                "fourclass_brier": [-0.02, 0.02],
                "one_sided_3plus_brier": [-0.01, 0.01],
            },
        }
        periods[period] = card
    return {"fourclass_over_under_btts_and_unilateral_tail_scores": {
        name: {"pooled": summary(3657), "by_period": copy.deepcopy(periods)}
        for name in CANDIDATES}}


class P37AggregateTests(unittest.TestCase):
    def assert_blocked(self, obj, reason):
        self.assertEqual(verify_aggregated_reliability(obj, CANDIDATES), (False, reason))

    def test_valid_synthetic_report_passes(self):
        self.assertTrue(verify_aggregated_reliability(receipt(), CANDIDATES)[0])

    def test_league_score_inflation_rejected(self):
        obj = receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2025_26"]["by_league"][LEAGUES[0]]["proper_scores"]["joint"]["over_btts_fourclass_brier"] += .1
        self.assert_blocked(obj, "p37_weighted_proper_score_inconsistent")

    def test_pooled_score_rewrite_rejected(self):
        obj = receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["goals_only"]["pooled"]["proper_scores"]["original"]["btts_yes_brier"] += .001
        self.assert_blocked(obj, "p37_weighted_proper_score_inconsistent")

    def test_fabricated_forecast_mean_rejected(self):
        obj = receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2024_25"]["event_reliability"]["over_2_5"]["joint_mean_forecast"] = .7
        self.assert_blocked(obj, "p37_weighted_forecast_mean_inconsistent")

    def test_corrupt_league_forecast_rejected(self):
        obj = receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["goals_xg_blend_50"]["by_period"]["2025_26"]["by_league"][LEAGUES[1]]["event_reliability"]["one_sided_3plus"]["original_mean_forecast"] = .51
        self.assert_blocked(obj, "p37_weighted_forecast_mean_inconsistent")

    def test_missing_or_wrong_day_block_rejected(self):
        obj = receipt()
        del obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2024_25"]["paired_calendar_day_uncertainty"]
        self.assert_blocked(obj, "p37_missing_day_block_uncertainty")
        obj = receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2024_25"]["paired_calendar_day_uncertainty"]["replicates"] = 199
        self.assert_blocked(obj, "p37_invalid_day_block_sampling_provenance")

    def test_day_block_fake_significance_rejected(self):
        obj = receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2024_25"]["paired_calendar_day_uncertainty"]["descriptive_not_independent_forward_significance"] = False
        self.assert_blocked(obj, "p37_invalid_day_block_sampling_provenance")

    def test_invalid_bootstrap_interval_rejected(self):
        for bounds in ([.2, -.2], [float("nan"), 0.2], [-3, .4], "a"):
            with self.subTest(bounds=bounds):
                obj = receipt()
                obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2024_25"]["paired_calendar_day_uncertainty"]["intervals_joint_minus_original"]["fourclass_brier"] = bounds
                self.assert_blocked(obj, "p37_invalid_day_block_interval_bounds")

    def test_boolean_sample_count_rejected(self):
        obj = receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2026_27_partial"]["by_league"][LEAGUES[0]]["fixtures"] = True
        self.assert_blocked(obj, "p37_aggregate_fixture_denominator_mismatch")

    def test_score_rounding_tolerance_accepted(self):
        obj = receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2024_25"]["proper_scores"]["joint"]["over_btts_fourclass_brier"] += 2e-8
        self.assertTrue(verify_aggregated_reliability(obj, CANDIDATES)[0])


if __name__ == "__main__":
    unittest.main()
