"""Deterministic replay checks for original M100 frozen predictions."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts.m100_durable_frozen_forecast_archive import empty_index, ingest
from scripts.m100_frozen_forecast_replay import replay_cohort
from test_m100_durable_espn_postmatch_bytes import observed_context, ROOT


class FrozenForecastReplayTests(unittest.TestCase):
    def test_original_source_bundle_reproduces_its_frozen_prediction(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, match_id, frozen, _, _ = observed_context(tmp)
            archive = Path(tmp) / "forecast_archive"
            index, _ = ingest(registry, empty_index(), frozen_root=frozen, archive_root=archive)
            report = replay_cohort(registry, index, archive, timeout_seconds=30)
            self.assertEqual(report["replayed_cases"], 1)
            self.assertEqual(report["matched"], 1)
            self.assertEqual(report["mismatched"], 0)
            self.assertEqual(report["errors"], 0)
            self.assertTrue(report["complete_cohort_replayed"])
            self.assertTrue(report["all_original_predictions_reproduced"])
            self.assertTrue(report["network_and_child_process_access_denied_in_replay"])
            self.assertFalse(report["production_ready"])
            self.assertEqual(report["cases"][0]["match_id"], match_id)

    def test_replay_refuses_incomplete_or_empty_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            registry, _, _, frozen, _, _ = observed_context(tmp)
            with self.assertRaisesRegex(ValueError, "incomplete_frozen_archive"):
                replay_cohort(registry, empty_index(), Path(tmp)/"missing_archive")

    def test_live_forecast_archive_is_complete_before_replay_gate(self):
        registry = json.loads((ROOT/"data/matches/m100_forward_freeze_registry.json").read_bytes())
        index = json.loads((ROOT/"data/matches/m100_durable_frozen_forecasts_index.json").read_bytes())
        self.assertEqual(len(index["cases"]), 34)
        self.assertEqual(len(index["runs"]), 3)
        self.assertFalse(index["production_ready"])
        self.assertTrue(index["original_model_inputs_persisted"])

    def test_replay_code_is_wired_into_release_and_research_workflows(self):
        release = (ROOT/".github/workflows/m99_release_gate.yml").read_text()
        workflow = (ROOT/".github/workflows/m100-forward-postmatch.yml").read_text()
        self.assertIn("scripts/m100_frozen_forecast_replay.py", release)
        self.assertIn("m100_frozen_forecast_replay_ci.json", release)
        self.assertIn("scripts/m100_frozen_forecast_replay.py", workflow)
        self.assertIn("test_m100_frozen_forecast_replay.py", workflow)


if __name__ == "__main__":
    unittest.main()
