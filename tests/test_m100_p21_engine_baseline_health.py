"""P2.1 engine health must not promise xG superiority from stale research."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import engine


class EngineHistoricalBaselineHealthTests(unittest.TestCase):
    def test_real_stored_retro_comparator_reports_actual_loss(self):
        health = engine.health()
        self.assertFalse(health["production_ready"])
        self.assertEqual(health["status"], "DEGRADED")
        baseline = health["historical_baseline_challenger"]
        self.assertEqual(baseline["original_paired_samples"], 7065)
        self.assertEqual(baseline["archive_row_gap_since_paired_scorecard"], 350)
        self.assertEqual(baseline["xg_minus_goals_only_proper_score"],
                         {"log_loss": .001053, "brier_score": .000662})
        self.assertTrue(baseline["goals_only_won_both_historical_losses"])
        self.assertFalse(baseline["research_xg_outperformance_proven"])
        self.assertFalse(baseline["numerical_forecast_changed"])

    def test_missing_scorecard_fails_closed_and_is_not_a_success(self):
        with TemporaryDirectory() as td, patch.object(
                engine, "__file__", str(Path(td)/"engine.py")):
            report = engine.health()
        self.assertEqual(report["historical_baseline_challenger"]["status"],
                         "BLOCKED_MISSING_OR_UNVERIFIED_HISTORICAL_BASELINE")
        self.assertFalse(report["historical_baseline_challenger"][
            "strong_model_direction_authorized"])
        self.assertFalse(report["production_ready"])


if __name__ == "__main__":
    unittest.main()
