import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import m100_prediction_archive as archive
from scripts import m100_release_gate as gate
from scripts import validate_release_gate as release
from test_m100_engine import envelope


class M100ReleaseGateTests(unittest.TestCase):
    def fixture(self, root):
        data = envelope()
        del data["analysis_at_utc"]
        with patch.object(archive, "now", return_value="2026-10-21T10:00:00Z"):
            folder = archive.freeze(data, root, model_commit_sha="a" * 40)
        index = {"schema_version": 1, "model_scope": archive.SCOPE,
                 "planned_match_ids": ["target"], "entries": [{"archive": folder.name, "match_id": "target"}]}
        return folder, index

    def write(self, root, index):
        (root / "m100_evidence_index.json").write_bytes(archive.encoded(index))

    def test_missing_and_legacy_pass_never_satisfy_m100_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "prediction_provenance_audit.json").write_text('{"status":"PASS"}')
            result = gate.build(root)
            self.assertFalse(result["production_gate_open"])
            self.assertFalse(result["legacy_reports_used_as_m100_validation"])
            self.assertEqual(result["scored_matches"], 0)

    def test_pending_and_missing_planned_predictions_are_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder, index = self.fixture(root)
            index["planned_match_ids"].append("not-frozen")
            self.write(root, index)
            result = gate.build(root)
            self.assertEqual(result["pending_match_ids"], ["target"])
            self.assertEqual(result["missing_match_ids"], ["not-frozen"])
            self.assertEqual(result["audited_archives"], 1)

    def test_scoring_replays_raw_evidence_and_false_authentication_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder, index = self.fixture(root)
            outcome = {**envelope()["target"], "completed": True, "home_goals": 1, "away_goals": 1,
                       "retrieved_at_utc": "2026-10-25T00:00:00Z",
                       "source_url": "https://example.org/result", "source_body_sha256": "c" * 64}
            source = archive.encoded({**envelope()["target"], "completed": True,
                                      "home_goals": 1, "away_goals": 1})
            outcome["source_body_sha256"] = archive.digest(source)
            (root / "outcome_raw.json").write_bytes(source)
            (root / "outcome.json").write_bytes(archive.encoded(outcome))
            index["entries"][0]["outcome"] = "outcome.json"
            index["entries"][0]["outcome_raw"] = "outcome_raw.json"
            index.update(external_timestamp_verified=True, untouched_holdout_verified=True)
            self.write(root, index)
            with patch.object(archive, "now", return_value="2026-10-25T01:00:00Z"):
                result = gate.build(root)
            self.assertEqual(result["scored_matches"], 1)
            self.assertGreater(result["metrics"]["log_loss"], 0)
            self.assertFalse(result["production_gate_open"])
            self.assertFalse(result["untouched_holdout_verified"])
            index["entries"].append(index["entries"][0])
            self.write(root, index)
            with patch.object(archive, "now", return_value="2026-10-25T01:00:00Z"):
                self.assertTrue(any("duplicate" in s for s in gate.build(root)["blockers"]))

    def test_path_escape_and_public_release_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                gate.local_path(root, "../outside")
            (root / "model.py").write_text('VERSION = "M100.0.0"\n')
            output = root / "release_gate_audit.json"
            with patch.object(release, "ROOT", root), patch.object(release, "DATA", root), patch.object(release, "OUTPUT", output):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(release.main(), 0)
            result = json.loads(output.read_bytes())
            self.assertEqual(result["model_scope"], archive.SCOPE)
            self.assertFalse(result["legacy_reports_used_as_m100_validation"])
