"""Synthetic P3.6 receipt tests. No real historical replay is claimed."""
import copy
import unittest

from scripts.m100_p36_receipt_integrity import (
    EVENTS, LEAGUES, METRICS, PERIOD_COUNTS, PARTITIONS,
    verify_p31_deep_receipt,
)

CANDIDATES = ("baseline", "goals_only", "goals_xg_blend_50")


def _sum_hist(cards):
    return {key: sum(card["joint_outcome_partition_counts"][key] for card in cards)
            for key in PARTITIONS}


def _sum_events(cards):
    return {key: sum(card["event_reliability"][key]["observed_count"] for card in cards)
            for key in EVENTS}


def _summary(n, hist, counts=None):
    if counts is None:
        over_no = hist["over_no_btts"]
        counts = {
            "over_2_5": hist["over_btts"] + over_no,
            "btts_yes": hist["over_btts"] + hist["under_btts"],
            "both_teams_score_and_over_2_5": hist["over_btts"],
            "over_2_5_without_btts": over_no,
            "one_sided_3plus": over_no,
            "one_sided_5plus": 0,
            "home_wins_by_3plus": over_no // 2,
            "away_wins_by_3plus": over_no - over_no // 2,
        }
    original = {name: (1.0 if name.endswith("log_loss") else
                       0.5 if name == "over_btts_fourclass_brier" else 0.2)
                for name in METRICS}
    joint = {name: round(value - 0.01, 8) for name, value in original.items()}
    return {
        "fixtures": n, "joint_outcome_partition_counts": dict(hist),
        "raw_results_used_only_as_scoring_labels": True,
        "event_reliability": {
            key: {"observed_count": c, "observed_fraction": round(c / n, 8),
                  "original_mean_forecast": 0.4, "joint_mean_forecast": 0.41,
                  "rare_event_below_50_observations": c < 50}
            for key, c in counts.items()},
        "proper_scores": {"original": original, "joint": joint},
        "joint_minus_original": {name: -0.01 for name in METRICS},
    }


def _split_hist(n):
    a = n // 4
    return {PARTITIONS[0]: a, PARTITIONS[1]: a,
            PARTITIONS[2]: a, PARTITIONS[3]: n - 3*a}


def valid_p31_receipt():
    periods = {}
    for period, n in PERIOD_COUNTS.items():
        leagues = {}
        for index, league in enumerate(LEAGUES):
            count = n // 5 + (index < n % 5)
            leagues[league] = _summary(count, _split_hist(count))
        card = _summary(n, _sum_hist(leagues.values()), _sum_events(leagues.values()))
        card["by_league"] = leagues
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
    pooled = _summary(3657, _sum_hist(periods.values()), _sum_events(periods.values()))
    template = {
        "pooled": pooled, "by_period": periods,
        "all_forecasts_from_same_original_or_joint_matrix": True,
        "new_weights_learned_from_outcomes": False,
    }
    return {
        "same_original_case_hash": "a" * 64,
        "historical_2024_25_training_inspected": True,
        "subsequent_2025_26_and_2026_27_not_untouched_holdouts": True,
        "fourclass_over_under_btts_and_unilateral_tail_scores": {
            name: copy.deepcopy(template) for name in CANDIDATES},
    }


class P36NestedIntegrityTests(unittest.TestCase):
    def check(self, receipt):
        return verify_p31_deep_receipt(receipt, CANDIDATES)

    def test_valid_synthetic_structure_passes(self):
        self.assertEqual(self.check(valid_p31_receipt()),
                         (True, "p36_nested_same_fixture_scorecards_reconciled"))

    def test_candidate_event_rate_tamper_rejected(self):
        obj = valid_p31_receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2024_25"]["event_reliability"]["over_2_5"]["observed_fraction"] = .99
        self.assertFalse(self.check(obj)[0])

    def test_missing_actual_label_event_rejected(self):
        obj = valid_p31_receipt()
        del obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["goals_only"]["pooled"]["event_reliability"]["one_sided_3plus"]
        self.assertFalse(self.check(obj)[0])

    def test_mutated_league_cohort_rejected(self):
        obj = valid_p31_receipt()
        card = obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["by_period"]["2025_26"]["by_league"][LEAGUES[0]]
        card["joint_outcome_partition_counts"]["over_no_btts"] += 1
        self.assertFalse(self.check(obj)[0])

    def test_different_candidate_labels_rejected(self):
        obj = valid_p31_receipt()
        card = obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["goals_only"]["pooled"]
        card["joint_outcome_partition_counts"]["over_btts"] += 1
        card["joint_outcome_partition_counts"]["under_no_btts"] -= 1
        self.assertFalse(self.check(obj)[0])

    def test_nan_score_and_wrong_delta_rejected(self):
        for value, field in ((float("nan"), "original"), (2., "joint")):
            with self.subTest(value=value):
                obj = valid_p31_receipt()
                card = obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["pooled"]
                card["proper_scores"][field]["over_2_5_brier"] = value
                self.assertFalse(self.check(obj)[0])
        obj = valid_p31_receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["pooled"]["joint_minus_original"]["btts_yes_brier"] = 0.4
        self.assertFalse(self.check(obj)[0])

    def test_missing_hash_or_false_holdout_claim_rejected(self):
        for field, value in (("same_original_case_hash", "garbage"),
                             ("subsequent_2025_26_and_2026_27_not_untouched_holdouts", False)):
            with self.subTest(field=field):
                obj = valid_p31_receipt()
                obj[field] = value
                self.assertFalse(self.check(obj)[0])

    def test_bad_flag_and_boolean_denominator_rejected(self):
        obj = valid_p31_receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["pooled"]["fixtures"] = True
        self.assertFalse(self.check(obj)[0])
        obj = valid_p31_receipt()
        obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["new_weights_learned_from_outcomes"] = True
        self.assertFalse(self.check(obj)[0])

    def test_forged_one_sided_margin_rejected(self):
        obj = valid_p31_receipt()
        card = obj["fourclass_over_under_btts_and_unilateral_tail_scores"]["baseline"]["pooled"]
        card["event_reliability"]["home_wins_by_3plus"]["observed_count"] = 0
        card["event_reliability"]["home_wins_by_3plus"]["observed_fraction"] = 0
        self.assertFalse(self.check(obj)[0])


if __name__ == "__main__":
    unittest.main()
