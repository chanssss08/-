"""Exercise the offline runner end-to-end on isolated synthetic repositories.

These tests validate the runner, NOT the M100 predictive engine or real data.
"""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "run_offline_acceptance.py"


def runner_module():
    spec = importlib.util.spec_from_file_location("m100_offline_runner_test_target", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_checkout(root, *, broken_test=False, skipped_test=False, scored=0):
    (root / "engine.py").write_text("# synthetic core\n", encoding="utf-8")
    (root / "model.py").write_text("# synthetic model\n", encoding="utf-8")
    tests = root / "tests"
    tests.mkdir()
    source = (
        "import unittest\nclass Smoke(unittest.TestCase):\n"
        " def test_pass(self): self.assertEqual(1,1)\n"
        if not broken_test else
        "import nonexistent_m100_offline_runner_dependency_xyz\n"
    )
    if skipped_test:
        source = (
            "import unittest\nclass Pending(unittest.TestCase):\n"
            " @unittest.skip('synthetic required regression')\n"
            " def test_pending(self): self.assertTrue(True)\n"
        )
    (tests / "test_smoke.py").write_text(source, encoding="utf-8")
    folder = root / "data" / "matches"
    folder.mkdir(parents=True)
    (folder / "release_gate_audit.json").write_text(
        json.dumps({"status": "PRODUCTION_GATE_CLOSED",
                    "production_gate_open": False, "planned_matches": 30,
                    "scored_matches": scored,
                    "research_cohort_admission": "BLOCKED_INCOMPLETE_OR_UNVERIFIED_COHORT",
                    "untouched_holdout_verified": False,
                    "blockers": ["outcomes_pending"]}), encoding="utf-8")


class OfflineAcceptanceRunnerTests(unittest.TestCase):
    def test_valid_synthetic_code_passes_checks_without_production_promotion(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            make_checkout(root)
            output = root / "acceptance.json"
            rc = runner_module().run_acceptance(root, output=output)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(rc, 0, report)
            self.assertTrue(report["all_checks_passed"])
            self.assertFalse(report["production_validated"])
            self.assertEqual(report["prospective_evidence"]["official_scored_matches"], 0)
            self.assertFalse(report["prospective_evidence"]["production_ready"])

    def test_failing_import_cannot_pass_offline_acceptance(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            make_checkout(root, broken_test=True)
            output = root / "acceptance.json"
            self.assertNotEqual(runner_module().run_acceptance(root, output=output), 0)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertFalse(report["all_checks_passed"])
            self.assertTrue(any(s["returncode"] != 0 for s in report["steps"]
                                if s["name"] in {"test_discovery", "unit_tests"}))

    def test_skipped_unit_test_never_passes_complete_offline_acceptance(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            make_checkout(root, skipped_test=True)
            output = root / "acceptance.json"
            rc = runner_module().run_acceptance(root, output=output)
            self.assertNotEqual(rc, 0)
            report = json.loads(output.read_text(encoding="utf-8"))
            step = next(s for s in report["steps"] if s["name"] == "unit_tests")
            self.assertNotEqual(step["returncode"], 0)
            self.assertIn("skipped: 1", step["stdout_tail"])
            self.assertFalse(report["all_checks_passed"])

    def test_release_gate_requires_explicit_nonempty_blockers(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            make_checkout(root)
            file = root / "data" / "matches" / "release_gate_audit.json"
            report = json.loads(file.read_text(encoding="utf-8"))
            report["blockers"] = []
            file.write_text(json.dumps(report), encoding="utf-8")
            output = root / "acceptance.json"
            rc = runner_module().run_acceptance(root, output=output)
            self.assertNotEqual(rc, 0)
            actual = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(actual["steps"][-1]["reason"],
                             "missing_or_invalid_production_blockers")

    def test_runner_never_overwrites_prior_report(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            make_checkout(root)
            output = root / "acceptance.json"
            output.write_text('OLD_AUDIT_NOT_TO_BE_OVERWRITTEN', encoding="utf-8")
            self.assertEqual(runner_module().run_acceptance(root, output=output), 2)
            self.assertEqual(output.read_text(encoding="utf-8"),
                             'OLD_AUDIT_NOT_TO_BE_OVERWRITTEN')

    def test_corrupt_prospective_cohort_counts_block_offline_acceptance(self):
        for scored in (-1, 31, True):
            with self.subTest(scored=scored), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                make_checkout(root, scored=scored)
                output = root / "acceptance.json"
                self.assertNotEqual(runner_module().run_acceptance(root, output=output), 0)
                report = json.loads(output.read_text(encoding="utf-8"))
                self.assertEqual(report["steps"][-1]["reason"],
                                 "invalid_prospective_cohort_counts")
                self.assertFalse(report["all_checks_passed"])

    def test_missing_core_refuses_acceptance_without_running_placeholder_tests(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            output = root / "acceptance.json"
            self.assertNotEqual(runner_module().run_acceptance(root, output=output), 0)
            report = json.loads(output.read_text(encoding="utf-8"))
            self.assertFalse(report["all_checks_passed"])
            self.assertEqual(report["steps"][0]["reason"], "missing_engine_or_model")


if __name__ == "__main__":
    unittest.main()
