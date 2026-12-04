import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from prematch_fixtures import AS_OF, POLICY, complete


class PrematchCLITests(unittest.TestCase):
    def execute(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.json"
            source.write_text(text, encoding="utf-8")
            return subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / "analyze_prematch.py"),
                                   "--input", str(source)], capture_output=True, text=True, encoding="utf-8")

    def test_complete_synthetic_envelope_runs_actual_gated_engine(self):
        result = self.execute(json.dumps({"match": complete(), "analysis_at_utc": AS_OF, "market_policy": POLICY}))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["model_eligible"])
        self.assertFalse(json.loads(result.stdout)["production_ready"])

    def test_incomplete_record_has_blocked_exit_and_no_probabilities(self):
        result = self.execute(json.dumps({"match": {}}))
        self.assertEqual(result.returncode, 1)
        self.assertIsNone(json.loads(result.stdout)["probabilities"])

    def test_malformed_json_is_input_error(self):
        result = self.execute("not json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stderr)["status"], "INPUT_ERROR")
