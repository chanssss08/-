"""Regression: offline acceptance discovery must fail closed for import errors."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class OfflineDiscoveryGuardTests(unittest.TestCase):
    def test_unittest_discovery_import_error_is_a_failure(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "tests"
            folder.mkdir()
            (folder / "test_broken.py").write_text(
                "import missing_module_for_m100_discovery_guard_12345\n", encoding="utf-8")
            statement = (
                "import unittest,sys; loader=unittest.TestLoader(); "
                "suite=loader.discover('tests',pattern='test_*.py'); "
                "n=suite.countTestCases(); print(n); "
                "print('discovery_errors:',loader.errors); "
                "sys.exit(0 if n and not loader.errors else 1)"
            )
            proc = subprocess.run([sys.executable, "-c", statement], cwd=d,
                                  capture_output=True, text=True, check=False)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("discovery_errors:", proc.stdout)

    def test_valid_discovery_remains_successful(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "tests"
            folder.mkdir()
            (folder / "test_valid.py").write_text(
                "import unittest\nclass Good(unittest.TestCase):\n"
                "    def test_ok(self): self.assertTrue(True)\n", encoding="utf-8")
            statement = (
                "import unittest,sys; loader=unittest.TestLoader(); "
                "suite=loader.discover('tests',pattern='test_*.py'); "
                "n=suite.countTestCases(); print(n); "
                "print('discovery_errors:',loader.errors); "
                "sys.exit(0 if n and not loader.errors else 1)"
            )
            proc = subprocess.run([sys.executable, "-c", statement], cwd=d,
                                  capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
