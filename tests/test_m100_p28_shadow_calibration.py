"""P2.8 research-only, chronological shadow 1X2 calibration regression tests."""
from __future__ import annotations

import copy
import unittest

from scripts.m100_p25_temporal_challenger_gate import (
    audit_temporal_challengers, PERIODS, CANDIDATES, LEAGUES,
)
from scripts.m100_p28_shadow_calibration import (
    LOGIT_CAP, _fit_training_only, _score_rows, _tilt, audit_shadow_calibration,
)
from test_m100_p25_temporal_challenger_gate import sample_rows


class P28ShadowCalibrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = sample_rows()

    def test_three_models_five_leagues_three_periods_and_read_only_inputs(self):
        rows = copy.deepcopy(self.base)
        previous = copy.deepcopy(rows)
        audit = audit_shadow_calibration(rows)
        self.assertEqual(rows, previous)
        self.assertEqual(audit["fixtures"], 500)
        self.assertEqual(set(audit["candidate_results"]), set(CANDIDATES))
        self.assertFalse(audit["production_ready"])
        self.assertEqual(audit["selection_recommendation"], "NO_CALL")
        self.assertTrue(audit["original_31_by_31_score_matrix_and_goal_markets_unchanged"])
        self.assertTrue(audit["shadow_1x2_not_jointly_consistent_with_original_totals_or_asian"])
        for variant in CANDIDATES:
            record = audit["candidate_results"][variant]
            self.assertEqual(set(record["periods"]), set(PERIODS))
            self.assertFalse(record["calibration_applied_to_live_probabilities"])
            for period in PERIODS:
                row = record["periods"][period]
                self.assertEqual(row["original"]["fixtures"], row["shadow"]["fixtures"])
                self.assertEqual(set(row["by_league"]), set(LEAGUES))
                for which in ("original", "shadow"):
                    self.assertAlmostEqual(sum(c["predicted_mean"]
                        for c in row[which]["classes"].values()), 1, places=6)

    def test_later_results_cannot_change_fitted_train_parameters(self):
        orig = audit_shadow_calibration(copy.deepcopy(self.base))
        changed = copy.deepcopy(self.base)
        for row in changed:
            if row["date"] >= "2025-08-01":
                row["actual_goals"] = {"home": 2, "away": 0}
        new = audit_shadow_calibration(changed)
        for variant in CANDIDATES:
            a = orig["candidate_results"][variant]
            b = new["candidate_results"][variant]
            self.assertEqual(a["frozen_2024_25_class_intercepts"],
                             b["frozen_2024_25_class_intercepts"])
            self.assertEqual(a["periods"]["2024_25"], b["periods"]["2024_25"])
            self.assertNotEqual(a["periods"]["2025_26"],
                                b["periods"]["2025_26"])

    def test_train_labels_do_change_fitted_parameters(self):
        old = audit_shadow_calibration(copy.deepcopy(self.base))
        changed = copy.deepcopy(self.base)
        for row in changed:
            if row["date"] <= "2025-07-31":
                row["actual_goals"] = {"home": 0, "away": 1}
        new = audit_shadow_calibration(changed)
        self.assertNotEqual(old["candidate_results"]["baseline"][
                            "frozen_2024_25_class_intercepts"],
                            new["candidate_results"]["baseline"][
                            "frozen_2024_25_class_intercepts"])

    def test_original_2024_25_matches_p25_and_calibrated_train_improves_draws(self):
        report = audit_shadow_calibration(copy.deepcopy(self.base))
        p25 = audit_temporal_challengers(copy.deepcopy(self.base))
        for variant in CANDIDATES:
            training = report["candidate_results"][variant]["periods"]["2024_25"]
            self.assertEqual(training["original"]["metrics"]["1x2_log_loss"],
                             p25["by_period"]["2024_25"]["scorecards"][variant][
                                 "metrics"]["1x2_log_loss"])
            self.assertLess(training["shadow"]["metrics"]["1x2_log_loss"],
                            training["original"]["metrics"]["1x2_log_loss"])
            self.assertEqual(training["original"]["classes"]["D"]["observed_fraction"], 1)

    def test_ordering_does_not_change_the_complete_report(self):
        rows = copy.deepcopy(self.base)
        self.assertEqual(audit_shadow_calibration(rows),
                         audit_shadow_calibration(list(reversed(rows))))

    def test_bounded_intercepts_and_away_anchor(self):
        audit = audit_shadow_calibration(copy.deepcopy(self.base))
        for variant in CANDIDATES:
            offsets = audit["candidate_results"][variant][
                "frozen_2024_25_class_intercepts"]
            self.assertEqual(offsets["A"], 0)
            self.assertTrue(all(abs(v) <= LOGIT_CAP + 1e-12
                                for v in offsets.values()))

    def test_missing_five_league_period_rejected(self):
        rows = [r for r in copy.deepcopy(self.base)
                if not (r["date"] >= "2026-08-01" and
                        r["competition"] == LEAGUES[0])]
        with self.assertRaises(ValueError):
            audit_shadow_calibration(rows)

    def test_duplicate_fixture_id_rejected(self):
        rows = copy.deepcopy(self.base)
        rows[1]["match_id"] = rows[0]["match_id"]
        with self.assertRaises(ValueError):
            audit_shadow_calibration(rows)

    def test_bad_total_probabilities_rejected_by_original_gate(self):
        rows = copy.deepcopy(self.base)
        rows[2]["per_variant"]["baseline"]["1x2"]["H"] = 1.2
        with self.assertRaises(ValueError):
            audit_shadow_calibration(rows)

    def test_bare_training_fitter_fails_on_future_labels(self):
        rows = copy.deepcopy(self.base)
        with self.assertRaisesRegex(ValueError, "training_future_label_leakage"):
            _fit_training_only(rows, "baseline")

    def test_zero_shadow_offsets_dont_change_1x2_probabilities(self):
        p = {"H": .41, "D": .29, "A": .30}
        q = _tilt(p, {"H": 0., "D": 0., "A": 0.})
        for key in p:
            self.assertAlmostEqual(q[key], p[key], places=14)

    def test_small_margin_is_an_audit_abstention_not_a_betting_pick(self):
        rows = copy.deepcopy(self.base)[:40]
        for row in rows:
            row["per_variant"]["baseline"]["1x2"] = {
                "H": .36, "D": .35, "A": .29}
        score = _score_rows(rows, "baseline", {"H": 0., "D": 0., "A": 0.})
        self.assertEqual(score["fixed_margin_shadow_no_call"]["eligible_count"], 0)
        self.assertIsNone(score["fixed_margin_shadow_no_call"]["eligible_hit_rate"])

    def test_shadow_uncertainty_does_not_authorize_production(self):
        result = audit_shadow_calibration(copy.deepcopy(self.base))
        for variant in CANDIDATES:
            selected = result["candidate_results"][variant]
            gate = selected["research_only_screen"]
            self.assertFalse(selected["calibration_applied_to_live_probabilities"])
            self.assertFalse(result["independent_forward_validation_passed"])
            self.assertEqual(selected["validation_day_block_uncertainty"][
                "replicates"], 400)
            self.assertTrue(isinstance(
                gate["eligible_for_additional_untouched_testing_only"], bool))


if __name__ == "__main__":
    unittest.main()
