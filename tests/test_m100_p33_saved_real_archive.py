"""Verify the archived, REAL V8 aggregate record is byte-bound, not remade.

Requires the complete GitHub checkout's three SMALL JSON reports. This is
not a rerun of 45 gzip compressed original source bodies or 3,657 Python cases.
"""
import unittest
from pathlib import Path

from scripts.m100_p33_v8_reliability_gate import verify_p33


class P33OriginalSavedV8ArtifactTests(unittest.TestCase):
    def test_saved_p22_p23_p33_reports_are_full_same_cohort_and_immutable(self):
        root = Path(__file__).resolve().parents[1] / "data" / "matches"
        report = verify_p33(
            (root / "m100_p23_tail_reliability_v8_replay_20261112.json").read_bytes(),
            (root / "m100_p22_full_archive_js_formula_replay_20261112.json").read_bytes(),
            (root / "m100_p33_v8_3657_tail_bias_reconciliation_20261117.json").read_bytes(),
        )
        self.assertEqual(report["historical_paired_fixtures"], 3657)
        self.assertEqual(report["independently_crosschecked_v8_event_cells"], 162)
        self.assertAlmostEqual(report[
            "main_pooled_xg_over2_5_excess_pp"], 4.4292, places=4)
        self.assertFalse(report["real_prematch_data_availability_proven"])
        self.assertFalse(report["original_45_gzip_replayed_now"])
        self.assertFalse(report["production_ready"])

    def test_engine_health_is_research_only(self):
        import engine
        report = engine.health()["research_p33_recorded_v8_bias"]
        self.assertEqual(
            report["status"],
            "P33_SAVED_P22_P23_V8_TAIL_BIAS_RECONCILED_RESEARCH_ONLY")
        self.assertEqual(report["historical_paired_fixtures_verified"], 3657)
        self.assertFalse(report["live_goal_rate_adjustment_authorized"])
        self.assertFalse(report["source_gzip_decompressed_in_this_health_call"])
        self.assertFalse(report["production_ready"])
        self.assertEqual(report["selection_recommendation"], "NO_CALL")


if __name__ == "__main__":
    unittest.main()
