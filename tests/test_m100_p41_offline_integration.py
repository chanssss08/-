"""P4.1 optional Windows offline driver attachment tests (no Actions)."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.run_offline_acceptance import run_acceptance


class P41OfflineIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "engine.py").write_text("# synthetic\n", encoding="utf-8")
        (self.root / "model.py").write_text("# synthetic\n", encoding="utf-8")
        folder = self.root / "data/matches"
        folder.mkdir(parents=True)
        (folder / "release_gate_audit.json").write_text(json.dumps({
            "status": "PRODUCTION_GATE_CLOSED", "production_gate_open": False,
            "planned_matches": 30, "scored_matches": 0,
            "blockers": ["original source time and cohort still blocked"],
            "untouched_holdout_verified": False,
        }), encoding="utf-8")
        self.parent = self.root / "parent.json"
        self.child = self.root / "p41.json"

    def ok_subprocess(self, args, **kwargs):
        return subprocess.CompletedProcess(args, 0, "synthetic step ok", "")

    def p41_success(self, argv):
        self.child.write_text(json.dumps({
            "status": "P41_FULL_REGISTERED_COHORT_STILL_INCOMPLETE_RESEARCH_ONLY",
            "registered_unique_fixtures": 50,
            "original_frozen_forecast_records": 34,
            "first_scored_subset_records": 15,
            "official_1x2_accuracy_authorized": False,
            "production_ready": False,
        }), encoding="utf-8")
        return 0

    def test_opt_in_does_not_rewrite_prod_gate(self):
        with patch("subprocess.run", side_effect=self.ok_subprocess), patch(
                "scripts.m100_p41_forward_evidence_gate.main",
                side_effect=self.p41_success) as launched:
            code = run_acceptance(self.root, output=self.parent,
                                  p41_forward_evidence=True, p41_output=self.child)
        self.assertEqual(code, 0)
        launched.assert_called_once()
        report = json.loads(self.parent.read_text(encoding="utf-8"))
        self.assertEqual(report["p41_forward_evidence"]["returncode"], 0)
        self.assertEqual(report["steps"][-1]["registered"], 50)
        self.assertFalse(report["p41_forward_evidence"]
                         ["complete_source_authenticated_prospective_cohort"])
        self.assertFalse(report["production_validated"])

    def test_default_does_not_run_p41(self):
        with patch("subprocess.run", side_effect=self.ok_subprocess), patch(
                "scripts.m100_p41_forward_evidence_gate.main") as launched:
            self.assertEqual(run_acceptance(self.root, output=self.parent), 0)
        launched.assert_not_called()
        self.assertNotIn("p41_forward_evidence",
                         json.loads(self.parent.read_text(encoding="utf-8")))

    def test_p41_bad_report_blocks_offline_code_gate(self):
        def bad(argv):
            self.child.write_text(json.dumps({
                "status": "P41_FORWARD_COHORT_AUDIT_BLOCKED",
                "production_ready": False,
            }), encoding="utf-8")
            return 1
        with patch("subprocess.run", side_effect=self.ok_subprocess), patch(
                "scripts.m100_p41_forward_evidence_gate.main", side_effect=bad):
            code = run_acceptance(self.root, output=self.parent,
                                  p41_forward_evidence=True, p41_output=self.child)
        self.assertEqual(code, 1)
        report = json.loads(self.parent.read_text(encoding="utf-8"))
        self.assertFalse(report["all_checks_passed"])

    def test_parent_and_child_path_collision_rejected(self):
        with patch("subprocess.run", side_effect=self.ok_subprocess), patch(
                "scripts.m100_p41_forward_evidence_gate.main") as launched:
            code = run_acceptance(self.root, output=self.parent,
                                  p41_forward_evidence=True, p41_output=self.parent)
        self.assertEqual(code, 1)
        launched.assert_not_called()
        self.assertEqual(json.loads(self.parent.read_text(encoding="utf-8"))[
            "p41_forward_evidence"]["status"],
            "p41_parent_or_child_report_paths_must_differ")

    def test_p41_prior_unit_test_failure_skips_source_audit(self):
        def bad_subprocess(args, **kwargs):
            return subprocess.CompletedProcess(args, 1, "", "")
        with patch("subprocess.run", side_effect=bad_subprocess), patch(
                "scripts.m100_p41_forward_evidence_gate.main") as launched:
            code = run_acceptance(self.root, output=self.parent,
                                  p41_forward_evidence=True, p41_output=self.child)
        self.assertEqual(code, 1)
        launched.assert_not_called()
        self.assertFalse(self.child.exists())


if __name__ == "__main__":
    unittest.main()
