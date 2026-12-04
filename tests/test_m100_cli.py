import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_m100_engine import envelope

ROOT = Path(__file__).resolve().parents[1]


class M100CliTests(unittest.TestCase):
    def test_real_entry_and_exclusive_output(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory, "input.json"), Path(directory, "result.json")
            source.write_text(json.dumps(envelope()), encoding="utf-8")
            command = [sys.executable, str(ROOT / "analyze_m100.py"), "--input", str(source), "--output", str(target)]
            first = subprocess.run(command, capture_output=True)
            self.assertEqual(first.returncode, 0, first.stderr)
            original = target.read_bytes()
            self.assertEqual(json.loads(original)["status"], "RESEARCH_ANALYZED")
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 2)
            self.assertEqual(target.read_bytes(), original)

    def test_invalid_json_and_blocked_history_have_different_exits(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory, "input.json")
            source.write_text("not json")
            command = [sys.executable, str(ROOT / "analyze_m100.py"), "--input", str(source)]
            self.assertEqual(subprocess.run(command, capture_output=True).returncode, 2)
            source.write_text("{}")
            result = subprocess.run(command, capture_output=True)
            self.assertEqual(result.returncode, 1)
            self.assertEqual(json.loads(result.stdout)["direction"], "NO_CALL")
