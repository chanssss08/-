import json
import tempfile
import unittest
from pathlib import Path

from scripts.report_build_manifest import INPUTS, REPORTS, build_manifest, verify_manifest


class ReportBuildManifestTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        for path in (*INPUTS, *REPORTS, "scripts/example.py", "data/matches/verified_score_overrides.json"):
            target = self.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("{}\n", encoding="utf-8")

    def test_unchanged_build_matches(self):
        report = build_manifest(self.root, "synthetic-revision")
        self.assertEqual(verify_manifest(self.root, report), [])
        self.assertEqual(len(report["report_sha256"]), len(REPORTS))

    def test_raw_input_change_is_detected(self):
        report = build_manifest(self.root, "test")
        (self.root / INPUTS[0]).write_text("changed\n")
        self.assertIn("input_sha256_mismatch", verify_manifest(self.root, report))

    def test_code_change_is_detected(self):
        report = build_manifest(self.root, "test")
        (self.root / "scripts/example.py").write_text("changed\n")
        self.assertIn("source_sha256_mismatch", verify_manifest(self.root, report))

    def test_report_change_is_detected(self):
        report = build_manifest(self.root, "test")
        (self.root / REPORTS[0]).write_text('{"changed": true}\n')
        self.assertIn("report_sha256_mismatch", verify_manifest(self.root, report))

    def test_missing_report_refuses_build_and_verification(self):
        report = build_manifest(self.root, "test")
        (self.root / REPORTS[-1]).unlink()
        with self.assertRaises(ValueError):
            build_manifest(self.root, "test")
        self.assertTrue(verify_manifest(self.root, report))

    def test_new_input_and_new_source_are_detected(self):
        report = build_manifest(self.root, "test")
        (self.root / "scripts/new.py").write_text("# new\n")
        (self.root / "data/matches/frozen_predictions.jsonl").write_text("{}\n")
        self.assertEqual(set(verify_manifest(self.root, report)),
                         {"input_sha256_mismatch", "source_sha256_mismatch"})

    def test_result_corrections_are_part_of_inputs(self):
        report = build_manifest(self.root, "test")
        self.assertIn("data/matches/verified_score_overrides.json", report["input_sha256"])

    def test_malformed_report_json_refuses_build(self):
        (self.root / REPORTS[0]).write_text("not json")
        with self.assertRaises(ValueError):
            build_manifest(self.root, "test")

    def test_nonobject_report_refuses_build(self):
        (self.root / REPORTS[0]).write_text("[]")
        with self.assertRaises(ValueError):
            build_manifest(self.root, "test")

    def test_runtime_package_sources_are_pinned(self):
        package = self.root / "market_validation"
        package.mkdir()
        path = package / "common.py"
        path.write_text("# first\n")
        report = build_manifest(self.root, "test")
        self.assertIn("market_validation/common.py", report["source_sha256"])
        path.write_text("# changed\n")
        self.assertIn("source_sha256_mismatch", verify_manifest(self.root, report))

    def test_missing_or_unsupported_manifest_fails(self):
        for value in (None, [], {}, {"schema_version": 2}):
            self.assertTrue(verify_manifest(self.root, value))


if __name__ == "__main__":
    unittest.main()
