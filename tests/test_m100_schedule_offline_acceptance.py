"""Offline M100 acceptance must never mistake missing code for a green result."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.m100_schedule_offline_acceptance import COMPILE, PATTERNS, acceptance


def create_minirepo(root, test_name="test_demo_unique.py"):
    root = Path(root)
    for relative in COMPILE:
        file = root / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("VALUE = 1\n", encoding="utf-8")
    t = root / "tests" / test_name
    t.parent.mkdir(parents=True, exist_ok=True)
    t.write_text(
        "import unittest\n"
        "class Passed(unittest.TestCase):\n"
        "    def test_one(self): self.assertEqual(1, 1)\n",
        encoding="utf-8")
    return test_name


class LocalAcceptanceContractTests(unittest.TestCase):
    def test_green_software_tests_still_do_not_claim_predictive_evidence(self):
        with TemporaryDirectory() as tmp:
            pat = create_minirepo(tmp)
            r = acceptance(root=tmp, patterns=(pat,))
            self.assertEqual(r["status"], "OFFLINE_REGRESSION_PASS_NOT_MODEL_VALIDATION")
            self.assertEqual(r["tests_executed"], 1)
            self.assertEqual(r["issues"], [])
            self.assertFalse(r["production_ready"])
            self.assertFalse(r["full_cohort_accuracy_validated"])
            self.assertEqual(r["real_match_predictions_evaluated"], 0)

    def test_missing_test_file_fails_closed(self):
        with TemporaryDirectory() as tmp:
            create_minirepo(tmp, "test_present_unique.py")
            r = acceptance(root=tmp, patterns=("test_missing_unique.py",))
            self.assertEqual(r["status"], "OFFLINE_REGRESSION_BLOCKED")
            self.assertIn("test_file_missing:test_missing_unique.py", r["issues"])

    def test_recent_p1_regressions_cannot_be_silently_omitted(self):
        self.assertTrue({
            "test_m100_schedule_fatigue_stress.py",
            "test_m100_component_ablation.py",
            "test_m100_component_temporal_replication.py",
            "test_m100_paired_block_uncertainty.py",
        }.issubset(set(PATTERNS)))
        self.assertTrue({
            "m100_schedule_fatigue_stress.py",
            "m100_paired_block_uncertainty.py",
            "scripts/m100_component_ablation.py",
            "scripts/m100_component_temporal_replication.py",
        }.issubset(set(COMPILE)))

    def test_empty_or_unsafe_test_patterns_fail_closed(self):
        with TemporaryDirectory() as tmp:
            create_minirepo(tmp)
            for requested in ((), ("../test_escape.py",), ("test_demo_unique.py",) * 2):
                with self.subTest(requested=requested):
                    r = acceptance(root=tmp, patterns=requested)
                    self.assertEqual(r["status"], "OFFLINE_REGRESSION_BLOCKED")
                    self.assertEqual(r["tests_executed"], 0)
                    self.assertTrue(r["issues"])

    def test_skipped_test_is_not_a_green_offline_regression(self):
        with TemporaryDirectory() as tmp:
            pat = create_minirepo(tmp, "test_intentional_skip_unique.py")
            (Path(tmp) / "tests" / pat).write_text(
                "import unittest\n"
                "class Skipped(unittest.TestCase):\n"
                "    @unittest.skip('synthetic coverage gap')\n"
                "    def test_missing(self): self.assertTrue(True)\n",
                encoding="utf-8")
            r = acceptance(root=tmp, patterns=(pat,))
            self.assertEqual(r["status"], "OFFLINE_REGRESSION_BLOCKED")
            self.assertEqual(len(r["skipped"]), 1)
            self.assertIn("test_cases_skipped:1", r["issues"])

    def test_syntax_error_stays_blocked_even_if_tests_are_green(self):
        with TemporaryDirectory() as tmp:
            pat = create_minirepo(tmp, "test_syntax_case_unique.py")
            (Path(tmp) / "m100_engine.py").write_text("def broken(:\n", encoding="utf-8")
            r = acceptance(root=tmp, patterns=(pat,))
            self.assertEqual(r["tests_executed"], 1)
            self.assertEqual(r["status"], "OFFLINE_REGRESSION_BLOCKED")
            self.assertTrue(any(s.startswith("source_compile_failed:m100_engine.py:")
                                for s in r["issues"]))


if __name__ == "__main__":
    unittest.main()
