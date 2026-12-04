import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import m100_prediction_archive as archive
from test_m100_engine import envelope


class PredictionArchiveTests(unittest.TestCase):
    def create(self, root):
        data = envelope()
        del data["analysis_at_utc"]
        with patch.object(archive, "now", side_effect=["2026-10-21T10:00:00Z", "2026-10-21T10:00:01Z"]):
            return archive.freeze(data, root, model_commit_sha="a" * 40)

    def test_round_trip_recomputes_and_never_claims_authenticated_time(self):
        with tempfile.TemporaryDirectory() as root:
            first = self.create(root)
            second = self.create(root)
            self.assertNotEqual(first, second)
            report = archive.audit(first)
            self.assertEqual(report["issues"], [])
            self.assertFalse(report["external_timestamp_verified"])
            self.assertFalse(report["production_ready"])

    def test_refuses_caller_backdating_and_postkickoff_completion(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaises(ValueError):
                archive.freeze(envelope(), root, model_commit_sha="a" * 40)
            data = envelope()
            del data["analysis_at_utc"]
            with patch.object(archive, "now", side_effect=["2026-10-21T10:00:00Z", "2030-01-01T00:00:00Z"]):
                with self.assertRaises(ValueError):
                    archive.freeze(data, root, model_commit_sha="a" * 40)
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_tampering_and_rehashing_output_still_fails_recomputation(self):
        with tempfile.TemporaryDirectory() as root:
            folder = self.create(root)
            path = folder / "prediction.json"
            result = json.loads(path.read_bytes())
            result["research_forecast"]["probabilities"] = {"H": .9, "D": .05, "A": .05}
            path.write_bytes(archive.encoded(result))
            self.assertIn("prediction.json_hash_mismatch", archive.audit(folder)["issues"])
            mp = folder / "manifest.json"
            manifest = json.loads(mp.read_bytes())
            manifest["file_sha256"]["prediction.json"] = archive.digest(path.read_bytes())
            mp.write_bytes(archive.encoded(manifest))
            self.assertIn("recomputed_prediction_mismatch", archive.audit(folder)["issues"])

    def test_old_model_scope_and_changed_source_are_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            folder = self.create(root)
            mp = folder / "manifest.json"
            manifest = json.loads(mp.read_bytes())
            manifest["model_scope"] = "full_m99_engine"
            manifest["source_sha256"] = {}
            mp.write_bytes(archive.encoded(manifest))
            issues = archive.audit(folder)["issues"]
            self.assertIn("unsupported_schema_or_model_scope", issues)
            self.assertIn("source_snapshot_mismatch", issues)

    def test_incomplete_archive_is_blocked(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(archive.audit(root)["status"], "BLOCKED")

    def test_changed_sources_during_calculation_do_not_publish(self):
        data = envelope()
        del data["analysis_at_utc"]
        with tempfile.TemporaryDirectory() as root, patch.object(archive, "now", return_value="2026-10-21T10:00:00Z"):
            with patch.object(archive, "source_hashes", side_effect=[{"a": "1"}, {"a": "2"}]):
                with self.assertRaises(ValueError):
                    archive.freeze(data, root, model_commit_sha="a" * 40)
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_scoring_requires_separate_matching_final_result_and_keeps_freeze(self):
        with tempfile.TemporaryDirectory() as root:
            folder = self.create(root)
            before = {p.name: p.read_bytes() for p in folder.iterdir()}
            result = {**envelope()["target"], "completed": True,
                      "home_goals": 2, "away_goals": 1,
                      "retrieved_at_utc": "2026-10-25T10:00:00Z",
                      "source_url": "https://source.example/result",
                      "source_body_sha256": "b" * 64}
            with patch.object(archive, "now", return_value="2026-10-25T10:01:00Z"):
                report = archive.score(folder, result)
                self.assertEqual(report["actual"], "H")
                self.assertFalse(report["production_ready"])
                self.assertGreaterEqual(report["brier_sum_three_classes"], 0)
                for key, value in [("match_id", "wrong"), ("home_team", "wrong"),
                                   ("completed", False), ("home_goals", True),
                                   ("retrieved_at_utc", "2030-01-01T00:00:00Z")]:
                    with self.subTest(key=key), self.assertRaises(ValueError):
                        archive.score(folder, {**result, key: value})
            self.assertEqual(before, {p.name: p.read_bytes() for p in folder.iterdir()})
