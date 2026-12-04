"""P3.4 combined offline entry: only run full archive after all prechecks."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.run_offline_acceptance import run_acceptance
from test_m100_p34_source_replay_gate import valid_receipt


class P34IntegratedOfflineDriverTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "engine.py").write_text("# mock engine\n", encoding="utf-8")
        (self.root / "model.py").write_text("# mock model\n", encoding="utf-8")
        folder = self.root / "data/matches"
        folder.mkdir(parents=True)
        (folder / "release_gate_audit.json").write_text(json.dumps({
            "status": "PRODUCTION_GATE_CLOSED",
            "production_gate_open": False,
            "planned_matches": 30, "scored_matches": 0,
            "untouched_holdout_verified": False,
            "blockers": ["source and prospective scoring incomplete"],
        }), encoding="utf-8")
        self.source_runner = self.root / "scripts/m100_p31_full_archive_goal_shape_replay.py"
        self.source_runner.parent.mkdir(parents=True)
        self.source_runner.write_text("# subprocess mock, not original P3.1 runner\n",
                                      encoding="utf-8")
        self.output = self.root / "parent.json"
        self.child = self.root / "original-source.json"
        self.n = 0

    def stub_ok(self, command, **kwargs):
        self.n += 1
        if any("m100_p31_full_archive_goal_shape_replay.py" in str(x) for x in command):
            self.child.write_text(json.dumps(valid_receipt()), encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, "source verified", "")
        return subprocess.CompletedProcess(command, 0, "prerequisite ok", "")

    def load_parent(self):
        return json.loads(self.output.read_text(encoding="utf-8"))

    def test_integrated_source_gate_succeeds_only_with_all_prechecks(self):
        with patch("subprocess.run", side_effect=self.stub_ok):
            code = run_acceptance(self.root, output=self.output,
                                  p31_full_replay=True, p31_output=self.child)
        self.assertEqual(code, 0)
        report = self.load_parent()
        self.assertEqual(len(report["steps"]), 5)
        self.assertTrue(report["all_checks_passed"])
        self.assertFalse(report["production_validated"])
        self.assertEqual(report["p31_full_original_source_replay"]["original_gzip_bodies_verified"], 45)
        self.assertEqual(report["p31_full_original_source_replay"]["same_fixture_replayed"], 3657)
        self.assertEqual(self.n, 4)

    def test_failed_unit_check_skips_expensive_source_replay(self):
        def bad_unit(command, **kwargs):
            self.n += 1
            return subprocess.CompletedProcess(command, 1 if self.n == 3 else 0, "", "")
        with patch("subprocess.run", side_effect=bad_unit):
            code = run_acceptance(self.root, output=self.output,
                                  p31_full_replay=True, p31_output=self.child)
        self.assertEqual(code, 1)
        report = self.load_parent()
        self.assertEqual(report["p31_full_original_source_replay"]["status"],
                         "p34_not_run_prior_offline_checks_failed")
        self.assertFalse(self.child.exists())
        self.assertEqual(self.n, 3)

    def test_production_gate_invalid_skips_source_replay(self):
        path = self.root / "data/matches/release_gate_audit.json"
        doc = json.loads(path.read_text(encoding="utf-8"))
        doc["production_gate_open"] = True
        path.write_text(json.dumps(doc), encoding="utf-8")
        with patch("subprocess.run", side_effect=self.stub_ok):
            code = run_acceptance(self.root, output=self.output,
                                  p31_full_replay=True, p31_output=self.child)
        self.assertEqual(code, 1)
        self.assertEqual(self.n, 3)
        self.assertFalse(self.child.exists())

    def test_same_parent_and_child_file_is_never_allowed(self):
        with patch("subprocess.run", side_effect=self.stub_ok):
            code = run_acceptance(self.root, output=self.output,
                                  p31_full_replay=True, p31_output=self.output)
        self.assertEqual(code, 1)
        self.assertEqual(self.n, 3)
        self.assertEqual(self.load_parent()["p31_full_original_source_replay"]["status"],
                         "p34_parent_child_report_paths_must_differ")

    def test_optional_replay_absent_by_default(self):
        with patch("subprocess.run", side_effect=self.stub_ok):
            code = run_acceptance(self.root, output=self.output)
        self.assertEqual(code, 0)
        self.assertEqual(self.n, 3)
        self.assertEqual(self.load_parent()["p31_full_original_source_replay"]["status"],
                         "NOT_REQUESTED")

    def test_missing_checkout_cannot_mark_source_verified(self):
        (self.root / "model.py").unlink()
        code = run_acceptance(self.root, output=self.output, p31_full_replay=True)
        self.assertEqual(code, 1)
        self.assertEqual(self.load_parent()["p31_full_original_source_replay"]["status"],
                         "NOT_RUN_MISSING_ENGINE_OR_MODEL")
        self.assertFalse(self.load_parent()["all_checks_passed"])


if __name__ == "__main__":
    unittest.main()
