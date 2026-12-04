"""P2.3 operational health faithfully warns on real overestimated 6+/8+ tails."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import engine


class P23HealthTailResearchTests(unittest.TestCase):
    def test_actual_archive_replay_exposes_goal_tail_overforecast_not_fake_improvement(self):
        health = engine.health()
        risk = health["historical_goal_tail_risk"]
        self.assertEqual(risk["status"],
                         "P23_RESEARCH_GOAL_TAIL_OVERFORECAST_AUDIT_ONLY")
        self.assertEqual(risk["historical_paired_matches"], 3657)
        self.assertTrue(risk["high_goal_thresholds"]["total_6plus"][
            "xg_forecast_exceeds_frequency"])
        self.assertTrue(risk["high_goal_thresholds"]["total_6plus"][
            "hybrid_forecast_exceeds_frequency"])
        self.assertEqual(risk["high_goal_thresholds"]["total_6plus"][
            "observed_matches"], 239)
        self.assertEqual(risk["high_goal_thresholds"]["total_8plus"][
            "observed_matches"], 27)
        self.assertTrue(risk["high_goal_thresholds"]["total_8plus"][
            "fewer_than_50_observed"])
        self.assertFalse(risk["goal_tail_wager_or_confidence_authorized"])
        self.assertFalse(risk["source_original_time_authenticated"])
        self.assertFalse(risk["numerical_forecast_changed"])
        self.assertFalse(health["production_ready"])

    def test_missing_original_evidence_is_blocked_not_treated_as_valid_calibration(self):
        with TemporaryDirectory() as td, patch.object(
                engine, "__file__", str(Path(td) / "engine.py")):
            risk = engine._historical_tail_risk_health()
        self.assertEqual(risk["status"],
                         "BLOCKED_UNVERIFIED_HISTORICAL_TAIL_AUDIT")
        self.assertFalse(risk["rare_goal_tail_calibration_verified"])
        self.assertFalse(risk["production_ready"])


if __name__ == "__main__":
    unittest.main()
