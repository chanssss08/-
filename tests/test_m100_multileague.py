import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from scripts.evaluate_m100_multileague import run
from test_m100_calendar import sample


class MultiLeagueTests(unittest.TestCase):
    def prepare(self, root):
        rows, outcomes = sample()
        raw = json.dumps({"rows": rows, "outcomes": outcomes}).encode()
        (root / "history.json").write_bytes(raw)
        manifest = {"schema_version": 1, "competitions": [{"competition": "League", "history": [
            {"path": "history.json", "sha256": hashlib.sha256(raw).hexdigest()}]}]}
        (root / "manifest.json").write_text(json.dumps(manifest))
        return manifest

    def test_reproducible_competition_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); self.prepare(root)
            first = run(root / "manifest.json")
            self.assertEqual(first, run(root / "manifest.json"))
            self.assertEqual(first["competitions"]["League"]["evaluated_matches"], 30)
            self.assertFalse(first["untouched_holdout"])

    def test_tampered_input_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); self.prepare(root)
            (root / "history.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                run(root / "manifest.json")

    def test_cross_competition_and_escaping_path_rejected(self):
        for change in ("competition", "path"):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp); manifest = self.prepare(root)
                if change == "competition":
                    manifest["competitions"][0]["competition"] = "Wrong"
                else:
                    manifest["competitions"][0]["history"][0]["path"] = "../outside.json"
                (root / "manifest.json").write_text(json.dumps(manifest))
                with self.assertRaises(ValueError):
                    run(root / "manifest.json")
