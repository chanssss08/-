"""Pooled sensitivity grids must never claim three fake window degrees of freedom."""
import unittest

from forecast_robustness import audit_forecast_robustness, SHRINKAGES, WINDOWS
from historical_model import forecast_history
from test_historical_model import TARGET, ASOF, CONFIG, history


class ResearchWindowSensitivityIntegrityTests(unittest.TestCase):
    def audit(self, variant):
        return audit_forecast_robustness(
            TARGET, history(), analysis_at_utc=ASOF,
            config={**CONFIG, "research_variant": variant})

    def test_pooled_variants_window_grid_does_not_exaggerate_effective_sensitivity(self):
        for variant in ("pooled", "time_decay_pooled",
                        "time_decay_pooled_dc", "time_decay_pooled_goals_94"):
            with self.subTest(variant=variant):
                report = self.audit(variant)
                self.assertEqual(report["status"], "RESEARCH_PARAMETER_SENSITIVITY")
                self.assertTrue(report["pooled_window_is_history_eligibility_only"])
                self.assertTrue(report["candidate_uses_all_eligible_prior_competition_rows"])
                self.assertFalse(report["window_sweep_valid_as_rate_sensitivity"])
                self.assertEqual(report["effective_probability_parameter_axes"], ["shrinkage"])
                self.assertEqual(report["nominal_grid_cells"], 9)
                self.assertEqual(report["evaluated_nominal_grid_cells"], 9)
                self.assertEqual(report["effective_independent_parameter_cells"], 3)
                self.assertEqual(report["duplicate_nominal_window_cells"], 6)
                self.assertFalse(report["unexpected_window_effect_detected"])
                self.assertTrue(report["review_required"])
                self.assertIn(
                    "pooled_window_only_gates_minimum_history_not_rate_estimation",
                    report["warnings"])
                for prior in SHRINKAGES:
                    same_prior = [tuple(v["probabilities"][k] for k in "HDA")
                                  for v in report["variants"] if v["shrinkage"] == prior]
                    self.assertEqual(len(same_prior), 3)
                    self.assertEqual(len(set(same_prior)), 1)

    def test_baseline_and_goals96_still_use_both_real_parameter_axes(self):
        for variant in ("baseline", "goals_96"):
            with self.subTest(variant=variant):
                report = self.audit(variant)
                self.assertFalse(report["pooled_window_is_history_eligibility_only"])
                self.assertFalse(report["candidate_uses_all_eligible_prior_competition_rows"])
                self.assertTrue(report["window_sweep_valid_as_rate_sensitivity"])
                self.assertEqual(report["effective_probability_parameter_axes"],
                                 ["window", "shrinkage"])
                self.assertEqual(report["nominal_grid_cells"], 9)
                self.assertEqual(report["effective_independent_parameter_cells"], 9)
                self.assertEqual(report["duplicate_nominal_window_cells"], 0)
                self.assertIsNone(report["research_window_controls_pooled_history"])

    def test_sample_time_decay_indicator_matches_selected_candidate(self):
        for variant in ("baseline", "pooled", "goals_96",
                        "time_decay_pooled", "time_decay_pooled_dc",
                        "time_decay_pooled_goals_94"):
            with self.subTest(variant=variant):
                report = self.audit(variant)
                should_decay = variant.startswith("time_decay_pooled")
                self.assertEqual(report["time_decay_applied"], should_decay)
                self.assertEqual(report["samples"]["home"]["time_decay_applied"],
                                 should_decay)
                self.assertEqual(report["samples"]["away"]["time_decay_applied"],
                                 should_decay)
                self.assertFalse(report["strong_direction_authorized"])
                self.assertFalse(report["production_ready"])

    def test_selected_model_probabilities_are_not_changed_by_diagnostic_repair(self):
        for variant in ("baseline", "time_decay_pooled",
                        "time_decay_pooled_goals_94"):
            with self.subTest(variant=variant):
                cfg={**CONFIG,"research_variant":variant}
                before=forecast_history(TARGET,history(),analysis_at_utc=ASOF,config=cfg)
                report=self.audit(variant)
                after=forecast_history(TARGET,history(),analysis_at_utc=ASOF,config=cfg)
                self.assertEqual(before,after)
                self.assertEqual(report["baseline_probabilities"],
                                 before["probabilities"])
                self.assertFalse(report["recommendation_authorized"])

    def test_nonresponsive_equal_probabilities_never_labeled_stable(self):
        # Flat test history has constant xG; nominal grid size alone says
        # nothing about whether a perturbation could move probabilities.
        for variant in ("baseline", "time_decay_pooled",
                        "time_decay_pooled_goals_94"):
            with self.subTest(variant=variant):
                audit = self.audit(variant)
                self.assertEqual(audit["actual_distinct_probability_vectors"], 1)
                self.assertEqual(audit["parameter_stability"], "NON_IDENTIFIABLE_GRID")
                self.assertIn(
                    "sensitivity_grid_cannot_identify_a_probability_effect",
                    audit["warnings"])
                self.assertFalse(audit["strong_direction_authorized"])

    def test_blocked_forecast_never_exposes_grid_probabilities(self):
        report=audit_forecast_robustness(
            TARGET, [], analysis_at_utc=ASOF,
            config={**CONFIG,"research_variant":"time_decay_pooled_goals_94"})
        self.assertEqual(report["status"],"FORECAST_UNAVAILABLE")
        self.assertNotIn("baseline_probabilities",report)
        self.assertFalse(report["production_ready"])


if __name__ == "__main__":
    unittest.main()
