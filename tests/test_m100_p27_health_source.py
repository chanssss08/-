"""P2.7 health surfaces recorded gzip hashes without claiming Python replay."""
from __future__ import annotations
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import engine


class P27CompressedSourceHealthTests(unittest.TestCase):
    def test_recorded_45_gzip_sources_reported_not_python_replay(self):
        value = engine.health()["historical_compressed_source_integrity"]
        self.assertEqual(value["status"],
            "P27_RECORDED_45_GITHUB_GZIP_SHA256_CHECKS_MATCH_ARCHIVE_MANIFEST")
        self.assertEqual(value["recorded_original_gzip_bodies_hashed"], 45)
        self.assertEqual(value["manifest_claimed_extracted_rows"], 14635)
        self.assertFalse(value["full_original_python_replay_completed"])
        self.assertFalse(value["source_gzip_bytes_rehashed_by_this_health_call"])
        self.assertFalse(value["production_ready"])

    def test_missing_recorded_evidence_blocks_cleanly(self):
        with TemporaryDirectory() as d, patch.object(
                engine, "__file__", str(Path(d) / "engine.py")):
            value = engine._historical_archive_source_health()
        self.assertEqual(value["status"],
            "P27_COMPRESSED_SOURCE_AUDIT_NOT_RECONCILED")
        self.assertEqual(value["recorded_original_gzip_bodies_hashed"], 0)
        self.assertFalse(value["full_original_python_replay_completed"])


if __name__ == "__main__":
    unittest.main()
