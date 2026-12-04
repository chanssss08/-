"""P2.6 score-matrix-derived, no-fit choice class and margin regression tests."""
from __future__ import annotations

import copy
import unittest
from unittest.mock import patch

from scripts.m100_p26_direction_bias_audit import audit_direction_bias, _direction_rows
from test_m100_p25_temporal_challenger_gate import sample_rows


class DirectionBiasAuditTests(unittest.TestCase):
    def test_three_period_five_league_real_matrix_choices_are_not_changed(self):
        rows = sample_rows()
        original = copy.deepcopy(rows)
        report = audit_direction_bias(rows)
        self.assertEqual(rows, original)
        self.assertEqual(report["fixtures"], 500)
        self.assertEqual(len(report["periods"]), 3)
        for period in report["periods"].values():
            self.assertEqual(len(period["by_league"]), 5)
            for candidate in period["candidates"].values():
                self.assertAlmostEqual(sum(x["probability_mean"]
                                           for x in candidate["classes"].values()), 1)
                self.assertAlmostEqual(sum(x["observed_fraction"]
                                           for x in candidate["classes"].values()), 1)
                self.assertEqual(sum(x["fixtures"] for x in
                                     candidate["selection_margin_bands"].values()),
                                 candidate["fixtures"])
        self.assertFalse(report["candidate_changed"])
        self.assertFalse(report["production_ready"])
        self.assertEqual(report["selection_recommendation"], "NO_CALL")

    def test_reverse_order_has_identical_report(self):
        rows = sample_rows()
        self.assertEqual(audit_direction_bias(rows),
                         audit_direction_bias(list(reversed(rows))))

    def test_home_top_pick_overrepresentation_and_draw_underprediction(self):
        report = audit_direction_bias(sample_rows())
        train = report["periods"]["2024_25"]["candidates"]["baseline"]
        self.assertEqual(train["classes"]["H"]["top_choice_fraction"], 1.0)
        self.assertEqual(train["classes"]["D"]["observed_fraction"], 1.0)
        self.assertAlmostEqual(train["classes"]["D"]["predicted_minus_observed"], -.76)
        self.assertEqual(train["top_choice_accuracy"], 0)
        self.assertEqual(train["selection_margin_bands"]["medium"]["fixtures"], 200)

    def test_empty_and_tiny_margin_bands_have_no_fake_hit_rate(self):
        row = sample_rows()[0]
        card = _direction_rows([row], "baseline")
        self.assertFalse(card["assessable"])
        self.assertEqual(card["fixtures"], 1)
        for band in card["selection_margin_bands"].values():
            self.assertFalse(band["assessable"])
            self.assertIsNone(band["top_choice_accuracy"])
        self.assertEqual(_direction_rows([], "baseline"),
                         {"fixtures": 0, "assessable": False})

    def test_corrupted_original_probabilities_fail_parent_validator(self):
        rows = sample_rows()
        rows[0]["per_variant"]["baseline"]["1x2"]["H"] = 2.0
        with self.assertRaises(ValueError):
            audit_direction_bias(rows)

    def test_duplicate_fixture_fails_closed(self):
        rows = sample_rows()
        rows[1]["match_id"] = rows[0]["match_id"]
        with self.assertRaises(ValueError):
            audit_direction_bias(rows)

    def test_cross_report_drift_blocks_success(self):
        rows = sample_rows()
        from scripts.m100_p25_temporal_challenger_gate import audit_temporal_challengers
        original = audit_temporal_challengers(rows)
        original["by_period"]["2025_26"]["scorecards"]["baseline"]["metrics"][
            "1x2_log_loss"] += .01
        with patch("scripts.m100_p26_direction_bias_audit.audit_temporal_challengers",
                   return_value=original), self.assertRaisesRegex(ValueError, "p26_p25"):
            audit_direction_bias(rows)


if __name__ == "__main__":
    unittest.main()
