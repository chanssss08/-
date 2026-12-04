"""P2.5 fixed temporal model choice and later-period paired scoring tests."""
from __future__ import annotations

import copy
from datetime import date, timedelta
import unittest

from scripts.m100_p23_reliability_tail_audit import _tail_events_from_buckets, GOAL_BUCKETS
from scripts.m100_p25_temporal_challenger_gate import (
    audit_temporal_challengers, LEAGUES, MIN_PER_LEAGUE, CANDIDATES, PERIODS,
)


def sample_rows():
    bucket = dict(zip(GOAL_BUCKETS,
                      (.07, .17, .26, .21, .14, .08, .04, .02, .01)))
    events = _tail_events_from_buckets(bucket)
    events["btts_yes"] = .5
    variants = {
        "baseline": {"H": .47, "D": .24, "A": .29},
        "goals_only": {"H": .42, "D": .35, "A": .23},
        "goals_xg_blend_50": {"H": .445, "D": .295, "A": .26},
    }
    n_by_period = {"2024_25": 40, "2025_26": 40,
                   "2026_27_partial": 20}
    out = []
    for s, (label, (begin, _)) in enumerate(PERIODS.items()):
        for day in range(n_by_period[label]):
            for league_ix, league in enumerate(LEAGUES):
                # Training is draw-rich; changes to later outcomes cannot
                # alter the 2024-25-only training winner.
                h, a = ((1, 1) if s != 2 else (0, 1))
                out.append({
                    "match_id": f"{label}-{league_ix}-{day}",
                    "date": (date.fromisoformat(begin) + timedelta(days=day)).isoformat(),
                    "competition": league,
                    "actual_goals": {"home": h, "away": a},
                    "per_variant": {
                        candidate: {"1x2": dict(probs),
                                    "goal_buckets": dict(bucket),
                                    "events": dict(events)}
                        for candidate, probs in variants.items()},
                })
    return out


class P25TemporalResearchTests(unittest.TestCase):
    def test_full_three_period_all_league_split_and_read_only(self):
        rows = sample_rows()
        before = copy.deepcopy(rows)
        report = audit_temporal_challengers(rows)
        self.assertEqual(report["fixtures"], 500)
        self.assertEqual(rows, before)
        self.assertEqual(set(report["by_period"]), set(PERIODS))
        for period in PERIODS:
            self.assertEqual(set(report["by_period"][period]["by_league"]), set(LEAGUES))
            self.assertGreaterEqual(report["by_period"][period]["calendar_days"], 20)
        self.assertTrue(report["all_candidates_evaluated_on_same_outcomes"])
        self.assertFalse(report["production_ready"])
        self.assertEqual(report["selection_recommendation"], "NO_CALL")

    def test_training_choice_only_uses_training_and_later_scores_still_move(self):
        original = sample_rows()
        before = audit_temporal_challengers(original)
        self.assertEqual(before["training_selected_candidate"], "goals_only")
        changed = copy.deepcopy(original)
        for row in changed:
            if row["date"] >= "2025-08-01":
                row["actual_goals"] = {"home": 2, "away": 1}
        after = audit_temporal_challengers(changed)
        self.assertEqual(before["training_selected_candidate"],
                         after["training_selected_candidate"])
        self.assertEqual(before["by_period"]["2024_25"], after["by_period"]["2024_25"])
        self.assertNotEqual(before["by_period"]["2025_26"], after["by_period"]["2025_26"])

    def test_candidate_can_pass_train_but_fail_later_gate(self):
        report = audit_temporal_challengers(sample_rows())
        gate = report["research_challenger_screen"]
        self.assertTrue(gate["validation_1x2_logloss_and_brier_better"])
        self.assertFalse(gate["later_partial_1x2_logloss_and_brier_nonworse"])
        self.assertFalse(gate["passed_for_further_future_testing_only"])
        self.assertFalse(report["chosen_candidate_deployed"])

    def test_mass_metrics_and_draw_observed_fraction(self):
        report = audit_temporal_challengers(sample_rows())
        card = report["by_period"]["2024_25"]["scorecards"]["baseline"]
        self.assertAlmostEqual(card["draw_observed_fraction"], 1)
        self.assertAlmostEqual(card["draw_predicted_mean"], .24)
        self.assertAlmostEqual(card["total_6plus_predicted_mean"], .07)
        self.assertEqual(card["total_6plus_observed_count"], 0)
        self.assertEqual(card["fixtures"], 200)

    def test_identical_rows_in_reversed_order_give_same_result(self):
        rows = sample_rows()
        self.assertEqual(audit_temporal_challengers(rows),
                         audit_temporal_challengers(list(reversed(rows))))

    def test_missing_league_period_blocks_no_fake_partial_success(self):
        rows = [row for row in sample_rows() if not (
            row["competition"] == LEAGUES[0] and row["date"] >= "2026-08-01")]
        with self.assertRaisesRegex(ValueError, "incomplete_league_period"):
            audit_temporal_challengers(rows)

    def test_duplicate_fixture_id_is_not_counted_twice(self):
        rows = sample_rows()
        rows[1]["match_id"] = rows[0]["match_id"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            audit_temporal_challengers(rows)

    def test_out_of_scope_match_or_date_rejected(self):
        a = sample_rows()
        a[0]["competition"] = "international_friendly"
        with self.assertRaisesRegex(ValueError, "out_of_scope_competition"):
            audit_temporal_challengers(a)
        b = sample_rows()
        b[0]["date"] = "2027-01-01"
        with self.assertRaisesRegex(ValueError, "outside_predeclared"):
            audit_temporal_challengers(b)

    def test_corrupted_buckets_or_events_fail_closed(self):
        for corruption in ("mass", "tail"):
            rows = sample_rows()
            if corruption == "mass":
                rows[0]["per_variant"]["baseline"]["goal_buckets"]["8+"] += .05
            else:
                rows[0]["per_variant"]["baseline"]["events"]["total_6plus"] += .2
            with self.subTest(corruption=corruption), self.assertRaises(ValueError):
                audit_temporal_challengers(rows)

    def test_wrong_models_must_not_silently_drop_a_candidate(self):
        rows = sample_rows()
        del rows[0]["per_variant"]["goals_only"]
        with self.assertRaisesRegex(ValueError, "missing_or_extra_fixed_candidate"):
            audit_temporal_challengers(rows)

    def test_retroactive_publication_and_live_accuracy_always_unproven(self):
        report = audit_temporal_challengers(sample_rows())
        for name in ("upstream_source_publication_times_authenticated",
                     "predeclared_untouched_live_cohort_verified",
                     "chosen_candidate_deployed", "retrained_goal_rates_or_weights"):
            self.assertFalse(report[name])
        self.assertFalse(report["asian_handicap_prices_or_roi_evaluated"])


if __name__ == "__main__":
    unittest.main()
